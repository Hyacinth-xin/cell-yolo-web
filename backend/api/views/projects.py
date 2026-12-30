"""项目内显式授权，个人任务不自动共享。"""
from pathlib import Path

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ..access import projects_for, shared_with
from ..models import (Activity, ExperimentGroup, Project, ProjectTask,
                      Submission, Task, TaskGrant, User)


class Conflict(APIException):
    status_code = 409
    default_detail = '状态已变化，请刷新后重试。'


def field(data, key, limit, required=False):
    value = data.get(key, '')
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise ValidationError(f'请核对字段 {key}，长度不能超过 {limit}。')
    return value.strip()


def existing_member(data):
    user = User.objects.filter(username=field(data, 'member', 100, True)).first()
    if not user:
        raise ValidationError('未找到该账号，请检查用户名或让对方先注册。')
    return user


def number(value):
    if type(value) is not int or not 0 < value < 2 ** 63:
        raise ValidationError('编号无效。')
    return value


def record(actor, action, project=None):
    Activity.objects.create(actor=actor, action=action[:300], project=project)


def logs(query):
    return [dict(actor=e.actor.username, action=e.action, time=e.created)
            for e in query.select_related('actor').order_by('-pk')[:50]]


def require(ok):
    if not ok:
        raise PermissionDenied('没有此操作的权限。')


def editable(account, pid, *, revoking=False):
    p = get_object_or_404(Project.objects.select_for_update(), pk=number(pid))
    require(p.owner_id == account.pk or p.members.filter(user=account).exists())
    if p.archived and not revoking:
        raise Conflict('项目已归档，仅可查看。')
    return p


def attach(p, account, task, data):
    require(task.user_id == account.pk)
    group_id = data.get('group_id')
    group = None if group_id is None else get_object_or_404(p.groups, pk=number(group_id))
    if ProjectTask.objects.filter(task=task).exists():
        raise Conflict('任务已关联项目。')
    ProjectTask.objects.create(project=p, task=task, group=group, sample=field(data, 'sample', 100),
                               conditions=field(data, 'conditions', 500))
    record(account, '关联分析任务 ' + task.task_id[:8], p)


def attach_new(account, task, data):
    # 与任务同一事务。只在用户显式选择项目时执行。
    attach(editable(account, data['project_id']), account, task, data)


def describe(p, a):
    return dict(id=p.pk, name=p.name, purpose=p.purpose, archived=p.archived,
                owner=p.owner.username, mine=p.owner_id == a.pk,
                groups=list(p.groups.values('id', 'name')))


class ProjectsView(APIView):
    def get(self, request):
        a = request.account
        projects = projects_for(a).select_related('owner').order_by('archived', '-id')
        return Response({'projects': [describe(p, a) for p in projects]})

    @transaction.atomic
    def post(self, request):
        name = field(request.data, 'name', 100, True)
        p = Project.objects.create(owner=request.account, name=name, purpose=field(request.data, 'purpose', 500))
        record(request.account, '创建项目 ' + name, p)
        return Response(describe(p, request.account), status=201)


def roster(p):
    return User.objects.filter(Q(pk=p.owner_id) | Q(projectmember__project=p)).distinct()


def version_info(v):
    return dict(id=v.pk, number=v.number, status=v.status, reviewer=v.reviewer.username,
                snapshot=v.snapshot, submitted=v.submitted, decided=v.decided, comment=v.comment)


def item_info(item, account):
    task = item.task
    mine = task.user_id == account.pk
    grants = list(item.grants.select_related('user'))
    return dict(id=item.pk, task_id=task.task_id, title=task.task_name, state=task.status,
                owner=task.user.username, mine=mine, sample=item.sample, conditions=item.conditions,
                group=item.group.name if item.group else '',
                export=mine or any(g.user_id == account.pk and g.can_export for g in grants),
                grants=[dict(member=g.user.username, export=g.can_export) for g in grants] if mine else [],
                versions=[version_info(v) for v in item.versions.select_related('reviewer').order_by('-number')])


class ProjectView(APIView):
    def get(self, request, pk):
        a = request.account
        p = get_object_or_404(projects_for(a), pk=pk)
        items = p.items.filter(Q(task__user=a) | Q(pk__in=shared_with(a)), task__is_deleted=False)
        available = Task.objects.filter(user=a, project_item__isnull=True, status='completed')
        return Response(dict(
            **describe(p, a), members=list(roster(p).order_by('id').values_list('username', flat=True)),
            items=[item_info(item, a) for item in items.select_related('task__user', 'group').order_by('-id')],
            available=list(available.order_by('-id').values('task_id', 'task_name')),
            logs=logs(p.events.all()) if p.owner_id == a.pk else []))

    @transaction.atomic
    def post(self, request, pk):
        a, data = request.account, request.data
        op = data.get('action')
        p = editable(a, pk, revoking=op == 'grant' and data.get('mode') == 'none')
        if op in ('add', 'remove', 'group', 'archive'):
            require(a.pk == p.owner_id)
            self.manage(p, a, op, data)
        elif op == 'attach':
            task = get_object_or_404(Task.objects.select_for_update(), user=a, status='completed',
                                     task_id=field(data, 'task_id', 36, True))
            attach(p, a, task, data)
        else:
            item = get_object_or_404(p.items.select_for_update(), pk=number(data.get('item_id')))
            if op == 'decide':
                self.decide(p, a, item, data)
            else:
                require(item.task.user_id == a.pk)
                self.change_item(p, a, item, op, data)
        return Response({'ok': True})

    def manage(self, p, a, op, data):
        if op == 'archive':
            if (Submission.objects.filter(item__project=p, status='pending').exists()
                    or p.items.filter(task__status__in=('pending', 'processing')).exists()):
                raise Conflict('仍有运行中的分析或待复核的结果。')
            p.archived = True
            p.save(update_fields=['archived'])
            record(a, '归档项目', p)
        elif op == 'group':
            name = field(data, 'name', 80, True)
            if not p.groups.get_or_create(name=name)[1]:
                raise Conflict('已有同名分组。')
            record(a, '创建分组 ' + name, p)
        else:
            user = existing_member(data)
            if user.pk == p.owner_id:
                raise Conflict('项目负责人已在项目中，不能移除。')
            if op == 'add':
                if not p.members.get_or_create(user=user)[1]:
                    raise Conflict('该账号已经是项目成员。')
            else:
                member = get_object_or_404(p.members, user=user)
                # 收回访问权和待办，保留历史结论，未提交的私有任务回到个人列表。
                Submission.objects.filter(item__project=p, reviewer=user, status='pending').update(
                    status='returned', decided=timezone.now(), comment='复核人已退出项目，请重新指定。')
                Submission.objects.filter(item__project=p, item__task__user=user, status='pending').update(
                    status='returned', decided=timezone.now(), comment='提交人已退出项目。')
                TaskGrant.objects.filter(Q(user=user) | Q(item__task__user=user), item__project=p).delete()
                p.items.filter(task__user=user, versions__isnull=True).delete()
                member.delete()
            record(a, ('添加成员 ' if op == 'add' else '移除成员 ') + user.username, p)

    def change_item(self, p, a, item, op, data):
        t = item.task
        if op == 'detach':
            if item.versions.exists():
                raise Conflict('已提交的版本必须保留，不能解除关联。')
            item.delete()
            record(a, '解除关联 ' + t.task_id[:8], p)
            return
        if t.status != 'completed' or t.is_deleted:
            raise Conflict('只能共享已完成的任务。')
        member = get_object_or_404(roster(p), username=field(data, 'member', 100, True))
        if member.pk == a.pk:
            raise ValidationError('请选择其他成员。')
        if op == 'grant':
            mode = data.get('mode')
            if mode == 'none':
                item.grants.filter(user=member).delete()
            elif mode in ('view', 'export'):
                item.grants.update_or_create(user=member, defaults={'can_export': mode == 'export'})
            else:
                raise ValidationError('请选择查看、导出或撤销。')
            title = {'view': '授权查看', 'export': '授权查看与导出', 'none': '撤销共享'}[mode]
        elif op == 'submit':
            from .task import _read_result
            last = item.versions.order_by('-number').first()
            if last and last.status != 'returned':
                raise Conflict('仅退回后可以再次提交。')
            try:
                result = _read_result(t)
            except (ValueError, OSError) as exc:
                raise Conflict('结果不可读，请检查数据。') from exc
            params = result.get('parameters')
            if params is None and t.task_name != '新 导入任务':
                params = {'conf': t.conf if t.conf >= 0 else None, 'imgsz': t.imgsz or None, 'fps': t.fps or None}
            snapshot = dict(task_id=t.task_id, author=a.username, model=Path(t.model.model_name).name,
                            video=t.video.video_name, model_sha256=result.get('model_sha256'),
                            video_sha256=result.get('video_sha256'), note=field(data, 'note', 500),
                            parameters=params or {})
            item.versions.create(number=last.number + 1 if last else 1, reviewer=member, snapshot=snapshot)
            title = '提交复核'
        else:
            raise ValidationError('未知项目操作。')
        record(a, f'{title} · {member.username} · {t.task_id[:8]}', p)

    def decide(self, p, a, item, data):
        version = get_object_or_404(item.versions, pk=number(data.get('version_id')))
        require(version.reviewer_id == a.pk and item.task.user_id != a.pk)
        decision = data.get('decision')
        if decision not in ('approved', 'returned'):
            raise ValidationError('请选择复核结论。')
        comment = field(data, 'comment', 1000, decision == 'returned')
        if not item.versions.filter(pk=version.pk, status='pending').update(
                status=decision, comment=comment, decided=timezone.now()):
            raise Conflict('该版本已处理。')
        record(a, ('通过' if decision == 'approved' else '退回') + f' · {item.task.task_id[:8]} v{version.number}', p)

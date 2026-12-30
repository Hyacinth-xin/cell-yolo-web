"""实验室角色只授予成员管理和模型发布权限，不改变项目权限。"""
from pathlib import Path

from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import Activity, LabConfig, LabMember, LabModel, ModelFile, User
from .projects import Conflict, existing_member, logs, number, record, require


def capabilities(account):
    cfg = LabConfig.objects.filter(pk=1).first()
    admin = bool(cfg and cfg.admin_id == account.pk)
    member = LabMember.objects.filter(user=account).first()
    enabled = bool(cfg and cfg.enabled)
    return dict(admin=admin, enabled=enabled, access=enabled and (admin or bool(member)),
                curator=enabled and (admin or bool(member and member.curator)))


class SessionInfo(APIView):
    def get(self, request):
        user = User.objects.filter(pk=request.session.get('celltrack_user_id')).first()
        if not user:
            return Response({'user': None})
        return Response({'user': dict(id=user.pk, username=user.username, email=user.email,
                                      dark_mode=user.dark_mode, model_base_path=user.model_base_path,
                                      output_base_path=user.output_base_path), 'lab': capabilities(user)})


class LabSwitch(APIView):
    @transaction.atomic
    def post(self, request):
        user = request.account
        cfg = get_object_or_404(LabConfig.objects.select_for_update(), pk=1, admin=user)
        enabled = request.data.get('enabled')
        if type(enabled) is not bool:
            raise ValidationError('请指定开关状态。')
        if cfg.enabled != enabled:
            cfg.enabled = enabled
            cfg.save(update_fields=['enabled'])
            record(user, '开启实验室管理' if enabled else '关闭实验室管理')
        return Response(capabilities(user))


def lab_access(account):
    rights = capabilities(account)
    if not rights['enabled']:
        raise NotFound('实验室管理未开启。')
    require(rights['access'])
    return rights


def publications():
    from django.db.models import Q
    return LabModel.objects.select_related('model__user').filter(
        Q(model__user__labmember__curator=True) | Q(model__user__labconfig__pk=1),
        model__is_deleted=False, model__user__is_deleted=False)


def weight_file(model):
    root = Path(model.user.model_base_path).resolve()
    path = (root / model.model_path).resolve()
    if not path.is_file() or path.parent != root or path.suffix.lower() != '.pt':
        raise Conflict('只能发布个人模型目录中的有效 .pt 文件。')
    return path


class LabView(APIView):
    def get(self, request):
        a = request.account
        rights = lab_access(a)
        published = [dict(id=m.id, name=m.model.model_name, owner=m.model.user.username)
                     for m in publications()]
        result = dict(models=published, available=[], members=[], logs=[])
        if rights['admin']:
            result.update(members=[dict(member=m.user.username, curator=m.curator)
                                   for m in LabMember.objects.filter(user__is_deleted=False)
                                   .exclude(user=a).select_related('user')],
                          logs=logs(Activity.objects.filter(project=None)))
        if rights['curator']:
            result['available'] = list(ModelFile.objects.filter(user=a, labmodel__isnull=True)
                                       .exclude(model_path='').values('id', 'model_name'))
        return Response(result)

    @transaction.atomic
    def post(self, request):
        a, data = request.account, request.data
        cfg = get_object_or_404(LabConfig.objects.select_for_update(), pk=1, enabled=True)
        rights = lab_access(a)
        action = data.get('action')
        if action in ('member', 'remove'):
            require(rights['admin'])
            user = existing_member(data)
            require(user.pk != cfg.admin_id)
            if action == 'remove':
                get_object_or_404(LabMember, user=user).delete()
                msg = '移除实验室成员 '
            else:
                curator = data.get('curator', False)
                if type(curator) is not bool:
                    raise ValidationError('成员类型无效。')
                LabMember.objects.update_or_create(user=user, defaults={'curator': curator})
                msg = '授予模型发布权 ' if curator else '设为普通成员 '
            if not data.get('curator') or action == 'remove':
                LabModel.objects.filter(model__user=user).delete()
            record(a, msg + user.username)
        elif action == 'publish':
            require(rights['curator'])
            model = get_object_or_404(ModelFile.objects.select_for_update(), user=a, pk=number(data.get('id')))
            weight_file(model)
            if LabModel.objects.get_or_create(model=model)[1]:
                record(a, '发布模型 ' + model.model_name)
        elif action == 'withdraw':
            public = get_object_or_404(publications(), pk=number(data.get('id')))
            require(rights['admin'] or public.model.user_id == a.pk)
            record(a, '撤下模型 ' + public.model.model_name)
            public.delete()
        else:
            raise ValidationError('未知操作。')
        return Response({'ok': True})


class LabDownload(APIView):
    def get(self, request, pk):
        lab_access(request.account)
        public = get_object_or_404(publications(), pk=pk)
        path = weight_file(public.model)
        response = FileResponse(path.open('rb'), as_attachment=True, filename=path.name)
        record(request.account, '下载模型 ' + public.model.model_name)
        return response

"""从服务器会话确定身份。任务文件、图片和导出的访问规则在同一处判断。"""
from django.conf import settings
from django.db.models import Q
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission

from .models import Project, ProjectTask, Task, User


class LoginRequired(APIException):
    status_code = 401
    default_detail = '请重新登录。'


def projects_for(account):
    return Project.objects.filter(
        Q(owner=account) | Q(members__user=account), owner__is_deleted=False
    ).distinct()


def shared_with(account, export=False):
    items = ProjectTask.objects.filter(project__in=projects_for(account), task__status='completed',
                                       task__is_deleted=False, task__user__is_deleted=False)
    if export:
        return items.filter(grants__user=account, grants__can_export=True)
    return items.filter(Q(grants__user=account) |
                        Q(versions__reviewer=account, versions__status='pending')).distinct()


class AccountAccess(BasePermission):
    public = {'test_api', 'login', 'register', 'logout', 'session_info'}
    readable = {'task_status', 'task_result', 'annotated_video', 'original_video',
                'frame_image', 'get_cells_by_task', 'get_cell_detail', 'trajectory_3d_image'}
    downloadable = {'export_data', 'export_task_data'}

    def has_permission(self, request, view):
        if request.method == 'OPTIONS':
            return True
        origin = request.headers.get('Origin')
        if origin and request.method not in ('GET', 'HEAD'):
            trusted = [f'{request.scheme}://{request.get_host()}', *settings.CORS_ALLOWED_ORIGINS]
            if origin not in trusted:
                raise PermissionDenied('请从应用页面操作。')
        route = getattr(request.resolver_match, 'url_name', None)
        if route in self.public:
            return True
        pk = getattr(request, 'session', {}).get('celltrack_user_id')
        account = User.objects.filter(pk=pk).first() if pk else None
        if not account:
            raise LoginRequired()
        request.account = account
        # 兼容原客户端提交的用户名，但不允许用其切换身份。
        sources = [request.query_params]
        if request.method in ('POST', 'PUT', 'PATCH'):
            sources.append(request.data)
        for data in sources:
            if not hasattr(data, 'get'):
                raise ValidationError('请提交对象形式的请求。')
            if 'username' in data and data.get('username') != account.username:
                if route == 'storage':
                    raise LoginRequired()
                raise PermissionDenied('账号与当前登录会话不符。')

        tid = view.kwargs.get('task_id')
        if tid is not None:
            if Task.objects.filter(task_id=tid, user=account).exists():
                return True
            if (route in self.readable | self.downloadable
                    and request.method in ('GET', 'HEAD')
                    and shared_with(account, route in self.downloadable).filter(task__task_id=tid).exists()):
                return True
            raise NotFound('任务不存在或无权访问。')
        return True

"""存储面板仅管理当前登录账号。所有不可逆操作必须显式确认。"""
import logging

from django.db import DatabaseError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import Task, User
from ..services.cleanup import (
    RETENTION, TASK_ID, cleanup_expired, cleanup_task, overview, restore_task,
)

logger = logging.getLogger(__name__)


def _account(request, data):
    pk = request.session.get('celltrack_user_id')
    if not pk or not isinstance(data, dict) or not isinstance(data.get('username'), str):
        return None
    return User.objects.filter(pk=pk, username=data['username']).first()


def _login_required():
    return Response({'error': '请退出后重新登录当前账号，再管理存储。'}, status=401)


class StorageView(APIView):
    parser_classes = [JSONParser]

    def get(self, request):
        user = _account(request, request.GET)
        if not user:
            return _login_required()
        return Response(overview(user, cleanup_expired(user)))

    def post(self, request):
        data = request.data
        user = _account(request, data)
        if not user:
            return _login_required()
        action = data.get('action')
        if action not in ('restore', 'purge', 'empty', 'compact', 'retention'):
            return Response({'error': '操作无效。'}, status=400)
        if action != 'restore' and data.get('confirm') is not True:
            return Response({'error': '需要明确确认本次操作。'}, status=400)
        if action == 'retention':
            days = data.get('retention_days')
            if type(days) is not int or days not in RETENTION:
                return Response({'error': '保留期只支持永久保留、7 天或 30 天。'}, status=400)
            User.objects.filter(pk=user.pk).update(trash_retention_days=days)
            return Response({'message': '已更新保留期。', 'freed_bytes': 0})
        ids = data.get('task_ids') if action == 'empty' else [data.get('task_id')]
        if (not isinstance(ids, list) or not ids or
                not all(isinstance(value, str) and TASK_ID.fullmatch(value) for value in ids)
                or len(set(ids)) != len(ids)):
            return Response({'error': '请指定本次操作的任务。'}, status=400)
        # 不用全量查询替代页面快照，确认对话框打开后新增的项目仍应保留。
        found = Task.all_objects.filter(user=user, task_id__in=ids, is_deleted=action != 'compact')
        if set(found.values_list('task_id', flat=True)) != set(ids):
            return Response({'error': '任务不存在或状态已变化，请刷新后重试。'}, status=409)
        freed, warnings = 0, []
        for task_id in ids:
            try:
                if action == 'restore':
                    restore_task(user, task_id)
                else:
                    size, warning = cleanup_task(user, task_id, compact=action == 'compact')
                    freed += size
                    if warning:
                        warnings.append(warning)
            except (ValueError, OSError, DatabaseError, Task.DoesNotExist, User.DoesNotExist) as exc:
                logger.warning('任务 %s 存储操作未完成', task_id, exc_info=True)
                reason = str(exc) if isinstance(exc, ValueError) else '请检查文件是否被占用、存储目录和任务状态。'
                if action != 'empty':
                    return Response({'error': reason}, status=409)
                warnings.append(f'{task_id} 已跳过，{reason}')
        message = {'restore': '已恢复任务。', 'purge': '已永久删除任务。',
                   'empty': '已处理选定的回收站任务。', 'compact': '已精简任务。'}[action]
        return Response({'message': message + ' '.join(warnings), 'freed_bytes': freed, 'warnings': warnings})

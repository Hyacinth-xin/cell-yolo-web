"""任务创建、进度、历史和结果管理。"""
import json
import logging
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil
from django.db import IntegrityError, close_old_connections, transaction
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import Cell, ModelFile, Task, TaskStatus, User, Video
from ..services.storage import archive_tasks
from ..services.video_processor import VideoProcessor


# 单机版本按提交顺序处理，避免多个大视频同时占满内存。
logger = logging.getLogger(__name__)
_workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix='video')


def _worker_owner():
    proc = psutil.Process()
    return f'{socket.gethostname()}:{proc.pid}:{proc.create_time()}'


def _owner_exited(owner):
    """只判断本机且确实已退出的进程。旧记录、其他主机和权限不明时不推断。"""
    if not owner:
        return False
    try:
        hostname, pid, created = owner.rsplit(':', 2)
        if hostname != socket.gethostname():
            return False
        return psutil.Process(int(pid)).create_time() != float(created)
    except psutil.NoSuchProcess:
        return True
    except (psutil.AccessDenied, ValueError, OSError):
        return False


def _fail_task(task_id, exc):
    """只终止仍在等待或处理的任务，避免覆盖已经提交的完成状态。"""
    message = str(exc).strip()[:4000] or type(exc).__name__
    now = timezone.now()
    with transaction.atomic():
        changed = Task.objects.filter(task_id=task_id, status__in=('pending', 'processing')).update(
            status='failed', error_message=message, updated_at=now)
        if changed:
            TaskStatus.objects.update_or_create(
                task_id=task_id, defaults={'status': 'failed', 'error_message': message,
                                           'progress': 0, 'worker_owner': None})


class ProcessTaskView(APIView):
    """先原子创建任务和状态，再提交给后台工作线程。"""

    def post(self, request):
        data = request.data
        task_id = data.get('task_id')
        username = data.get('username')
        video_id = data.get('video_id')
        if not isinstance(task_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,36}', task_id):
            return Response({'error': '请提供有效的任务 ID'}, status=400)
        if not username or not str(video_id).isdecimal():
            return Response({'error': '请提供用户名和有效的视频 ID'}, status=400)
        try:
            conf = float(data.get('conf', 0.3))
            imgsz, fps = int(data.get('imgsz', 1024)), int(data.get('fps', 10))
            if not 0 <= conf <= 1 or min(imgsz, fps) <= 0 or max(imgsz, fps) > 2147483647:
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            return Response({'error': '无效的任务参数'}, status=400)
        try:
            with transaction.atomic():
                user = User.objects.select_for_update().get(username=username)
                video = Video.objects.select_for_update().get(user=user, pk=video_id)
                model = ModelFile.objects.select_for_update().exclude(model_path='').get(
                    user=user, model_name=data.get('model_name', 'best_split.pt'))
                base = Path(user.output_base_path).resolve()
                video_path = base / video.video_path
                model_path = Path(user.model_base_path).resolve() / model.model_path
                if not video_path.is_file() or not model_path.is_file():
                    return Response({'error': '视频或模型文件不可用，请核对资源路径。'}, status=404)
                if (base / 'tasks' / task_id).exists() or Task.all_objects.filter(task_id=task_id).exists():
                    return Response({'error': '任务 ID 已存在，请重新创建任务。'}, status=409)
                task = Task.objects.create(
                    user=user, video=video, model=model, task_id=task_id, task_name=video.video_name,
                    conf=conf, imgsz=imgsz, fps=fps, annotated_video_name='tracking_result.mp4')
                if data.get('project_id') is not None:
                    from .projects import attach_new
                    attach_new(user, task, data)
                TaskStatus.objects.create(task=task, worker_owner=_worker_owner())
        except (User.DoesNotExist, Video.DoesNotExist, ModelFile.DoesNotExist):
            return Response({'error': '未找到用户、视频或可运行的模型。'}, status=404)
        except IntegrityError:
            return Response({'error': '任务记录冲突，请刷新后重试。'}, status=409)

        try:
            _workers.submit(self._process_video, task_id, str(video_path), str(model_path),
                            str(base), conf, imgsz, fps)
        except Exception as exc:
            _fail_task(task_id, exc)
            return Response({'error': f'任务提交失败: {exc}'}, status=500)
        return Response({'task_id': task_id, 'status': 'pending', 'message': '任务已提交'})

    @staticmethod
    def _process_video(task_id, video_path, model_path, output_base_path, conf, imgsz, fps):
        close_old_connections()
        try:
            with transaction.atomic():
                changed = Task.objects.filter(task_id=task_id, status='pending').update(
                    status='processing', updated_at=timezone.now())
                if not changed:
                    return
                TaskStatus.objects.filter(task_id=task_id).update(
                    status='processing', stage='extracting', updated_at=timezone.now())

            def progress_callback(stage, progress, data):
                # 各阶段的 100% 不能对外表示整项任务已交付。
                update = dict(progress=min(99, max(0, progress)), stage=stage, updated_at=timezone.now())
                for key in ('current_frame', 'total_frames'):
                    if key in data:
                        update[key] = data[key]
                TaskStatus.objects.filter(task_id=task_id, status='processing').update(**update)

            processor = VideoProcessor(model_path, output_base_path)
            result = processor.process_video(
                video_path, task_id, conf=conf, imgsz=imgsz, fps=fps,
                model_path=model_path, progress_callback=progress_callback)
            if result.get('status') != 'completed' or result.get('task_id') != task_id:
                raise ValueError('结果状态或任务编号不一致')
            with transaction.atomic():
                task = Task.objects.select_for_update().get(task_id=task_id, status='processing')
                if Cell.objects.filter(task=task).count() != result['row_count']:
                    raise ValueError('已保存的明细行数与结果不一致')
                task.status = 'completed'
                task.save(update_fields=['status', 'updated_at'])
                TaskStatus.objects.update_or_create(
                    task=task, defaults={'status': 'completed', 'progress': 100, 'error_message': None, 'worker_owner': None,
                                         'total_frames': result['total_frames'],
                                         'current_frame': result['total_frames']})
        except Exception as exc:
            logger.exception('任务 %s 失败', task_id)
            close_old_connections()
            try:
                _fail_task(task_id, exc)
            except Exception:
                logger.exception('无法写入任务 %s 的失败状态', task_id)
        finally:
            close_old_connections()


def _visible_tasks():
    return Task.objects.filter(user__is_deleted=False, video__is_deleted=False).select_related(
        'video', 'model', 'user', 'taskstatus')


def _read_result(task):
    folder = Path(task.user.output_base_path) / 'tasks' / task.task_id
    with (folder / 'result.json').open(encoding='utf-8') as stream:
        result = json.load(stream)
    if not isinstance(result, dict) or result.get('task_id') != task.task_id:
        raise ValueError('任务编号与结果文件不匹配')
    if result.get('status') != 'completed':
        raise ValueError('结果尚未完成')
    if not isinstance(result.get('cells'), list) or result.get('cell_count') != len(result['cells']):
        raise ValueError('分析结果与汇总数量不一致')
    if result.get('metrics_version'):
        for required in (folder / f'processed_cells_{task.task_id}.csv',
                         folder / 'output' / 'tracking_result.mp4'):
            if not required.is_file() or not required.stat().st_size:
                raise ValueError(f'结果文件缺失或为空: {required.name}')
    return result


def _task_payload(task):
    state = getattr(task, 'taskstatus', None)
    if task.status in ('pending', 'processing') and state and _owner_exited(state.worker_owner):
        _fail_task(task.task_id, RuntimeError('任务因服务退出而中断，请检查输出目录后重新创建任务。'))
        task.refresh_from_db()
        state.refresh_from_db()
    raw_name = task.model.model_name.replace('\\', '/').split('/')[-1]
    data = {
        'id': task.pk, 'task_id': task.task_id, 'task_name': task.task_name,
        'user_id': task.user_id, 'username': task.user.username,
        'video_id': task.video_id, 'video_name': task.video.video_name,
        'model_id': task.model_id, 'model_display_name': raw_name[:-3] if raw_name.lower().endswith('.pt') else raw_name,
        'status': task.status, 'error_message': task.error_message,
        'progress': state.progress if state else 0, 'stage': state.stage if state else None,
        'current_frame': state.current_frame if state else 0,
        'total_frames': state.total_frames if state else 0,
        'created_at': task.created_at, 'updated_at': task.updated_at,
        'annotated_video_name': task.annotated_video_name,
        # 旧包未记录的参数在数据库中使用保留值，展示时不能冒充实测参数。
        'conf': task.conf if task.conf >= 0 else None,
        'imgsz': task.imgsz or None, 'fps': task.fps or None,
    }
    if task.status == 'completed':
        try:
            data['result'] = _read_result(task)
            data['progress'] = 100
        except (OSError, ValueError) as exc:
            # 文件可能只是暂时离线。告知当前不可用，不改写历史记录。
            data.update(status='failed', progress=0, result_unavailable=True, error_message=f'结果不可用: {exc}')
    return data


def _for_viewer(result, task, account):
    if task.user_id != account.pk:
        for key in ('model_path', 'original_video_path', 'annotated_video_path'):
            result.pop(key, None)
        result['model_name'] = Path(result.get('model_name') or '').name
    return result


class TaskStatusView(APIView):
    def get(self, request, task_id):
        task = _visible_tasks().filter(task_id=task_id).first()
        if not task:
            return Response({'error': '任务不存在'}, status=404)
        data = _task_payload(task)
        if 'result' in data:
            _for_viewer(data['result'], task, request.account)
        return Response(data)


class TaskResultView(APIView):
    def get(self, request, task_id):
        task = _visible_tasks().filter(task_id=task_id).first()
        if not task:
            return Response({'error': '任务不存在'}, status=404)
        if task.status != 'completed':
            return Response({'error': task.error_message or '任务尚未完成'}, status=400)
        try:
            return Response(_for_viewer(_read_result(task), task, request.account))
        except (OSError, ValueError) as exc:
            return Response({'error': f'结果不可用: {exc}'}, status=409)


class TaskListView(APIView):
    def get(self, request):
        tasks = _visible_tasks().filter(user=request.account)
        if request.GET.get('username'):
            tasks = tasks.filter(user__username=request.GET['username'])
        try:
            sort = json.loads(request.GET.get('sort_by', '[]'))
        except ValueError:
            sort = []
        fields = {'createdAt': 'created_at', 'updatedAt': 'updated_at',
                  'taskName': 'task_name', 'modelName': 'model__model_name'}
        order = []
        for item in sort if isinstance(sort, list) else []:
            if isinstance(item, dict) and isinstance(item.get('field'), str) and item['field'] in fields:
                prefix = '' if str(item.get('direction')).lower() == 'asc' else '-'
                order.append(prefix + fields[item['field']])
        records = [_task_payload(t) for t in tasks.order_by(*(order or ['-created_at']))]
        return Response({'tasks': records, 'count': len(records)})


class RenameTaskView(APIView):
    def post(self, request):
        name = request.data.get('new_task_name')
        if not isinstance(name, str) or not name.strip() or len(name) > 255:
            return Response({'error': '请输入有效的任务名称'}, status=400)
        task = Task.objects.filter(
            user__username=request.data.get('username'), user__is_deleted=False,
            task_id=request.data.get('task_id')).first()
        if not task:
            return Response({'error': '任务不存在'}, status=404)
        if hasattr(task, 'project_item') and (task.project_item.project.archived or task.project_item.versions.exists()):
            return Response({'error': '已提交或归档的任务名称不可修改。'}, status=409)
        old_name = task.task_name
        task.task_name = name.strip()
        task.save(update_fields=['task_name', 'updated_at'])
        return Response({
            'status': 'success', 'message': '任务名称修改成功', 'task_id': task.task_id,
            'old_task_name': old_name, 'new_task_name': task.task_name,
        })


class DeleteTaskView(APIView):
    def delete(self, request, task_id):
        with transaction.atomic():
            task = Task.objects.select_for_update().filter(task_id=task_id, user=request.account).first()
            if not task:
                return Response({'error': '任务不存在'}, status=404)
            if task.status in ('pending', 'processing'):
                return Response({'error': '任务正在等待或处理中，无法删除。'}, status=409)
            if hasattr(task, 'project_item'):
                return Response({'error': '项目仍引用这项分析，请先在科研项目中解除关联。'}, status=409)
            archive_tasks(Task.objects.filter(pk=task.pk))
        return Response({'status': 'success', 'message': '任务记录已移除，磁盘文件已保留。', 'task_id': task_id})

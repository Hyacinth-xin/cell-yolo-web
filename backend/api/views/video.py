"""
视频管理相关视图

提供视频上传、原始视频访问、视频列表、删除、重命名等功能。
支持 MP4、AVI、MOV、MKV 格式。
"""

from contextlib import ExitStack
import uuid
from pathlib import Path

import cv2
from rest_framework.response import Response
from rest_framework.views import APIView
from django.http import FileResponse, HttpResponseNotFound
from django.db import IntegrityError, transaction

from ..models import Task, User, Video
from ..services.storage import FileConflict, check_same_upload, new_upload


class UploadVideoView(APIView):
    """上传视频接口"""

    def post(self, request):
        video_file = request.FILES.get('video')
        username = request.data.get('username')
        if not video_file or not username:
            return Response({'error': '请选择视频并提供用户名'}, status=400)
        if Path(video_file.name).suffix.lower() not in ('.mp4', '.avi', '.mov', '.mkv'):
            return Response({'error': '仅支持 MP4、AVI、MOV 和 MKV 视频'}, status=400)

        # 资源事务成功提交后才释放文件清理上下文。
        try:
            with ExitStack() as files, transaction.atomic():
                user = User.objects.select_for_update().get(username=username)
                base = Path(user.output_base_path)
                video = Video.all_objects.select_for_update().filter(
                    user=user, video_name=video_file.name).first()
                if video:
                    check_same_upload(base / video.video_path, video_file)
                    if video.is_deleted:
                        video.restore()
                    return Response({
                        'task_id': str(uuid.uuid4()), 'video_id': video.pk,
                        'video_name': video.video_name, 'status': 'existing',
                        'message': '已核对内容，使用相同的视频文件。',
                    })

                video = Video.objects.create(user=user, video_name=video_file.name)
                video.video_path = f'videos/{video.pk}/{video_file.name}'
                if len(video.video_path) > Video._meta.get_field('video_path').max_length:
                    raise ValueError('视频文件名过长，请缩短文件名。')
                path = base / video.video_path
                files.enter_context(new_upload(path, video_file))
                cap = cv2.VideoCapture(str(path))
                try:
                    if not cap.isOpened() or not cap.read()[0]:
                        raise ValueError('视频不可读取，请核对文件格式和完整性。')
                    video.total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                    fps = cap.get(cv2.CAP_PROP_FPS)
                    video.video_duration = video.total_frames / fps if fps > 0 else 0
                finally:
                    cap.release()
                video.file_size = path.stat().st_size
                video.save()
        except User.DoesNotExist:
            return Response({'error': '用户不存在'}, status=404)
        except FileConflict as exc:
            return Response({'error': str(exc)}, status=409)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)
        except Exception as exc:
            return Response({'error': f'上传失败: {exc}'}, status=500)

        return Response({
            'task_id': str(uuid.uuid4()), 'video_id': video.pk,
            'video_name': video.video_name, 'status': 'uploaded', 'message': '视频上传成功',
        }, status=201)


class OriginalVideoView(APIView):
    """获取未移除任务的原始视频。"""

    def get(self, request, task_id):
        task = Task.objects.select_related('user', 'video').filter(
            task_id=task_id, video__is_deleted=False, user__is_deleted=False).first()
        if not task or task.video.user_id != task.user_id:
            return HttpResponseNotFound('任务不存在或视频不存在')
        path = Path(task.user.output_base_path) / task.video.video_path
        try:
            return FileResponse(path.open('rb'), content_type='video/mp4')
        except OSError:
            return HttpResponseNotFound('视频文件不存在')


class VideoListView(APIView):
    """缺失原文件的历史记录仍显示在列表中。"""

    def get(self, request):
        username = request.GET.get('username')
        if not username:
            return Response({'error': '未提供用户名'}, status=400)
        user = User.objects.filter(username=username).first()
        if not user:
            return Response({'error': '用户不存在'}, status=404)

        videos = []
        folder = Path(user.output_base_path) / 'videos'
        for video in Video.objects.filter(user=user).order_by('-created_at'):
            relative = video.video_path or f'{video.pk}/{video.video_name}'
            if relative.startswith('videos/'):
                relative = relative[len('videos/'):]
            available = (folder / relative).is_file()
            videos.append({
                'id': video.pk, 'name': video.video_name, 'path': relative,
                'size_mb': round((video.file_size or 0) / (1024 * 1024), 2) if available else 0,
                'total_frames': (video.total_frames or 0) if available else 0,
                'duration': (video.video_duration or 0) if available else 0,
            })
        return Response({'videos': videos})


class DeleteVideoView(APIView):
    """只移除未被任务使用的视频记录。"""

    def delete(self, request):
        username, video_id = request.GET.get('username'), request.GET.get('video_id')
        if not username or not video_id or not video_id.isdecimal():
            return Response({'error': '请提供用户名和有效的视频 ID'}, status=400)
        with transaction.atomic():
            video = Video.objects.select_for_update().filter(
                pk=video_id, user__username=username, user__is_deleted=False).first()
            if not video:
                return Response({'error': '视频不存在'}, status=404)
            if Task.objects.filter(video=video).exists():
                return Response({'error': '仍有任务引用此视频，请先核对关联任务。'}, status=409)
            video.soft_delete()
        return Response({'message': '视频记录已移除，原文件已保留。', 'video_name': video.video_name})


class RenameVideoView(APIView):
    """只更新显示名称，保留实际文件路径。"""

    def post(self, request):
        username = request.data.get('username')
        video_id = request.data.get('video_id')
        name = request.data.get('new_video_name')
        if not username or not str(video_id).isdecimal():
            return Response({'error': '请提供用户名和有效的视频 ID'}, status=400)
        if (not isinstance(name, str) or not name.strip()
                or len(name) > Video._meta.get_field('video_name').max_length
                or Path(name).suffix.lower() not in ('.mp4', '.avi', '.mov', '.mkv')):
            return Response({'error': '请提供有效的 MP4、AVI、MOV 或 MKV 视频名称'}, status=400)
        try:
            with transaction.atomic():
                video = Video.objects.select_for_update().get(
                    pk=video_id, user__username=username, user__is_deleted=False)
                old = video.video_name
                if old == name:
                    return Response({'message': '新名称与原名称相同'})
                video.video_name = name
                video.save(update_fields=['video_name', 'updated_at'])
        except Video.DoesNotExist:
            return Response({'error': '视频不存在'}, status=404)
        except IntegrityError:
            return Response({'error': f'视频名称 "{name}" 已存在'}, status=400)
        return Response({'message': '视频名称修改成功', 'old_video_name': old, 'new_video_name': name})

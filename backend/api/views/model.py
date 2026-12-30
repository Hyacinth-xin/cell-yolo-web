"""
模型管理相关视图

提供模型的列表查询、上传、删除、重命名等功能。
仅支持 .pt 格式的 YOLO 模型文件。
"""

from contextlib import ExitStack
from django.db import IntegrityError, transaction
from pathlib import Path

from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import ModelFile, Task, User
from ..services.storage import FileConflict, check_same_upload, new_upload


class ModelListView(APIView):
    """只列出可实际用于新任务的模型，历史导入引用不参与选择。"""

    def get(self, request):
        username = request.GET.get('username')
        if not username:
            return Response({'error': '未提供用户名'}, status=400)
        user = User.objects.filter(username=username).first()
        if not user:
            return Response({'error': '用户不存在'}, status=404)
        models = []
        for record in ModelFile.objects.filter(user=user).exclude(model_path='').order_by('model_name'):
            path = Path(user.model_base_path) / record.model_path
            if path.is_file():
                models.append({
                    'name': record.model_name, 'path': record.model_path,
                    'size_mb': round(path.stat().st_size / (1024 * 1024), 2),
                })
        return Response({'models': models, 'count': len(models), 'default': 'best_split'})


class DeleteModelView(APIView):
    """不删除本地模型、共享模型或外部目录中的文件。"""

    def delete(self, request):
        username, name = request.GET.get('username'), request.GET.get('model_name')
        if not username or not name:
            return Response({'error': '请提供用户名和模型名称'}, status=400)
        with transaction.atomic():
            model = ModelFile.objects.select_for_update().filter(
                user__username=username, user__is_deleted=False, model_name=name).first()
            if not model:
                return Response({'error': '模型不存在'}, status=404)
            if hasattr(model, 'labmodel'):
                return Response({'error': '请先从实验室撤下该模型。'}, status=409)
            if Task.objects.filter(model=model).exists():
                return Response({'error': '仍有任务引用此模型，请先核对关联任务。'}, status=409)
            model.soft_delete()
        return Response({'message': '模型记录已移除，原文件已保留。', 'model_name': name})


class RenameModelView(APIView):
    """只更新显示名称，保留权重文件路径。"""

    def post(self, request):
        username = request.data.get('username')
        old = request.data.get('old_model_name')
        name = request.data.get('new_model_name')
        if not username or not old:
            return Response({'error': '请提供用户名和原模型名称'}, status=400)
        if (not isinstance(name, str) or not name.strip()
                or len(name) > ModelFile._meta.get_field('model_name').max_length):
            return Response({'error': '请提供有效的新模型名称'}, status=400)
        try:
            with transaction.atomic():
                model = ModelFile.objects.select_for_update().get(
                    user__username=username, user__is_deleted=False, model_name=old)
                model.model_name = name
                model.save(update_fields=['model_name', 'updated_at'])
        except ModelFile.DoesNotExist:
            return Response({'error': f'模型 {old} 不存在'}, status=404)
        except IntegrityError:
            # 数据库唯一约束也覆盖回收站中的同名记录。
            return Response({'error': f'模型名称 {name} 已存在'}, status=400)
        return Response({
            'status': 'success', 'message': '模型名称修改成功',
            'old_model_name': old, 'new_model_name': name,
        })


class ModelUploadView(APIView):
    """模型登记和写入使用同一文件，绝不以上传覆盖原有文件。"""

    def post(self, request):
        upload = request.FILES.get('model')
        username = request.data.get('username')
        if not upload or not username:
            return Response({'error': '请选择模型并提供用户名'}, status=400)
        name = Path(upload.name).stem
        if (Path(upload.name).suffix.lower() != '.pt' or not upload.size
                or len(name) > ModelFile._meta.get_field('model_name').max_length):
            return Response({'error': '请提供非空 .pt 文件，模型名称不超过 100 个字符。'}, status=400)

        try:
            with ExitStack() as files, transaction.atomic():
                user = User.objects.select_for_update().get(username=username)
                model = ModelFile.all_objects.select_for_update().filter(
                    user=user, model_name=name).first()
                base = Path(user.model_base_path)
                if model:
                    path = base / model.model_path
                    check_same_upload(path, upload)
                    if model.is_deleted:
                        model.restore()
                    message = '已核对内容，使用相同的模型文件。'
                else:
                    path = base / upload.name
                    if path.exists():
                        check_same_upload(path, upload)
                    else:
                        files.enter_context(new_upload(path, upload))
                    model = ModelFile.objects.create(user=user, model_name=name, model_path=upload.name)
                    message = '模型上传成功'
        except User.DoesNotExist:
            return Response({'error': '用户不存在'}, status=404)
        except FileConflict as exc:
            return Response({'error': str(exc)}, status=409)
        except Exception as exc:
            return Response({'error': f'上传失败: {exc}'}, status=500)

        return Response({
            'status': 'success', 'message': message, 'model_name': model.model_name,
            'model_path': model.model_path, 'model_size_mb': round(upload.size / (1024 * 1024), 2)
        }, status=201)

"""账户与个人设置。单机版和现有 MySQL 部署共用 Django ORM。"""
from pathlib import Path

import bcrypt
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import ModelFile, Task, User, Video
from ..services.storage import archive_tasks, sha256_file


def _session_response(request, user, message, code=200):
    request.session.cycle_key()
    request.session['celltrack_user_id'] = user.pk
    return Response({
        'status': 'success', 'message': message,
        'user': {
            'id': user.pk, 'username': user.username, 'email': user.email,
            'dark_mode': user.dark_mode, 'model_base_path': user.model_base_path,
            'output_base_path': user.output_base_path,
        },
    }, status=code)


def _default_storage_path(user, subdir):
    # SQLite 账号按编号分目录，防止 Windows 忽略大小写导致不同用户指向同一位置。
    if settings.LOCAL_MODE:
        base, account = settings.DATA_DIR / 'users', str(user.pk)
    else:
        base, account = settings.USER_STORAGE_ROOT, user.username

    base = base.resolve()
    directory = base / account / subdir
    # 拒绝通过用户名或预先放置的链接跳出账号目录。
    if directory.parent.parent != base or directory.resolve() != directory:
        raise ValueError('账号存储目录无效，请检查用户名和目录链接')
    return directory


def _storage_paths(user, data):
    paths = {}
    for field, default in (('model_base_path', 'models'), ('output_base_path', 'outputs')):
        raw = data.get(field, '')
        if not isinstance(raw, str):
            raise ValueError('请输入有效的存储路径')
        directory = Path(raw.strip()) if raw.strip() else _default_storage_path(user, default)
        if not directory.is_absolute() or len(str(directory)) > User._meta.get_field(field).max_length:
            raise ValueError('请输入长度不超过 500 个字符的绝对路径')
        paths[field] = str(directory)
    return paths


def _check_ownership(user, paths):
    # 防止通过注册或更改存储路径接管其他账号的受管文件。
    requested = [Path(raw).resolve() for raw in paths.values()]
    others = User.all_objects.exclude(pk=user.pk).values_list('model_base_path', 'output_base_path')
    for roots in others:
        for raw in roots:
            if not raw or not Path(raw).is_absolute():
                continue
            root = Path(raw).resolve()
            if any(path == root or root in path.parents or path in root.parents for path in requested):
                raise ValueError('存储路径与已有账号的数据目录重叠。')


def _create_storage_dirs(paths):
    for value in paths.values():
        Path(value).mkdir(parents=True, exist_ok=True)


def _readable_file(path):
    try:
        if not path.is_file():
            return False
        with path.open('rb'):
            return True
    except OSError:
        return False


def _would_lose_files(user, paths):
    # 同时保护回收站里仍可恢复的文件。旧记录中原本缺失的文件不阻止更新。
    def missing(base, target, names):
        return any(base / name != target / name and _readable_file(base / name)
                   and not _readable_file(target / name) for name in names if name)

    models, outputs = Path(user.model_base_path), Path(user.output_base_path)
    new_models, new_outputs = Path(paths['model_base_path']), Path(paths['output_base_path'])
    if models != new_models:
        names = ModelFile.all_objects.filter(user=user).values_list('model_path', flat=True)
        if missing(models, new_models, names.iterator()):
            return True
    if outputs != new_outputs:
        videos = Video.all_objects.filter(user=user).values_list('video_path', flat=True)
        if missing(outputs, new_outputs, videos.iterator()):
            return True
        tasks = Task.all_objects.filter(user=user, status='completed').values_list('task_id', flat=True)
        results = (Path('tasks') / tid / 'result.json' for tid in tasks.iterator())
        return missing(outputs, new_outputs, results)
    return False


class LoginView(APIView):
    def post(self, request):
        username, password = request.data.get('username'), request.data.get('password')
        if not (isinstance(username, str) and username and isinstance(password, str) and password):
            return Response({'error': '用户名和密码不能为空'}, status=400)

        user = User.objects.filter(username=username).first()
        try:
            valid = user and bcrypt.checkpw(password.encode(), user.password_hash.encode())
        except ValueError:
            valid = False
        if not valid:
            return Response({'error': '用户名或密码错误'}, status=401)
        return _session_response(request, user, '登录成功')


class LogoutView(APIView):
    def post(self, request):
        request.session.flush()
        return Response({'status': 'success'})


class RegisterView(APIView):
    def post(self, request):
        username, password = request.data.get('username'), request.data.get('password')
        if not (isinstance(username, str) and username.strip() and isinstance(password, str) and password):
            return Response({'error': '用户名和密码不能为空'}, status=400)
        username = username.strip()
        if (len(username) > User._meta.get_field('username').max_length
                or username.endswith('.') or any(char in username for char in '/\\:\0')):
            return Response({'error': '用户名过长或含无效字符'}, status=400)
        if len(password) < 6 or len(password.encode()) > 72:
            return Response({'error': '密码至少为6位，UTF-8 编码后最多72字节'}, status=400)

        # 已删除账号仍拥有历史文件与回收站记录，不能通过同名注册继承。
        if User.all_objects.filter(username=username).exists():
            return Response({'error': '用户名已存在'}, status=400)
        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        try:
            with transaction.atomic():
                user = User.objects.create(username=username, password_hash=password_hash)
                paths = _storage_paths(user, request.data)
                _check_ownership(user, paths)
                _create_storage_dirs(paths)
                user.model_base_path = paths['model_base_path']
                user.output_base_path = paths['output_base_path']
                user.save(update_fields=['model_base_path', 'output_base_path', 'updated_at'])
        except IntegrityError:
            return Response({'error': '用户名已存在'}, status=400)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)
        except OSError:
            return Response({'error': '无法创建存储目录，请检查路径和写入权限。'}, status=400)
        return _session_response(request, user, '注册成功', 201)


class UpdateUserView(APIView):
    def post(self, request):
        username, dark = request.data.get('username'), request.data.get('dark_mode')
        if not username or not isinstance(dark, bool):
            return Response({'error': '请提供用户名和有效的 dark_mode'}, status=400)
        if not User.objects.filter(username=username).update(dark_mode=dark, updated_at=timezone.now()):
            return Response({'error': '更新失败，用户不存在'}, status=404)
        return Response({'status': 'success', 'message': '用户信息更新成功'})


def _check_shared_files(user, paths):
    # 在个人目录改动时防止同名文件替换已经发布的模型或项目中的证据。
    def check(old, new, name):
        if not name or (old / name).resolve() == (new / name).resolve():
            return
        original, target = old / name, new / name
        if (not original.is_file() or not target.is_file()
                or original.stat().st_size != target.stat().st_size
                or sha256_file(original) != sha256_file(target)):
            raise ValueError('项目任务或已发布模型的文件不一致，请核对迁移内容后重试。')

    base, target = Path(user.model_base_path), Path(paths['model_base_path'])
    if base != target:
        for name in ModelFile.objects.filter(user=user, labmodel__isnull=False).values_list('model_path', flat=True):
            check(base, target, name)
    base, target = Path(user.output_base_path), Path(paths['output_base_path'])
    if base != target:
        tasks = Task.objects.filter(user=user, project_item__isnull=False, status='completed').select_related('video')
        for task in tasks:
            folder = Path('tasks') / task.task_id
            check(base, target, task.video.video_path)
            check(base, target, folder / 'result.json')
            check(base, target, folder / 'output' / (task.annotated_video_name or 'tracking_result.mp4'))
            check(base, target, folder / f'processed_cells_{task.task_id}.csv')


class UpdateUserPathsView(APIView):
    @transaction.atomic
    def post(self, request):
        username = request.data.get('username')
        if not username or not all(request.data.get(field) for field in ('model_base_path', 'output_base_path')):
            return Response({'error': '请提供用户名和两个存储路径'}, status=400)
        user = User.objects.select_for_update().filter(username=username).first()
        if not user:
            return Response({'error': '更新失败，用户不存在'}, status=404)
        try:
            paths = _storage_paths(user, request.data)
            _check_ownership(user, paths)
            if (Path(paths['output_base_path']) != Path(user.output_base_path)
                    and Task.objects.filter(user=user, status__in=('pending', 'processing')).exists()):
                return Response({'error': '任务仍在等待或运行，请在任务结束后更改输出目录。'}, status=409)
            if _would_lose_files(user, paths):
                return Response({'error': '目标目录缺少当前可读的文件，请先迁移文件。若已迁移，请重新登录后再试。'},
                                status=409)
            _check_shared_files(user, paths)
            _create_storage_dirs(paths)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)
        except OSError:
            return Response({'error': '无法创建存储目录，请检查路径和写入权限。'}, status=400)
        if not User.objects.filter(pk=user.pk).update(**paths, updated_at=timezone.now()):
            return Response({'error': '更新失败，用户不存在'}, status=404)
        return Response({'status': 'success', 'message': '路径配置更新成功'})


class DeleteUserView(APIView):
    """移除账号及其记录，不改变用户指定目录中的任何文件。"""

    def delete(self, request):
        username = request.GET.get('username')
        if not username:
            return Response({'error': '未提供用户名'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            user = User.objects.select_for_update().filter(username=username).first()
            if not user:
                return Response({'error': '用户不存在'}, status=status.HTTP_404_NOT_FOUND)
            from ..models import LabConfig, LabMember, ProjectMember
            tasks = Task.objects.filter(user=user)
            if (user.owned_projects.exists() or tasks.filter(project_item__isnull=False).exists()
                    or ProjectMember.objects.filter(user=user).exists() or LabConfig.objects.filter(admin=user).exists()
                    or LabMember.objects.filter(user=user).exists()):
                return Response({'error': '账号仍关联项目或实验室，请先核对成员及数据归属。'}, status=409)
            if tasks.filter(status__in=('pending', 'processing')).exists():
                return Response({'error': '仍有任务在等待或运行，请稍后再删除账号。'},
                                status=status.HTTP_409_CONFLICT)
            archive_tasks(tasks)
            now = timezone.now()
            for resource in (Video, ModelFile):
                resource.objects.filter(user=user).update(
                    is_deleted=True, deleted_at=now, updated_at=now)
            user.soft_delete()

        request.session.flush()

        return Response({
            'status': 'success',
            'message': '账号及关联记录已移除，磁盘上的文件已保留。',
            'username': username,
        })

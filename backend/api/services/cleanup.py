"""只处理数据库中登记的任务目录，绝不按用户选择的根目录递归删除。"""
import json
import logging
import re
import stat
import tempfile
from datetime import timedelta
from pathlib import Path

import cv2
from django.db import DatabaseError, transaction
from django.utils import timezone

from ..models import Cell, ModelFile, Task, TaskStatus, User, Video
from .storage import OWNER_FILE, owner_record, sha256_file

logger = logging.getLogger(__name__)
RETENTION = (0, 7, 30)
TASK_ID = re.compile(r'[A-Za-z0-9_-]{1,36}')
FRAME = re.compile(r'(?:frames|output)/t[0-9]{4,}\.png')
SOURCE = r'source/[A-Za-z0-9_-]{1,36}'
EXTRA = re.compile(
    r'output/labels/t[0-9]{4,}\.txt|output/tracking_(?:result\.mp4|results_mot\.txt|summary\.txt)'
    rf'|{SOURCE}/(?:result\.json|manifest\.json|processed_cells_[A-Za-z0-9_-]{{1,36}}\.csv)')


def validate_video(path, frames):
    """在移除帧副本前完整解码，避免只检查容器元数据而漏掉中途截断。"""
    if type(frames) is not int or frames < 1 or not path.is_file():
        raise ValueError('视频不存在或帧数无效。')
    stream = cv2.VideoCapture(str(path))
    try:
        if not stream.isOpened():
            raise ValueError('无法打开视频。')
        for _ in range(frames):
            ok, image = stream.read()
            if not ok or image is None or not image.size:
                raise ValueError('视频无法完整解码，已保留中间帧。')
        if stream.read()[0]:
            raise ValueError('视频帧数与结果不符。')
    finally:
        stream.release()


def _plain(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('目录包含链接或重解析点，已跳过。')
    return info


def _result(root, task):
    with (root / 'result.json').open(encoding='utf-8') as stream:
        data = json.load(stream)
    if not isinstance(data, dict) or data.get('task_id') != task.task_id or data.get('status') != 'completed':
        raise ValueError('旧任务缺少匹配的完成记录。')
    return data


def _inventory(root, task):
    """只接受已知结构。未知内容连同任务一起保留，避免删到混放的用户文件。"""
    files, directories = {}, []
    # 轨迹图是结果文件，精简中间帧时保留。其余自存图片仍需人工核对。
    fixed = {OWNER_FILE, 'result.json', 'manifest.json', f'processed_cells_{task.task_id}.csv',
             'plots/trajectory_3d.png'}

    def scan(directory):
        for path in directory.iterdir():
            info = _plain(path)
            rel = path.relative_to(root).as_posix()
            if stat.S_ISDIR(info.st_mode):
                if rel not in ('frames', 'output', 'output/labels', 'plots', 'source') and not re.fullmatch(SOURCE, rel):
                    raise ValueError('任务内有未知目录，请人工核对。')
                scan(path)
                directories.append(rel)
            elif stat.S_ISREG(info.st_mode) and (rel in fixed or FRAME.fullmatch(rel) or EXTRA.fullmatch(rel)):
                files[rel] = info.st_size
            else:
                raise ValueError('任务内有未知文件，请人工核对。')

    scan(root)
    if OWNER_FILE in files:
        with (root / OWNER_FILE).open(encoding='utf-8') as stream:
            if json.load(stream) != owner_record(task):
                raise ValueError('目录归属与任务不符。')
    else:
        if 'result.json' not in files:
            raise ValueError('未找到可核对归属的任务结果。')
        _result(root, task)
    return files, directories


def _resources(user=None):
    for model, base, field, kind in [
        (Video, 'output_base_path', 'video_path', 'videos'),
        (ModelFile, 'model_base_path', 'model_path', 'models'),
    ]:
        records = model.all_objects.exclude(**{field: ''})
        if user:
            records = records.filter(user=user)
        for directory, name in records.values_list('user__' + base, field):
            yield kind, Path(directory) / name


def _protected_dirs():
    # 包括其他账号、已移除资源和自选的绝对路径，避免目录重叠时移除输入文件。
    protected = set()
    for _, path in _resources():
        protected.update(path.absolute().parents)
        protected.update(path.resolve().parents)
    for roots in User.all_objects.values_list('output_base_path', 'model_base_path'):
        for name in roots:
            if name:
                path = Path(name).resolve()
                protected.add(path)
                protected.update(path.parents)
    return protected


def _inspect(task, protected):
    base = Path(task.user.output_base_path)
    if not base.is_absolute() or not TASK_ID.fullmatch(task.task_id):
        raise ValueError('任务路径或编号无效。')
    root = base / 'tasks' / task.task_id
    for directory in (base, root.parent, root):
        if not stat.S_ISDIR(_plain(directory).st_mode):
            raise ValueError('任务目录不可用。')
    if root.resolve() in protected:
        raise ValueError('任务目录与资源目录重叠。')
    files, dirs = _inventory(root, task)
    return root, files, dirs


def _eligible(task, files):
    if hasattr(task, 'project_item'):
        item = task.project_item
        if task.is_deleted or item.project.archived or item.versions.exists():
            return '项目「' + item.project.name + '」正在保留该结果，不能清理。'
    if task.status not in ('completed', 'failed'):
        return '任务尚未结束。'
    if task.is_deleted:
        return ''
    if task.status != 'completed' or task.is_compact or not any(FRAME.fullmatch(p) for p in files):
        return '没有可精简的中间帧。'
    if (not all(files.get(p) for p in ('result.json', f'processed_cells_{task.task_id}.csv',
                                      'output/tracking_result.mp4'))
            or not (Path(task.user.output_base_path) / task.video.video_path).is_file()):
        return '原视频、标注视频或结果文件不可用。'
    return ''


def overview(user, warnings):
    usage = dict(videos=0, models=0, tasks=0, trash=0, intermediate=0)
    seen, tasks = set(), []
    for kind, path in _resources(user):
        try:
            info = path.stat()
            if stat.S_ISREG(info.st_mode) and path.resolve() not in seen:
                seen.add(path.resolve())
                usage[kind] += info.st_size
        except OSError:
            warnings.append('部分视频或模型无法读取，未计入统计。')
    protected = _protected_dirs()
    for task in Task.all_objects.filter(user=user).select_related(
            'user', 'video', 'project_item__project').order_by('-deleted_at', '-created_at'):
        size = frames = 0
        try:
            _, files, _ = _inspect(task, protected)
            size = sum(files.values())
            reason = _eligible(task, files)
            if not reason and not task.is_deleted:
                frames = sum(size for name, size in files.items() if FRAME.fullmatch(name))
        except (OSError, ValueError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else '目录不可用，请检查存储位置。'
            warnings.append('部分任务无法核对，未计入统计，已禁止清理。')
        usage['trash' if task.is_deleted else 'tasks'] += size
        usage['intermediate'] += frames
        tasks.append(dict(task_id=task.task_id, task_name=task.task_name, status=task.status,
                          video_name=task.video.video_name, deleted_at=task.deleted_at if task.is_deleted else None,
                          bytes=size, intermediate_bytes=frames, can_compact=bool(frames),
                          can_purge=task.is_deleted and not reason, reason=reason))
    return dict(retention_days=user.trash_retention_days or 0, usage=usage, tasks=tasks,
                warnings=list(dict.fromkeys(warnings)))


def _verify_compact(task, root):
    result = _result(root, task)
    if (not isinstance(result.get('cells'), list) or len(result['cells']) != result.get('cell_count')
            or ('row_count' in result and result['row_count'] != Cell.objects.filter(task=task).count())):
        raise ValueError('任务结果与明细不一致，已保留中间帧。')
    original = Path(task.user.output_base_path) / task.video.video_path
    if result.get('video_sha256') and result['video_sha256'] != sha256_file(original):
        raise ValueError('原视频内容已发生变化，已保留中间帧。')
    validate_video(original, result.get('total_frames'))
    validate_video(root / 'output' / 'tracking_result.mp4', result.get('total_frames'))


def restore_task(user, task_id):
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        task = Task.all_objects.select_for_update().get(user=user, task_id=task_id, is_deleted=True)
        if not (Video.objects.filter(user=user, pk=task.video_id).exists()
                and ModelFile.objects.filter(user=user, pk=task.model_id).exists()):
            raise ValueError('关联的视频或模型已移除，请先重新上传同名且内容相同的资源。')
        # 仅恢复与任务在同一批次删除的记录。
        for model in (Cell, TaskStatus):
            model.all_objects.filter(task=task, is_deleted=True, deleted_at=task.deleted_at).update(
                is_deleted=False, deleted_at=None, updated_at=timezone.now())
        task.restore()


def _stage_compact(root, stage, files, moved):
    for name in files:
        if FRAME.fullmatch(name):
            target = stage / name
            target.parent.mkdir(exist_ok=True)
            (root / name).rename(target)
            moved.append(name)


def _discard(stage, files, directories):
    """只删除已核对并转移的清单项，磁盘占用按实际成功删除的文件字节汇总。"""
    freed = 0
    for name, size in files.items():
        try:
            target = stage / name
            if not stat.S_ISREG(_plain(target).st_mode):
                continue
            target.unlink()
            freed += size
        except OSError:
            logger.exception('清理暂存文件失败 %s', stage / name)
    for name in directories:
        try:
            (stage / name).rmdir()
        except OSError:
            logger.warning('暂存目录非空或不可用 %s', stage / name)
    try:
        stage.rmdir()
    except OSError:
        logger.warning('请检查残留的暂存目录 %s', stage)
        return freed, '部分暂存文件未能移除，请关闭占用文件的程序后检查 ' + str(stage)
    return freed, ''


def cleanup_task(user, task_id, *, compact=False, expired=False):
    """先在同一文件系统暂存，数据库提交失败时原路撤回。"""
    stage = None
    moved = []
    if compact:
        # 解码可能耗时较长，先在事务外完成，持锁后再核对身份与文件状态。
        candidate = Task.objects.get(user=user, task_id=task_id)
        root, files, _ = _inspect(candidate, _protected_dirs())
        reason = _eligible(candidate, files)
        if reason:
            raise ValueError(reason)
        _verify_compact(candidate, root)
        initial = candidate.pk, root, files
    try:
        with transaction.atomic(durable=True):
            user = User.objects.select_for_update().get(pk=user.pk)
            task = Task.all_objects.select_for_update().get(
                user=user, task_id=task_id, is_deleted=not compact)
            if expired and not _expired(user).filter(pk=task.pk).exists():
                return 0, ''
            root, files, directories = _inspect(task, _protected_dirs())
            reason = _eligible(task, files)
            if reason:
                raise ValueError(reason)
            if compact and initial != (task.pk, root, files):
                raise ValueError('验证期间文件发生变化，请刷新后重试。')
            stage = Path(tempfile.mkdtemp(prefix=f'.celltrack-{task.task_id}-', dir=str(root.parent)))
            if compact:
                _stage_compact(root, stage, files, moved)
                files = {name: files[name] for name in moved}
                directories = sorted({name.split('/')[0] for name in moved})
                task.is_compact = True
                task.save(update_fields=['is_compact', 'updated_at'])
            else:
                root.rename(stage / 'task')
                files = {'task/' + name: size for name, size in files.items()}
                directories = ['task/' + name for name in directories] + ['task']
                Cell.all_objects.filter(task=task).delete()
                TaskStatus.all_objects.filter(task=task).delete()
                task.delete()
    except Exception:
        if stage:
            try:
                if compact:
                    for name in reversed(moved):
                        if (root / name).exists():
                            raise OSError('原位置已有文件')
                        (stage / name).rename(root / name)
                    for name in ('frames', 'output'):
                        if (stage / name).exists():
                            (stage / name).rmdir()
                elif (stage / 'task').exists():
                    (stage / 'task').rename(root)
                stage.rmdir()
            except OSError as exc:
                logger.exception('需手动恢复任务暂存目录 %s', stage)
                raise ValueError(f'撤回未完成，文件仍保存在 {stage}，请勿删除。') from exc
        raise
    return _discard(stage, files, directories)


def _expired(user):
    if user.trash_retention_days not in (7, 30):
        return Task.all_objects.none()
    cutoff = timezone.now() - timedelta(days=user.trash_retention_days)
    return Task.all_objects.filter(user=user, is_deleted=True, deleted_at__lte=cutoff)


def cleanup_expired(user=None):
    """仅执行账户主动启用的策略。单个离线目录不会妨碍其余项目。"""
    users = [user] if user else User.objects.filter(trash_retention_days__in=(7, 30))
    warnings = []
    for account in users:
        for task_id in list(_expired(account).values_list('task_id', flat=True)):
            try:
                _, warning = cleanup_task(account, task_id, expired=True)
                if warning:
                    warnings.append(warning)
            except (OSError, ValueError, DatabaseError, Task.DoesNotExist, User.DoesNotExist):
                logger.warning('过期任务 %s 未清理', task_id, exc_info=True)
                warnings.append(f'过期任务 {task_id} 未清理，请检查任务目录。')
    return warnings

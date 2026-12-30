"""受管资源写入和软删除。自选目录和已有文件始终归用户所有。"""
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

from django.utils import timezone

from ..models import Cell, TaskStatus


OWNER_FILE = '.celltrack-owner.json'


def owner_record(task):
    return {'task_id': task.task_id, 'task_pk': task.pk, 'user_id': task.user_id}


def mark_task_directory(task, directory):
    """仅在独占创建的本机目录写入。导入包不继承其他机器的标记。"""
    with (directory / OWNER_FILE).open('x', encoding='utf-8') as out:
        json.dump(owner_record(task), out)


class FileConflict(Exception):
    """同名资源无法确定为同一内容。"""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def check_same_upload(path: Path, upload):
    if path.is_file() and path.stat().st_size == upload.size:
        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        if digest.hexdigest() == sha256_file(path):
            return
    raise FileConflict('同名资源的内容不同或原文件不可用，请核对文件并改名后再上传。')


@contextmanager
def new_upload(path: Path, upload):
    """只创建新文件。失败时只撤回本次独占创建的文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        stream = path.open('xb')
    except FileExistsError as exc:
        raise FileConflict('目标文件已存在，请改名后再上传。') from exc
    try:
        with stream:
            for chunk in upload.chunks():
                stream.write(chunk)
            if not stream.tell() or stream.tell() != upload.size:
                raise ValueError('上传文件为空或写入不完整')
        yield
    except Exception:
        path.unlink(missing_ok=True)
        raise


def archive_tasks(tasks):
    """调用方须在同一事务中锁定任务或所属用户，且已排除正在运行的任务。"""
    now = timezone.now()
    fields = dict(is_deleted=True, deleted_at=now, updated_at=now)
    # Cell 外键是整数主键，TaskStatus 外键是公开的 task_id。
    Cell.objects.filter(task_id__in=tasks.values('pk')).update(**fields)
    TaskStatus.objects.filter(task_id__in=tasks.values('task_id')).update(**fields)
    tasks.update(**fields)

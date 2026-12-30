"""任务回收站的维护入口，默认预览。不会删除账号、视频、模型或禁用外键。"""
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from django.utils import timezone

from api.models import Task, User
from api.services.cleanup import cleanup_task


class Command(BaseCommand):
    help = '预览指定用户的已删除任务，实际清理需要 --apply 和 --username'

    def add_arguments(self, parser):
        parser.add_argument('--username')
        parser.add_argument('--days', type=int, default=30)
        parser.add_argument('--dry-run', action='store_true', help='只预览')
        parser.add_argument('--force', action='store_true', help='忽略保留天数，仍需 --apply 才会执行')
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        apply = options['apply'] and not options['dry_run']
        if apply and not options['username']:
            raise CommandError('请用 --username 指定一个账号。')
        if not 0 <= options['days'] <= 36500:
            raise CommandError('保留天数无效。')
        tasks = Task.all_objects.filter(is_deleted=True, user__is_deleted=False).select_related('user')
        if options['username']:
            tasks = tasks.filter(user__username=options['username'])
        if not options['force']:
            tasks = tasks.filter(deleted_at__lte=timezone.now() - timedelta(days=options['days']))
        if not apply:
            self.stdout.write('仅预览，未执行清理。')
        freed = 0
        for task in list(tasks):
            self.stdout.write(f'{task.user.username} / {task.task_id} / {task.task_name}')
            if apply:
                try:
                    size, warning = cleanup_task(task.user, task.task_id)
                    freed += size
                    if warning:
                        self.stderr.write(warning)
                except (ValueError, OSError, DatabaseError, Task.DoesNotExist, User.DoesNotExist) as exc:
                    self.stderr.write(f'已跳过 {task.task_id}，{exc}')
        self.stdout.write(f'已清理任务文件 {freed} 字节。')

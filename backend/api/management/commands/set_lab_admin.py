"""在部署环境中指定已有账号，避免把首个注册者或预置 root 自动提升为管理员。"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.models import Activity, LabConfig, User


class Command(BaseCommand):
    help = '指定实验室管理员，首次初始化时使用 CELLTRACK_LAB_ENABLED，后续保留开关状态。'

    def add_arguments(self, parser):
        parser.add_argument('username')

    @transaction.atomic
    def handle(self, *args, **options):
        admin = User.objects.filter(username=options['username']).first()
        if not admin:
            raise CommandError('请先在目标实例注册该账号。')
        config, created = LabConfig.objects.select_for_update().get_or_create(
            pk=1, defaults={'admin': admin, 'enabled': settings.LAB_ENABLED})
        if not created:
            config.admin = admin
            config.save(update_fields=['admin'])
        Activity.objects.create(actor=admin, action='服务端指定实验室管理员 ' + admin.username)
        self.stdout.write(f'管理员 {admin.username}，实验室管理已{"开启" if config.enabled else "关闭"}。')

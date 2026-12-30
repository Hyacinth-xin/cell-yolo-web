from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0010_taskstatus_worker_owner')]

    operations = [
        migrations.AddField(
            model_name='user', name='trash_retention_days',
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='回收站保留天数'),
        ),
        migrations.AddField(
            model_name='task', name='is_compact',
            field=models.BooleanField(default=False, verbose_name='已精简中间帧'),
        ),
    ]

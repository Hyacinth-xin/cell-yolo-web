from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('api', '0009_alter_cell_conf'),
    ]

    operations = [
        migrations.AddField(
            model_name='taskstatus',
            name='worker_owner',
            field=models.CharField(blank=True, max_length=255, null=True, verbose_name='执行进程标记'),
        ),
    ]

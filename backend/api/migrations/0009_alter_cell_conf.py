from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('api', '0008_remove_taskstatus_estimated_remaining_time'),
    ]

    operations = [
        migrations.AlterField(
            model_name='cell',
            name='conf',
            field=models.FloatField(blank=True, null=True, verbose_name='置信度'),
        ),
    ]

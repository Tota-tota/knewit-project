import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assignments', '0002_submission_attempts'),
        ('groups', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='assignment',
            name='group',
            field=models.ForeignKey(
                blank=True,
                help_text='Старые задания без группы недоступны ученикам до ручной привязки.',
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='assignments',
                to='groups.group',
            ),
        ),
        migrations.AlterField(
            model_name='submission',
            name='assignment',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='submissions',
                to='assignments.assignment',
            ),
        ),
    ]

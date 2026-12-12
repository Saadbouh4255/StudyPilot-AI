# Generated for Smart Quiz Generation mode.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('studyai', '0010_aiquotastate'),
    ]

    operations = [
        migrations.AddField(
            model_name='quizgenerationjob',
            name='smart',
            field=models.BooleanField(default=False),
        ),
    ]

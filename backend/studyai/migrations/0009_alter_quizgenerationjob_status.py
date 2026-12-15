# Generated for quiz-job cancellation support.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('studyai', '0008_quizgenerationjob'),
    ]

    operations = [
        migrations.AlterField(
            model_name='quizgenerationjob',
            name='status',
            field=models.CharField(choices=[('queued', 'Queued'), ('processing', 'Processing'), ('ready', 'Ready'), ('failed', 'Failed'), ('cancelled', 'Cancelled')], default='queued', max_length=16),
        ),
    ]

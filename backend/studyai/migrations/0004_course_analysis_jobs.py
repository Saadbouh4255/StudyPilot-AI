import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("studyai", "0003_unique_course_content")]

    operations = [
        migrations.AddField(
            model_name="course", name="language",
            field=models.CharField(max_length=2, default="en"),
        ),
        migrations.AddField(
            model_name="course", name="analysis_state",
            field=models.CharField(max_length=12, default="ready"),
        ),
        migrations.AddField(
            model_name="course", name="analysis_progress",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="course", name="analysis_total",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="course", name="analysis_parts",
            field=models.JSONField(default=list),
        ),
        migrations.AddField(
            model_name="course", name="analysis_retry_at",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
        migrations.AddField(
            model_name="course", name="analysis_retry_count",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="course", name="analysis_error",
            field=models.CharField(max_length=250, blank=True),
        ),
    ]

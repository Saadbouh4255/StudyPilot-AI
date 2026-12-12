from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("studyai", "0004_course_analysis_jobs")]
    operations = [
        migrations.AddField(
            model_name="course", name="analysis_chunk_chars",
            field=models.PositiveSmallIntegerField(default=3500),
        ),
    ]

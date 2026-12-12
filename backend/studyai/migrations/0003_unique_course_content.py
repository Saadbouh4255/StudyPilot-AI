from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("studyai", "0002_student_features")]
    operations = [
        migrations.AddConstraint(
            model_name="course",
            constraint=models.UniqueConstraint(
                fields=("owner", "content_hash"),
                condition=Q(owner__isnull=False) & ~Q(content_hash=""),
                name="one_course_per_student_source",
            ),
        ),
    ]

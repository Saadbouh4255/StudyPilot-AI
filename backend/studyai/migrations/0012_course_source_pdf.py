# Generated for background PDF extraction pipeline.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('studyai', '0011_quizgenerationjob_smart'),
    ]

    operations = [
        migrations.AddField(
            model_name='course',
            name='source_pdf_path',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='course',
            name='source_file_hash',
            field=models.CharField(blank=True, db_index=True, max_length=64),
        ),
    ]

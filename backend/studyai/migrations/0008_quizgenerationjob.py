# Generated for batched/background quiz generation with progress.

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('studyai', '0007_alter_course_analysis_chunk_chars'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='QuizGenerationJob',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('status', models.CharField(choices=[('queued', 'Queued'), ('processing', 'Processing'), ('ready', 'Ready'), ('failed', 'Failed')], default='queued', max_length=16)),
                ('requested_count', models.PositiveSmallIntegerField()),
                ('generated_count', models.PositiveSmallIntegerField(default=0)),
                ('difficulty', models.CharField(default='mixed', max_length=16)),
                ('coverage', models.CharField(default='entire_course', max_length=24)),
                ('concepts', models.JSONField(blank=True, default=list)),
                ('details', models.TextField(blank=True, default='')),
                ('language', models.CharField(default='en', max_length=8)),
                ('questions', models.JSONField(blank=True, default=list)),
                ('error', models.TextField(blank=True, default='')),
                ('retry_at', models.DateTimeField(blank=True, null=True)),
                ('attempts', models.PositiveSmallIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('course', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='quiz_generation_jobs', to='studyai.course')),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='quiz_generation_jobs', to=settings.AUTH_USER_MODEL)),
                ('quiz', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='generation_job', to='studyai.quiz')),
            ],
        ),
    ]

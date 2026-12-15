# Generated for cross-process quota scheduler state.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('studyai', '0009_alter_quizgenerationjob_status'),
    ]

    operations = [
        migrations.CreateModel(
            name='AiQuotaState',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('scope', models.CharField(db_index=True, max_length=128, unique=True)),
                ('remaining_tokens', models.IntegerField(blank=True, null=True)),
                ('remaining_requests', models.IntegerField(blank=True, null=True)),
                ('limit_tokens', models.IntegerField(blank=True, null=True)),
                ('limit_requests', models.IntegerField(blank=True, null=True)),
                ('reset_tokens_at', models.DateTimeField(blank=True, null=True)),
                ('reset_requests_at', models.DateTimeField(blank=True, null=True)),
                ('deferred_since', models.DateTimeField(blank=True, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
        ),
    ]

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('inbox', '0002_draft_queue')]

    operations = [migrations.CreateModel(
        name='AICallLog',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('attempt', models.PositiveSmallIntegerField()),
            ('model_name', models.CharField(max_length=255)),
            ('response_model', models.CharField(blank=True, max_length=255)),
            ('status', models.CharField(choices=[('started', 'Started'), ('completed', 'Completed'),
                                                 ('failed', 'Failed')], default='started', max_length=9)),
            ('started_at', models.DateTimeField(auto_now_add=True)),
            ('duration_ms', models.PositiveIntegerField(null=True)),
            ('input_text', models.TextField()),
            ('output_text', models.TextField(blank=True)),
            ('input_tokens', models.PositiveIntegerField(null=True)),
            ('output_tokens', models.PositiveIntegerField(null=True)),
            ('total_tokens', models.PositiveIntegerField(null=True)),
            ('reasoning_tokens', models.PositiveIntegerField(null=True)),
            ('request_id', models.CharField(blank=True, max_length=255)),
            ('response_id', models.CharField(blank=True, max_length=255)),
            ('error_type', models.CharField(blank=True, max_length=100)),
            ('metadata', models.JSONField(blank=True, default=dict)),
            ('enquiry', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                          related_name='ai_calls', to='inbox.enquiry')),
        ],
        options={
            'ordering': ['-started_at', '-id'],
            'constraints': [models.UniqueConstraint(fields=('enquiry', 'attempt'), name='unique_enquiry_ai_call_attempt')],
        },
    )]

from django.db import migrations, models
from django.db.models.functions import Now


class Migration(migrations.Migration):
    dependencies = [('inbox', '0001_initial')]

    operations = [
        migrations.AddField('enquiry', 'ai_attempts', models.PositiveSmallIntegerField(default=0)),
        migrations.AddField('enquiry', 'ai_available_at', models.DateTimeField(db_default=Now())),
        migrations.AddIndex('enquiry', models.Index(fields=['ai_available_at', 'id'],
                                                    condition=models.Q(ai_status='pending'),
                                                    name='enquiry_pending_queue')),
    ]

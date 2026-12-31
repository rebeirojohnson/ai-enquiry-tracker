from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('inbox', '0003_ai_call_log')]

    operations = [
        migrations.AddField('enquiry', 'replied', models.BooleanField(default=False)),
        migrations.AddField('enquiry', 'verified_draft', models.TextField(max_length=2000, null=True, blank=True)),
    ]

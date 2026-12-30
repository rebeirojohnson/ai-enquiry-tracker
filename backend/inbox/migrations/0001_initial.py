from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [migrations.CreateModel(
        name='Enquiry',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('name', models.CharField(max_length=100)),
            ('email', models.EmailField(blank=True, max_length=254, null=True)),
            ('phone', models.CharField(blank=True, max_length=30, null=True)),
            ('message', models.TextField(max_length=4000)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('ai_status', models.CharField(choices=[('pending', 'Pending'), ('ready', 'Ready'), ('failed', 'Failed')], default='pending', max_length=7)),
            ('intent', models.CharField(blank=True, choices=[('pricing', 'Pricing'), ('booking', 'Booking'), ('complaint', 'Complaint'), ('other', 'Other')], max_length=9, null=True)),
            ('draft', models.TextField(blank=True, max_length=700, null=True)),
        ],
        options={
            'ordering': ['-created_at', '-id'],
            'constraints': [models.CheckConstraint(
                condition=models.Q(email__isnull=False) & ~models.Q(email='')
                | models.Q(phone__isnull=False) & ~models.Q(phone=''),
                name='enquiry_has_contact',
            )],
        },
    )]

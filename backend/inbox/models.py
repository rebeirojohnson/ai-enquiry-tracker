from django.db import models


class Enquiry(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        READY = 'ready', 'Ready'
        FAILED = 'failed', 'Failed'

    class Intent(models.TextChoices):
        PRICING = 'pricing', 'Pricing'
        BOOKING = 'booking', 'Booking'
        COMPLAINT = 'complaint', 'Complaint'
        OTHER = 'other', 'Other'

    name = models.CharField(max_length=100)
    email = models.EmailField(null=True, blank=True)
    phone = models.CharField(max_length=30, null=True, blank=True)
    message = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
    ai_status = models.CharField(max_length=7, choices=Status.choices, default=Status.PENDING)
    intent = models.CharField(max_length=9, choices=Intent.choices, null=True, blank=True)
    draft = models.TextField(max_length=700, null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [models.CheckConstraint(
            condition=models.Q(email__isnull=False) & ~models.Q(email='')
            | models.Q(phone__isnull=False) & ~models.Q(phone=''),
            name='enquiry_has_contact',
        )]

    def __str__(self):
        return f'Enquiry #{self.pk}'

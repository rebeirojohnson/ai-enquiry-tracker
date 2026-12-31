from django.db import models
from django.db.models.functions import Now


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
    replied = models.BooleanField(default=False)
    verified_draft = models.TextField(max_length=2000, null=True, blank=True)
    ai_attempts = models.PositiveSmallIntegerField(default=0)
    ai_available_at = models.DateTimeField(db_default=Now())

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['ai_available_at', 'id'], condition=models.Q(ai_status='pending'),
                                name='enquiry_pending_queue')]
        constraints = [models.CheckConstraint(
            condition=models.Q(email__isnull=False) & ~models.Q(email='')
            | models.Q(phone__isnull=False) & ~models.Q(phone=''),
            name='enquiry_has_contact',
        )]

    def __str__(self):
        return f'Enquiry #{self.pk}'


class AICallLog(models.Model):
    class Status(models.TextChoices):
        STARTED = 'started', 'Started'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'

    enquiry = models.ForeignKey(Enquiry, on_delete=models.CASCADE, related_name='ai_calls')
    attempt = models.PositiveSmallIntegerField()
    model_name = models.CharField(max_length=255)
    response_model = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.STARTED)
    started_at = models.DateTimeField(auto_now_add=True)
    duration_ms = models.PositiveIntegerField(null=True)
    input_text = models.TextField()
    output_text = models.TextField(blank=True)
    input_tokens = models.PositiveIntegerField(null=True)
    output_tokens = models.PositiveIntegerField(null=True)
    total_tokens = models.PositiveIntegerField(null=True)
    reasoning_tokens = models.PositiveIntegerField(null=True)
    request_id = models.CharField(max_length=255, blank=True)
    response_id = models.CharField(max_length=255, blank=True)
    error_type = models.CharField(max_length=100, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-started_at', '-id']
        constraints = [models.UniqueConstraint(fields=['enquiry', 'attempt'], name='unique_enquiry_ai_call_attempt')]

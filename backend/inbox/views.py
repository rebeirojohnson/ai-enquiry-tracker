import json
import logging

from django.core.exceptions import RequestDataTooBig
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.csrf import csrf_failure as default_csrf_failure
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .ai import enrich
from .forms import EnquiryForm
from .models import Enquiry

logger = logging.getLogger(__name__)


@require_GET
def health(request):
    return JsonResponse({'status': 'ok'})


@require_GET
@never_cache
def csrf_token(request):
    return JsonResponse({'csrfToken': get_token(request)})


def csrf_failure(request, reason=''):
    if request.path.startswith('/api/'):
        return JsonResponse({'error': 'Form security check failed. Please try again.'}, status=403)
    return default_csrf_failure(request, reason=reason)


@require_POST
def submit(request):
    if request.content_type != 'application/json':
        return JsonResponse({'error': 'Expected JSON.'}, status=415)
    try:
        data = json.loads(request.body.decode('utf-8'))
    except RequestDataTooBig:
        return JsonResponse({'error': 'Submission is too large.'}, status=413)
    except (ValueError, RecursionError):
        return JsonResponse({'error': 'Invalid JSON.'}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({'error': 'Expected a JSON object.'}, status=400)

    valid_text, invalid_fields = {}, set()
    for field in EnquiryForm.base_fields.keys() & data.keys():
        try:
            if not isinstance(data[field], str):
                raise ValueError
            data[field].encode('utf-8')
        except ValueError:
            invalid_fields.add(field)
        else:
            valid_text[field] = data[field]
    form = EnquiryForm(valid_text)
    errors = dict(form.errors)
    errors.update({field: ['Enter valid text.'] for field in invalid_fields})
    if errors:
        return JsonResponse({'errors': errors}, status=400)

    values = form.cleaned_data
    try:
        with transaction.atomic(durable=True):
            enquiry = Enquiry.objects.create(
                name=values['name'], email=values['email'] or None,
                phone=values['phone'] or None, message=values['message'],
            )
    except DatabaseError:
        logger.error('Could not save an enquiry')
        return JsonResponse({'error': 'Could not save your enquiry. Please try again.'}, status=503)

    enrich(enquiry)
    return JsonResponse({'received': True}, status=201)

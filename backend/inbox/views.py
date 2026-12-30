import json
import logging

from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import RequestDataTooBig
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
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
    return JsonResponse({'error': 'Form security check failed. Please try again.'}, status=403)


def can_review(user):
    return user.is_active and user.is_staff and (
        user.has_perm('inbox.view_enquiry') or user.has_perm('inbox.change_enquiry')
    )


@never_cache
@require_POST
def staff_login(request):
    if request.content_type != 'application/json':
        return JsonResponse({'error': 'Expected JSON.'}, status=415)
    try:
        data = json.loads(request.body.decode('utf-8'))
    except RequestDataTooBig:
        return JsonResponse({'error': 'Request is too large.'}, status=413)
    except (ValueError, RecursionError):
        return JsonResponse({'error': 'Invalid JSON.'}, status=400)
    if not isinstance(data, dict) or not all(isinstance(data.get(key), str) for key in ('username', 'password')):
        return JsonResponse({'error': 'Enter a username and password.'}, status=400)

    username, password = data['username'].strip(), data['password']
    try:
        username.encode('utf-8')
        password.encode('utf-8')
    except UnicodeEncodeError:
        return JsonResponse({'error': 'Invalid credentials.'}, status=400)
    user = authenticate(request, username=username, password=password) if '\x00' not in username else None
    if user is None or not can_review(user):
        return JsonResponse({'error': 'Invalid credentials or no staff inbox access.'}, status=401)
    login(request, user)
    return JsonResponse({'signedIn': True})


@never_cache
@require_POST
def staff_logout(request):
    logout(request)
    return JsonResponse({'signedIn': False})


@never_cache
@require_GET
def staff_enquiries(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Sign in to view enquiries.'}, status=401)
    if not can_review(request.user):
        return JsonResponse({'error': 'You do not have staff inbox access.'}, status=403)

    enquiries = Enquiry.objects.all()
    status = request.GET.get('status', '')
    intent = request.GET.get('intent', '')
    if status:
        if status not in Enquiry.Status.values:
            return JsonResponse({'error': 'Unknown AI status.'}, status=400)
        enquiries = enquiries.filter(ai_status=status)
    if intent:
        if intent not in Enquiry.Intent.values:
            return JsonResponse({'error': 'Unknown intent.'}, status=400)
        enquiries = enquiries.filter(intent=intent)

    page = Paginator(enquiries.values(
        'id', 'created_at', 'name', 'email', 'phone', 'message', 'ai_status', 'intent', 'draft',
    ), 25).get_page(request.GET.get('page', 1))
    return JsonResponse({'enquiries': list(page), 'page': page.number, 'pages': page.paginator.num_pages})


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

import json
import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import RequestDataTooBig
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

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
    replied = request.GET.get('replied', '')
    verified = request.GET.get('verified', '')
    day = request.GET.get('date', '')
    if status:
        if status not in Enquiry.Status.values:
            return JsonResponse({'error': 'Unknown AI status.'}, status=400)
        enquiries = enquiries.filter(ai_status=status)
    if intent:
        if intent not in Enquiry.Intent.values:
            return JsonResponse({'error': 'Unknown intent.'}, status=400)
        enquiries = enquiries.filter(intent=intent)
    if replied:
        if replied not in ('true', 'false'):
            return JsonResponse({'error': 'Unknown reply status.'}, status=400)
        enquiries = enquiries.filter(replied=replied == 'true')
    if verified:
        if verified not in ('true', 'false'):
            return JsonResponse({'error': 'Unknown draft verification status.'}, status=400)
        enquiries = enquiries.filter(verified_draft__isnull=verified == 'false')
    if day:
        try:
            zone = ZoneInfo(request.GET.get('timezone', 'UTC'))
            if day in ('today', 'yesterday'):
                selected = datetime.now(zone).date() - timedelta(days=day == 'yesterday')
            else:
                selected = date.fromisoformat(day)
                if selected.isoformat() != day:
                    raise ValueError('Expected YYYY-MM-DD')
            start = datetime.combine(selected, time.min, zone).astimezone(timezone.utc)
            end = datetime.combine(selected + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
        except (ValueError, ZoneInfoNotFoundError, OverflowError):
            return JsonResponse({'error': 'Invalid date or timezone.'}, status=400)
        enquiries = enquiries.filter(created_at__gte=start, created_at__lt=end)

    page = Paginator(enquiries.values(
        'id', 'created_at', 'name', 'email', 'phone', 'message', 'ai_status', 'intent', 'draft', 'replied', 'verified_draft',
    ), 25).get_page(request.GET.get('page', 1))
    return JsonResponse({'enquiries': list(page), 'page': page.number, 'pages': page.paginator.num_pages,
                         'canEditReply': request.user.has_perm('inbox.change_enquiry')})


@never_cache
@require_http_methods(['PATCH'])
def staff_update_reply(request, enquiry_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Sign in to update this reply.'}, status=401)
    if not can_review(request.user) or not request.user.has_perm('inbox.change_enquiry'):
        return JsonResponse({'error': 'You do not have permission to update this reply.'}, status=403)
    if request.content_type != 'application/json':
        return JsonResponse({'error': 'Expected JSON.'}, status=415)
    try:
        data = json.loads(request.body.decode('utf-8'))
    except RequestDataTooBig:
        return JsonResponse({'error': 'Request is too large.'}, status=413)
    except (ValueError, RecursionError):
        return JsonResponse({'error': 'Invalid JSON.'}, status=400)
    if isinstance(data, dict) and data.keys() == {'replied'} and isinstance(data['replied'], bool):
        update = {'replied': data['replied']}
    elif isinstance(data, dict) and data.keys() == {'verified_draft'} and isinstance(data['verified_draft'], str):
        draft = data['verified_draft'].strip()
        if not 1 <= len(draft) <= Enquiry._meta.get_field('verified_draft').max_length or '\x00' in draft:
            return JsonResponse({'error': 'Enter a valid draft of 1 to 2000 characters.'}, status=400)
        try:
            draft.encode('utf-8')
        except UnicodeEncodeError:
            return JsonResponse({'error': 'Enter valid draft text.'}, status=400)
        update = {'verified_draft': draft}
    else:
        return JsonResponse({'error': 'Expected a boolean reply status or verified draft text.'}, status=400)

    if not Enquiry.objects.filter(pk=enquiry_id).update(**update):
        return JsonResponse({'error': 'Enquiry not found.'}, status=404)
    return JsonResponse(update)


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
            Enquiry.objects.create(
                name=values['name'], email=values['email'] or None,
                phone=values['phone'] or None, message=values['message'],
            )
    except DatabaseError:
        logger.error('Could not save an enquiry')
        return JsonResponse({'error': 'Could not save your enquiry. Please try again.'}, status=503)

    return JsonResponse({'received': True}, status=201)

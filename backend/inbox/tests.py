import json
from datetime import datetime, timedelta, timezone as utc_zone
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import DatabaseError, IntegrityError, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from faker import Faker
from openai import APITimeoutError

from .ai import MAX_ATTEMPTS, process_next
from .models import AICallLog, Enquiry


@override_settings(OPENAI_API_KEY='fake-key')
class SubmissionTests(TransactionTestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        csrf = self.client.get('/api/csrf/')
        self.assertIn('no-store', csrf.headers['Cache-Control'])
        self.token = csrf.json()['csrfToken']
        provider = patch('inbox.ai.OpenAI')
        self.openai = provider.start()
        self.addCleanup(provider.stop)
        self.generate = self.openai.return_value.__enter__.return_value.responses.create
        self.generate.return_value = SimpleNamespace(
            status='completed', output_text='{"intent":"booking","draft":"Thanks. What dates work for you?"}',
        )

    def submit(self, **fields):
        return self.client.post('/api/enquiries/', {'name': '  Taylor ', 'message': '  Can I book?  ', **fields},
                                content_type='application/json', headers={'X-CSRFToken': self.token})

    def test_email_only_commits_before_provider_and_keeps_contact_private(self):
        def check_commit(**kwargs):
            self.assertTrue(connection.get_autocommit())
            self.assertEqual(Enquiry.objects.get().ai_status, 'pending')
            self.assertEqual(kwargs['input'], 'Can I book?')
            self.assertNotIn('taylor@example.com', str(kwargs))
            self.assertFalse(kwargs['store'])
            return self.generate.return_value

        self.generate.side_effect = check_commit
        response = self.submit(email=' taylor@example.com ')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {'received': True})
        row = Enquiry.objects.get()
        self.assertEqual((row.name, row.email, row.phone), ('Taylor', 'taylor@example.com', None))
        self.assertEqual((row.ai_status, row.intent, row.draft), ('pending', None, None))
        self.openai.assert_not_called()
        self.assertTrue(process_next())
        row.refresh_from_db()
        self.assertEqual((row.ai_status, row.intent, row.draft), ('ready', 'booking', 'Thanks. What dates work for you?'))
        self.openai.assert_called_once_with(api_key='fake-key', timeout=6.0, max_retries=0)

    def test_phone_only(self):
        self.assertEqual(self.submit(phone=' +1 (555) 123-4567 ').status_code, 201)
        row = Enquiry.objects.get()
        self.assertIsNone(row.email)
        self.assertEqual(row.phone, '+1 (555) 123-4567')

    def test_dummy_sky_enquiry_with_fake_email_and_phone(self):
        fake = Faker('en_US')
        fake.seed_instance(42)
        name = fake.name()
        email = fake.bothify('enquiry-####-????') + '@example.com'
        phone = fake.numerify('+1 202-555-01##')
        message = 'What is the colour of the sky?'
        draft = 'The sky usually looks blue on a clear day.'
        self.generate.return_value = SimpleNamespace(
            status='completed', output_text=json.dumps({'intent': 'other', 'draft': draft}),
        )

        response = self.submit(name=name, email=email, phone=phone, message=message)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json(), {'received': True})
        row = Enquiry.objects.get()
        self.assertEqual((row.name, row.email, row.phone, row.message), (name, email, phone, message))
        self.assertEqual((row.ai_status, row.draft), ('pending', None))
        self.openai.assert_not_called()

        self.assertTrue(process_next())
        row.refresh_from_db()
        self.assertEqual((row.ai_status, row.intent, row.draft), ('ready', 'other', draft))
        self.generate.assert_called_once()
        self.assertEqual(self.generate.call_args.kwargs['input'], message)

    @override_settings(OPENAI_MODEL='gpt-6-luna')
    def test_worker_logs_usage_and_public_summary_but_not_private_reasoning(self):
        self.generate.return_value._request_id = 'req_test'
        self.generate.return_value.id = 'resp_test'
        self.generate.return_value.model = 'gpt-6-luna-test-snapshot'
        self.generate.return_value.usage = SimpleNamespace(
            input_tokens=20, output_tokens=30, total_tokens=50,
            input_tokens_details=SimpleNamespace(cached_tokens=4),
            output_tokens_details=SimpleNamespace(reasoning_tokens=8),
        )
        self.generate.return_value.output = [SimpleNamespace(
            type='reasoning', summary=[SimpleNamespace(type='summary_text', text='Classified the enquiry.')],
            content='private reasoning', encrypted_content='encrypted reasoning',
        )]

        self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
        self.assertFalse(AICallLog.objects.exists())
        self.assertTrue(process_next())
        call = Enquiry.objects.get().ai_calls.get()
        self.assertEqual((call.attempt, call.status, call.model_name, call.response_model),
                         (1, 'completed', 'gpt-6-luna', 'gpt-6-luna-test-snapshot'))
        self.assertEqual((call.request_id, call.response_id), ('req_test', 'resp_test'))
        self.assertEqual((call.input_tokens, call.output_tokens, call.total_tokens, call.reasoning_tokens),
                         (20, 30, 50, 8))
        self.assertEqual(call.metadata['cached_input_tokens'], 4)
        self.assertEqual(call.metadata['reasoning_summaries'], ['Classified the enquiry.'])
        self.assertNotIn('private reasoning', json.dumps(call.metadata))
        self.assertNotIn('encrypted reasoning', json.dumps(call.metadata))
        self.assertEqual(call.input_text, 'Can I book?')
        self.assertEqual(call.output_text, self.generate.return_value.output_text)
        self.assertIsNotNone(call.duration_ms)

    def test_invalid_or_missing_contact_and_fields(self):
        for fields, field in [({}, 'email'), ({'email': 'bad'}, 'email'), ({'phone': '123'}, 'phone'),
                              ({'email': 'a@b.com', 'message': 'x' * 4001}, 'message'),
                              ({'email': 'a@b.com', 'name': ['name']}, 'name'),
                              ({'email': 'a@b.com', 'message': '\ud800'}, 'message')]:
            with self.subTest(field=field):
                response = self.submit(**fields)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()['errors'])
        self.assertFalse(Enquiry.objects.exists())
        self.openai.assert_not_called()

    def test_database_rejects_missing_contact(self):
        for email in (None, ''):
            with self.assertRaises(IntegrityError):
                Enquiry.objects.create(name='Taylor', email=email, message='Message')

    def test_csrf_and_public_read(self):
        self.assertEqual(self.client.post('/api/enquiries/', {}, content_type='application/json').status_code, 403)
        self.assertEqual(self.client.post('/api/enquiries/', {}, content_type='application/json',
                                         headers={'X-CSRFToken': self.token, 'Origin': 'https://other.example'}).status_code, 403)
        self.assertEqual(self.client.get('/api/enquiries/').status_code, 405)
        self.assertFalse(Enquiry.objects.exists())

    def test_bad_llm_responses_keep_rows(self):
        for output in ['', 'not json', '{"intent":"unknown","draft":"Hello"}',
                       '{"intent":"other","draft":" "}', '{"intent":"other","draft":null}']:
            with self.subTest(output=output), self.assertLogs('inbox.ai', 'WARNING'):
                self.generate.return_value.output_text = output
                self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
                self.assertTrue(process_next())
                row = Enquiry.objects.first()
                self.assertEqual((row.ai_status, row.intent, row.draft), ('failed', None, None))

    def test_provider_timeouts_retry_then_fail(self):
        self.generate.side_effect = APITimeoutError(request=httpx.Request('POST', 'https://example.invalid'))
        self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            with self.assertLogs('inbox.ai', 'WARNING'):
                self.assertTrue(process_next())
            row = Enquiry.objects.get()
            self.assertEqual(row.ai_attempts, attempt)
            self.assertEqual(row.ai_status, 'pending' if attempt < MAX_ATTEMPTS else 'failed')
            self.assertFalse(process_next())
            Enquiry.objects.filter(pk=row.pk).update(ai_available_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.generate.call_count, MAX_ATTEMPTS)
        calls = list(AICallLog.objects.order_by('attempt'))
        self.assertEqual([call.attempt for call in calls], list(range(1, MAX_ATTEMPTS + 1)))
        for call in calls:
            self.assertEqual((call.status, call.error_type, call.total_tokens), ('failed', 'APITimeoutError', None))

    @override_settings(OPENAI_API_KEY='')
    def test_missing_key_keeps_row(self):
        self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
        self.assertEqual(Enquiry.objects.get().ai_status, 'pending')
        self.openai.assert_not_called()

    def test_expired_claim_is_recovered_without_overwriting_newer_result(self):
        self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)

        def reclaim(**kwargs):
            self.assertFalse(process_next())
            Enquiry.objects.update(ai_available_at=timezone.now() - timedelta(seconds=1))
            self.generate.side_effect = None
            self.assertTrue(process_next())
            return SimpleNamespace(status='completed', output_text='{"intent":"other","draft":"Stale attempt"}')

        self.generate.side_effect = reclaim
        self.assertTrue(process_next())
        row = Enquiry.objects.get()
        self.assertEqual((row.ai_attempts, row.ai_status, row.intent), (2, 'ready', 'booking'))

    def test_expired_final_claim_is_marked_failed(self):
        self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
        Enquiry.objects.update(ai_attempts=MAX_ATTEMPTS, ai_available_at=timezone.now() - timedelta(seconds=1))
        with self.assertLogs('inbox.ai', 'WARNING'):
            self.assertTrue(process_next())
        self.assertEqual(Enquiry.objects.get().ai_status, 'failed')
        self.openai.assert_not_called()

    def test_save_failure_does_not_call_provider(self):
        with patch('inbox.views.Enquiry.objects.create', side_effect=DatabaseError), self.assertLogs('inbox.views', 'ERROR'):
            self.assertEqual(self.submit(email='taylor@example.com').status_code, 503)
        self.openai.assert_not_called()


class AdminApiTests(TestCase):
    login_url = '/api/admin/login/'
    logout_url = '/api/admin/logout/'
    inbox_url = '/api/admin/enquiries/'
    credentials = {'username': 'reviewer', 'password': 'example-password'}

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.permission = Permission.objects.get(content_type__app_label='inbox', codename='view_enquiry')

    def csrf_headers(self):
        return {'X-CSRFToken': self.client.get('/api/csrf/').json()['csrfToken']}

    def sign_in(self, headers):
        return self.client.post(self.login_url, self.credentials, content_type='application/json', headers=headers)

    def test_django_no_longer_serves_admin_pages(self):
        for url in ('/admin/', '/admin/login/', '/django-static/admin/css/base.css'):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_anonymous_and_unprivileged_accounts_cannot_read(self):
        response = self.client.get(self.inbox_url)
        self.assertEqual(response.status_code, 401)
        self.assertIn('no-store', response.headers['Cache-Control'])
        user = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        self.assertEqual(self.sign_in(self.csrf_headers()).status_code, 401)
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.inbox_url).status_code, 403)
        user.user_permissions.add(self.permission)
        user.is_staff = False
        user.save(update_fields=['is_staff'])
        self.assertEqual(self.client.get(self.inbox_url).status_code, 403)
        self.assertEqual(self.sign_in(self.csrf_headers()).status_code, 401)
        user.is_staff, user.is_active = True, False
        user.save(update_fields=['is_staff', 'is_active'])
        self.assertEqual(self.sign_in(self.csrf_headers()).status_code, 401)

    def test_reviewer_session_requires_csrf_and_ends_at_logout(self):
        reviewer = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        reviewer.user_permissions.add(self.permission)
        self.assertEqual(self.sign_in({}).status_code, 403)
        headers = self.csrf_headers()
        self.assertEqual(self.sign_in({**headers, 'Origin': 'https://other.example'}).status_code, 403)
        response = self.sign_in(headers)
        self.assertEqual(response.json(), {'signedIn': True})
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(self.client.get(self.inbox_url).status_code, 200)
        self.assertEqual(self.client.post(self.logout_url, headers=headers).status_code, 403)
        self.assertEqual(self.client.post(self.logout_url, headers=self.csrf_headers()).json(), {'signedIn': False})
        self.assertEqual(self.client.get(self.inbox_url).status_code, 401)

    def test_reviewer_can_read_newest_first_and_filter_but_cannot_write(self):
        older = Enquiry.objects.create(name='Older', email='a@example.com', message='First')
        newer = Enquiry.objects.create(name='Newer', phone='+15551234567', message='Second',
                                       ai_status='ready', intent='booking', draft='Thanks!')
        Enquiry.objects.filter(pk=newer.pk).update(created_at=older.created_at)
        reviewer = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        reviewer.user_permissions.add(self.permission)
        self.client.force_login(reviewer)
        response = self.client.get(self.inbox_url)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertFalse(response.json()['canEditReply'])
        rows = response.json()['enquiries']
        self.assertEqual([row['id'] for row in rows], [newer.pk, older.pk])
        self.assertEqual((rows[0]['phone'], rows[0]['message'], rows[0]['draft']), (newer.phone, 'Second', 'Thanks!'))
        for filters in ({'status': 'ready'}, {'intent': 'booking'}, {'status': 'ready', 'intent': 'booking'}):
            self.assertEqual(self.client.get(self.inbox_url, filters).json()['enquiries'], rows[:1])
        self.assertEqual(self.client.get(self.inbox_url, {'status': 'pending', 'intent': 'booking'}).json()['enquiries'], [])
        self.assertEqual(self.client.get(self.inbox_url, {'intent': 'unknown'}).status_code, 400)
        headers = self.csrf_headers()
        for method in (self.client.post, self.client.patch, self.client.delete):
            self.assertEqual(method(self.inbox_url, headers=headers).status_code, 405)

    def test_reply_updates_require_staff_change_permission_and_csrf(self):
        enquiry = Enquiry.objects.create(name='Taylor', email='a@example.com', message='Hello')
        url = f'{self.inbox_url}{enquiry.pk}/reply/'
        content_type = 'application/json'
        headers = self.csrf_headers()
        self.assertEqual(self.client.patch(url, {'replied': True}, content_type, headers=headers).status_code, 401)
        reviewer = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        reviewer.user_permissions.add(self.permission)
        self.client.force_login(reviewer)
        headers = self.csrf_headers()
        for update in ({'replied': True}, {'verified_draft': 'Thanks'}):
            self.assertEqual(self.client.patch(url, update, content_type, headers=headers).status_code, 403)
        reviewer.user_permissions.add(Permission.objects.get(content_type__app_label='inbox', codename='change_enquiry'))
        self.assertEqual(self.client.patch(url, {'verified_draft': 'Thanks'}, content_type).status_code, 403)
        enquiry.refresh_from_db()
        self.assertFalse(enquiry.replied)
        self.assertIsNone(enquiry.verified_draft)

    def test_staff_can_verify_draft_and_toggle_reply_status_independently(self):
        enquiry = Enquiry.objects.create(name='Taylor', email='a@example.com', message='Hello', draft='AI suggestion')
        other = Enquiry.objects.create(name='Other', email='b@example.com', message='Second message')
        url = f'{self.inbox_url}{enquiry.pk}/reply/'
        reviewer = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        reviewer.user_permissions.add(Permission.objects.get(content_type__app_label='inbox', codename='change_enquiry'))
        self.client.force_login(reviewer)
        self.assertTrue(self.client.get(self.inbox_url).json()['canEditReply'])
        headers = self.csrf_headers()

        def save(update, target=url):
            return self.client.patch(target, update, 'application/json', headers=headers)

        for invalid in ({'replied': 'true'}, {'draft': 'AI suggestion'}, {'verified_draft': ' '},
                        {'verified_draft': 'x' * 2001}, {'verified_draft': 'a\x00b'}):
            self.assertEqual(save(invalid).status_code, 400)
        self.assertEqual(save({'replied': True}, f'{self.inbox_url}{other.pk + 1}/reply/').status_code, 404)
        self.assertEqual(save({'verified_draft': '  Edited reply  '}).json(), {'verified_draft': 'Edited reply'})
        enquiry.refresh_from_db()
        self.assertFalse(enquiry.replied)
        self.assertEqual(enquiry.draft, 'AI suggestion')

        self.assertEqual(save({'replied': True}).json(), {'replied': True})
        replied = self.client.get(self.inbox_url, {'replied': 'true'}).json()['enquiries']
        self.assertEqual([(row['id'], row['verified_draft']) for row in replied], [(enquiry.pk, 'Edited reply')])
        not_replied = self.client.get(self.inbox_url, {'replied': 'false'}).json()['enquiries']
        self.assertEqual([row['id'] for row in not_replied], [other.pk])
        self.assertEqual(self.client.get(self.inbox_url, {'replied': 'unknown'}).status_code, 400)
        self.assertEqual(save({'replied': False}).json(), {'replied': False})
        self.assertEqual(self.client.get(self.inbox_url, {'replied': 'true'}).json()['enquiries'], [])

    def test_inbox_is_paginated(self):
        reviewer = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        reviewer.user_permissions.add(self.permission)
        self.client.force_login(reviewer)
        Enquiry.objects.bulk_create([
            Enquiry(name=f'Enquiry {index}', email='a@example.com', message='Message') for index in range(26)
        ])
        first = self.client.get(self.inbox_url).json()
        second = self.client.get(self.inbox_url, {'page': 2}).json()
        self.assertEqual((first['page'], first['pages'], len(first['enquiries'])), (1, 2, 25))
        self.assertEqual((second['page'], second['pages'], len(second['enquiries'])), (2, 2, 1))
        self.assertEqual(second['enquiries'][0]['name'], 'Enquiry 0')

    def test_inbox_date_filters_use_viewer_timezone_and_local_day_boundaries(self):
        reviewer = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        reviewer.user_permissions.add(self.permission)
        self.client.force_login(reviewer)

        def add_enquiry(hour, minute, day):
            row = Enquiry.objects.create(name='Taylor', email='a@example.com', message='Hello')
            Enquiry.objects.filter(pk=row.pk).update(created_at=datetime(2026, 3, day, hour, minute, tzinfo=utc_zone.utc))
            return row.pk

        previous = add_enquiry(4, 59, 8)
        first = add_enquiry(5, 0, 8)
        last = add_enquiry(3, 59, 9)
        following = add_enquiry(4, 0, 9)
        browser_zone = 'America/New_York'

        def ids(day):
            result = self.client.get(self.inbox_url, {'date': day, 'timezone': browser_zone})
            self.assertEqual(result.status_code, 200)
            return [row['id'] for row in result.json()['enquiries']]

        self.assertEqual(ids('2026-03-08'), [last, first])
        with patch('inbox.views.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 3, 9, 12, tzinfo=utc_zone.utc)
            self.assertEqual(ids('today'), [following])
            self.assertEqual(ids('yesterday'), [last, first])
        self.assertEqual(ids('2026-03-07'), [previous])
        for query in ({'date': '2026-02-30'}, {'date': '9999-12-31'}, {'date': 'today', 'timezone': 'Invalid/Zone'}):
            self.assertEqual(self.client.get(self.inbox_url, query).status_code, 400)

    def test_draft_verification_filter_is_independent_of_reply_status(self):
        reviewer = get_user_model().objects.create_user(**self.credentials, is_staff=True)
        reviewer.user_permissions.add(self.permission)
        self.client.force_login(reviewer)
        unverified = Enquiry.objects.create(name='Taylor', email='a@example.com', message='Hello', draft='AI draft')
        verified = Enquiry.objects.create(name='Taylor', email='a@example.com', message='Hello', verified_draft='Hi')
        replied = Enquiry.objects.create(name='Taylor', email='a@example.com', message='Hello', verified_draft='Hi', replied=True)

        for filters, expected in [({'verified': 'true'}, [replied.pk, verified.pk]),
                                  ({'verified': 'false'}, [unverified.pk]),
                                  ({'verified': 'true', 'replied': 'true'}, [replied.pk])]:
            result = self.client.get(self.inbox_url, filters)
            self.assertEqual([row['id'] for row in result.json()['enquiries']], expected)
        self.assertEqual(self.client.get(self.inbox_url, {'verified': 'unknown'}).status_code, 400)

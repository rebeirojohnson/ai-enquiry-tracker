from types import SimpleNamespace
from unittest.mock import patch

import httpx
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import DatabaseError, IntegrityError, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from openai import APITimeoutError

from .models import Enquiry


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
        self.assertEqual((row.ai_status, row.intent, row.draft), ('ready', 'booking', 'Thanks. What dates work for you?'))
        self.openai.assert_called_once_with(api_key='fake-key', timeout=6.0, max_retries=0)

    def test_phone_only(self):
        self.assertEqual(self.submit(phone=' +1 (555) 123-4567 ').status_code, 201)
        row = Enquiry.objects.get()
        self.assertIsNone(row.email)
        self.assertEqual(row.phone, '+1 (555) 123-4567')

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
                row = Enquiry.objects.first()
                self.assertEqual((row.ai_status, row.intent, row.draft), ('failed', None, None))

    def test_provider_timeout_keeps_row(self):
        self.generate.side_effect = APITimeoutError(request=httpx.Request('POST', 'https://example.invalid'))
        with self.assertLogs('inbox.ai', 'WARNING'):
            self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
        self.assertEqual(Enquiry.objects.get().ai_status, 'failed')

    @override_settings(OPENAI_API_KEY='')
    def test_missing_key_keeps_row(self):
        with self.assertLogs('inbox.ai', 'WARNING'):
            self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
        self.assertEqual(Enquiry.objects.get().ai_status, 'failed')
        self.openai.assert_not_called()

    def test_update_failure_keeps_pending_row(self):
        with patch('inbox.ai.Enquiry.objects.filter', side_effect=DatabaseError), self.assertLogs('inbox.ai', 'ERROR'):
            self.assertEqual(self.submit(email='taylor@example.com').status_code, 201)
        self.assertEqual(Enquiry.objects.get().ai_status, 'pending')

    def test_save_failure_does_not_call_provider(self):
        with patch('inbox.views.Enquiry.objects.create', side_effect=DatabaseError), self.assertLogs('inbox.views', 'ERROR'):
            self.assertEqual(self.submit(email='taylor@example.com').status_code, 503)
        self.openai.assert_not_called()


class AdminTests(TestCase):
    def test_anonymous_and_unprivileged_staff_cannot_read(self):
        url = '/admin/inbox/enquiry/'
        self.assertRedirects(self.client.get(url), f'/admin/login/?next={url}')
        self.client.force_login(get_user_model().objects.create_user('staff', is_staff=True))
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_reviewer_can_read_newest_first_but_cannot_write(self):
        older = Enquiry.objects.create(name='Older', email='a@example.com', message='First')
        newer = Enquiry.objects.create(name='Newer', email='b@example.com', message='Second')
        Enquiry.objects.filter(pk=newer.pk).update(created_at=older.created_at)
        reviewer = get_user_model().objects.create_user('reviewer', is_staff=True)
        reviewer.user_permissions.add(Permission.objects.get(content_type__app_label='inbox', codename='view_enquiry'))
        self.client.force_login(reviewer)
        url = '/admin/inbox/enquiry/'
        self.assertEqual(list(self.client.get(url).context['cl'].result_list), [newer, older])
        self.assertContains(self.client.get(f'{url}{older.pk}/change/'), 'Not available')
        self.assertEqual(self.client.post(f'{url}{older.pk}/change/', {'name': 'Edited'}).status_code, 403)
        self.assertEqual(self.client.get(f'{url}add/').status_code, 403)
        self.assertEqual(self.client.post(f'{url}{older.pk}/delete/', {'post': 'yes'}).status_code, 403)

import re
from datetime import timedelta
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from email_verification.models import EmailVerification
from .views import _verification_digest


@override_settings(
    RESEND_API_KEY='re_test_key',
    RESEND_FROM_EMAIL='noreply@example.com',
)
class EmailVerificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.email = 'student@example.com'
        self.username = 'student'
        self.password = 'A-strong-password-123!'

    @patch('user.email_service.requests.post')
    def test_send_verification_email(self, resend_post):
        resend_post.return_value = Mock(status_code=200)

        response = self.client.post(
            '/api/auth/email-verification/send/',
            {'email': self.email},
            format='json',
        )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data, {'message': '验证码已发送，请查收邮件'})
        self.assertEqual(resend_post.call_args.kwargs['json']['to'], [self.email])
        payload = resend_post.call_args.kwargs['json']
        self.assertEqual(payload['subject'], '您的cqm-studio验证码')
        self.assertIn('接收后10分钟内有效', payload['html'])
        code = re.search(r'<span[^>]*>([0-9]{6})</span>', payload['html']).group(1)
        verification = EmailVerification.objects.get(email=self.email)
        self.assertEqual(
            verification.code_digest,
            _verification_digest(self.email, code),
        )
        self.assertGreater(verification.expires_at, timezone.now())

    def test_registration_requires_valid_verification_code(self):
        response = self.client.post(
            '/api/auth/register/',
            {
                'username': self.username,
                'email': self.email,
                'password': self.password,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(username=self.username).exists())

    def test_registration_rejects_expired_code(self):
        code = '381024'
        EmailVerification.objects.create(
            email=self.email,
            code_digest=_verification_digest(self.email, code),
            expires_at=timezone.now() - timedelta(seconds=1),
            last_sent_at=timezone.now() - timedelta(minutes=11),
        )

        response = self.client.post(
            '/api/auth/register/',
            {
                'username': self.username,
                'email': self.email,
                'password': self.password,
                'verification_code': code,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(username=self.username).exists())
        self.assertFalse(EmailVerification.objects.filter(email=self.email).exists())

    def test_successful_registration_consumes_verification(self):
        code = '381024'
        EmailVerification.objects.create(
            email=self.email,
            code_digest=_verification_digest(self.email, code),
            expires_at=timezone.now() + timedelta(minutes=10),
            last_sent_at=timezone.now(),
        )

        response = self.client.post(
            '/api/auth/register/',
            {
                'username': self.username,
                'email': self.email,
                'password': self.password,
                'verification_code': code,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(get_user_model().objects.filter(username=self.username).exists())
        self.assertFalse(EmailVerification.objects.filter(email=self.email).exists())

    def test_invalid_code_attempts_are_limited(self):
        code = '381024'
        verification = EmailVerification.objects.create(
            email=self.email,
            code_digest=_verification_digest(self.email, code),
            expires_at=timezone.now() + timedelta(minutes=10),
            last_sent_at=timezone.now(),
        )

        for _ in range(5):
            response = self.client.post(
                '/api/auth/register/',
                {
                    'username': self.username,
                    'email': self.email,
                    'password': self.password,
                    'verification_code': '000000',
                },
                format='json',
            )
            self.assertEqual(response.status_code, 400)

        verification.refresh_from_db()
        self.assertEqual(verification.attempts, 5)
        response = self.client.post(
            '/api/auth/register/',
            {
                'username': self.username,
                'email': self.email,
                'password': self.password,
                'verification_code': code,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(username=self.username).exists())

    @patch('user.email_service.requests.post')
    def test_send_is_rate_limited(self, resend_post):
        resend_post.return_value = Mock(status_code=200)
        first = self.client.post(
            '/api/auth/email-verification/send/',
            {'email': self.email},
            format='json',
        )
        second = self.client.post(
            '/api/auth/email-verification/send/',
            {'email': self.email},
            format='json',
        )

        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(resend_post.call_count, 1)

    @patch('user.email_service.requests.post')
    def test_missing_resend_configuration_fails_without_saving_code(self, resend_post):
        with self.settings(RESEND_API_KEY=''):
            response = self.client.post(
                '/api/auth/email-verification/send/',
                {'email': self.email},
                format='json',
            )

        self.assertEqual(response.status_code, 503)
        self.assertFalse(EmailVerification.objects.filter(email=self.email).exists())
        resend_post.assert_not_called()

    @patch('user.email_service.requests.post')
    def test_resend_delivery_error_does_not_save_code(self, resend_post):
        resend_post.side_effect = requests.Timeout
        response = self.client.post(
            '/api/auth/email-verification/send/',
            {'email': self.email},
            format='json',
        )

        self.assertEqual(response.status_code, 503)
        self.assertFalse(EmailVerification.objects.filter(email=self.email).exists())

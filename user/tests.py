from django.contrib.auth import get_user_model
from django.forms.models import model_to_dict
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
import requests
from unittest.mock import Mock, patch

from .models import UserLoginSession, UserSettings


class UserProfileAndSettingsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(
            username='profile-user',
            email='profile@example.com',
            password='Strong-pass-123!',
            nickname='Before',
        )

    def test_profile_requires_authentication_and_returns_current_user(self):
        unauthorized = self.client.get('/api/me/profile/')
        self.assertEqual(unauthorized.status_code, 401)

        self.client.force_authenticate(self.user)
        response = self.client.get('/api/me/profile/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['username'], 'profile-user')
        self.assertEqual(response.data['email'], 'profile@example.com')
        self.assertEqual(response.data['nickname'], 'Before')

    def test_profile_update_changes_only_editable_profile_fields(self):
        self.client.force_authenticate(self.user)

        response = self.client.patch(
            '/api/me/profile/',
            {
                'nickname': 'After',
                'bio': 'A short profile',
                'username': 'attacker',
                'email': 'changed@example.com',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['username'], 'profile-user')
        self.assertEqual(response.data['email'], 'profile@example.com')
        self.assertEqual(response.data['nickname'], 'After')
        self.assertEqual(response.data['bio'], 'A short profile')
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, 'profile-user')
        self.assertEqual(self.user.email, 'profile@example.com')

    def test_settings_are_created_with_defaults_and_can_be_updated(self):
        self.client.force_authenticate(self.user)

        initial = self.client.get('/api/me/settings/')
        updated = self.client.patch(
            '/api/me/settings/',
            {'theme': 'dark', 'language': 'en'},
            format='json',
        )

        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.data['theme'], 'system')
        self.assertEqual(initial.data['language'], 'zh-hans')
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data['theme'], 'dark')
        self.assertEqual(updated.data['language'], 'en')
        self.assertEqual(UserSettings.objects.filter(user=self.user).count(), 1)

    def test_settings_reject_invalid_values_and_require_authentication(self):
        unauthorized = self.client.get('/api/me/settings/')
        self.assertEqual(unauthorized.status_code, 401)

        self.client.force_authenticate(self.user)
        response = self.client.patch(
            '/api/me/settings/',
            {'theme': 'neon'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        settings_obj = UserSettings.objects.get(user=self.user)
        self.assertEqual(settings_obj.theme, 'system')
        self.assertEqual(settings_obj.language, 'zh-hans')

    def test_admin_can_revoke_selected_users_sessions(self):
        other_user = get_user_model().objects.create_user(
            username='other-session-user',
            password='Strong-pass-456!',
        )
        login = self.client.post(
            '/api/auth/login/',
            {'username': 'profile-user', 'password': 'Strong-pass-123!'},
            format='json',
        )
        other_login = self.client.post(
            '/api/auth/login/',
            {'username': 'other-session-user', 'password': 'Strong-pass-456!'},
            format='json',
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(other_login.status_code, 200)
        self.assertEqual(UserLoginSession.objects.filter(user=self.user).count(), 1)

        user_client = APIClient()
        user_client.credentials(
            HTTP_AUTHORIZATION=f'Bearer {login.data["access"]}',
        )
        self.assertEqual(user_client.get('/api/me/profile/').status_code, 200)

        admin_user = get_user_model().objects.create_superuser(
            username='session-admin',
            email='admin@example.com',
            password='Strong-pass-789!',
        )
        admin_client = Client()
        admin_client.force_login(admin_user)
        response = admin_client.post(
            reverse('admin:user_user_changelist'),
            {
                'action': 'revoke_login_sessions',
                '_selected_action': [str(self.user.pk)],
            },
        )

        self.assertEqual(response.status_code, 302)
        user_client.logout()
        user_client.credentials(
            HTTP_AUTHORIZATION=f'Bearer {login.data["access"]}',
        )
        self.assertEqual(user_client.get('/api/me/profile/').status_code, 401)

        other_client = APIClient()
        other_client.credentials(
            HTTP_AUTHORIZATION=f'Bearer {other_login.data["access"]}',
        )
        self.assertEqual(other_client.get('/api/me/profile/').status_code, 200)
        self.assertEqual(
            UserLoginSession.objects.filter(
                user=self.user,
                revoked_at__isnull=True,
            ).count(),
            0,
        )
        self.assertEqual(
            UserLoginSession.objects.filter(
                user=other_user,
                revoked_at__isnull=True,
            ).count(),
            1,
        )

    def test_system_user_has_stable_api_token_and_cannot_login(self):
        self.user.is_system_user = True
        self.user.save()
        token = self.user.system_api_token

        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertEqual(self.user.system_api_token, token)
        self.assertNotIn(token, model_to_dict(self.user).values())

        login = self.client.post(
            '/api/auth/login/',
            {'username': self.user.username, 'password': 'Strong-pass-123!'},
            format='json',
        )
        self.assertEqual(login.status_code, 401)

        api_client = APIClient()
        api_client.credentials(HTTP_AUTHORIZATION=f'System {token}')
        response = api_client.get('/api/me/profile/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['username'], self.user.username)

    def test_system_token_is_rejected_if_invalid_or_user_is_unmarked(self):
        self.user.is_system_user = True
        self.user.save()
        token = self.user.system_api_token
        api_client = APIClient()
        api_client.credentials(HTTP_AUTHORIZATION=f'System {token}x')
        self.assertEqual(api_client.get('/api/me/profile/').status_code, 401)

        self.user.is_system_user = False
        self.user.save()
        api_client.credentials(HTTP_AUTHORIZATION=f'System {token}')
        self.assertEqual(api_client.get('/api/me/profile/').status_code, 401)

    def test_admin_shows_system_token_at_bottom_of_user_detail(self):
        self.user.is_system_user = True
        self.user.save()
        admin_user = get_user_model().objects.create_superuser(
            username='system-token-admin',
            email='system-admin@example.com',
            password='Strong-pass-789!',
        )
        admin_client = Client()
        admin_client.force_login(admin_user)

        response = admin_client.get(
            reverse('admin:user_user_change', args=[self.user.pk]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.user.system_api_token)
        self.assertContains(response, '系统 API')

    @override_settings(
        NOCODB_AUTHORIZATION='test-secret',
        NOCODB_USER_CREATE_URL='https://noco.example/api/users:create',
        NOCODB_REQUEST_TIMEOUT=1,
        NOCODB_CREATE_RETRIES=3,
        NOCODB_RETRY_DELAY=0,
    )
    @patch('user.provisioning.requests.post')
    def test_registration_provisions_external_user_with_mapped_fields(self, post):
        response = requests.Response()
        response.status_code = 201
        post.return_value = response

        result = self.client.post(
            '/api/auth/register/',
            {
                'username': 'new-local-user',
                'email': 'new@example.com',
                'password': 'Strong-pass-456!',
                'nickname': 'New Nickname',
            },
            format='json',
        )

        self.assertEqual(result.status_code, 201)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(
            post.call_args.args[0],
            'https://noco.example/api/users:create',
        )
        self.assertEqual(post.call_args.kwargs['headers'], {
            'Authorization': 'test-secret',
            'Content-Type': 'application/json',
        })
        self.assertEqual(post.call_args.kwargs['json'], {
            'email': 'new@example.com',
            'password': 'Strong-pass-456!',
            'confirmPassword': 'Strong-pass-456!',
            'nickname': 'New Nickname',
            'username': 'new-local-user',
            'authenticator': 'basic',
        })

    @override_settings(
        NOCODB_AUTHORIZATION='test-secret',
        NOCODB_CREATE_RETRIES=3,
        NOCODB_RETRY_DELAY=0,
    )
    @patch('user.provisioning.requests.post')
    def test_registration_retries_failed_external_sync_then_creates_local_user(self, post):
        failed_response = requests.Response()
        failed_response.status_code = 503
        post.return_value = failed_response

        result = self.client.post(
            '/api/auth/register/',
            {
                'username': 'local-only-user',
                'email': 'local@example.com',
                'password': 'Strong-pass-456!',
            },
            format='json',
        )

        self.assertEqual(result.status_code, 201)
        self.assertEqual(post.call_count, 3)
        local_user = get_user_model().objects.get(username='local-only-user')
        self.assertEqual(local_user.email, 'local@example.com')

    @override_settings(
        GITHUB_CLIENT_ID='client-id',
        GITHUB_CLIENT_SECRET='client-secret',
        NOCODB_AUTHORIZATION='test-secret',
        NOCODB_CREATE_RETRIES=3,
        NOCODB_RETRY_DELAY=0,
    )
    @patch('user.views.requests.get')
    @patch('user.views.requests.post')
    def test_github_first_login_also_provisions_external_user(self, post, get):
        exchange = Mock()
        exchange.json.return_value = {'access_token': 'github-access'}
        external_create = Mock()
        external_create.raise_for_status.return_value = None
        post.side_effect = [exchange, external_create]

        github_profile = Mock()
        github_profile.json.return_value = {
            'id': 987654,
            'login': 'new-github-user',
            'email': 'new-gh@example.com',
            'avatar_url': '',
            'name': 'GitHub Nickname',
        }
        get.return_value = github_profile

        result = self.client.post(
            '/api/auth/github/callback/',
            {'code': 'oauth-code'},
            format='json',
        )

        self.assertEqual(result.status_code, 200)
        self.assertEqual(post.call_count, 2)
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['username'], 'github_987654')
        self.assertEqual(payload['email'], 'new-gh@example.com')
        self.assertEqual(payload['nickname'], 'GitHub Nickname')
        self.assertEqual(payload['password'], payload['confirmPassword'])
        self.assertEqual(payload['authenticator'], 'basic')
        self.assertNotIn('password', result.data)

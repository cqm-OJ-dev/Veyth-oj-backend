from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import UserSettings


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

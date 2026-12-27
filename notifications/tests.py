from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Notification, NotificationRecipient


class NotificationApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username='admin',
            password='Admin-pass-123!',
            is_staff=True,
        )
        self.user = user_model.objects.create_user(
            username='alice',
            password='Alice-pass-123!',
        )
        self.other_user = user_model.objects.create_user(
            username='bob',
            password='Bob-pass-123!',
        )
        self.client = APIClient()

    def test_bearer_and_token_authorization_headers_are_accepted(self):
        token_response = self.client.post(
            '/api/auth/login/',
            {'username': 'alice', 'password': 'Alice-pass-123!'},
            format='json',
        )
        self.assertEqual(token_response.status_code, 200)
        access = token_response.data['access']

        bearer_response = self.client.get(
            '/notifications/',
            HTTP_AUTHORIZATION=f'Bearer {access}',
        )
        token_response = self.client.get(
            '/notifications/',
            HTTP_AUTHORIZATION=f'Token {access}',
        )

        self.assertEqual(bearer_response.status_code, 200)
        self.assertEqual(token_response.status_code, 200)

    def test_staff_can_send_one_notification_to_multiple_users(self):
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            '/notifications/admin/send/',
            {
                'title': '维护通知',
                'body': '今晚系统维护。',
                'link': 'https://example.com/status',
                'user_ids': [self.user.id, self.other_user.id, self.user.id],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['recipient_count'], 2)
        notification = Notification.objects.get(pk=response.data['id'])
        self.assertEqual(notification.sender, self.admin)
        self.assertEqual(
            set(notification.recipients.values_list('user_id', flat=True)),
            {self.user.id, self.other_user.id},
        )

    def test_staff_can_send_notification_by_usernames(self):
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            '/notifications/admin/send/',
            {
                'title': '用户名通知',
                'body': '按用户名发送。',
                'usernames': ['alice', 'bob', 'alice'],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['recipient_count'], 2)
        notification = Notification.objects.get(pk=response.data['id'])
        self.assertEqual(
            set(notification.recipients.values_list('user__username', flat=True)),
            {'alice', 'bob'},
        )

    def test_staff_can_combine_user_ids_and_usernames_without_duplicate_recipients(self):
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            '/notifications/admin/send/',
            {
                'title': '混合收件人通知',
                'body': 'ID 与用户名合并。',
                'user_ids': [self.user.id],
                'usernames': [' alice ', 'bob'],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['recipient_count'], 2)
        notification = Notification.objects.get(pk=response.data['id'])
        self.assertEqual(notification.recipients.count(), 2)

    def test_username_send_rejects_unknown_users_without_partial_delivery(self):
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            '/notifications/admin/send/',
            {
                'title': '用户名通知',
                'body': '按用户名发送。',
                'usernames': ['alice', 'unknown-user'],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['usernames'], ['unknown-user'])
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(NotificationRecipient.objects.exists())

    def test_non_staff_cannot_send_and_unknown_users_are_rejected_atomically(self):
        payload = {
            'title': 'Notice',
            'body': 'Text',
            'user_ids': [self.user.id, 999999],
        }
        self.client.force_authenticate(self.user)
        forbidden = self.client.post(
            '/notifications/admin/send/',
            payload,
            format='json',
        )
        self.assertEqual(forbidden.status_code, 403)

        self.client.force_authenticate(self.admin)
        invalid = self.client.post(
            '/notifications/admin/send/',
            payload,
            format='json',
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(Notification.objects.count(), 0)
        self.assertEqual(NotificationRecipient.objects.count(), 0)

    def test_inbox_is_private_and_user_can_mark_read_or_delete(self):
        notification = Notification.objects.create(
            title='Private',
            body='Hello',
            sender=self.admin,
        )
        own_recipient = NotificationRecipient.objects.create(
            notification=notification,
            user=self.user,
        )
        other_recipient = NotificationRecipient.objects.create(
            notification=notification,
            user=self.other_user,
        )
        self.client.force_authenticate(self.user)

        inbox = self.client.get('/notifications/')
        count = self.client.get('/notifications/unread-count/')
        forbidden_read = self.client.post(
            f'/notifications/{other_recipient.id}/read/',
        )
        marked = self.client.post(
            f'/notifications/{own_recipient.id}/read/',
        )
        deleted = self.client.delete(f'/notifications/{own_recipient.id}/')

        self.assertEqual(inbox.status_code, 200)
        self.assertEqual(inbox.data['count'], 1)
        self.assertEqual(inbox.data['results'][0]['title'], 'Private')
        self.assertEqual(count.data, {'unread_count': 1})
        self.assertEqual(forbidden_read.status_code, 404)
        self.assertEqual(marked.status_code, 200)
        self.assertTrue(marked.data['is_read'])
        self.assertEqual(deleted.status_code, 204)
        self.assertTrue(Notification.objects.filter(pk=notification.pk).exists())
        self.assertTrue(
            NotificationRecipient.objects.filter(pk=other_recipient.pk).exists()
        )

    def test_read_all_marks_only_current_users_notifications(self):
        notification = Notification.objects.create(title='A', body='B')
        own_recipient = NotificationRecipient.objects.create(
            notification=notification,
            user=self.user,
        )
        other_recipient = NotificationRecipient.objects.create(
            notification=notification,
            user=self.other_user,
        )
        self.client.force_authenticate(self.user)

        response = self.client.post('/notifications/read-all/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['marked_read'], 1)
        own_recipient.refresh_from_db()
        other_recipient.refresh_from_db()
        self.assertIsNotNone(own_recipient.read_at)
        self.assertIsNone(other_recipient.read_at)

    def test_staff_can_review_notification_delivery_and_read_status(self):
        notification = Notification.objects.create(
            title='Announcement',
            body='Hello users',
            sender=self.admin,
        )
        recipient = NotificationRecipient.objects.create(
            notification=notification,
            user=self.user,
        )
        self.client.force_authenticate(self.user)
        self.client.post(f'/notifications/{recipient.id}/read/')

        self.client.force_authenticate(self.admin)
        summaries = self.client.get('/notifications/admin/')
        recipients = self.client.get(
            f'/notifications/admin/{notification.id}/recipients/',
        )

        self.assertEqual(summaries.status_code, 200)
        self.assertEqual(summaries.data['count'], 1)
        self.assertEqual(summaries.data['results'][0]['recipient_count'], 1)
        self.assertEqual(summaries.data['results'][0]['unread_count'], 0)
        self.assertEqual(recipients.status_code, 200)
        self.assertEqual(recipients.data['results'][0]['user_id'], self.user.id)
        self.assertIsNotNone(recipients.data['results'][0]['read_at'])

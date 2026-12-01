from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Conversation, Message


class DirectMessageApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.alice = user_model.objects.create_user(
            username='alice',
            password='Alice-pass-123!',
            nickname='Alice',
        )
        self.bob = user_model.objects.create_user(
            username='bob',
            password='Bob-pass-123!',
            nickname='Bob',
        )
        self.mallory = user_model.objects.create_user(
            username='mallory',
            password='Mallory-pass-123!',
        )
        self.client = APIClient()

    def test_sending_messages_reuses_one_direct_conversation(self):
        self.client.force_authenticate(self.alice)
        first = self.client.post(
            '/messages/send/',
            {'recipient_username': 'bob', 'body': 'Hello Bob'},
            format='json',
        )
        second = self.client.post(
            '/messages/send/',
            {'recipient_id': self.bob.id, 'body': 'Are you there?'},
            format='json',
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 2)
        self.assertEqual(first.data['sender_username'], 'alice')
        self.assertEqual(first.data['conversation_id'], second.data['conversation_id'])

    def test_conversation_messages_and_unread_counts_are_private_and_readable(self):
        self.client.force_authenticate(self.alice)
        sent = self.client.post(
            '/messages/send/',
            {'recipient_id': self.bob.id, 'body': 'Private message'},
            format='json',
        )
        conversation = Conversation.objects.get()
        sender_unread = self.client.get('/messages/unread-count/')
        self.assertEqual(sender_unread.data, {'unread_count': 0})

        self.client.force_authenticate(self.mallory)
        hidden = self.client.get(
            f'/messages/conversations/{conversation.id}/',
        )
        denied_read = self.client.post(
            f'/messages/conversations/{conversation.id}/read/',
        )
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(denied_read.status_code, 404)

        self.client.force_authenticate(self.bob)
        inbox = self.client.get('/messages/')
        unread = self.client.get('/messages/unread-count/')
        message_list = self.client.get(
            f'/messages/conversations/{conversation.id}/',
        )
        self.assertEqual(inbox.status_code, 200)
        self.assertEqual(inbox.data['count'], 1)
        self.assertEqual(inbox.data['results'][0]['peer']['username'], 'alice')
        self.assertEqual(inbox.data['results'][0]['latest_message'], 'Private message')
        self.assertEqual(unread.data, {'unread_count': 1})
        self.assertEqual(message_list.data['count'], 1)
        self.assertEqual(message_list.data['results'][0]['id'], sent.data['id'])

        marked = self.client.post(
            f'/messages/conversations/{conversation.id}/read/',
        )
        self.assertEqual(marked.data, {'marked_read': 1})
        self.assertEqual(
            self.client.get('/messages/unread-count/').data,
            {'unread_count': 0},
        )

    def test_sending_requires_auth_valid_recipient_and_non_self_target(self):
        unauthorized = self.client.post(
            '/messages/send/',
            {'recipient_id': self.bob.id, 'body': 'Hi'},
            format='json',
        )
        self.assertEqual(unauthorized.status_code, 401)

        self.client.force_authenticate(self.alice)
        self_message = self.client.post(
            '/messages/send/',
            {'recipient_id': self.alice.id, 'body': 'Hi'},
            format='json',
        )
        missing_recipient = self.client.post(
            '/messages/send/',
            {'recipient_id': 999999, 'body': 'Hi'},
            format='json',
        )
        blank_body = self.client.post(
            '/messages/send/',
            {'recipient_id': self.bob.id, 'body': '   '},
            format='json',
        )
        missing_recipient_selector = self.client.post(
            '/messages/send/',
            {'body': 'Hi'},
            format='json',
        )
        conflicting_recipient_selectors = self.client.post(
            '/messages/send/',
            {
                'recipient_id': self.bob.id,
                'recipient_username': 'bob',
                'body': 'Hi',
            },
            format='json',
        )
        missing_username = self.client.post(
            '/messages/send/',
            {'recipient_username': 'unknown-user', 'body': 'Hi'},
            format='json',
        )

        self.assertEqual(self_message.status_code, 400)
        self.assertEqual(missing_recipient.status_code, 404)
        self.assertEqual(blank_body.status_code, 400)
        self.assertEqual(missing_recipient_selector.status_code, 400)
        self.assertEqual(conflicting_recipient_selectors.status_code, 400)
        self.assertEqual(missing_username.status_code, 404)
        self.assertEqual(Message.objects.count(), 0)

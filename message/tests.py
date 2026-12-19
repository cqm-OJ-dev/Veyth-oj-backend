import asyncio
import base64
import json
from io import BytesIO
import zipfile

from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient
from asgiref.sync import async_to_sync
from oj_server.asgi import application
from problems.models import ProblemTestCaseSet
from team.models import Team, TeamMembership

from .models import (
    Conversation,
    GroupMembership,
    GroupMessage,
    Message,
    MessageGroup,
)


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


class MessageGroupApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username='owner',
            password='Owner-pass-123!',
            nickname='Owner',
        )
        self.member = user_model.objects.create_user(
            username='member',
            password='Member-pass-123!',
            nickname='Member',
        )
        self.outside = user_model.objects.create_user(
            username='outside',
            password='Outside-pass-123!',
        )
        self.client = APIClient()

    def test_owner_creates_group_and_sends_messages(self):
        self.client.force_authenticate(self.owner)
        created = self.client.post(
            '/messages/groups/',
            {
                'name': 'OJ Club',
                'description': 'Discussion',
                'member_usernames': ['member'],
            },
            format='json',
        )
        self.assertEqual(created.status_code, 201)
        group_id = created.data['id']
        self.assertEqual(created.data['member_count'], 2)

        sent = self.client.post(
            f'/messages/groups/{group_id}/messages/',
            {'body': 'Hello members'},
            format='json',
        )
        self.assertEqual(sent.status_code, 201)
        self.assertEqual(sent.data['sender_username'], 'owner')

        self.client.force_authenticate(self.member)
        messages = self.client.get(
            f'/messages/groups/{group_id}/messages/',
        )
        unread = self.client.get('/messages/groups/unread-count/')
        self.assertEqual(messages.status_code, 200)
        self.assertEqual(messages.data['count'], 1)
        self.assertEqual(unread.data, {'unread_count': 1})

        marked = self.client.post(
            f'/messages/groups/{group_id}/read/',
        )
        self.assertEqual(marked.status_code, 200)
        self.assertEqual(
            self.client.get('/messages/groups/unread-count/').data,
            {'unread_count': 0},
        )

        owner_read = GroupMembership.objects.get(
            group_id=group_id,
            user=self.owner,
        )
        member_read = GroupMembership.objects.get(
            group_id=group_id,
            user=self.member,
        )
        self.assertEqual(owner_read.role, GroupMembership.ROLE_OWNER)
        self.assertIsNotNone(member_read.last_read_at)

    def test_owner_manages_members_and_outside_cannot_access(self):
        self.client.force_authenticate(self.owner)
        created = self.client.post(
            '/messages/groups/',
            {'name': 'Private OJ', 'member_ids': [self.member.id]},
            format='json',
        )
        group_id = created.data['id']

        added = self.client.post(
            f'/messages/groups/{group_id}/members/',
            {'username': 'outside'},
            format='json',
        )
        self.assertEqual(added.status_code, 201)

        removed = self.client.delete(
            f'/messages/groups/{group_id}/members/',
            {'username': 'outside'},
            format='json',
        )
        self.assertEqual(removed.status_code, 204)
        self.assertFalse(
            GroupMembership.objects.filter(
                group_id=group_id,
                user=self.outside,
            ).exists()
        )

        self.client.force_authenticate(self.member)
        forbidden_add = self.client.post(
            f'/messages/groups/{group_id}/members/',
            {'username': 'outside'},
            format='json',
        )
        self.assertEqual(forbidden_add.status_code, 403)

        left = self.client.post(
            f'/messages/groups/{group_id}/leave/',
        )
        self.assertEqual(left.status_code, 200)
        self.assertFalse(
            GroupMembership.objects.filter(
                group_id=group_id,
                user=self.member,
            ).exists()
        )

        self.client.force_authenticate(self.outside)
        denied = self.client.get(
            f'/messages/groups/{group_id}/messages/',
        )
        self.assertEqual(denied.status_code, 404)

    def test_owner_cannot_leave_but_can_dissolve_group(self):
        self.client.force_authenticate(self.owner)
        created = self.client.post(
            '/messages/groups/',
            {'name': 'Temporary Group'},
            format='json',
        )
        group_id = created.data['id']

        left = self.client.post(
            f'/messages/groups/{group_id}/leave/',
        )
        self.assertEqual(left.status_code, 400)

        deleted = self.client.delete(
            f'/messages/groups/{group_id}/',
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(MessageGroup.objects.filter(id=group_id).exists())
        self.assertFalse(GroupMessage.objects.filter(group_id=group_id).exists())


class APIWebSocketTests(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='ws-user',
            password='Websocket-pass-123!',
            email='ws-user@example.com',
        )

    def _request(self, request_data):
        async def make_request():
            incoming = asyncio.Queue()
            await incoming.put({'type': 'websocket.connect'})
            await incoming.put({
                'type': 'websocket.receive',
                'text': json.dumps(request_data),
            })
            await incoming.put({'type': 'websocket.disconnect', 'code': 1000})
            outgoing = []

            async def receive():
                return await incoming.get()

            async def send(message):
                outgoing.append(message)

            await application(
                {
                    'type': 'websocket',
                    'asgi': {'version': '3.0', 'spec_version': '2.3'},
                    'http_version': '1.1',
                    'scheme': 'ws',
                    'path': '/ws/api/',
                    'raw_path': b'/ws/api/',
                    'query_string': b'',
                    'headers': [
                        (b'host', b'testserver'),
                        (b'origin', b'http://localhost:3000'),
                    ],
                    'client': ('127.0.0.1', 12345),
                    'server': ('testserver', 80),
                    'subprotocols': [],
                },
                receive,
                send,
            )
            response = next(
                event for event in outgoing
                if event['type'] == 'websocket.send'
            )
            return json.loads(response['text'])

        return async_to_sync(make_request)()

    def test_websocket_routes_http_get_and_preserves_http_response(self):
        response = self._request({
            'id': 'public-contests',
            'method': 'GET',
            'path': '/contest/',
        })

        self.assertEqual(response['id'], 'public-contests')
        self.assertEqual(response['status'], 200)
        self.assertEqual(response['body']['count'], 0)

    def test_websocket_routes_json_post_and_authenticated_api_calls(self):
        login = self._request({
            'id': 'login',
            'method': 'POST',
            'path': '/api/auth/login/',
            'body': {
                'username': 'ws-user',
                'password': 'Websocket-pass-123!',
            },
        })

        self.assertEqual(login['status'], 200)
        access_token = login['body']['access']
        unauthorized = self._request({
            'id': 'unread-without-token',
            'method': 'GET',
            'path': '/messages/unread-count/',
        })
        self.assertEqual(unauthorized['status'], 401)

        profile = self._request({
            'id': 'profile',
            'method': 'GET',
            'path': '/api/me/profile/',
            'headers': [['Authorization', f'Bearer {access_token}']],
        })

        self.assertEqual(profile['id'], 'profile')
        self.assertEqual(profile['status'], 200)
        self.assertEqual(profile['body']['username'], self.user.username)
        self.assertTrue(all(
            isinstance(header, list) and len(header) == 2
            for header in profile['headers']
        ))

        unread = self._request({
            'id': 'unread-with-token',
            'method': 'GET',
            'path': '/messages/unread-count/',
            'headers': [['Authorization', f'Bearer {access_token}']],
        })
        self.assertEqual(unread['status'], 200)
        self.assertEqual(unread['body'], {'unread_count': 0})

    def test_websocket_supports_multipart_upload_requests(self):
        team = Team.objects.create(
            name='WebSocket upload team',
            owner=self.user,
        )
        TeamMembership.objects.create(
            team=team,
            user=self.user,
            role=TeamMembership.OWNER,
        )
        login = self._request({
            'id': 'upload-login',
            'method': 'POST',
            'path': '/api/auth/login/',
            'body': {
                'username': 'ws-user',
                'password': 'Websocket-pass-123!',
            },
        })
        archive_buffer = BytesIO()
        with zipfile.ZipFile(archive_buffer, 'w') as archive:
            archive.writestr('1.in', '2 3')
            archive.writestr('1.out', '5')

        response = self._request({
            'id': 'team-upload',
            'method': 'POST',
            'path': f'/teams/{team.pk}/problems/add/',
            'headers': {
                'Authorization': f"Bearer {login['body']['access']}",
            },
            'body_format': 'multipart',
            'body': {
                'title': 'Uploaded problem',
                'description': 'Multipart body transport',
                'test_case_file': {
                    'filename': 'cases.zip',
                    'content_type': 'application/zip',
                    'base64': base64.b64encode(
                        archive_buffer.getvalue(),
                    ).decode('ascii'),
                },
            },
        })

        self.assertEqual(response['id'], 'team-upload')
        self.assertEqual(response['status'], 201, response)
        self.assertEqual(ProblemTestCaseSet.objects.count(), 1)

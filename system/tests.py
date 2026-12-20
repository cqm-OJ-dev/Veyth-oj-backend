from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import DesktopFile


class DesktopFileApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.alice = user_model.objects.create_user(
            username='desktop-alice',
            password='Alice-pass-123!',
        )
        self.bob = user_model.objects.create_user(
            username='desktop-bob',
            password='Bob-pass-123!',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.alice)
        self.base_url = '/api/system/desktop/files'

    def _create(self, name, kind='file', parent=None, content=''):
        return self.client.post(
            self.base_url,
            {
                'name': name,
                'kind': kind,
                'parent': parent,
                'content': content,
            },
            format='json',
        )

    def test_create_and_list_children_under_parent_folder(self):
        folder_response = self._create('Documents', kind='folder')
        self.assertEqual(folder_response.status_code, 200)
        folder = folder_response.data['file']
        self.assertIsNone(folder['parent'])

        child_response = self._create(
            'notes.txt',
            parent=folder['id'],
            content='Saved text',
        )
        self.assertEqual(child_response.status_code, 200)
        child = child_response.data['file']
        self.assertEqual(child['parent'], folder['id'])
        self.assertEqual(child['content'], 'Saved text')

        root_listing = self.client.get(self.base_url)
        child_listing = self.client.get(
            self.base_url,
            {'parent': folder['id']},
        )

        self.assertEqual(root_listing.status_code, 200)
        self.assertEqual([item['id'] for item in root_listing.data['files']], [
            folder['id'],
        ])
        self.assertEqual(child_listing.status_code, 200)
        self.assertEqual([item['id'] for item in child_listing.data['files']], [
            child['id'],
        ])
        self.assertEqual(
            child_listing.data['files'][0]['content'],
            'Saved text',
        )

    def test_patch_moves_file_between_parent_folders_and_back_to_root(self):
        first_folder = self._create('First', kind='folder').data['file']
        second_folder = self._create('Second', kind='folder').data['file']
        file_obj = self._create(
            'report.txt',
            parent=first_folder['id'],
            content='report',
        ).data['file']

        moved = self.client.patch(
            f'{self.base_url}/{file_obj["id"]}',
            {'parent': second_folder['id']},
            format='json',
        )
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(moved.data['file']['parent'], second_folder['id'])
        self.assertEqual(
            self.client.get(self.base_url, {'parent': first_folder['id']})
            .data['files'],
            [],
        )
        self.assertEqual(
            self.client.get(self.base_url, {'parent': second_folder['id']})
            .data['files'][0]['id'],
            file_obj['id'],
        )

        moved_to_root = self.client.patch(
            f'{self.base_url}/{file_obj["id"]}',
            {'parent': None},
            format='json',
        )
        self.assertEqual(moved_to_root.status_code, 200)
        self.assertIsNone(moved_to_root.data['file']['parent'])
        root_ids = {
            item['id']
            for item in self.client.get(self.base_url).data['files']
        }
        self.assertIn(file_obj['id'], root_ids)

    def test_file_content_and_name_patch_are_persisted(self):
        file_obj = self._create('draft.txt', content='draft').data['file']

        response = self.client.patch(
            f'{self.base_url}/{file_obj["id"]}',
            {'name': 'final.txt', 'content': 'persisted'},
            format='json',
        )
        fetched = self.client.get(f'{self.base_url}/{file_obj["id"]}')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['file']['name'], 'final.txt')
        self.assertEqual(fetched.data['file']['content'], 'persisted')
        self.assertEqual(fetched.data['file']['parent'], None)

    def test_user_cannot_list_or_move_files_into_another_users_folder(self):
        foreign_folder = DesktopFile.objects.create(
            user=self.bob,
            name='Bob private folder',
            kind='folder',
        )
        own_file = self._create('alice.txt').data['file']

        foreign_listing = self.client.get(
            self.base_url,
            {'parent': foreign_folder.pk},
        )
        invalid_move = self.client.patch(
            f'{self.base_url}/{own_file["id"]}',
            {'parent': foreign_folder.pk},
            format='json',
        )
        foreign_detail = self.client.get(
            f'{self.base_url}/{foreign_folder.pk}',
        )

        self.assertEqual(foreign_listing.status_code, 404)
        self.assertEqual(invalid_move.status_code, 404)
        self.assertEqual(foreign_detail.status_code, 404)
        self.assertIsNone(
            DesktopFile.objects.get(pk=own_file['id']).parent_id
        )

    def test_folder_cannot_be_moved_into_itself_or_its_descendant(self):
        parent = self._create('Parent', kind='folder').data['file']
        child = self._create(
            'Child',
            kind='folder',
            parent=parent['id'],
        ).data['file']

        move_into_self = self.client.patch(
            f'{self.base_url}/{parent["id"]}',
            {'parent': parent['id']},
            format='json',
        )
        move_into_descendant = self.client.patch(
            f'{self.base_url}/{parent["id"]}',
            {'parent': child['id']},
            format='json',
        )

        self.assertEqual(move_into_self.status_code, 400)
        self.assertEqual(move_into_descendant.status_code, 400)
        parent_record = DesktopFile.objects.get(pk=parent['id'])
        self.assertIsNone(parent_record.parent_id)

    def test_deleting_folder_cascades_through_its_children(self):
        folder = self._create('To delete', kind='folder').data['file']
        child = self._create('child.txt', parent=folder['id']).data['file']

        response = self.client.delete(f'{self.base_url}/{folder["id"]}')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(DesktopFile.objects.filter(
            pk__in=[folder['id'], child['id']],
        ).exists())

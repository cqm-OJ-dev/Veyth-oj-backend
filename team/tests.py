from datetime import timedelta
from io import BytesIO
import tempfile
import zipfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from contest.models import Contest
from message.models import GroupMembership, MessageGroup
from problems.models import Problem, ProblemTestCaseSet
from problems.testcase_files import read_test_case_archive
from .models import Team, TeamMembership


def make_test_case_archive(entries):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for path, content in entries:
            archive.writestr(path, content)
    return SimpleUploadedFile(
        'testcases.zip',
        buffer.getvalue(),
        content_type='application/zip',
    )


class TeamApiTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        User = get_user_model()
        self.owner = User.objects.create_user(
            username='team-owner',
            password='Owner-pass-123!',
            nickname='Owner',
        )
        self.member = User.objects.create_user(
            username='team-member',
            password='Member-pass-123!',
            nickname='Member',
        )
        self.outsider = User.objects.create_user(
            username='team-outsider',
            password='Outsider-pass-123!',
        )
        self.client = APIClient()

    def test_owner_creates_team_and_private_fields_are_editable(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            '/teams/',
            {
                'name': 'Algorithms',
                'description': 'Competitive programming',
                'is_public': False,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['owner'], self.owner.id)
        self.assertEqual(response.data['member_count'], 1)
        self.assertTrue(response.data['is_member'])
        self.assertEqual(
            TeamMembership.objects.get(team_id=response.data['id']).role,
            TeamMembership.OWNER,
        )
        team = Team.objects.get(pk=response.data['id'])
        self.assertEqual(team.message_group.name, 'Algorithms')
        self.assertTrue(
            team.message_group.memberships.filter(user=self.owner).exists()
        )

        listed = self.client.get('/teams/')
        self.assertEqual(listed.data['count'], 1)
        updated = self.client.patch(
            f'/teams/{response.data["id"]}/',
            {'name': 'Algorithms Club'},
            format='json',
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data['name'], 'Algorithms Club')
        team.refresh_from_db()
        team.message_group.refresh_from_db()
        self.assertEqual(team.message_group.name, 'Algorithms Club')

    def test_public_join_leave_and_membership_privacy(self):
        team = Team.objects.create(
            name='Public team',
            owner=self.owner,
        )
        TeamMembership.objects.create(
            team=team,
            user=self.owner,
            role=TeamMembership.OWNER,
        )
        self._attach_message_group(team)
        self.client.force_authenticate(self.member)

        listed = self.client.get('/teams/')
        self.assertEqual(listed.data['count'], 1)
        joined = self.client.post(f'/teams/{team.id}/join/')
        self.assertEqual(joined.status_code, 201)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=team.message_group,
                user=self.member,
            ).exists()
        )
        self.assertEqual(
            self.client.get(f'/teams/{team.id}/members/').data['count'],
            2,
        )
        left = self.client.post(f'/teams/{team.id}/leave/')
        self.assertEqual(left.status_code, 200)
        self.assertFalse(
            TeamMembership.objects.filter(team=team, user=self.member).exists()
        )
        self.assertFalse(
            GroupMembership.objects.filter(
                group=team.message_group,
                user=self.member,
            ).exists()
        )

    def test_private_team_is_hidden_from_nonmembers(self):
        team = Team.objects.create(
            name='Private team',
            owner=self.owner,
            is_public=False,
        )
        TeamMembership.objects.create(
            team=team,
            user=self.owner,
            role=TeamMembership.OWNER,
        )
        self.client.force_authenticate(self.outsider)

        self.assertEqual(self.client.get('/teams/').data['count'], 0)
        self.assertEqual(self.client.get(f'/teams/{team.id}/').status_code, 404)
        self.assertEqual(
            self.client.get(f'/teams/{team.id}/members/').status_code,
            404,
        )
        self.assertEqual(self.client.post(f'/teams/{team.id}/join/').status_code, 404)

    def test_owner_manages_members_and_only_owner_can_delete(self):
        team = Team.objects.create(name='Managed team', owner=self.owner)
        TeamMembership.objects.create(
            team=team,
            user=self.owner,
            role=TeamMembership.OWNER,
        )
        self.client.force_authenticate(self.owner)
        added = self.client.post(
            f'/teams/{team.id}/members/add/',
            {'username': self.member.username},
            format='json',
        )
        self.assertEqual(added.status_code, 201)
        self.assertEqual(added.data['role'], TeamMembership.MEMBER)

        self.client.force_authenticate(self.member)
        forbidden = self.client.post(
            f'/teams/{team.id}/members/add/',
            {'username': self.outsider.username},
            format='json',
        )
        forbidden_delete = self.client.delete(f'/teams/{team.id}/')
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden_delete.status_code, 403)

        self.client.force_authenticate(self.owner)
        removed = self.client.delete(
            f'/teams/{team.id}/members/{self.member.id}/',
        )
        self.assertEqual(removed.status_code, 204)
        deleted = self.client.delete(f'/teams/{team.id}/')
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(Team.objects.filter(pk=team.pk).exists())

    def test_team_creation_requires_auth_and_rejects_duplicate_names(self):
        self.assertEqual(
            self.client.post('/teams/', {'name': 'No auth'}).status_code,
            401,
        )
        self.client.force_authenticate(self.owner)
        first = self.client.post(
            '/teams/',
            {'name': 'Unique Team'},
            format='json',
        )
        duplicate = self.client.post(
            '/teams/',
            {'name': 'unique team'},
            format='json',
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 400)

    def test_problem_list_can_be_updated_and_team_contests_list(self):
        team = Team.objects.create(name='Feature team', owner=self.owner)
        TeamMembership.objects.create(
            team=team,
            user=self.owner,
            role=TeamMembership.OWNER,
        )
        self.client.force_authenticate(self.owner)

        problem_list = self.client.post(
            f'/teams/{team.id}/problem-lists/',
            {'title': 'Week one', 'description': 'Basics'},
            format='json',
        )
        self.assertEqual(problem_list.status_code, 201)
        updated = self.client.patch(
            f'/teams/{team.id}/problem-lists/{problem_list.data["id"]}/',
            {'title': 'Week one revised'},
            format='json',
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data['title'], 'Week one revised')

        contest = Contest.objects.create(
            title='Team round',
            team=team,
            contest_format=Contest.FORMAT_IOI,
            access_type=Contest.ACCESS_TEAM_INVITE,
            start_time=timezone.now() + timedelta(days=1),
            end_time=timezone.now() + timedelta(days=1, hours=2),
        )
        contests = self.client.get(f'/teams/{team.id}/contests/')
        self.assertEqual(contests.status_code, 200)
        self.assertEqual(contests.data[0]['id'], contest.id)
        self.assertEqual(contests.data[0]['problem_count'], 0)

    def test_team_contest_rejects_removed_format(self):
        team = Team.objects.create(name='No Ledou team', owner=self.owner)
        TeamMembership.objects.create(
            team=team,
            user=self.owner,
            role=TeamMembership.OWNER,
        )
        self.client.force_authenticate(self.owner)
        start_time = timezone.now() + timedelta(days=1)

        response = self.client.post(
            f'/teams/{team.id}/contests/',
            {
                'title': 'Unsupported team contest',
                'start_time': start_time.isoformat(),
                'end_time': (start_time + timedelta(hours=2)).isoformat(),
                'contest_format': 'LEDOU',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Contest.objects.filter(title='Unsupported team contest').exists()
        )

    def test_bulk_team_membership_changes_sync_message_group(self):
        team = Team.objects.create(name='Bulk membership team', owner=self.owner)
        group = MessageGroup.objects.create(name=team.name, owner=self.owner)
        team.message_group = group
        team.save(update_fields=['message_group'])

        TeamMembership.objects.bulk_create([
            TeamMembership(team=team, user=self.member),
            TeamMembership(team=team, user=self.outsider),
        ])

        self.assertEqual(
            set(GroupMembership.objects.filter(group=group).values_list(
                'user_id',
                flat=True,
            )),
            {self.member.id, self.outsider.id},
        )

        TeamMembership.objects.filter(team=team).delete()

        self.assertFalse(GroupMembership.objects.filter(group=group).exists())

    def test_team_problem_uploads_test_case_zip(self):
        team = Team.objects.create(name='Problem upload team', owner=self.owner)
        TeamMembership.objects.create(
            team=team,
            user=self.owner,
            role=TeamMembership.OWNER,
        )
        self.client.force_authenticate(self.owner)
        archive = make_test_case_archive([
            ('1.in', '2 3'),
            ('1.out', '5'),
            ('2.in', '4 5'),
            ('2.out', '9'),
            ('manifest.json', '[{"score":5},{"score":10}]'),
        ])

        response = self.client.post(
            f'/teams/{team.id}/problems/add/',
            {
                'title': 'Team sum',
                'description': 'Add two integers.',
                'test_case_file': archive,
            },
            format='multipart',
        )

        self.assertEqual(response.status_code, 201, response.data)
        problem = Problem.objects.get(pk=response.data['problem_id'])
        test_case_set = ProblemTestCaseSet.objects.get(problem=problem)
        with test_case_set.test_case_file.open('rb') as uploaded_archive:
            cases = read_test_case_archive(uploaded_archive)
        self.assertEqual(len(cases), 2)
        self.assertEqual(cases[0]['input_data'], '2 3')
        self.assertEqual(cases[1]['score'], 10)

    def test_team_problem_rejects_invalid_test_case_zip(self):
        team = Team.objects.create(name='Invalid zip team', owner=self.owner)
        TeamMembership.objects.create(
            team=team,
            user=self.owner,
            role=TeamMembership.OWNER,
        )
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            f'/teams/{team.id}/problems/add/',
            {
                'title': 'Invalid problem',
                'description': 'Invalid archive.',
                'test_case_file': SimpleUploadedFile(
                    'broken.zip',
                    b'not a zip file',
                    content_type='application/zip',
                ),
            },
            format='multipart',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Problem.objects.count(), 0)

    def _attach_message_group(self, team):
        group = MessageGroup.objects.create(name=team.name, owner=self.owner)
        team.message_group = group
        team.save(update_fields=['message_group'])
        GroupMembership.objects.create(
            group=group,
            user=self.owner,
            role=GroupMembership.ROLE_OWNER,
        )

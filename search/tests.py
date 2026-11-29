from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from contest.models import Contest
from judge.models import Submission
from problems.models import Problem


class SearchApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(
            username='searcher',
            password='Strong-pass-123!',
        )
        self.problem = Problem.objects.create(
            title='Number addition',
            description='Find the needle in this problem.',
        )
        now = timezone.now()
        self.public_contest = Contest.objects.create(
            title='Needle contest',
            description='Public event',
            start_time=now,
            end_time=now + timedelta(hours=1),
            is_public=True,
        )
        self.private_contest = Contest.objects.create(
            title='Private needle contest',
            description='Hidden event',
            start_time=now,
            end_time=now + timedelta(hours=1),
            is_public=False,
        )
        self.submission = Submission.objects.create(
            user=self.user,
            problem=self.problem,
            language='python',
            code='# needle in source',
            status='Accepted',
            score=100,
        )

    def test_search_returns_matching_public_contests_problems_and_submissions(self):
        response = self.client.get('/search', {'m': 'needle'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['query'], 'needle')
        self.assertEqual(
            [item['id'] for item in response.data['contests']],
            [self.public_contest.id],
        )
        self.assertEqual(
            [item['id'] for item in response.data['problems']],
            [self.problem.id],
        )
        self.assertEqual(
            [item['id'] for item in response.data['submissions']],
            [self.submission.id],
        )
        self.assertNotIn('code', response.data['submissions'][0])

    def test_search_accepts_trailing_slash_and_requires_nonempty_term(self):
        empty_response = self.client.get('/search', {'m': '  '})
        slash_response = self.client.get('/search/', {'m': 'Number'})

        self.assertEqual(empty_response.status_code, 400)
        self.assertEqual(slash_response.status_code, 200)
        self.assertEqual(slash_response.data['problems'][0]['id'], self.problem.id)

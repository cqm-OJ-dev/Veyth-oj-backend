from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from judge.models import Submission
from problems.models import Problem

from .models import Contest, ContestProblem, ContestRegistration, ContestSubmission


class ContestApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(
            username='contestant',
            password='Strong-pass-123!',
        )
        self.problem = Problem.objects.create(
            title='Contest sum',
            description='Add numbers',
            time_limit_ms=1000,
            memory_limit_mb=256,
        )
        now = timezone.now()
        self.contest = Contest.objects.create(
            title='Weekly contest',
            description='Test contest',
            start_time=now - timedelta(minutes=30),
            end_time=now + timedelta(hours=2),
            is_public=True,
            require_registration=True,
        )
        self.contest_problem = ContestProblem.objects.create(
            contest=self.contest,
            problem=self.problem,
            label='A',
            order=1,
        )

    def test_staff_can_set_format_when_creating_regular_contest(self):
        staff_user = get_user_model().objects.create_user(
            username='contest-admin',
            password='Strong-pass-789!',
            is_staff=True,
        )
        self.client.force_authenticate(staff_user)
        start_time = timezone.now() + timedelta(days=1)
        payload = {
            'title': 'OI Challenge',
            'description': 'Regular public contest',
            'start_time': start_time.isoformat(),
            'end_time': (start_time + timedelta(hours=2)).isoformat(),
            'contest_format': Contest.FORMAT_OI,
        }

        response = self.client.post('/contest/', payload, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        contest = Contest.objects.get(pk=response.data['id'])
        self.assertEqual(contest.contest_format, Contest.FORMAT_OI)
        self.assertEqual(response.data['contest_format'], Contest.FORMAT_OI)

    def test_regular_contest_format_can_be_updated(self):
        staff_user = get_user_model().objects.create_user(
            username='contest-admin-update',
            password='Strong-pass-789!',
            is_staff=True,
        )
        self.client.force_authenticate(staff_user)

        response = self.client.patch(
            f'/contest/{self.contest.id}/',
            {'contest_format': Contest.FORMAT_IOI},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.contest.refresh_from_db()
        self.assertEqual(self.contest.contest_format, Contest.FORMAT_IOI)

    def test_removed_contest_format_is_rejected(self):
        staff_user = get_user_model().objects.create_user(
            username='contest-admin-invalid-format',
            password='Strong-pass-789!',
            is_staff=True,
        )
        self.client.force_authenticate(staff_user)
        start_time = timezone.now() + timedelta(days=1)

        response = self.client.post(
            '/contest/',
            {
                'title': 'Unsupported format',
                'start_time': start_time.isoformat(),
                'end_time': (start_time + timedelta(hours=2)).isoformat(),
                'contest_format': 'LEDOU',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Contest.objects.filter(title='Unsupported format').exists())

    def test_registration_and_cancel(self):
        self.client.force_authenticate(self.user)

        registered = self.client.post(
            f'/contest/{self.contest.id}/register/',
        )
        cancelled = self.client.delete(
            f'/contest/{self.contest.id}/register/',
        )

        self.assertEqual(registered.status_code, 201)
        self.assertTrue(registered.data['registered'])
        self.assertEqual(cancelled.status_code, 200)
        self.assertFalse(cancelled.data['registered'])
        self.assertFalse(
            ContestRegistration.objects.filter(
                contest=self.contest,
                user=self.user,
            ).exists()
        )

    def test_current_user_can_list_only_their_contest_registrations(self):
        other_user = get_user_model().objects.create_user(
            username='another-contestant',
            password='Strong-pass-456!',
        )
        ContestRegistration.objects.create(
            contest=self.contest,
            user=self.user,
        )
        other_contest = Contest.objects.create(
            title='Other contest',
            description='Another event',
            start_time=self.contest.start_time,
            end_time=self.contest.end_time,
            is_public=False,
        )
        ContestRegistration.objects.create(
            contest=other_contest,
            user=other_user,
        )

        unauthenticated = self.client.get('/contest/my-registrations/')
        self.assertEqual(unauthenticated.status_code, 401)

        self.client.force_authenticate(self.user)
        response = self.client.get('/contest/my-registrations/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        registration = response.data['results'][0]
        self.assertEqual(registration['contest_id'], self.contest.id)
        self.assertEqual(registration['contest_title'], self.contest.title)
        self.assertEqual(registration['contest_status'], 'Running')
        self.assertNotEqual(registration['contest_id'], other_contest.id)

    @patch('contest.views.evaluate_submission')
    def test_contest_submit_requires_registration_and_creates_link(self, evaluate):
        def finish(submission):
            submission.status = 'Accepted'
            submission.passed_cases = 1
            submission.total_cases = 1
            submission.save(update_fields=[
                'status',
                'passed_cases',
                'total_cases',
            ])
            return submission

        evaluate.side_effect = finish
        self.client.force_authenticate(self.user)
        payload = {
            'problem_id': self.problem.id,
            'language': 'python',
            'code': 'print(5)',
        }

        rejected = self.client.post(
            f'/contest/{self.contest.id}/submit/',
            payload,
            format='json',
        )
        ContestRegistration.objects.create(
            contest=self.contest,
            user=self.user,
        )
        accepted = self.client.post(
            f'/contest/{self.contest.id}/submit/',
            payload,
            format='json',
        )

        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(accepted.status_code, 201)
        contest_submission = ContestSubmission.objects.get(
            submission_id=accepted.data['id'],
        )
        self.assertEqual(contest_submission.contest, self.contest)
        self.assertEqual(contest_submission.contest_problem, self.contest_problem)
        evaluate.assert_called_once()

    def test_standing_calculates_solved_count_and_acm_penalty(self):
        wrong = Submission.objects.create(
            user=self.user,
            problem=self.problem,
            language='python',
            code='wrong',
            status='Wrong Answer',
            total_cases=1,
        )
        accepted = Submission.objects.create(
            user=self.user,
            problem=self.problem,
            language='python',
            code='accepted',
            status='Accepted',
            total_cases=1,
        )
        ContestSubmission.objects.create(
            contest=self.contest,
            contest_problem=self.contest_problem,
            submission=wrong,
        )
        ContestSubmission.objects.create(
            contest=self.contest,
            contest_problem=self.contest_problem,
            submission=accepted,
        )

        accepted.created_at = timezone.now()
        accepted.save(update_fields=['created_at'])
        response = self.client.get(
            f'/contest/{self.contest.id}/standing/',
        )

        self.assertEqual(response.status_code, 200)
        row = response.data['standing'][0]
        self.assertEqual(row['solved'], 1)
        self.assertGreaterEqual(row['penalty'], 20)
        self.assertIn('first_bloods', response.data)

    def test_oi_hides_scores_and_submissions_until_contest_ends(self):
        self.contest.contest_format = Contest.FORMAT_OI
        self.contest.save(update_fields=['contest_format'])
        submission = Submission.objects.create(
            user=self.user,
            problem=self.problem,
            language='python',
            code='accepted',
            status='Accepted',
            score=100,
            total_cases=1,
        )
        ContestSubmission.objects.create(
            contest=self.contest,
            contest_problem=self.contest_problem,
            submission=submission,
        )
        latest_submission = Submission.objects.create(
            user=self.user,
            problem=self.problem,
            language='python',
            code='latest',
            status='Wrong Answer',
            score=40,
            total_cases=1,
        )
        ContestSubmission.objects.create(
            contest=self.contest,
            contest_problem=self.contest_problem,
            submission=latest_submission,
        )

        hidden = self.client.get(f'/contest/{self.contest.id}/standing/')
        hidden_submissions = self.client.get(
            f'/contest/{self.contest.id}/submissions/',
        )
        hidden_detail = self.client.get(
            f'/contest/{self.contest.id}/submissions/{submission.id}/',
        )

        self.assertEqual(hidden.status_code, 200)
        self.assertFalse(hidden.data['scoreboard_visible'])
        self.assertEqual(hidden.data['standing'], [])
        self.assertEqual(hidden_submissions.data['count'], 0)
        self.assertEqual(hidden_detail.status_code, 404)
        public_submissions = self.client.get('/submissions/')
        self.assertNotIn(submission.id, [
            item['id'] for item in public_submissions.data['results']
        ])
        self.assertEqual(
            self.client.get(f'/submissions/{submission.id}/').status_code,
            404,
        )
        self.client.force_authenticate(self.user)
        self.assertIn(
            submission.id,
            [item['id'] for item in self.client.get('/submissions/').data['results']],
        )

        self.contest.end_time = timezone.now() - timedelta(seconds=1)
        self.contest.save(update_fields=['end_time'])
        published = self.client.get(f'/contest/{self.contest.id}/standing/')

        self.assertTrue(published.data['scoreboard_visible'])
        self.assertEqual(published.data['standing'][0]['score'], 40)

    def test_ioi_keeps_highest_score_for_each_problem(self):
        self.contest.contest_format = Contest.FORMAT_IOI
        self.contest.save(update_fields=['contest_format'])
        for code, score in (('high', 80), ('low', 30)):
            submission = Submission.objects.create(
                user=self.user,
                problem=self.problem,
                language='python',
                code=code,
                status='Wrong Answer',
                score=score,
                total_cases=1,
            )
            ContestSubmission.objects.create(
                contest=self.contest,
                contest_problem=self.contest_problem,
                submission=submission,
            )

        response = self.client.get(f'/contest/{self.contest.id}/standing/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['standing'][0]['score'], 80)

    def test_icpc_reports_first_accepted_submission_per_problem(self):
        another_user = get_user_model().objects.create_user(
            username='first-blood-contestant',
            password='Strong-pass-456!',
        )
        first = Submission.objects.create(
            user=another_user,
            problem=self.problem,
            language='python',
            code='first',
            status='Accepted',
            total_cases=1,
        )
        later = Submission.objects.create(
            user=self.user,
            problem=self.problem,
            language='python',
            code='later',
            status='Accepted',
            total_cases=1,
        )
        first.created_at = self.contest.start_time + timedelta(minutes=10)
        first.save(update_fields=['created_at'])
        later.created_at = self.contest.start_time + timedelta(minutes=15)
        later.save(update_fields=['created_at'])
        ContestSubmission.objects.create(
            contest=self.contest,
            contest_problem=self.contest_problem,
            submission=first,
        )
        ContestSubmission.objects.create(
            contest=self.contest,
            contest_problem=self.contest_problem,
            submission=later,
        )

        response = self.client.get(f'/contest/{self.contest.id}/standing/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['first_bloods'][0]['label'], 'A')
        self.assertEqual(
            response.data['first_bloods'][0]['submission_id'],
            first.id,
        )
        first_row = next(
            row for row in response.data['standing']
            if row['user_id'] == another_user.id
        )
        later_row = next(
            row for row in response.data['standing']
            if row['user_id'] == self.user.id
        )
        self.assertTrue(first_row['problems'][self.contest_problem.id]['first_blood'])
        self.assertFalse(later_row['problems'][self.contest_problem.id]['first_blood'])

from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient
import requests

from problems.models import Problem, TestCase as ProblemTestCase
from .models import Submission
from .sandbox import judge_single_case


@override_settings(JUDGE_ALLOWED_LANGUAGES=['python'])
class SubmissionJudgingTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.problem = Problem.objects.create(
            title='Sum',
            description='Add two numbers',
            time_limit_ms=1000,
            memory_limit_mb=256,
        )
        ProblemTestCase.objects.create(
            problem=self.problem,
            input_data='2 3',
            expected_output='5',
            time_limit_ms=200,
            memory_limit_mb=20,
            score=2,
            order=1,
        )
        ProblemTestCase.objects.create(
            problem=self.problem,
            input_data='4 5',
            expected_output='9',
            score=3,
            order=2,
        )

    def _submit(self):
        return self.client.post(
            '/judge/',
            {
                'problem_id': self.problem.pk,
                'language': 'python',
                'code': 'print(sum(map(int, input().split())))',
            },
            format='json',
        )

    @patch('judge.views.judge_single_case')
    def test_judges_and_persists_each_test_case_separately(self, judge_case):
        judge_case.side_effect = [
            {
                'status': 'Accepted',
                'time_ms': 12,
                'wall_time_ms': 15,
                'stdout': '5\n',
                'stderr': '',
                'returncode': 0,
            },
            {
                'status': 'Wrong Answer',
                'time_ms': 20,
                'wall_time_ms': 24,
                'stdout': '8\n',
                'stderr': '',
                'returncode': 0,
            },
        ]

        response = self._submit()

        self.assertEqual(response.status_code, 201)
        submission = Submission.objects.get(pk=response.data['id'])
        self.assertEqual(submission.status, 'Wrong Answer')
        self.assertEqual(submission.total_cases, 2)
        self.assertEqual(submission.passed_cases, 1)
        self.assertEqual(submission.score, 2)
        self.assertEqual(list(
            submission.case_results.values_list('case_index', 'status')
        ), [(1, 'Accepted'), (2, 'Wrong Answer')])
        self.assertEqual(judge_case.call_count, 2)
        self.assertEqual(judge_case.call_args_list[0].args[2], {
            'input': '2 3',
            'expected_output': '5',
        })
        self.assertEqual(judge_case.call_args_list[0].args[3:], (200, 20))
        self.assertEqual(judge_case.call_args_list[1].args[2], {
            'input': '4 5',
            'expected_output': '9',
        })

    @patch('judge.views.judge_single_case')
    def test_compile_error_is_saved_and_stops_remaining_cases(self, judge_case):
        judge_case.return_value = {
            'status': 'Compile Error',
            'time_ms': 0,
            'wall_time_ms': 0,
            'stdout': '',
            'stderr': 'syntax error',
            'returncode': 1,
        }

        response = self._submit()

        self.assertEqual(response.status_code, 201)
        submission = Submission.objects.get(pk=response.data['id'])
        self.assertEqual(submission.status, 'Compile Error')
        self.assertEqual(submission.total_cases, 2)
        self.assertEqual(submission.case_results.count(), 1)
        self.assertEqual(judge_case.call_count, 1)


class SingleCaseServiceTests(TestCase):
    @override_settings(JUDGE_SERVICE_URL='https://judge.example/api/v1/judgments/')
    @patch('judge.sandbox.requests.post')
    def test_sends_exactly_one_case_in_each_service_request(self, post):
        response = requests.Response()
        response.status_code = 200
        response._content = (
            b'{"status":"Accepted","passed":1,"total":1,"results":['
            b'{"status":"Accepted","time_ms":5,"stdout":"5","stderr":"",'
            b'"returncode":0,"wall_time_ms":8,"case":1}]}'
        )
        post.return_value = response

        result = judge_single_case(
            'cpp',
            'int main() {}',
            {'input': '2 3', 'expected_output': '5'},
            100,
            512,
        )

        self.assertEqual(result['status'], 'Accepted')
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs['json'], {
            'language': 'cpp',
            'code': 'int main() {}',
            'test_cases': [{'input': '2 3', 'output': '5'}],
            'time_limit_ms': 100,
            'memory_limit_mb': 512,
        })

from io import BytesIO
import tempfile
import zipfile
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
import requests

from problems.models import Problem, ProblemTestCaseSet, TestCase as LegacyTestCase
from .models import Submission
from .sandbox import judge_single_case


def make_test_case_archive():
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('1.in', '2 3')
        archive.writestr('1.out', '5')
        archive.writestr('2.in', '4 5')
        archive.writestr('2.out', '9')
        archive.writestr(
            'manifest.json',
            '[{"time_limit_ms":200,"memory_limit_mb":20,"score":2},'
            '{"score":3}]',
        )
    return SimpleUploadedFile(
        'testcases.zip',
        buffer.getvalue(),
        content_type='application/zip',
    )


def make_subtask_archive():
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('all/config.yml', 'name: All cases\nscore: 3\ntype: all')
        archive.writestr('all/1.in', '1')
        archive.writestr('all/1.out', '1')
        archive.writestr('all/2.in', '2')
        archive.writestr('all/2.out', '2')
        archive.writestr('partial/config.yml', 'score: 5\ntype: sum')
        archive.writestr('partial/1.in', '3')
        archive.writestr('partial/1.out', '3')
        archive.writestr('partial/2.in', '4')
        archive.writestr('partial/2.out', '4')
    return SimpleUploadedFile(
        'subtasks.zip',
        buffer.getvalue(),
        content_type='application/zip',
    )


@override_settings(JUDGE_ALLOWED_LANGUAGES=['python'])
class SubmissionJudgingTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        self.client = APIClient()
        self.problem = Problem.objects.create(
            title='Sum',
            description='Add two numbers',
            time_limit_ms=1000,
            memory_limit_mb=256,
        )
        ProblemTestCaseSet.objects.create(
            problem=self.problem,
            test_case_file=make_test_case_archive(),
        )

    def _submit(self, language='python'):
        return self.client.post(
            '/judge/',
            {
                'problem_id': self.problem.pk,
                'language': language,
                'code': 'print(sum(map(int, input().split())))',
            },
            format='json',
        )

    @patch('judge.evaluation.judge_single_case')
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

    @patch('judge.evaluation.judge_single_case')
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

    @patch('judge.evaluation.judge_single_case')
    def test_subtask_all_and_sum_scoring(self, judge_case):
        test_case_set = ProblemTestCaseSet.objects.get(problem=self.problem)
        test_case_set.test_case_file = make_subtask_archive()
        test_case_set.save()
        judge_case.side_effect = [
            {'status': 'Accepted'},
            {'status': 'Accepted'},
            {'status': 'Accepted'},
            {'status': 'Wrong Answer'},
        ]

        response = self._submit()

        self.assertEqual(response.status_code, 201)
        submission = Submission.objects.get(pk=response.data['id'])
        self.assertEqual(submission.status, 'Wrong Answer')
        self.assertEqual(submission.passed_cases, 3)
        self.assertEqual(submission.score, 5)
        self.assertEqual(submission.total_cases, 4)

    @patch('judge.evaluation.judge_single_case')
    def test_existing_individual_test_cases_remain_supported(self, judge_case):
        test_case_set = ProblemTestCaseSet.objects.get(problem=self.problem)
        test_case_set.test_case_file.delete(save=True)
        test_case_set.delete()
        LegacyTestCase.objects.create(
            problem=self.problem,
            input_data='2 3',
            expected_output='5',
            time_limit_ms=200,
            memory_limit_mb=20,
            score=2,
            order=1,
        )
        judge_case.return_value = {
            'status': 'Accepted',
            'time_ms': 5,
            'wall_time_ms': 8,
            'stdout': '5',
            'stderr': '',
            'returncode': 0,
        }

        response = self._submit()

        self.assertEqual(response.status_code, 201)
        self.assertFalse(ProblemTestCaseSet.objects.filter(problem=self.problem).exists())
        self.assertEqual(judge_case.call_args.args[2], {
            'input': '2 3',
            'expected_output': '5',
        })
        self.assertEqual(judge_case.call_args.args[3:], (200, 20))
        self.assertEqual(judge_case.call_count, 1)

    @override_settings(JUDGE_ALLOWED_LANGUAGES=['cpp'])
    @patch('judge.evaluation.judge_single_case')
    def test_cpp_submission_reuses_first_response_code(self, judge_case):
        accepted = {
            'status': 'Accepted',
            'time_ms': 5,
            'wall_time_ms': 8,
            'stdout': '',
            'stderr': '',
            'returncode': 0,
        }
        judge_case.side_effect = [
            dict(accepted, reusecode=12345),
            dict(accepted, reusecode='a-later-code'),
        ]

        response = self._submit(language='cpp')

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(judge_case.call_args_list[0].kwargs['reusecode'])
        self.assertEqual(judge_case.call_args_list[1].kwargs['reusecode'], '12345')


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

    @override_settings(JUDGE_SERVICE_URL='https://judge.example/api/v1/judgments/')
    @patch('judge.sandbox.requests.post')
    def test_cpp_passes_first_response_reusecode_as_string(self, post):
        first_response = requests.Response()
        first_response.status_code = 200
        first_response._content = (
            b'{"status":"Accepted","reusecode":12345,"results":['
            b'{"status":"Accepted","time_ms":5,"stdout":"5","stderr":"",'
            b'"returncode":0,"wall_time_ms":8,"case":1}]}'
        )
        second_response = requests.Response()
        second_response.status_code = 200
        second_response._content = (
            b'{"status":"Accepted","reusecode":12345,"results":['
            b'{"status":"Accepted","time_ms":6,"stdout":"9","stderr":"",'
            b'"returncode":0,"wall_time_ms":9,"case":1}]}'
        )
        post.side_effect = [first_response, second_response]
        test_case = {'input': '2 3', 'expected_output': '5'}

        first_result = judge_single_case('cpp', 'int main() {}', test_case, 100, 512)
        second_result = judge_single_case(
            'cpp',
            'int main() {}',
            {'input': '4 5', 'expected_output': '9'},
            100,
            512,
            reusecode=first_result['reusecode'],
        )

        self.assertEqual(first_result['reusecode'], '12345')
        self.assertEqual(second_result['status'], 'Accepted')
        self.assertNotIn('reusecode', post.call_args_list[0].kwargs['json'])
        self.assertEqual(post.call_args_list[1].kwargs['json']['reusecode'], '12345')

    @override_settings(JUDGE_SERVICE_URL='https://judge.example/api/v1/judgments/')
    @patch('judge.sandbox.requests.post')
    def test_non_cpp_languages_do_not_send_reusecode(self, post):
        response = requests.Response()
        response.status_code = 200
        response._content = (
            b'{"status":"Accepted","reusecode":"ignored","results":['
            b'{"status":"Accepted","time_ms":5,"stdout":"5","stderr":"",'
            b'"returncode":0,"wall_time_ms":8,"case":1}]}'
        )
        post.return_value = response

        result = judge_single_case(
            'python',
            'print(5)',
            {'input': '', 'expected_output': '5'},
            100,
            512,
            reusecode='must-not-be-sent',
        )

        self.assertEqual(result['status'], 'Accepted')
        self.assertNotIn('reusecode', post.call_args.kwargs['json'])

    @override_settings(JUDGE_SERVICE_URL='https://judge.example/api/v1/judgments/')
    @patch('judge.sandbox.requests.post')
    def test_internal_error_uses_service_diagnostic_when_stderr_is_missing(self, post):
        response = requests.Response()
        response.status_code = 200
        response._content = (
            b'{"status":"Internal Error","error":"worker initialization failed",'
            b'"results":[{"status":"Internal Error","stdout":"","stderr":"",'
            b'"returncode":-1,"time_ms":0,"wall_time_ms":0}]}'
        )
        post.return_value = response

        result = judge_single_case(
            'cpp',
            'int main() {}',
            {'input': '2 3', 'expected_output': '5'},
            100,
            512,
        )

        self.assertEqual(result['status'], 'Internal Error')
        self.assertEqual(result['stderr'], 'worker initialization failed')

    @override_settings(JUDGE_SERVICE_URL='https://judge.example/api/v1/judgments/')
    @patch('judge.sandbox.requests.post')
    def test_internal_error_without_diagnostic_has_explicit_fallback(self, post):
        response = requests.Response()
        response.status_code = 200
        response._content = (
            b'{"status":"Internal Error","results":['
            b'{"status":"Internal Error","stdout":"","stderr":"",'
            b'"returncode":-1,"time_ms":0,"wall_time_ms":0}]}'
        )
        post.return_value = response

        result = judge_single_case(
            'cpp',
            'int main() {}',
            {'input': '2 3', 'expected_output': '5'},
            100,
            512,
        )

        self.assertEqual(result['status'], 'Internal Error')
        self.assertIn('without diagnostic details', result['stderr'])

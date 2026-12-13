from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from problems.models import Problem, ProblemTestCaseSet
from problems.testcase_files import read_test_case_archive
from .models import Submission, JudgeResult
from .sandbox import judge_single_case


def get_problem_test_cases(problem):
    test_case_set = ProblemTestCaseSet.objects.filter(problem=problem).first()
    if test_case_set and test_case_set.test_case_file:
        try:
            with test_case_set.test_case_file.open('rb') as archive_file:
                return read_test_case_archive(archive_file)
        except ValueError as error:
            raise ValidationError(f'invalid problem test case archive: {error}') from error

    return [
        {
            'input_data': case.input_data,
            'expected_output': case.expected_output,
            'time_limit_ms': case.time_limit_ms,
            'memory_limit_mb': case.memory_limit_mb,
            'score': case.score,
        }
        for case in problem.test_cases.all().order_by('order')
    ]


def test_case_limit(test_case, field, problem_default):
    return test_case.get(field) or problem_default


def evaluate_submission(submission):
    problem = submission.problem
    test_cases = get_problem_test_cases(problem)
    if not test_cases:
        raise ValidationError('problem has no test cases')

    submission.status = 'Judging'
    submission.save(update_fields=['status'])

    overall_status = 'Accepted'
    errors = []
    reusecode = None
    subtask_progress = {}
    for idx, test_case in enumerate(test_cases, 1):
        memory_limit_mb = min(max(
            test_case_limit(test_case, 'memory_limit_mb', problem.memory_limit_mb),
            17,
        ), 2047)
        result = judge_single_case(
            submission.language,
            submission.code,
            {
                'input': test_case['input_data'],
                'expected_output': test_case['expected_output'],
            },
            test_case_limit(test_case, 'time_limit_ms', problem.time_limit_ms),
            memory_limit_mb,
            reusecode=reusecode if submission.language in ('c', 'cpp') else None,
        )
        if submission.language in ('c', 'cpp') and reusecode is None:
            returned_reusecode = result.get('reusecode')
            if returned_reusecode is not None:
                reusecode = str(returned_reusecode)

        case_status = result.get('status', 'Internal Error')
        if case_status not in dict(Submission.STATUS_CHOICES):
            case_status = 'Internal Error'
        time_ms = float(result.get('time_ms') or 0)
        wall_time_ms = float(result.get('wall_time_ms') or 0)
        memory_kb = max(0, int(result.get('memory_kb') or 0))
        stderr = str(result.get('stderr') or '')
        stdout = str(result.get('stdout') or '')
        returncode = int(result.get('returncode', 0) or 0)

        with transaction.atomic():
            JudgeResult.objects.create(
                submission=submission,
                case_index=idx,
                status=case_status,
                time_ms=time_ms,
                wall_time_ms=wall_time_ms,
                memory_kb=memory_kb,
                stdout=stdout,
                stderr=stderr,
                returncode=returncode,
            )
            submission.passed_cases += int(case_status == 'Accepted')
            if 'subtask_name' in test_case:
                subtask_id = test_case['subtask_id']
                progress = subtask_progress.setdefault(subtask_id, {
                    'passed': 0,
                    'score': test_case['subtask_score'],
                    'type': test_case['subtask_type'],
                    'case_count': test_case['subtask_case_count'],
                    'awarded': 0,
                })
                progress['passed'] += int(case_status == 'Accepted')
                if progress['type'] == 'all':
                    awarded = (
                        progress['score']
                        if progress['passed'] == progress['case_count']
                        else 0
                    )
                else:
                    awarded = (
                        progress['score'] * progress['passed']
                    ) // progress['case_count']
                submission.score += awarded - progress['awarded']
                progress['awarded'] = awarded
            elif case_status == 'Accepted':
                submission.score += test_case.get('score', 10)
            if case_status != 'Accepted':
                if overall_status == 'Accepted' or case_status == 'Compile Error':
                    overall_status = case_status
                if stderr:
                    errors.append(f'Case {idx}: {case_status}\n{stderr[:200]}')
            submission.max_time_ms = max(submission.max_time_ms, int(time_ms))
            submission.max_memory_mb = max(
                submission.max_memory_mb,
                (memory_kb + 1023) // 1024,
            )
            submission.error_message = '\n'.join(errors)[:2000]
            submission.save(update_fields=[
                'passed_cases',
                'score',
                'max_time_ms',
                'max_memory_mb',
                'error_message',
            ])

        if case_status == 'Compile Error':
            break

    submission.status = overall_status
    submission.save(update_fields=['status'])
    submission.total_cases = len(test_cases)
    submission.save(update_fields=['total_cases'])
    Problem.objects.filter(pk=problem.pk).update(
        submissions=F('submissions') + 1,
        accepted=F('accepted') + int(overall_status == 'Accepted'),
    )
    return submission

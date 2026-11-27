from rest_framework import generics, serializers, status, filters
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.exceptions import ValidationError
from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from problems.models import Problem, ProblemTestCaseSet
from problems.testcase_files import read_test_case_archive
from .models import Submission, JudgeResult
from .sandbox import judge_all, judge_single_case

def _allowed_langs():
    return getattr(settings, 'JUDGE_ALLOWED_LANGUAGES', ['python', 'cpp', 'java'])

class SubmissionCreateSerializer(serializers.Serializer):
    problem_id = serializers.IntegerField(write_only=True)
    language = serializers.ChoiceField(choices=[(l, l) for l in _allowed_langs()])
    code = serializers.CharField(trim_whitespace=False)

class SubmissionSerializer(serializers.ModelSerializer):
    problem_title = serializers.CharField(source='problem.title', read_only=True)
    difficulty = serializers.CharField(source='problem.difficulty', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True, default=None)

    class Meta:
        model = Submission
        fields = ['id', 'problem_id', 'problem_title', 'difficulty', 'language',
                  'status', 'total_cases', 'passed_cases', 'score',
                  'max_time_ms', 'max_memory_mb', 'username', 'created_at']
        read_only_fields = fields

class CaseResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = JudgeResult
        fields = ['case_index', 'status', 'time_ms', 'wall_time_ms',
                  'memory_kb', 'stdout', 'stderr', 'returncode']

class SubmissionDetailSerializer(SubmissionSerializer):
    case_results = CaseResultSerializer(many=True, read_only=True)
    code = serializers.CharField(read_only=True)
    error_message = serializers.CharField(read_only=True)

    class Meta(SubmissionSerializer.Meta):
        fields = SubmissionSerializer.Meta.fields + ['code', 'error_message', 'case_results']


def _get_problem_test_cases(problem):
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


def _test_case_limit(test_case, field, problem_default):
    return test_case.get(field) or problem_default


class SubmissionCreateView(generics.CreateAPIView):
    serializer_class = SubmissionCreateSerializer
    permission_classes = [AllowAny]

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        problem = get_object_or_404(Problem, pk=data['problem_id'])
        tcs = _get_problem_test_cases(problem)
        if not tcs:
            raise ValidationError('problem has no test cases')

        language = data['language']
        code = data['code']
        if len(code) > 100_000:
            raise ValidationError('code too large')

        submission = Submission.objects.create(
            user=request.user if request.user and request.user.is_authenticated else None,
            problem=problem,
            language=language,
            code=code,
            status='Pending',
            total_cases=len(tcs),
            passed_cases=0,
        )
        submission.status = 'Judging'
        submission.save(update_fields=['status'])

        overall_status = 'Accepted'
        errors = []
        reusecode = None
        for idx, test_case in enumerate(tcs, 1):
            memory_limit_mb = min(max(
                _test_case_limit(test_case, 'memory_limit_mb', problem.memory_limit_mb),
                17,
            ), 2047)
            result = judge_single_case(
                language,
                code,
                {
                    'input': test_case['input_data'],
                    'expected_output': test_case['expected_output'],
                },
                _test_case_limit(test_case, 'time_limit_ms', problem.time_limit_ms),
                memory_limit_mb,
                reusecode=reusecode if language in ('c', 'cpp') else None,
            )
            if language in ('c', 'cpp') and reusecode is None:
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
                if case_status == 'Accepted':
                    submission.score += test_case.get('score', 10)
                if case_status != 'Accepted':
                    if overall_status == 'Accepted' or case_status == 'Compile Error':
                        overall_status = case_status
                    if stderr:
                        errors.append(f'Case {idx}: {case_status}\n{stderr[:200]}')
                submission.max_time_ms = max(
                    submission.max_time_ms,
                    int(time_ms),
                )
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
        Problem.objects.filter(pk=problem.pk).update(
            submissions=F('submissions') + 1,
            accepted=F('accepted') + int(overall_status == 'Accepted'),
        )

        return Response(SubmissionDetailSerializer(submission).data, status=status.HTTP_201_CREATED)

class SubmissionListView(generics.ListAPIView):
    serializer_class = SubmissionSerializer
    permission_classes = [AllowAny]
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ['created_at', 'max_time_ms']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = Submission.objects.select_related('problem', 'user').all()
        pid = self.request.query_params.get('problem_id')
        if pid:
            qs = qs.filter(problem_id=pid)
        uid = self.request.query_params.get('user_id')
        if uid:
            qs = qs.filter(user_id=uid)
        lang = self.request.query_params.get('language')
        if lang:
            qs = qs.filter(language=lang)
        s = self.request.query_params.get('status')
        if s:
            qs = qs.filter(status=s)
        return qs

class SubmissionDetailView(generics.RetrieveAPIView):
    queryset = Submission.objects.select_related('problem', 'user').prefetch_related('case_results').all()
    serializer_class = SubmissionDetailSerializer
    permission_classes = [AllowAny]
    lookup_field = 'pk'

from rest_framework.decorators import api_view, permission_classes
from django.views.decorators.csrf import csrf_exempt

@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def evaluate_code(request):
    try:
        data = request.data or {}
        code = data.get('code', '')
        language = data.get('language', 'python')
        input_data = data.get('input', '') or ''

        if not code:
            return Response({'status': 'error', 'error': 'No code provided'},
                            status=status.HTTP_400_BAD_REQUEST)

        if language not in _allowed_langs():
            return Response({'status': 'error', 'error': f'unsupported language: {language}'},
                            status=status.HTTP_400_BAD_REQUEST)

        result = judge_all(
            language,
            code,
            test_cases=[{'input': input_data, 'expected_output': ''}],
            time_limit_ms=getattr(settings, 'JUDGE_DEFAULT_TIME_LIMIT_MS', 1000),
            memory_limit_mb=getattr(settings, 'JUDGE_DEFAULT_MEMORY_LIMIT_MB', 256),
        )
        first = result['results'][0] if result.get('results') else {}
        return Response({
            'status': 'success',
            'stdout': first.get('stdout', ''),
            'stderr': first.get('stderr', ''),
            'returncode': first.get('returncode', 0),
            'elapsed_ms': int(first.get('time_ms') or first.get('wall_time_ms') or 0),
            'error': None if first.get('status') in ('Accepted', 'Running') else first.get('status'),
            'case_status': first.get('status'),
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'status': 'error', 'error': str(e)},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR)

from django.conf import settings
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from judge.evaluation import evaluate_submission
from judge.models import Submission
from judge.views import SubmissionDetailSerializer
from problems.models import Problem

from .models import (
    Contest,
    ContestProblem,
    ContestRegistration,
    ContestSubmission,
)


class ContestProblemSerializer(serializers.ModelSerializer):
    problem_id = serializers.IntegerField(source='problem.id', read_only=True)
    title = serializers.CharField(source='problem.title', read_only=True)
    difficulty = serializers.CharField(source='problem.difficulty', read_only=True)

    class Meta:
        model = ContestProblem
        fields = ['id', 'label', 'order', 'problem_id', 'title', 'difficulty']


class ContestSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)
    problem_count = serializers.IntegerField(
        source='contest_problems__count',
        read_only=True,
        default=0,
    )
    problems = ContestProblemSerializer(
        source='contest_problems',
        many=True,
        read_only=True,
    )

    class Meta:
        model = Contest
        fields = [
            'id', 'title', 'description', 'start_time', 'end_time',
            'is_public', 'require_registration', 'status', 'problem_count',
            'problems', 'created_at', 'updated_at',
        ]
        read_only_fields = ['created_by', 'created_at', 'updated_at']


class ContestListCreateView(generics.ListCreateAPIView):
    queryset = Contest.objects.all()
    serializer_class = ContestSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAdminUser()]
        return [AllowAny()]

    def get_queryset(self):
        return Contest.objects.filter(is_public=True).annotate(
            contest_problems__count=Count('contest_problems')
        ).prefetch_related('contest_problems__problem')

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class ContestDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Contest.objects.all().prefetch_related('contest_problems__problem')
    serializer_class = ContestSerializer

    def get_permissions(self):
        if self.request.method in ('PUT', 'PATCH', 'DELETE'):
            return [IsAdminUser()]
        return [AllowAny()]

    def get_queryset(self):
        if self.request.method in ('PUT', 'PATCH', 'DELETE'):
            return Contest.objects.all().prefetch_related('contest_problems__problem')
        return Contest.objects.filter(is_public=True).prefetch_related('contest_problems__problem')


class ContestRegistrationView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        now = timezone.now()
        if now >= contest.end_time:
            return Response(
                {'error': '比赛已结束，无法报名'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        registration, created = ContestRegistration.objects.get_or_create(
            contest=contest,
            user=request.user,
        )
        return Response(
            {'message': '报名成功' if created else '已经报名', 'registered': True},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        if timezone.now() >= contest.end_time:
            return Response(
                {'error': '比赛已结束，无法取消报名'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        deleted, _ = ContestRegistration.objects.filter(
            contest=contest,
            user=request.user,
        ).delete()
        if not deleted:
            return Response(
                {'error': '尚未报名'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({'message': '已取消报名', 'registered': False})


class ContestRegistrationSerializer(serializers.ModelSerializer):
    contest_id = serializers.IntegerField(source='contest.id', read_only=True)
    contest_title = serializers.CharField(source='contest.title', read_only=True)
    contest_status = serializers.CharField(source='contest.status', read_only=True)
    start_time = serializers.DateTimeField(source='contest.start_time', read_only=True)
    end_time = serializers.DateTimeField(source='contest.end_time', read_only=True)

    class Meta:
        model = ContestRegistration
        fields = [
            'id',
            'contest_id',
            'contest_title',
            'contest_status',
            'start_time',
            'end_time',
            'created_at',
        ]
        read_only_fields = fields


class CurrentUserContestRegistrationsView(generics.ListAPIView):
    serializer_class = ContestRegistrationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ContestRegistration.objects.filter(
            user=self.request.user,
        ).select_related('contest')


class ContestSubmitSerializer(serializers.Serializer):
    problem_id = serializers.IntegerField()
    language = serializers.ChoiceField(
        choices=[(language, language) for language in settings.JUDGE_ALLOWED_LANGUAGES]
    )
    code = serializers.CharField(trim_whitespace=False)


class ContestSubmitView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        now = timezone.now()
        if now < contest.start_time:
            return Response(
                {'error': '比赛尚未开始'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if now > contest.end_time:
            return Response(
                {'error': '比赛已结束'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if contest.require_registration and not ContestRegistration.objects.filter(
            contest=contest,
            user=request.user,
        ).exists():
            return Response(
                {'error': '请先报名比赛'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = ContestSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        contest_problem = get_object_or_404(
            ContestProblem,
            contest=contest,
            problem_id=data['problem_id'],
        )
        if len(data['code']) > 100_000:
            return Response(
                {'error': 'code too large'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        submission = Submission.objects.create(
            user=request.user,
            problem=contest_problem.problem,
            language=data['language'],
            code=data['code'],
            status='Pending',
            total_cases=0,
            passed_cases=0,
        )
        ContestSubmission.objects.create(
            contest=contest,
            contest_problem=contest_problem,
            submission=submission,
        )
        evaluate_submission(submission)
        return Response(
            SubmissionDetailSerializer(submission).data,
            status=status.HTTP_201_CREATED,
        )


class ContestProblemListView(generics.ListAPIView):
    serializer_class = ContestProblemSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        contest = get_object_or_404(Contest, pk=self.kwargs['pk'])
        return contest.contest_problems.select_related('problem').all()


class ContestProblemManageSerializer(serializers.ModelSerializer):
    problem_id = serializers.IntegerField(write_only=True)

    class Meta:
        model = ContestProblem
        fields = ['id', 'problem_id', 'label', 'order']

    def create(self, validated_data):
        problem_id = validated_data.pop('problem_id')
        return ContestProblem.objects.create(
            problem_id=problem_id,
            **validated_data,
        )


class ContestProblemManageView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        serializer = ContestProblemManageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        problem_id = serializer.validated_data['problem_id']
        problem = get_object_or_404(Problem, pk=problem_id)
        existing_label = ContestProblem.objects.filter(
            contest=contest,
            label=serializer.validated_data['label'],
        ).exists()
        if existing_label:
            return Response(
                {'error': '该题号已存在'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        contest_problem = ContestProblem.objects.create(
            contest=contest,
            problem=problem,
            label=serializer.validated_data['label'],
            order=serializer.validated_data.get('order', 0),
        )
        return Response(
            ContestProblemSerializer(contest_problem).data,
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request, pk, problem_id):
        contest = get_object_or_404(Contest, pk=pk)
        contest_problem = get_object_or_404(
            ContestProblem,
            contest=contest,
            problem_id=problem_id,
        )
        contest_problem.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ContestSubmissionListView(generics.ListAPIView):
    permission_classes = [AllowAny]

    class ContestSubmissionSerializer(serializers.ModelSerializer):
        id = serializers.IntegerField(source='submission.id', read_only=True)
        label = serializers.CharField(source='contest_problem.label', read_only=True)
        problem_id = serializers.IntegerField(
            source='contest_problem.problem_id',
            read_only=True,
        )
        username = serializers.CharField(
            source='submission.user.username',
            read_only=True,
        )
        status = serializers.CharField(source='submission.status', read_only=True)
        score = serializers.IntegerField(source='submission.score', read_only=True)
        language = serializers.CharField(source='submission.language', read_only=True)
        submitted_at = serializers.DateTimeField(
            source='submission.created_at',
            read_only=True,
        )

        class Meta:
            model = ContestSubmission
            fields = [
                'id', 'label', 'problem_id', 'username', 'status', 'score',
                'language', 'submitted_at',
            ]

    serializer_class = ContestSubmissionSerializer

    def get_queryset(self):
        contest = get_object_or_404(Contest, pk=self.kwargs['pk'])
        return ContestSubmission.objects.filter(contest=contest).select_related(
            'submission',
            'submission__user',
            'contest_problem',
        )


class ContestSubmissionDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = SubmissionDetailSerializer

    def get_queryset(self):
        return Submission.objects.filter(
            contest_submission__contest_id=self.kwargs['pk'],
        ).select_related('problem', 'user').prefetch_related('case_results')

    lookup_url_kwarg = 'submission_id'


class ContestStandingView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        links = ContestSubmission.objects.filter(contest=contest).select_related(
            'submission',
            'submission__user',
            'contest_problem',
        )

        participants = {}
        for link in links.order_by('submission__created_at'):
            user = link.submission.user
            if user is None:
                continue
            participant = participants.setdefault(
                user.id,
                {
                    'user_id': user.id,
                    'username': user.username,
                    'solved': 0,
                    'penalty': 0,
                    'problems': {},
                },
            )
            problem_key = link.contest_problem_id
            problem_record = participant['problems'].setdefault(
                problem_key,
                {'solved': False, 'attempts': 0, 'penalty': 0},
            )
            if problem_record['solved']:
                continue
            if link.submission.status == 'Accepted':
                elapsed = max(
                    0,
                    int((link.submission.created_at - contest.start_time).total_seconds() // 60),
                )
                problem_record['solved'] = True
                problem_record['penalty'] = elapsed + problem_record['attempts'] * 20
                participant['solved'] += 1
                participant['penalty'] += problem_record['penalty']
            else:
                problem_record['attempts'] += 1

        rows = sorted(
            participants.values(),
            key=lambda row: (-row['solved'], row['penalty'], row['username']),
        )
        for rank, row in enumerate(rows, 1):
            row['rank'] = rank
        return Response({
            'contest_id': contest.id,
            'status': contest.status,
            'standing': rows,
        })

import csv
import secrets

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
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
    ContestInvitation,
    ContestProblem,
    ContestRegistration,
    ContestSubmission,
)


def _visible_contests(user):
    queryset = Contest.objects.filter(
        is_public=True,
        access_type=Contest.ACCESS_PUBLIC,
    )
    if user and user.is_authenticated:
        queryset = Contest.objects.filter(
            Q(is_public=True, access_type=Contest.ACCESS_PUBLIC)
            | Q(team__memberships__user=user)
            | Q(registrations__user=user),
        ).distinct()
    return queryset


def _can_manage_contest(user, contest):
    if user.is_staff:
        return True
    if not contest.team_id:
        return False
    from team.models import TeamMembership
    return contest.team.owner_id == user.id or TeamMembership.objects.filter(
        team=contest.team,
        user=user,
        manage_contests=True,
    ).exists()


class ContestProblemSerializer(serializers.ModelSerializer):
    problem_id = serializers.IntegerField(source='problem.id', read_only=True)
    title = serializers.CharField(source='problem.title', read_only=True)
    difficulty = serializers.CharField(source='problem.difficulty', read_only=True)

    class Meta:
        model = ContestProblem
        fields = ['id', 'label', 'order', 'problem_id', 'title', 'difficulty']


class ContestSerializer(serializers.ModelSerializer):
    contest_format = serializers.ChoiceField(
        choices=[value for value, _ in Contest.FORMAT_CHOICES],
        default=Contest.FORMAT_ICPC,
    )
    status = serializers.CharField(read_only=True)
    problem_count = serializers.IntegerField(read_only=True, default=0)
    problems = ContestProblemSerializer(
        source='contest_problems',
        many=True,
        read_only=True,
    )
    team_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Contest
        fields = [
            'id', 'title', 'description', 'start_time', 'end_time',
            'is_public', 'require_registration', 'status', 'problem_count',
            'problems', 'contest_format', 'access_type', 'team_id',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['created_by', 'created_at', 'updated_at']

    def validate(self, attrs):
        start_time = attrs.get(
            'start_time',
            getattr(self.instance, 'start_time', None),
        )
        end_time = attrs.get(
            'end_time',
            getattr(self.instance, 'end_time', None),
        )
        if start_time and end_time and end_time <= start_time:
            raise serializers.ValidationError(
                {'end_time': '结束时间必须晚于开始时间。'}
            )

        access_type = attrs.get(
            'access_type',
            getattr(self.instance, 'access_type', Contest.ACCESS_PUBLIC),
        )
        team_id = getattr(self.instance, 'team_id', None)
        if access_type == Contest.ACCESS_TEAM_INVITE and not team_id:
            raise serializers.ValidationError({
                'access_type': '普通比赛不能设置为团队邀请赛，请通过团队比赛接口创建。'
            })
        return attrs

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        representation['contest_format'] = instance.effective_format
        return representation


class ContestListCreateView(generics.ListCreateAPIView):
    queryset = Contest.objects.all()
    serializer_class = ContestSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAdminUser()]
        return [AllowAny()]

    def get_queryset(self):
        return _visible_contests(self.request.user).annotate(
            problem_count=Count('contest_problems')
        ).prefetch_related('contest_problems__problem')

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class ContestDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Contest.objects.all().prefetch_related('contest_problems__problem')
    serializer_class = ContestSerializer

    def get_permissions(self):
        if self.request.method in ('PUT', 'PATCH', 'DELETE'):
            return [IsAuthenticated()]
        return [AllowAny()]

    def get_queryset(self):
        if self.request.method in ('PUT', 'PATCH', 'DELETE'):
            if self.request.user.is_staff:
                return Contest.objects.all().prefetch_related('contest_problems__problem')
        return _visible_contests(self.request.user).prefetch_related(
            'contest_problems__problem',
            'team',
        )

    def update(self, request, *args, **kwargs):
        contest = self.get_object()
        if not _can_manage_contest(request.user, contest):
            return Response({'error': '无权管理此比赛'}, status=status.HTTP_403_FORBIDDEN)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        contest = self.get_object()
        if not _can_manage_contest(request.user, contest):
            return Response({'error': '无权管理此比赛'}, status=status.HTTP_403_FORBIDDEN)
        contest.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ContestRegistrationView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        contest = get_object_or_404(_visible_contests(request.user), pk=pk)
        if contest.access_type == Contest.ACCESS_TEAM_INVITE:
            from team.models import TeamMembership
            if not TeamMembership.objects.filter(
                team=contest.team,
                user=request.user,
            ).exists():
                return Response(
                    {'error': '仅团队成员或持邀请的用户可以报名'},
                    status=status.HTTP_403_FORBIDDEN,
                )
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
        contest = get_object_or_404(_visible_contests(request.user), pk=pk)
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


class ContestInvitationCreateSerializer(serializers.Serializer):
    max_uses = serializers.IntegerField(min_value=1, max_value=100, default=1)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


class ContestSubmitView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        contest = get_object_or_404(_visible_contests(request.user), pk=pk)
        if contest.access_type == Contest.ACCESS_TEAM_INVITE:
            from team.models import TeamMembership
            if not TeamMembership.objects.filter(
                team=contest.team,
                user=request.user,
            ).exists():
                return Response(
                    {'error': '此比赛仅限团队成员或已获邀请的用户'},
                    status=status.HTTP_403_FORBIDDEN,
                )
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
        contest = get_object_or_404(
            _visible_contests(self.request.user),
            pk=self.kwargs['pk'],
        )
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
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        if not _can_manage_contest(request.user, contest):
            return Response({'error': '无权管理此比赛'}, status=status.HTTP_403_FORBIDDEN)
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
        if not _can_manage_contest(request.user, contest):
            return Response({'error': '无权管理此比赛'}, status=status.HTTP_403_FORBIDDEN)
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
        contest = get_object_or_404(
            _visible_contests(self.request.user),
            pk=self.kwargs['pk'],
        )
        if (
            contest.effective_format == Contest.FORMAT_OI
            and timezone.now() < contest.end_time
        ):
            return ContestSubmission.objects.none()
        return ContestSubmission.objects.filter(contest=contest).select_related(
            'submission',
            'submission__user',
            'contest_problem',
        )


class ContestSubmissionDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = SubmissionDetailSerializer

    def get_queryset(self):
        contest = get_object_or_404(
            _visible_contests(self.request.user),
            pk=self.kwargs['pk'],
        )
        if (
            contest.effective_format == Contest.FORMAT_OI
            and timezone.now() < contest.end_time
        ):
            return Submission.objects.none()
        return Submission.objects.filter(
            contest_submission__contest=contest,
        ).select_related('problem', 'user').prefetch_related('case_results')

    lookup_url_kwarg = 'submission_id'


class ContestStandingView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        contest = get_object_or_404(_visible_contests(request.user), pk=pk)
        if (
            contest.effective_format == Contest.FORMAT_OI
            and timezone.now() < contest.end_time
        ):
            return Response({
                'contest_id': contest.id,
                'status': contest.status,
                'contest_format': contest.effective_format,
                'scoreboard_visible': False,
                'standing': [],
            })
        links = ContestSubmission.objects.filter(contest=contest).select_related(
            'submission',
            'submission__user',
            'contest_problem',
        )

        if contest.effective_format in (
            Contest.FORMAT_OI,
            Contest.FORMAT_IOI,
        ):
            return self._score_standing(contest, links)

        first_blood_links = {}
        for link in links.filter(submission__status='Accepted').order_by(
            'contest_problem_id',
            'submission__created_at',
            'submission_id',
        ):
            first_blood_links.setdefault(
                link.contest_problem_id,
                link,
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
                {
                    'solved': False,
                    'attempts': 0,
                    'penalty': 0,
                    'first_blood': False,
                },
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
                problem_record['first_blood'] = (
                    first_blood_links.get(problem_key).submission_id
                    == link.submission_id
                )
                participant['solved'] += 1
                participant['penalty'] += problem_record['penalty']
            elif link.submission.status not in (
                'Pending',
                'Judging',
                'Internal Error',
            ):
                problem_record['attempts'] += 1

        rows = sorted(
            participants.values(),
            key=lambda row: (-row['solved'], row['penalty'], row['username']),
        )
        for rank, row in enumerate(rows, 1):
            row['rank'] = rank
        first_bloods = []
        for link in first_blood_links.values():
            first_bloods.append({
                'problem_id': link.contest_problem.problem_id,
                'label': link.contest_problem.label,
                'user_id': link.submission.user_id,
                'username': (
                    link.submission.user.username
                    if link.submission.user else None
                ),
                'submission_id': link.submission_id,
                'submitted_at': link.submission.created_at,
            })
        return Response({
            'contest_id': contest.id,
            'status': contest.status,
            'contest_format': contest.effective_format,
            'scoreboard_visible': True,
            'first_bloods': first_bloods,
            'standing': rows,
        })

    def _score_standing(self, contest, links):
        participants = {}
        for link in links.order_by('submission__created_at', 'submission_id'):
            submission = link.submission
            user = submission.user
            if user is None:
                continue
            participant = participants.setdefault(
                user.id,
                {
                    'user_id': user.id,
                    'username': user.username,
                    'score': 0,
                    'solved': 0,
                    'problems': {},
                    '_problem_scores': {},
                },
            )
            problem_id = link.contest_problem_id
            current_score = participant['_problem_scores'].get(problem_id)
            if contest.effective_format == Contest.FORMAT_OI or current_score is None:
                current_score = submission.score
            else:
                current_score = max(current_score, submission.score)
            participant['_problem_scores'][problem_id] = current_score
            participant['problems'][link.contest_problem.label] = {
                'score': current_score,
                'status': submission.status,
            }

        for participant in participants.values():
            scores = participant.pop('_problem_scores')
            participant['score'] = sum(scores.values())
            participant['solved'] = sum(score > 0 for score in scores.values())
        rows = sorted(
            participants.values(),
            key=lambda row: (-row['score'], -row['solved'], row['username']),
        )
        for rank, row in enumerate(rows, start=1):
            row['rank'] = rank
        return Response({
            'contest_id': contest.id,
            'status': contest.status,
            'contest_format': contest.effective_format,
            'scoreboard_visible': True,
            'standing': rows,
        })


class ContestInvitationCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        if not _can_manage_contest(request.user, contest):
            return Response(
                {'error': '无权管理此比赛'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = ContestInvitationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        max_uses = serializer.validated_data['max_uses']
        expires_at = serializer.validated_data.get('expires_at')
        if expires_at and expires_at <= timezone.now():
            return Response(
                {'error': 'expires_at 必须是未来时间'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        invitation = ContestInvitation.objects.create(
            contest=contest,
            created_by=request.user,
            max_uses=max_uses,
            code=secrets.token_urlsafe(24),
            expires_at=expires_at,
        )
        return Response(
            {
                'id': invitation.id,
                'code': invitation.code,
                'max_uses': invitation.max_uses,
                'expires_at': invitation.expires_at,
            },
            status=status.HTTP_201_CREATED,
        )


class ContestInvitationRegisterView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, code):
        with transaction.atomic():
            invitation = get_object_or_404(
                ContestInvitation.objects.select_for_update().select_related('contest'),
                code=code,
            )
            if not invitation.is_usable:
                return Response(
                    {'error': '邀请已失效或使用次数已用完'},
                    status=status.HTTP_410_GONE,
                )
            if timezone.now() >= invitation.contest.end_time:
                return Response(
                    {'error': '比赛已结束，无法报名'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            _, created = ContestRegistration.objects.get_or_create(
                contest=invitation.contest,
                user=request.user,
            )
            if not created:
                return Response(
                    {'error': '已经报名此比赛'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            invitation.uses += 1
            invitation.save(update_fields=['uses'])
        return Response(
            {'contest_id': invitation.contest_id, 'registered': True},
            status=status.HTTP_201_CREATED,
        )


class ContestStandingExportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        contest = get_object_or_404(Contest, pk=pk)
        if not _can_manage_contest(request.user, contest):
            return Response(
                {'error': '无权导出此比赛成绩'},
                status=status.HTTP_403_FORBIDDEN,
            )
        standing_response = ContestStandingView().get(request, pk)
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="contest-{contest.id}-standing.csv"'
        )
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(['rank', 'user_id', 'username', 'solved', 'score', 'penalty'])
        for row in standing_response.data['standing']:
            writer.writerow([
                row.get('rank'),
                row.get('user_id'),
                row.get('username'),
                row.get('solved'),
                row.get('score', ''),
                row.get('penalty', ''),
            ])
        return response

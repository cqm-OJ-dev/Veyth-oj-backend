import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from message.models import GroupMembership as ChatGroupMembership
from message.models import MessageGroup
from problems.models import Example, Problem, TestCase

from .models import (
    Team,
    TeamAssignment,
    TeamAssignmentProblem,
    TeamAssignmentSubmission,
    TeamInvitation,
    TeamJoinRequest,
    TeamMembership,
    TeamProblem,
    TeamProblemList,
    TeamProblemListEntry,
)
from .serializers import (
    AddTeamMemberSerializer,
    CreateInvitationSerializer,
    TeamAssignmentSerializer,
    TeamContestCreateSerializer,
    TeamJoinRequestSerializer,
    TeamMemberSerializer,
    TeamProblemCreateSerializer,
    TeamProblemListCreateSerializer,
    TeamProblemListEntrySerializer,
    TeamProblemListSerializer,
    TeamSerializer,
)


def _require_team_permission(team, user, permission):
    if team.owner_id == user.id:
        return
    membership = TeamMembership.objects.filter(
        team=team,
        user=user,
        **{permission: True},
    ).first()
    if membership is None:
        raise PermissionDenied('你没有执行此操作的团队权限。')


def _teams_for_user(user):
    membership = TeamMembership.objects.filter(
        team=OuterRef('pk'),
        user=user,
    )
    return Team.objects.annotate(
        member_count=Count('memberships', distinct=True),
        is_member=Exists(membership),
    )


def _team_for_member(team_id, user):
    return get_object_or_404(
        Team.objects.filter(memberships__user=user),
        pk=team_id,
    )


class TeamListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TeamSerializer

    def get_queryset(self):
        return _teams_for_user(self.request.user).filter(
            Q(is_public=True) | Q(memberships__user=self.request.user),
        ).distinct().order_by('-updated_at', '-id')

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            chat_group = MessageGroup.objects.create(
                name=serializer.validated_data['name'],
                description=serializer.validated_data.get('description', ''),
                owner=request.user,
            )
            team = serializer.save(owner=request.user, message_group=chat_group)
            TeamMembership.objects.create(
                team=team,
                user=request.user,
                role=TeamMembership.OWNER,
            )
            ChatGroupMembership.objects.create(
                group=chat_group,
                user=request.user,
                role=ChatGroupMembership.ROLE_OWNER,
            )
        team = _teams_for_user(request.user).get(pk=team.pk)
        return Response(
            TeamSerializer(team, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class TeamDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TeamSerializer
    lookup_url_kwarg = 'team_id'

    def get_queryset(self):
        return _teams_for_user(self.request.user).filter(
            Q(is_public=True) | Q(memberships__user=self.request.user),
        ).distinct().order_by('-updated_at', '-id')

    def check_owner(self, team):
        if team.owner_id != self.request.user.id:
            raise PermissionDenied('只有团队负责人可以修改或删除团队。')

    def update(self, request, *args, **kwargs):
        team = self.get_object()
        self.check_owner(team)
        response = super().update(request, *args, **kwargs)
        if response.status_code < 400:
            team.refresh_from_db()
        if response.status_code < 400 and team.message_group_id:
            team.message_group.name = team.name
            team.message_group.description = team.description
            team.message_group.save(update_fields=['name', 'description'])
        return response

    def destroy(self, request, *args, **kwargs):
        team = self.get_object()
        self.check_owner(team)
        chat_group = team.message_group
        team.delete()
        if chat_group:
            chat_group.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamJoinView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id):
        team = get_object_or_404(Team, pk=team_id, is_public=True)
        if TeamMembership.objects.filter(team=team, user=request.user).exists():
            return Response(
                {'error': '已经是团队成员'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if team.join_policy == Team.JOIN_CLOSED:
            return Response(
                {'error': '该团队禁止申请加入'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if team.join_policy == Team.JOIN_APPROVAL:
            join_request, created = TeamJoinRequest.objects.get_or_create(
                team=team,
                user=request.user,
                defaults={'status': TeamJoinRequest.PENDING},
            )
            if not created and join_request.status == TeamJoinRequest.REJECTED:
                join_request.status = TeamJoinRequest.PENDING
                join_request.created_at = timezone.now()
                join_request.reviewed_at = None
                join_request.save(update_fields=[
                    'status', 'created_at', 'reviewed_at',
                ])
                created = True
            if not created:
                return Response(
                    {'error': '已经提交过加入申请', 'status': join_request.status},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {'team_id': team.id, 'status': TeamJoinRequest.PENDING},
                status=status.HTTP_202_ACCEPTED,
            )
        with transaction.atomic():
            TeamMembership.objects.create(team=team, user=request.user)
            if team.message_group_id:
                ChatGroupMembership.objects.get_or_create(
                    group=team.message_group,
                    user=request.user,
                )
        return Response(
            {'team_id': team.id, 'joined': True},
            status=status.HTTP_201_CREATED,
        )


class TeamLeaveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id):
        membership = get_object_or_404(
            TeamMembership.objects.select_related('team'),
            team_id=team_id,
            user=request.user,
        )
        if membership.role == TeamMembership.OWNER:
            return Response(
                {'error': '负责人不能退出团队，请先转让负责人或删除团队'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        membership.delete()
        if membership.team.message_group_id:
            ChatGroupMembership.objects.filter(
                group=membership.team.message_group,
                user=request.user,
            ).delete()
        return Response({'left': True})


class TeamMemberListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TeamMemberSerializer

    def get_queryset(self):
        team = _team_for_member(self.kwargs['team_id'], self.request.user)
        return TeamMembership.objects.filter(team=team).select_related('user')


class TeamMemberManageView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_members')

        serializer = AddTeamMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        User = get_user_model()
        user = get_object_or_404(
            User,
            username=serializer.validated_data['username'],
            is_active=True,
        )
        membership, created = TeamMembership.objects.get_or_create(
            team=team,
            user=user,
        )
        if not created:
            return Response(
                {'error': '该用户已经是团队成员'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if team.message_group_id:
            ChatGroupMembership.objects.get_or_create(
                group=team.message_group,
                user=user,
            )
        return Response(
            TeamMemberSerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request, team_id, user_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_members')
        if user_id == team.owner_id:
            return Response(
                {'error': '不能移除团队负责人'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        deleted, _ = TeamMembership.objects.filter(
            team=team,
            user_id=user_id,
        ).delete()
        if not deleted:
            return Response(
                {'error': '该用户不是团队成员'},
                status=status.HTTP_404_NOT_FOUND,
            )
        if team.message_group_id:
            ChatGroupMembership.objects.filter(
                group=team.message_group,
                user_id=user_id,
            ).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamMemberBatchAddView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_members')
        usernames = request.data.get('usernames')
        if (
            not isinstance(usernames, list)
            or not usernames
            or len(usernames) > 250
            or any(not isinstance(username, str) or not username.strip() for username in usernames)
        ):
            return Response(
                {'error': 'usernames 必须是 1 至 250 个非空用户名组成的数组'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        usernames = set(username.strip() for username in usernames)
        User = get_user_model()
        users = list(User.objects.filter(username__in=usernames, is_active=True))
        found_usernames = {user.username for user in users}
        missing_usernames = sorted(usernames - found_usernames)
        if missing_usernames:
            return Response(
                {'error': '部分用户不存在或已停用', 'usernames': missing_usernames},
                status=status.HTTP_400_BAD_REQUEST,
            )
        users = [user for user in users if user.pk != request.user.pk]
        existing_ids = set(
            TeamMembership.objects.filter(
                team=team,
                user__in=users,
            ).values_list('user_id', flat=True)
        )
        added = [
            user for user in users
            if user.pk not in existing_ids
        ]
        with transaction.atomic():
            TeamMembership.objects.bulk_create([
                TeamMembership(team=team, user=user) for user in added
            ])
            if team.message_group_id:
                ChatGroupMembership.objects.bulk_create([
                    ChatGroupMembership(group=team.message_group, user=user)
                    for user in added
                ], ignore_conflicts=True)
        return Response({
            'added_count': len(added),
            'already_member_count': len(users) - len(added),
        }, status=status.HTTP_201_CREATED)


class TeamMemberPermissionsView(APIView):
    permission_classes = [IsAuthenticated]
    permission_fields = {
        'manage_members',
        'manage_problems',
        'manage_problem_sets',
        'manage_assignments',
        'manage_contests',
    }

    def patch(self, request, team_id, user_id):
        team = _team_for_member(team_id, request.user)
        if team.owner_id != request.user.id:
            raise PermissionDenied('只有团队负责人可以设置成员权限。')
        membership = get_object_or_404(
            TeamMembership,
            team=team,
            user_id=user_id,
        )
        if membership.role == TeamMembership.OWNER:
            return Response(
                {'error': '负责人权限不可修改'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not request.data or set(request.data) - self.permission_fields:
            return Response(
                {'error': '请求只接受 manage_members、manage_problems、manage_problem_sets、manage_assignments、manage_contests 布尔字段'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        for field, value in request.data.items():
            if not isinstance(value, bool):
                return Response(
                    {'error': f'{field} 必须是布尔值'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            setattr(membership, field, value)
        membership.save(update_fields=list(request.data))
        return Response(TeamMemberSerializer(membership).data)


class TeamJoinRequestListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TeamJoinRequestSerializer

    def get_queryset(self):
        team = _team_for_member(self.kwargs['team_id'], self.request.user)
        _require_team_permission(team, self.request.user, 'manage_members')
        return TeamJoinRequest.objects.filter(
            team=team,
            status=TeamJoinRequest.PENDING,
        ).select_related('user')


class TeamJoinRequestReviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id, request_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_members')
        decision = request.data.get('decision')
        if decision not in (TeamJoinRequest.APPROVED, TeamJoinRequest.REJECTED):
            return Response(
                {'error': 'decision 必须为 approved 或 rejected'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        join_request = get_object_or_404(
            TeamJoinRequest,
            pk=request_id,
            team=team,
            status=TeamJoinRequest.PENDING,
        )
        with transaction.atomic():
            join_request.status = decision
            join_request.reviewed_at = timezone.now()
            join_request.save(update_fields=['status', 'reviewed_at'])
            if decision == TeamJoinRequest.APPROVED:
                TeamMembership.objects.get_or_create(
                    team=team,
                    user=join_request.user,
                )
                if team.message_group_id:
                    ChatGroupMembership.objects.get_or_create(
                        group=team.message_group,
                        user=join_request.user,
                    )
        return Response(TeamJoinRequestSerializer(join_request).data)


class TeamInvitationView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_members')
        serializer = CreateInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expires_at = serializer.validated_data.get('expires_at')
        if expires_at and expires_at <= timezone.now():
            return Response(
                {'error': 'expires_at 必须是未来时间'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        invitation = TeamInvitation.objects.create(
            team=team,
            created_by=request.user,
            max_uses=serializer.validated_data['max_uses'],
            expires_at=expires_at,
            code=secrets.token_urlsafe(24),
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

    def delete(self, request, team_id, invitation_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_members')
        invitation = get_object_or_404(
            TeamInvitation,
            pk=invitation_id,
            team=team,
            revoked_at__isnull=True,
        )
        invitation.revoked_at = timezone.now()
        invitation.save(update_fields=['revoked_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamInvitationAcceptView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, code):
        with transaction.atomic():
            invitation = get_object_or_404(
                TeamInvitation.objects.select_for_update().select_related('team'),
                code=code,
            )
            if not invitation.is_usable:
                return Response(
                    {'error': '邀请已失效或使用次数已用完'},
                    status=status.HTTP_410_GONE,
                )
            if TeamMembership.objects.filter(
                team=invitation.team,
                user=request.user,
            ).exists():
                return Response(
                    {'error': '已经是团队成员'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            invitation.uses += 1
            invitation.save(update_fields=['uses'])
            TeamMembership.objects.create(
                team=invitation.team,
                user=request.user,
            )
            if invitation.team.message_group_id:
                ChatGroupMembership.objects.get_or_create(
                    group=invitation.team.message_group,
                    user=request.user,
                )
        return Response(
            {'team_id': invitation.team_id, 'joined': True},
            status=status.HTTP_201_CREATED,
        )


class TeamProblemListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TeamProblemListSerializer

    def get_queryset(self):
        team = _team_for_member(self.kwargs['team_id'], self.request.user)
        return TeamProblem.objects.filter(team=team).select_related(
            'problem',
            'copied_from',
        )


class TeamProblemCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_problems')
        serializer = TeamProblemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if 'problem_id' in data:
            problem = get_object_or_404(Problem, pk=data['problem_id'])
        else:
            cases = data['test_cases']
            if len(cases) > 2000:
                return Response(
                    {'error': '每题最多支持 2000 个测试点'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            with transaction.atomic():
                problem = Problem.objects.create(
                    title=data['title'],
                    description=data['description'],
                    difficulty=data.get('difficulty', 'Easy'),
                    time_limit_ms=data.get('time_limit_ms', 1000),
                    memory_limit_mb=data.get('memory_limit_mb', 256),
                )
                for order, case in enumerate(cases, start=1):
                    try:
                        score = int(case.get('score', 10))
                        time_limit = int(case.get('time_limit_ms', 0))
                        memory_limit = int(case.get('memory_limit_mb', 0))
                    except (TypeError, ValueError):
                        return Response(
                            {'error': f'测试点 {order} 的 score/time_limit_ms/memory_limit_mb 必须为整数'},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    if min(score, time_limit, memory_limit) < 0:
                        return Response(
                            {'error': f'测试点 {order} 的 score/time_limit_ms/memory_limit_mb 不能为负数'},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    TestCase.objects.create(
                        problem=problem,
                        order=order,
                        input_data=case['input_data'],
                        expected_output=case['expected_output'],
                        score=score,
                        time_limit_ms=time_limit,
                        memory_limit_mb=memory_limit,
                    )
        team_problem, created = TeamProblem.objects.get_or_create(
            team=team,
            problem=problem,
            defaults={'added_by': request.user},
        )
        if not created:
            return Response(
                {'error': '题目已经在团队题库中'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            TeamProblemListSerializer(team_problem).data,
            status=status.HTTP_201_CREATED,
        )


class TeamProblemListCollectionView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TeamProblemListCreateSerializer

    def get_team(self):
        return _team_for_member(self.kwargs['team_id'], self.request.user)

    def get_queryset(self):
        return TeamProblemList.objects.filter(team=self.get_team()).annotate(
            problem_count=Count('entries'),
        )

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        items = page if page is not None else queryset
        data = [{
            'id': item.id,
            'title': item.title,
            'description': item.description,
            'problem_count': item.problem_count,
            'created_at': item.created_at,
        } for item in items]
        if page is not None:
            return self.get_paginated_response(data)
        return Response(data)

    def create(self, request, *args, **kwargs):
        team = self.get_team()
        _require_team_permission(team, request.user, 'manage_problem_sets')
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        problem_list = TeamProblemList.objects.create(
            team=team,
            created_by=request.user,
            **serializer.validated_data,
        )
        return Response(
            {
                'id': problem_list.id,
                'team_id': team.id,
                'title': problem_list.title,
                'description': problem_list.description,
                'problem_count': 0,
            },
            status=status.HTTP_201_CREATED,
        )


class TeamProblemListEntryView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id, list_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_problem_sets')
        problem_list = get_object_or_404(TeamProblemList, pk=list_id, team=team)
        serializer = TeamProblemListEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        team_problem = get_object_or_404(
            TeamProblem,
            pk=serializer.validated_data['team_problem_id'],
            team=team,
        )
        entry, created = TeamProblemListEntry.objects.get_or_create(
            problem_list=problem_list,
            team_problem=team_problem,
            defaults={'order': serializer.validated_data['order']},
        )
        if not created:
            return Response(
                {'error': '题目已存在于该题单'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                'id': entry.id,
                'team_problem_id': team_problem.id,
                'problem_id': team_problem.problem_id,
                'title': team_problem.problem.title,
                'order': entry.order,
            },
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request, team_id, list_id, entry_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_problem_sets')
        entry = get_object_or_404(
            TeamProblemListEntry,
            pk=entry_id,
            problem_list_id=list_id,
            problem_list__team=team,
        )
        entry.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamProblemListDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, team_id, list_id):
        team = _team_for_member(team_id, request.user)
        problem_list = get_object_or_404(
            TeamProblemList.objects.prefetch_related(
                'entries__team_problem__problem',
            ),
            pk=list_id,
            team=team,
        )
        return Response({
            'id': problem_list.id,
            'team_id': team.id,
            'title': problem_list.title,
            'description': problem_list.description,
            'problems': [{
                'team_problem_id': entry.team_problem_id,
                'problem_id': entry.team_problem.problem_id,
                'title': entry.team_problem.problem.title,
                'order': entry.order,
            } for entry in problem_list.entries.all()],
        })

    def patch(self, request, team_id, list_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_problem_sets')
        problem_list = get_object_or_404(TeamProblemList, pk=list_id, team=team)
        serializer = TeamProblemListCreateSerializer(
            problem_list,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(problem_list, field, value)
        if serializer.validated_data:
            problem_list.save(update_fields=list(serializer.validated_data))
        return self.get(request, team_id, list_id)

    def delete(self, request, team_id, list_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_problem_sets')
        problem_list = get_object_or_404(TeamProblemList, pk=list_id, team=team)
        problem_list.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamAssignmentListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TeamAssignmentSerializer

    def get_team(self):
        return _team_for_member(self.kwargs['team_id'], self.request.user)

    def get_queryset(self):
        return TeamAssignment.objects.filter(team=self.get_team()).annotate(
            problem_count=Count('problems'),
        )

    def create(self, request, *args, **kwargs):
        team = self.get_team()
        _require_team_permission(team, request.user, 'manage_assignments')
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        problem_ids = set(data.pop('problem_ids', []))
        team_problems = TeamProblem.objects.filter(team=team, id__in=problem_ids)
        found_ids = set(team_problems.values_list('id', flat=True))
        if problem_ids - found_ids:
            return Response(
                {'error': '所有 problem_ids 必须属于当前团队题库'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            assignment = TeamAssignment.objects.create(
                team=team,
                created_by=request.user,
                **data,
            )
            TeamAssignmentProblem.objects.bulk_create([
                TeamAssignmentProblem(
                    assignment=assignment,
                    team_problem=team_problem,
                    order=index,
                )
                for index, team_problem in enumerate(team_problems, start=1)
            ])
        return Response(
            TeamAssignmentSerializer(assignment).data,
            status=status.HTTP_201_CREATED,
        )


class TeamAssignmentSubmitView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, team_id, assignment_id):
        team = _team_for_member(team_id, request.user)
        assignment = get_object_or_404(
            TeamAssignment.objects.filter(team=team),
            pk=assignment_id,
        )
        now = timezone.now()
        if assignment.starts_at and now < assignment.starts_at:
            return Response({'error': '作业尚未开始'}, status=status.HTTP_400_BAD_REQUEST)
        if assignment.due_at and now > assignment.due_at:
            return Response({'error': '作业已截止'}, status=status.HTTP_400_BAD_REQUEST)
        problem_id = request.data.get('problem_id')
        if not assignment.problems.filter(
            team_problem__problem_id=problem_id,
        ).exists():
            return Response(
                {'error': '题目不属于此作业'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from contest.views import ContestSubmitSerializer
        serializer = ContestSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if len(data['code']) > 100_000:
            return Response({'error': 'code too large'}, status=status.HTTP_400_BAD_REQUEST)
        from judge.evaluation import evaluate_submission
        from judge.models import Submission
        submission = Submission.objects.create(
            user=request.user,
            problem_id=data['problem_id'],
            language=data['language'],
            code=data['code'],
        )
        TeamAssignmentSubmission.objects.create(
            assignment=assignment,
            submission=submission,
        )
        evaluate_submission(submission)
        from judge.views import SubmissionDetailSerializer
        return Response(
            SubmissionDetailSerializer(submission).data,
            status=status.HTTP_201_CREATED,
        )


class TeamAssignmentExportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, team_id, assignment_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_assignments')
        assignment = get_object_or_404(
            TeamAssignment.objects.filter(team=team),
            pk=assignment_id,
        )
        rows = TeamAssignmentSubmission.objects.filter(
            assignment=assignment,
        ).select_related('submission', 'submission__user', 'submission__problem')
        import csv
        from django.http import HttpResponse
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="assignment-{assignment.id}-results.csv"'
        )
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(['username', 'problem', 'status', 'score', 'submitted_at'])
        for row in rows:
            submission = row.submission
            writer.writerow([
                submission.user.username if submission.user else '',
                submission.problem.title,
                submission.status,
                submission.score,
                submission.created_at.isoformat(),
            ])
        return response


class TeamContestListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, team_id):
        team = _team_for_member(team_id, request.user)
        from contest.models import Contest
        from contest.views import ContestSerializer
        contests = Contest.objects.filter(team=team).annotate(
            problem_count=Count('contest_problems'),
        ).prefetch_related('contest_problems__problem')
        return Response(
            ContestSerializer(
                contests,
                many=True,
                context={'request': request},
            ).data
        )

    def post(self, request, team_id):
        team = _team_for_member(team_id, request.user)
        _require_team_permission(team, request.user, 'manage_contests')
        serializer = TeamContestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from contest.models import Contest
        data = serializer.validated_data
        contest = Contest.objects.create(
            team=team,
            created_by=request.user,
            is_public=(data['access_type'] == Contest.ACCESS_PUBLIC),
            **data,
        )
        from contest.views import ContestSerializer
        return Response(
            ContestSerializer(
                contest,
                context={'request': request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

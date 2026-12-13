from django.conf import settings
from django.db import models


class TeamMembershipManager(models.Manager):
    def bulk_create(self, objs, **kwargs):
        memberships = super().bulk_create(objs, **kwargs)
        from .synchronization import sync_message_group_membership

        for membership in memberships:
            sync_message_group_membership(
                membership.team_id,
                membership.user_id,
                membership.role,
                joined=True,
            )
        return memberships


class Team(models.Model):
    JOIN_OPEN = 'open'
    JOIN_APPROVAL = 'approval'
    JOIN_CLOSED = 'closed'
    JOIN_POLICY_CHOICES = [
        (JOIN_OPEN, '可直接加入'),
        (JOIN_APPROVAL, '审核加入'),
        (JOIN_CLOSED, '禁止加入'),
    ]

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_public = models.BooleanField(default=True)
    join_policy = models.CharField(
        max_length=10,
        choices=JOIN_POLICY_CHOICES,
        default=JOIN_OPEN,
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='owned_teams',
    )
    message_group = models.OneToOneField(
        'message.MessageGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='team',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']

    def __str__(self):
        return self.name


class TeamMembership(models.Model):
    OWNER = 'owner'
    MEMBER = 'member'
    ROLE_CHOICES = [
        (OWNER, '负责人'),
        (MEMBER, '成员'),
    ]

    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='team_memberships',
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=MEMBER)
    manage_members = models.BooleanField(default=False)
    manage_problems = models.BooleanField(default=False)
    manage_problem_sets = models.BooleanField(default=False)
    manage_assignments = models.BooleanField(default=False)
    manage_contests = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    objects = TeamMembershipManager()

    class Meta:
        ordering = ['joined_at', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=('team', 'user'),
                name='unique_team_membership',
            ),
        ]
        indexes = [
            models.Index(fields=('user', 'team')),
        ]

    def __str__(self):
        return f'{self.team.name}: {self.user.username} ({self.role})'


class TeamJoinRequest(models.Model):
    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'
    STATUS_CHOICES = [
        (PENDING, '待审核'),
        (APPROVED, '已通过'),
        (REJECTED, '已拒绝'),
    ]

    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='join_requests',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='team_join_requests',
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=('team', 'user'),
                name='unique_team_join_request',
            ),
        ]


class TeamInvitation(models.Model):
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='invitations',
    )
    code = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='created_team_invitations',
    )
    max_uses = models.PositiveSmallIntegerField(default=1)
    uses = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def is_usable(self):
        from django.utils import timezone
        return (
            self.revoked_at is None
            and self.uses < self.max_uses
            and (self.expires_at is None or self.expires_at > timezone.now())
        )


class TeamProblem(models.Model):
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='team_problems',
    )
    problem = models.ForeignKey(
        'problems.Problem',
        on_delete=models.CASCADE,
        related_name='team_copies',
    )
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='team_problems_added',
    )
    copied_from = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='copies',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=('team', 'problem'),
                name='unique_team_problem',
            ),
        ]


class TeamProblemList(models.Model):
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='problem_lists',
    )
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='team_problem_lists_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']


class TeamProblemListEntry(models.Model):
    problem_list = models.ForeignKey(
        TeamProblemList,
        on_delete=models.CASCADE,
        related_name='entries',
    )
    team_problem = models.ForeignKey(
        TeamProblem,
        on_delete=models.CASCADE,
        related_name='list_entries',
    )
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=('problem_list', 'team_problem'),
                name='unique_team_problem_list_entry',
            ),
        ]


class TeamAssignment(models.Model):
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name='assignments',
    )
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='team_assignments_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']


class TeamAssignmentProblem(models.Model):
    assignment = models.ForeignKey(
        TeamAssignment,
        on_delete=models.CASCADE,
        related_name='problems',
    )
    team_problem = models.ForeignKey(
        TeamProblem,
        on_delete=models.CASCADE,
        related_name='assignments',
    )
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=('assignment', 'team_problem'),
                name='unique_team_assignment_problem',
            ),
        ]


class TeamAssignmentSubmission(models.Model):
    assignment = models.ForeignKey(
        TeamAssignment,
        on_delete=models.CASCADE,
        related_name='submissions',
    )
    submission = models.OneToOneField(
        'judge.Submission',
        on_delete=models.CASCADE,
        related_name='team_assignment_submission',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

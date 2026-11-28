from django.conf import settings
from django.db import models
from django.utils import timezone

from problems.models import Problem


class Contest(models.Model):
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    is_public = models.BooleanField(default=True)
    require_registration = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_contests',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_time']

    def __str__(self):
        return self.title

    @property
    def status(self):
        now = timezone.now()
        if now < self.start_time:
            return 'Upcoming'
        if now <= self.end_time:
            return 'Running'
        return 'Ended'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({'end_time': '结束时间必须晚于开始时间。'})


class ContestProblem(models.Model):
    contest = models.ForeignKey(
        Contest,
        on_delete=models.CASCADE,
        related_name='contest_problems',
    )
    problem = models.ForeignKey(
        Problem,
        on_delete=models.CASCADE,
        related_name='contest_entries',
    )
    label = models.CharField(max_length=10)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order']
        unique_together = (
            ('contest', 'problem'),
            ('contest', 'label'),
        )

    def __str__(self):
        return f'{self.contest.title} - {self.label}'


class ContestRegistration(models.Model):
    contest = models.ForeignKey(
        Contest,
        on_delete=models.CASCADE,
        related_name='registrations',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='contest_registrations',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('contest', 'user')
        ordering = ['created_at']

    def __str__(self):
        return f'{self.contest.title}: {self.user.username}'


class ContestSubmission(models.Model):
    contest = models.ForeignKey(
        Contest,
        on_delete=models.CASCADE,
        related_name='contest_submissions',
    )
    contest_problem = models.ForeignKey(
        ContestProblem,
        on_delete=models.CASCADE,
        related_name='submissions',
    )
    submission = models.OneToOneField(
        'judge.Submission',
        on_delete=models.CASCADE,
        related_name='contest_submission',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

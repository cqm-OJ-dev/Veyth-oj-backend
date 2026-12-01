from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DefaultUserAdmin
from django.contrib import messages
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import User, UserLoginSession


@admin.register(User)
class UserAdmin(DefaultUserAdmin):
    actions = ['revoke_login_sessions']
    fieldsets = DefaultUserAdmin.fieldsets + (
        (_('OJ 信息'), {
            'fields': (
                'nickname',
                'avatar',
                'bio',
                'school',
                'organization',
                'country',
                'rating',
                'solved_count',
                'submission_count',
                'accepted_count',
                'score',
                'last_submission_at',
                'is_banned',
            ),
        }),
    )
    list_display = (
        'id',
        'username',
        'email',
        'nickname',
        'rating',
        'solved_count',
        'submission_count',
        'accepted_count',
        'is_banned',
        'is_staff',
        'active_login_sessions',
    )
    search_fields = ('username', 'email', 'nickname')

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _active_login_sessions=Count(
                'login_sessions',
                filter=Q(
                    login_sessions__revoked_at__isnull=True,
                    login_sessions__expires_at__gt=timezone.now(),
                ),
            ),
        )

    @admin.display(description='有效会话数', ordering='_active_login_sessions')
    def active_login_sessions(self, obj):
        return obj._active_login_sessions

    @admin.action(
        description='注销所选用户的所有有效会话',
        permissions=['change'],
    )
    def revoke_login_sessions(self, request, queryset):
        revoked_count = UserLoginSession.objects.filter(
            user__in=queryset,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        ).update(revoked_at=timezone.now())
        self.message_user(
            request,
            f'已注销 {revoked_count} 个登录会话。',
            messages.SUCCESS,
        )

import secrets
import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.crypto import salted_hmac


class User(AbstractUser):
    # 保留 AbstractUser 的所有默认字段：username / password / email / first_name / last_name / is_staff / is_active / date_joined / last_login / is_superuser
    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = ['email']

    nickname = models.CharField('昵称', max_length=150, blank=True)
    avatar = models.URLField('头像URL', blank=True)
    bio = models.TextField('个人简介', blank=True)
    school = models.CharField('学校', max_length=100, blank=True)
    organization = models.CharField('机构', max_length=100, blank=True)
    country = models.CharField('国家/地区', max_length=50, blank=True)
    rating = models.IntegerField('OJ 评分', default=1500)
    solved_count = models.PositiveIntegerField('已解决题目数', default=0)
    submission_count = models.PositiveIntegerField('提交次数', default=0)
    accepted_count = models.PositiveIntegerField('通过次数', default=0)
    score = models.PositiveIntegerField('估值', default=0)
    last_submission_at = models.DateTimeField('最近提交时间', null=True, blank=True)
    is_banned = models.BooleanField('已封禁', default=False)
    is_system_user = models.BooleanField('系统用户', default=False)
    system_api_token_salt = models.CharField(
        '系统 API Token 盐值',
        max_length=64,
        blank=True,
        editable=False,
    )

    @property
    def system_api_token(self):
        if not self.is_system_user or not self.pk or not self.system_api_token_salt:
            return ''
        digest = salted_hmac(
            'user.system_api_token',
            f'{self.pk}:{self.system_api_token_salt}',
            algorithm='sha256',
        ).hexdigest()
        return f'system_{self.pk}_{digest}'

    def save(self, *args, **kwargs):
        update_fields = kwargs.get('update_fields')
        changed_fields = set(update_fields or ())
        if self.is_system_user:
            self.is_active = False
            if not self.system_api_token_salt:
                self.system_api_token_salt = secrets.token_urlsafe(32)
        else:
            self.system_api_token_salt = ''

        if update_fields is not None and changed_fields.intersection({
            'is_system_user',
            'is_active',
            'system_api_token_salt',
        }):
            kwargs['update_fields'] = changed_fields | {
                'is_active',
                'system_api_token_salt',
            }
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = '用户'
        verbose_name_plural = '用户'


class UserSettings(models.Model):
    THEME_CHOICES = [
        ('system', '跟随系统'),
        ('light', '浅色'),
        ('dark', '深色'),
    ]
    LANGUAGE_CHOICES = [
        ('zh-hans', '简体中文'),
        ('en', 'English'),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='settings',
    )
    theme = models.CharField(
        '界面主题',
        max_length=10,
        choices=THEME_CHOICES,
        default='system',
    )
    language = models.CharField(
        '界面语言',
        max_length=10,
        choices=LANGUAGE_CHOICES,
        default='zh-hans',
    )
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '用户设置'
        verbose_name_plural = '用户设置'

    def __str__(self):
        return f'{self.user.username} 的设置'


class UserLoginSession(models.Model):
    session_id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='login_sessions',
    )
    created_at = models.DateTimeField('登录时间', auto_now_add=True)
    expires_at = models.DateTimeField('过期时间')
    revoked_at = models.DateTimeField('注销时间', null=True, blank=True)

    class Meta:
        verbose_name = '用户登录会话'
        verbose_name_plural = '用户登录会话'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=('user', 'revoked_at', 'expires_at')),
        ]

    def __str__(self):
        return f'{self.user.username} - {self.session_id}'

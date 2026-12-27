from hmac import compare_digest

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import User, UserLoginSession


class SystemApiTokenAuthentication(BaseAuthentication):
    keyword = 'System'

    def authenticate(self, request):
        authorization = request.headers.get('Authorization', '').split()
        if not authorization or authorization[0].lower() != self.keyword.lower():
            return None
        if len(authorization) != 2:
            raise AuthenticationFailed('系统 API Token 格式无效。')

        token = authorization[1]
        try:
            prefix, user_id, _ = token.split('_', 2)
            if (
                prefix != 'system'
                or not user_id.isdecimal()
                or len(user_id) > 20
            ):
                raise ValueError
            user = User.objects.get(
                pk=int(user_id),
                is_system_user=True,
            )
        except (OverflowError, ValueError, User.DoesNotExist):
            raise AuthenticationFailed('系统 API Token 无效。')

        if not compare_digest(user.system_api_token, token):
            raise AuthenticationFailed('系统 API Token 无效。')
        return user, token

    def authenticate_header(self, request):
        return self.keyword


class SessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        session_id = validated_token.get('sid')
        if not session_id or not UserLoginSession.objects.filter(
            session_id=session_id,
            user=user,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        ).exists():
            raise AuthenticationFailed(
                '登录会话已注销或过期，请重新登录。',
                code='session_invalid',
            )
        return user

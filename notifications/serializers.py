from rest_framework import serializers

from .models import Notification, NotificationRecipient


class NotificationRecipientSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    title = serializers.CharField(source='notification.title', read_only=True)
    body = serializers.CharField(source='notification.body', read_only=True)
    link = serializers.CharField(source='notification.link', read_only=True)
    sender = serializers.CharField(
        source='notification.sender.username',
        read_only=True,
        allow_null=True,
    )
    sent_at = serializers.DateTimeField(
        source='notification.created_at',
        read_only=True,
    )
    is_read = serializers.SerializerMethodField()

    class Meta:
        model = NotificationRecipient
        fields = [
            'id',
            'user_id',
            'username',
            'title',
            'body',
            'link',
            'sender',
            'sent_at',
            'created_at',
            'read_at',
            'is_read',
        ]

    def get_is_read(self, obj):
        return obj.read_at is not None


class AdminSendNotificationSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    body = serializers.CharField()
    link = serializers.URLField(required=False, allow_blank=True)
    user_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        max_length=10000,
    )
    usernames = serializers.ListField(
        child=serializers.CharField(max_length=150, allow_blank=False),
        required=False,
        max_length=10000,
    )

    def validate_user_ids(self, user_ids):
        return list(dict.fromkeys(user_ids))

    def validate_usernames(self, usernames):
        normalized = [username.strip() for username in usernames]
        if any(not username for username in normalized):
            raise serializers.ValidationError('用户名不能为空。')
        return list(dict.fromkeys(normalized))

    def validate(self, attrs):
        if not attrs.get('user_ids') and not attrs.get('usernames'):
            raise serializers.ValidationError(
                {'user_ids': '请至少提供一个 user_id 或 username。'}
            )
        return attrs


class AdminNotificationRecipientSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = NotificationRecipient
        fields = ['id', 'user_id', 'username', 'read_at', 'created_at']


class AdminNotificationSummarySerializer(serializers.ModelSerializer):
    sender = serializers.CharField(
        source='sender.username',
        read_only=True,
        allow_null=True,
    )
    recipient_count = serializers.IntegerField(read_only=True)
    unread_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Notification
        fields = [
            'id',
            'title',
            'body',
            'link',
            'sender',
            'created_at',
            'recipient_count',
            'unread_count',
        ]

from rest_framework import serializers

from .models import (
    Conversation,
    GroupMembership,
    GroupMessage,
    Message,
    MessageGroup,
)


class SendMessageSerializer(serializers.Serializer):
    recipient_id = serializers.IntegerField(min_value=1, required=False)
    recipient_username = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=False,
        trim_whitespace=True,
    )
    body = serializers.CharField(
        max_length=10000,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate(self, attrs):
        has_recipient_id = 'recipient_id' in attrs
        has_recipient_username = 'recipient_username' in attrs
        if has_recipient_id == has_recipient_username:
            raise serializers.ValidationError(
                'recipient_id 和 recipient_username 必须且只能提供一个。'
            )
        return attrs


class MessageSerializer(serializers.ModelSerializer):
    sender_id = serializers.IntegerField(read_only=True)
    sender_username = serializers.CharField(
        source='sender.username',
        read_only=True,
    )
    sender_nickname = serializers.CharField(
        source='sender.nickname',
        read_only=True,
    )

    class Meta:
        model = Message
        fields = [
            'id',
            'conversation_id',
            'sender_id',
            'sender_username',
            'sender_nickname',
            'body',
            'created_at',
            'read_at',
        ]
        read_only_fields = fields


class ConversationSerializer(serializers.ModelSerializer):
    peer = serializers.SerializerMethodField()
    latest_message = serializers.CharField(
        source='latest_message_body',
        read_only=True,
        allow_null=True,
    )
    latest_message_at = serializers.DateTimeField(read_only=True, allow_null=True)
    unread_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Conversation
        fields = [
            'id',
            'peer',
            'latest_message',
            'latest_message_at',
            'unread_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_peer(self, conversation):
        peer = conversation.other_user(self.context['request'].user)
        if peer is None:
            return None
        return {
            'id': peer.id,
            'username': peer.username,
            'nickname': peer.nickname,
            'avatar': peer.avatar,
        }


class GroupMemberSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source='user.id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    nickname = serializers.CharField(source='user.nickname', read_only=True)
    avatar = serializers.CharField(source='user.avatar', read_only=True)

    class Meta:
        model = GroupMembership
        fields = ['id', 'username', 'nickname', 'avatar', 'role', 'joined_at']
        read_only_fields = fields


class MessageGroupSerializer(serializers.ModelSerializer):
    member_count = serializers.IntegerField(read_only=True)
    members = GroupMemberSerializer(
        source='memberships',
        many=True,
        read_only=True,
    )

    class Meta:
        model = MessageGroup
        fields = [
            'id',
            'name',
            'description',
            'owner',
            'member_count',
            'members',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'owner', 'member_count', 'members', 'created_at', 'updated_at']

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('群组名称不能为空。')
        return value


class GroupCreateSerializer(serializers.ModelSerializer):
    member_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    member_usernames = serializers.ListField(
        child=serializers.CharField(max_length=150, trim_whitespace=True),
        required=False,
        default=list,
    )

    class Meta:
        model = MessageGroup
        fields = ['name', 'description', 'member_ids', 'member_usernames']

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('群组名称不能为空。')
        return value


class GroupMemberUpdateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, required=False)
    username = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate(self, attrs):
        if ('user_id' in attrs) == ('username' in attrs):
            raise serializers.ValidationError(
                'user_id 和 username 必须且只能提供一个。'
            )
        return attrs


class GroupMessageSerializer(serializers.ModelSerializer):
    sender_id = serializers.IntegerField(read_only=True)
    sender_username = serializers.CharField(
        source='sender.username',
        read_only=True,
    )
    sender_nickname = serializers.CharField(
        source='sender.nickname',
        read_only=True,
    )

    class Meta:
        model = GroupMessage
        fields = [
            'id',
            'group',
            'sender_id',
            'sender_username',
            'sender_nickname',
            'body',
            'created_at',
        ]
        read_only_fields = fields


class SendGroupMessageSerializer(serializers.Serializer):
    body = serializers.CharField(
        max_length=10000,
        allow_blank=False,
        trim_whitespace=True,
    )

from rest_framework import serializers

from .models import Conversation, Message


class SendMessageSerializer(serializers.Serializer):
    recipient_id = serializers.IntegerField(min_value=1)
    body = serializers.CharField(
        max_length=10000,
        allow_blank=False,
        trim_whitespace=True,
    )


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

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Conversation, Message
from .serializers import (
    ConversationSerializer,
    MessageSerializer,
    SendMessageSerializer,
)


def _user_conversations(user):
    latest_message = Message.objects.filter(
        conversation=OuterRef('pk'),
    ).order_by('-created_at', '-id')
    return Conversation.objects.filter(
        Q(user_one=user) | Q(user_two=user),
    ).select_related(
        'user_one',
        'user_two',
    ).annotate(
        latest_message_body=Subquery(latest_message.values('body')[:1]),
        latest_message_at=Subquery(latest_message.values('created_at')[:1]),
        unread_count=Count(
            'messages',
            filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender=user),
        ),
    ).order_by('-latest_message_at', '-updated_at', '-id')


class ConversationListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ConversationSerializer

    def get_queryset(self):
        return _user_conversations(self.request.user)


class SendMessageView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SendMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        User = get_user_model()
        recipient_lookup = (
            {'pk': data['recipient_id']}
            if 'recipient_id' in data
            else {'username': data['recipient_username']}
        )
        recipient = get_object_or_404(
            User,
            **recipient_lookup,
            is_active=True,
        )
        if recipient.pk == request.user.pk:
            return Response(
                {'error': '不能给自己发送私信'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            conversation, _ = Conversation.get_or_create_between(
                request.user,
                recipient,
            )
            message = Message.objects.create(
                conversation=conversation,
                sender=request.user,
                body=data['body'],
            )
            conversation.save(update_fields=['updated_at'])

        return Response(
            MessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )


class ConversationMessageListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MessageSerializer

    def get_queryset(self):
        conversation = get_object_or_404(
            Conversation.objects.filter(
                Q(user_one=self.request.user) | Q(user_two=self.request.user),
            ),
            pk=self.kwargs['conversation_id'],
        )
        return Message.objects.filter(
            conversation=conversation,
        ).select_related('sender')


class ConversationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id):
        conversation = get_object_or_404(
            Conversation.objects.filter(
                Q(user_one=request.user) | Q(user_two=request.user),
            ),
            pk=conversation_id,
        )
        updated_count = Message.objects.filter(
            conversation=conversation,
            read_at__isnull=True,
        ).exclude(sender=request.user).update(read_at=timezone.now())
        return Response({'marked_read': updated_count})


class UnreadMessageCountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        count = Message.objects.filter(
            conversation__in=_user_conversations(request.user).values('pk'),
            read_at__isnull=True,
        ).exclude(sender=request.user).count()
        return Response({'unread_count': count})

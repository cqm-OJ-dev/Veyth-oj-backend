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
from .models import GroupMembership, GroupMessage, MessageGroup
from .serializers import (
    ConversationSerializer,
    GroupCreateSerializer,
    GroupMemberUpdateSerializer,
    GroupMessageSerializer,
    MessageGroupSerializer,
    MessageSerializer,
    SendMessageSerializer,
    SendGroupMessageSerializer,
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


def _group_membership(group, user):
    return get_object_or_404(
        GroupMembership,
        group=group,
        user=user,
    )


def _resolve_group_member(serializer_data):
    User = get_user_model()
    lookup = (
        {'pk': serializer_data['user_id']}
        if 'user_id' in serializer_data
        else {'username': serializer_data['username']}
    )
    return get_object_or_404(User, **lookup, is_active=True)


class MessageGroupListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return GroupCreateSerializer
        return MessageGroupSerializer

    def get_queryset(self):
        return MessageGroup.objects.filter(
            memberships__user=self.request.user,
        ).annotate(
            member_count=Count('memberships'),
        ).prefetch_related(
            'memberships__user',
        ).distinct()

    def create(self, request, *args, **kwargs):
        serializer = GroupCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        User = get_user_model()
        member_ids = set(data.get('member_ids', []))
        member_ids.update(
            User.objects.filter(
                username__in=data.get('member_usernames', []),
                is_active=True,
            ).values_list('id', flat=True),
        )
        member_ids.discard(request.user.id)

        users = User.objects.filter(id__in=member_ids, is_active=True)
        found_ids = set(users.values_list('id', flat=True))
        missing_ids = sorted(member_ids - found_ids)
        missing_usernames = sorted(
            set(data.get('member_usernames', []))
            - set(users.values_list('username', flat=True))
        )
        if missing_ids or missing_usernames:
            return Response(
                {
                    'error': '部分群成员不存在或已停用',
                    'missing_user_ids': missing_ids,
                    'missing_usernames': missing_usernames,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            group = MessageGroup.objects.create(
                name=data['name'],
                description=data.get('description', ''),
                owner=request.user,
            )
            GroupMembership.objects.create(
                group=group,
                user=request.user,
                role=GroupMembership.ROLE_OWNER,
            )
            GroupMembership.objects.bulk_create([
                GroupMembership(group=group, user=user)
                for user in users
            ])

        result = MessageGroup.objects.annotate(
            member_count=Count('memberships'),
        ).prefetch_related('memberships__user').get(pk=group.pk)
        return Response(
            MessageGroupSerializer(result, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class MessageGroupDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MessageGroupSerializer

    def get_queryset(self):
        return MessageGroup.objects.filter(
            memberships__user=self.request.user,
        ).annotate(member_count=Count('memberships')).prefetch_related(
            'memberships__user',
        ).distinct()

    def update(self, request, *args, **kwargs):
        group = self.get_object()
        if group.owner_id != request.user.id:
            return Response(
                {'error': '只有群主可以修改群组'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        group = self.get_object()
        if group.owner_id != request.user.id:
            return Response(
                {'error': '只有群主可以解散群组'},
                status=status.HTTP_403_FORBIDDEN,
            )
        group.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class GroupMemberView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, group_id):
        group = get_object_or_404(
            MessageGroup,
            pk=group_id,
            memberships__user=request.user,
        )
        membership = _group_membership(group, request.user)
        if membership.role != GroupMembership.ROLE_OWNER:
            return Response(
                {'error': '只有群主可以添加成员'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = GroupMemberUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = _resolve_group_member(serializer.validated_data)
        if member.pk == request.user.pk:
            return Response(
                {'error': '群主已经是群成员'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _, created = GroupMembership.objects.get_or_create(
            group=group,
            user=member,
        )
        if not created:
            return Response(
                {'error': '该用户已经是群成员'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        group.save(update_fields=['updated_at'])
        return Response(
            {
                'group_id': group.id,
                'user_id': member.id,
                'username': member.username,
                'joined': True,
            },
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request, group_id):
        group = get_object_or_404(
            MessageGroup,
            pk=group_id,
            memberships__user=request.user,
        )
        owner_membership = _group_membership(group, request.user)
        if owner_membership.role != GroupMembership.ROLE_OWNER:
            return Response(
                {'error': '只有群主可以移除成员'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = GroupMemberUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = _resolve_group_member(serializer.validated_data)
        if member.pk == request.user.pk:
            return Response(
                {'error': '群主不能移除自己；请解散群组或使用退出接口'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        deleted, _ = GroupMembership.objects.filter(
            group=group,
            user=member,
        ).delete()
        if not deleted:
            return Response(
                {'error': '该用户不是群成员'},
                status=status.HTTP_404_NOT_FOUND,
            )
        group.save(update_fields=['updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class GroupLeaveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, group_id):
        group = get_object_or_404(
            MessageGroup,
            pk=group_id,
            memberships__user=request.user,
        )
        membership = _group_membership(group, request.user)
        if membership.role == GroupMembership.ROLE_OWNER:
            return Response(
                {'error': '群主不能退出群组，请解散群组'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        membership.delete()
        return Response({'left': True})


class GroupMessageListSendView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return SendGroupMessageSerializer
        return GroupMessageSerializer

    def get_group(self):
        return get_object_or_404(
            MessageGroup,
            pk=self.kwargs['group_id'],
            memberships__user=self.request.user,
        )

    def get_queryset(self):
        group = self.get_group()
        return GroupMessage.objects.filter(
            group=group,
        ).select_related('sender')

    def create(self, request, *args, **kwargs):
        group = self.get_group()
        serializer = SendGroupMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = GroupMessage.objects.create(
            group=group,
            sender=request.user,
            body=serializer.validated_data['body'],
        )
        group.save(update_fields=['updated_at'])
        return Response(
            GroupMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )


class GroupReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, group_id):
        group = get_object_or_404(
            MessageGroup,
            pk=group_id,
            memberships__user=request.user,
        )
        membership = _group_membership(group, request.user)
        now = timezone.now()
        membership.last_read_at = now
        membership.save(update_fields=['last_read_at'])
        return Response({'marked_read_at': now})


class GroupUnreadCountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        memberships = GroupMembership.objects.filter(
            user=request.user,
        ).select_related('group')
        unread_count = 0
        for membership in memberships:
            messages = GroupMessage.objects.filter(group=membership.group).exclude(
                sender=request.user,
            )
            if membership.last_read_at is not None:
                messages = messages.filter(created_at__gt=membership.last_read_at)
            unread_count += messages.count()
        return Response({'unread_count': unread_count})

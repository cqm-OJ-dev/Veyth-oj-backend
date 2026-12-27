from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification, NotificationRecipient
from .serializers import (
    AdminNotificationRecipientSerializer,
    AdminNotificationSummarySerializer,
    AdminSendNotificationSerializer,
    NotificationRecipientSerializer,
)


class NotificationInboxView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationRecipientSerializer

    def get_queryset(self):
        queryset = NotificationRecipient.objects.filter(
            user=self.request.user,
        ).select_related('notification', 'notification__sender')
        unread = self.request.query_params.get('unread')
        if unread == 'true':
            queryset = queryset.filter(read_at__isnull=True)
        elif unread == 'false':
            queryset = queryset.filter(read_at__isnull=False)
        return queryset


class NotificationUnreadCountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        count = NotificationRecipient.objects.filter(
            user=request.user,
            read_at__isnull=True,
        ).count()
        return Response({'unread_count': count})


class NotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, recipient_id):
        recipient = get_object_or_404(
            NotificationRecipient,
            pk=recipient_id,
            user=request.user,
        )
        if recipient.read_at is None:
            recipient.read_at = timezone.now()
            recipient.save(update_fields=['read_at'])
        return Response({
            'id': recipient.id,
            'is_read': True,
            'read_at': recipient.read_at,
        })


class NotificationReadAllView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        updated = NotificationRecipient.objects.filter(
            user=request.user,
            read_at__isnull=True,
        ).update(read_at=timezone.now())
        return Response({'marked_read': updated})


class NotificationDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, recipient_id):
        recipient = get_object_or_404(
            NotificationRecipient,
            pk=recipient_id,
            user=request.user,
        )
        recipient.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminSendNotificationView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        serializer = AdminSendNotificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        User = get_user_model()
        requested_ids = data.get('user_ids', [])
        requested_usernames = data.get('usernames', [])
        users = User.objects.filter(
            Q(id__in=requested_ids)
            | Q(username__in=requested_usernames),
            is_active=True,
        )
        users_by_id = {user.id: user for user in users}
        found_usernames = {user.username for user in users_by_id.values()}
        missing_ids = sorted(set(requested_ids) - set(users_by_id))
        missing_usernames = sorted(set(requested_usernames) - found_usernames)
        if missing_ids or missing_usernames:
            error = {'error': '部分用户不存在或已停用'}
            if missing_ids:
                error['user_ids'] = missing_ids
            if missing_usernames:
                error['usernames'] = missing_usernames
            return Response(
                error,
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            notification = Notification.objects.create(
                title=data['title'],
                body=data['body'],
                link=data.get('link', ''),
                sender=request.user,
            )
            NotificationRecipient.objects.bulk_create([
                NotificationRecipient(notification=notification, user=user)
                for user in users_by_id.values()
            ])

        return Response(
            {
                'id': notification.id,
                'title': notification.title,
                'recipient_count': len(users_by_id),
                'created_at': notification.created_at,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminNotificationListView(generics.ListAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = AdminNotificationRecipientSerializer

    def get_queryset(self):
        notification = get_object_or_404(
            Notification,
            pk=self.kwargs['notification_id'],
        )
        return notification.recipients.select_related('user').order_by('user_id')


class AdminNotificationSummaryView(generics.ListAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = AdminNotificationSummarySerializer

    def get_queryset(self):
        return Notification.objects.annotate(
            recipient_count=Count('recipients', distinct=True),
            unread_count=Count(
                'recipients',
                filter=Q(recipients__read_at__isnull=True),
                distinct=True,
            ),
        ).order_by('-created_at')

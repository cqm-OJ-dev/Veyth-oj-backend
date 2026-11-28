from django.urls import path

from .views import (
    AdminNotificationListView,
    AdminNotificationSummaryView,
    AdminSendNotificationView,
    NotificationDeleteView,
    NotificationInboxView,
    NotificationReadAllView,
    NotificationReadView,
    NotificationUnreadCountView,
)

app_name = 'notifications'

urlpatterns = [
    path('', NotificationInboxView.as_view(), name='inbox'),
    path('unread-count/', NotificationUnreadCountView.as_view(), name='unread-count'),
    path('read-all/', NotificationReadAllView.as_view(), name='read-all'),
    path('<int:recipient_id>/read/', NotificationReadView.as_view(), name='read'),
    path('<int:recipient_id>/', NotificationDeleteView.as_view(), name='delete'),
    path('admin/send/', AdminSendNotificationView.as_view(), name='admin-send'),
    path('admin/', AdminNotificationSummaryView.as_view(), name='admin-list'),
    path(
        'admin/<int:notification_id>/recipients/',
        AdminNotificationListView.as_view(),
        name='admin-recipients',
    ),
]

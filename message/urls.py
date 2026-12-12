from django.urls import path

from .views import (
    ConversationListView,
    ConversationMessageListView,
    ConversationReadView,
    GroupLeaveView,
    GroupMemberView,
    GroupMessageListSendView,
    GroupReadView,
    GroupUnreadCountView,
    MessageGroupDetailView,
    MessageGroupListCreateView,
    SendMessageView,
    UnreadMessageCountView,
)

app_name = 'message'

urlpatterns = [
    path('', ConversationListView.as_view(), name='conversation-list'),
    path('send/', SendMessageView.as_view(), name='send'),
    path('unread-count/', UnreadMessageCountView.as_view(), name='unread-count'),
    path('groups/', MessageGroupListCreateView.as_view(), name='group-list-create'),
    path(
        'groups/unread-count/',
        GroupUnreadCountView.as_view(),
        name='group-unread-count',
    ),
    path(
        'groups/<int:pk>/',
        MessageGroupDetailView.as_view(),
        name='group-detail',
    ),
    path(
        'groups/<int:group_id>/members/',
        GroupMemberView.as_view(),
        name='group-members',
    ),
    path(
        'groups/<int:group_id>/leave/',
        GroupLeaveView.as_view(),
        name='group-leave',
    ),
    path(
        'groups/<int:group_id>/messages/',
        GroupMessageListSendView.as_view(),
        name='group-messages',
    ),
    path(
        'groups/<int:group_id>/read/',
        GroupReadView.as_view(),
        name='group-read',
    ),
    path(
        'conversations/<int:conversation_id>/',
        ConversationMessageListView.as_view(),
        name='conversation-messages',
    ),
    path(
        'conversations/<int:conversation_id>/read/',
        ConversationReadView.as_view(),
        name='conversation-read',
    ),
]

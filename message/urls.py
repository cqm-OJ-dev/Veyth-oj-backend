from django.urls import path

from .views import (
    ConversationListView,
    ConversationMessageListView,
    ConversationReadView,
    SendMessageView,
    UnreadMessageCountView,
)

app_name = 'message'

urlpatterns = [
    path('', ConversationListView.as_view(), name='conversation-list'),
    path('send/', SendMessageView.as_view(), name='send'),
    path('unread-count/', UnreadMessageCountView.as_view(), name='unread-count'),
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

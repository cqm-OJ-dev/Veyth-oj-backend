from django.contrib import admin

from .models import (
    Conversation,
    GroupMembership,
    GroupMessage,
    Message,
    MessageGroup,
)


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ('sender', 'body', 'created_at', 'read_at')
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('id', 'user_one', 'user_two', 'created_at', 'updated_at')
    search_fields = (
        'user_one__username',
        'user_two__username',
        'user_one__email',
        'user_two__email',
    )
    inlines = [MessageInline]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'conversation', 'sender', 'created_at', 'read_at')
    search_fields = ('sender__username', 'body')
    readonly_fields = ('conversation', 'sender', 'body', 'created_at', 'read_at')

    def has_add_permission(self, request):
        return False


class GroupMembershipInline(admin.TabularInline):
    model = GroupMembership
    extra = 0
    readonly_fields = ('joined_at', 'last_read_at')


@admin.register(MessageGroup)
class MessageGroupAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'owner', 'created_at', 'updated_at')
    search_fields = ('name', 'description', 'owner__username')
    inlines = [GroupMembershipInline]


@admin.register(GroupMessage)
class GroupMessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'group', 'sender', 'created_at')
    search_fields = ('group__name', 'sender__username', 'body')
    readonly_fields = ('group', 'sender', 'body', 'created_at')

    def has_add_permission(self, request):
        return False

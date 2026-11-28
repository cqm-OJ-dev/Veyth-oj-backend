from django.contrib import admin

from .models import Notification, NotificationRecipient


class NotificationRecipientInline(admin.TabularInline):
    model = NotificationRecipient
    extra = 0
    readonly_fields = ('user', 'read_at', 'created_at')
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'sender', 'recipient_count', 'created_at')
    search_fields = ('title', 'body', 'sender__username')
    readonly_fields = ('sender', 'created_at')
    inlines = (NotificationRecipientInline,)

    @admin.display(description='接收人数')
    def recipient_count(self, obj):
        return obj.recipients.count()

    def has_add_permission(self, request):
        return False


@admin.register(NotificationRecipient)
class NotificationRecipientAdmin(admin.ModelAdmin):
    list_display = ('notification', 'user', 'read_at', 'created_at')
    list_filter = ('read_at', 'created_at')
    search_fields = ('notification__title', 'user__username', 'user__email')
    readonly_fields = ('notification', 'user', 'read_at', 'created_at')

    def has_add_permission(self, request):
        return False

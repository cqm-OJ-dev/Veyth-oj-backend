from django.conf import settings
from django.db import models


class Notification(models.Model):
    title = models.CharField(max_length=200)
    body = models.TextField()
    link = models.URLField(blank=True)
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_notifications',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class NotificationRecipient(models.Model):
    notification = models.ForeignKey(
        Notification,
        on_delete=models.CASCADE,
        related_name='recipients',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=('notification', 'user'),
                name='unique_notification_recipient',
            ),
        ]
        indexes = [
            models.Index(fields=('user', 'read_at', '-created_at')),
        ]

    def __str__(self):
        return f'{self.notification.title} → {self.user.username}'

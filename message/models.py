from django.conf import settings
from django.db import models
from django.db.models import Q


class Conversation(models.Model):
    user_one = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='direct_conversations_one',
    )
    user_two = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='direct_conversations_two',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=('user_one', 'user_two'),
                name='unique_direct_conversation_pair',
            ),
            models.CheckConstraint(
                condition=~Q(user_one=models.F('user_two')),
                name='direct_conversation_users_differ',
            ),
        ]

    @classmethod
    def get_or_create_between(cls, first_user, second_user):
        user_one, user_two = sorted((first_user, second_user), key=lambda user: user.pk)
        return cls.objects.get_or_create(user_one=user_one, user_two=user_two)

    def includes(self, user):
        return user.pk in (self.user_one_id, self.user_two_id)

    def other_user(self, user):
        if user.pk == self.user_one_id:
            return self.user_two
        if user.pk == self.user_two_id:
            return self.user_one
        return None

    def __str__(self):
        return f'{self.user_one} ↔ {self.user_two}'


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_direct_messages',
    )
    body = models.TextField(max_length=10000)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=('conversation', '-created_at', '-id')),
            models.Index(fields=('conversation', 'read_at')),
        ]

    def __str__(self):
        return f'Message #{self.pk} in conversation #{self.conversation_id}'


class MessageGroup(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='owned_message_groups',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']

    def __str__(self):
        return self.name


class GroupMembership(models.Model):
    ROLE_OWNER = 'owner'
    ROLE_MEMBER = 'member'
    ROLE_CHOICES = [
        (ROLE_OWNER, '群主'),
        (ROLE_MEMBER, '成员'),
    ]

    group = models.ForeignKey(
        MessageGroup,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='message_group_memberships',
    )
    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
        default=ROLE_MEMBER,
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=('group', 'user'),
                name='unique_message_group_membership',
            ),
        ]
        ordering = ['joined_at', 'id']

    def __str__(self):
        return f'{self.group.name}: {self.user.username} ({self.role})'


class GroupMessage(models.Model):
    group = models.ForeignKey(
        MessageGroup,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_group_messages',
    )
    body = models.TextField(max_length=10000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=('group', '-created_at', '-id')),
        ]

    def __str__(self):
        return f'GroupMessage #{self.pk} in {self.group.name}'

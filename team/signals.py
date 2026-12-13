from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import TeamMembership
from .synchronization import sync_message_group_membership


@receiver(post_save, sender=TeamMembership)
def add_message_group_membership(sender, instance, **kwargs):
    sync_message_group_membership(
        instance.team_id,
        instance.user_id,
        instance.role,
        joined=True,
    )


@receiver(post_delete, sender=TeamMembership)
def remove_message_group_membership(sender, instance, **kwargs):
    sync_message_group_membership(
        instance.team_id,
        instance.user_id,
        instance.role,
        joined=False,
    )

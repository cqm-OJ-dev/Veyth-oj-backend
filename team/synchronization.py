def sync_message_group_membership(team_id, user_id, role, joined):
    from message.models import GroupMembership

    from .models import Team, TeamMembership

    group_id = Team.objects.filter(pk=team_id).values_list(
        'message_group_id',
        flat=True,
    ).first()
    if group_id is None:
        return

    if not joined:
        GroupMembership.objects.filter(
            group_id=group_id,
            user_id=user_id,
        ).delete()
        return

    group_role = (
        GroupMembership.ROLE_OWNER
        if role == TeamMembership.OWNER
        else GroupMembership.ROLE_MEMBER
    )
    membership, created = GroupMembership.objects.get_or_create(
        group_id=group_id,
        user_id=user_id,
        defaults={'role': group_role},
    )
    if not created and group_role == GroupMembership.ROLE_OWNER:
        membership.role = group_role
        membership.save(update_fields=['role'])

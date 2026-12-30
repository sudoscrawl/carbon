import discord

from app.db.models.case_logs import CaseLog
from app.i18n.marker import _
from app.utils.confs.enums import ActionType

# The permission each action needs, so nobody can undo what they couldn't do.
CASE_PERMISSIONS = {
    ActionType.BAN: "ban_members",
    ActionType.UNBAN: "ban_members",
    ActionType.KICK: "kick_members",
    ActionType.TIMEOUT: "moderate_members",
    ActionType.WARN: "manage_messages",
}


def case_refusal(interaction: discord.Interaction, case: CaseLog) -> str | None:
    """Why this moderator may not change a case, or None if they may."""
    assert interaction.guild is not None
    assert isinstance(interaction.user, discord.Member)

    if interaction.user.id == interaction.guild.owner_id:
        return None
    if case.target_id == interaction.user.id:
        return _("You can't change a case about yourself.")
    permissions = interaction.user.guild_permissions
    if not getattr(permissions, CASE_PERMISSIONS[case.action_type]):
        return _("You don't have the required permissions to change this case.")
    return None

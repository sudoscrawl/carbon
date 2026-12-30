import discord
from discord import app_commands
from discord.ext import commands

from app.bot import Carbon
from app.i18n.marker import _
from app.services.commands.cases import CaseService
from app.services.commands.moderation import ModCmdService
from app.utils.helpers.reason_autocomplete import reason_autocomplete

# Fits every place a reason is shown: embeds, the edit form and the audit log.
Reason = app_commands.Range[str, 1, 500]


class Moderation(commands.Cog):
    def __init__(self, bot: Carbon) -> None:
        self.bot = bot
        self.service = ModCmdService(self.bot)
        self.cases = CaseService(self.bot)

    # KICK COMMAND

    @app_commands.command(
        name="kick",
        description=app_commands.locale_str(_("Kick someone from this server.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.bot_has_permissions(kick_members=True)
    @app_commands.checks.has_permissions(kick_members=True)
    @app_commands.describe(
        target=app_commands.locale_str(_("The user you want to kick.")),
        reason=app_commands.locale_str(_("Your reason to kick them. (Optional)")),
    )
    @app_commands.autocomplete(reason=reason_autocomplete)
    async def kick(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        reason: Reason = "No reason provided.",
    ):
        await self.service._kick(interaction, target, reason)

    # BAN COMMAND

    @app_commands.command(
        name="ban",
        description=app_commands.locale_str(_("Ban someone from this server.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.bot_has_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.describe(
        target=app_commands.locale_str(_("The user you want to ban.")),
        reason=app_commands.locale_str(_("Your reason to ban them. (Optional)")),
    )
    @app_commands.autocomplete(reason=reason_autocomplete)
    async def ban(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        reason: Reason = "No reason provided.",
    ):
        await self.service._ban(interaction, target, reason)

    # UNBAN COMMAND

    @app_commands.command(
        name="unban",
        description=app_commands.locale_str(_("Unban someone from this server.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.bot_has_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.describe(
        user_id=app_commands.locale_str(
            _("Discord ID of the person you want to unban.")
        ),
        reason=app_commands.locale_str(_("Your reason to unban them. (Optional)")),
    )
    @app_commands.autocomplete(reason=reason_autocomplete)
    async def unban(
        self,
        interaction: discord.Interaction,
        user_id: str,
        reason: Reason = "No reason provided.",
    ):
        await self.service._unban(interaction, user_id, reason)

    # TIMEOUT COMMAND

    @app_commands.command(
        name="timeout",
        description=app_commands.locale_str(_("Timeout someone in this server.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.describe(
        target=app_commands.locale_str(_("The user you want to timeout.")),
        duration=app_commands.locale_str(
            _("The duration for which you want to timeout them.")
        ),
        reason=app_commands.locale_str(_("Your reason to timeout them. (Optional)")),
    )
    @app_commands.autocomplete(reason=reason_autocomplete)
    async def timeout(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        duration: str,
        reason: Reason = "No reason provided.",
    ):
        await self.service._timeout(interaction, target, duration, reason)

    # WARN COMMAND

    @app_commands.command(
        name="warn",
        description=app_commands.locale_str(_("Warn a member of this server.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.describe(
        target=app_commands.locale_str(_("The user you want to warn.")),
        reason=app_commands.locale_str(_("Your reason to warn them. (Optional)")),
    )
    @app_commands.autocomplete(reason=reason_autocomplete)
    async def warn(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        reason: Reason = "No reason provided.",
    ):
        await self.service._warn(interaction, target, reason)

    # HISTORY COMMAND

    @app_commands.command(
        name="history",
        description=app_commands.locale_str(_("See everything on someone's record.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.describe(
        user=app_commands.locale_str(
            _("The user to look up. Works for people who left, by their ID.")
        )
    )
    async def history(self, interaction: discord.Interaction, user: discord.User):
        await self.cases._history(interaction, user)

    # CASE COMMAND

    @app_commands.command(
        name="case",
        description=app_commands.locale_str(_("Look up one case by its number.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.describe(number=app_commands.locale_str(_("The case number.")))
    async def case(
        self,
        interaction: discord.Interaction,
        number: app_commands.Range[int, 1, 2147483647],
    ):
        await self.cases._case(interaction, number)


async def setup(bot: Carbon):
    await bot.add_cog(Moderation(bot))

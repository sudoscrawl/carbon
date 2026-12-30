import discord
from discord import app_commands
from discord.ext import commands

from app.bot import Carbon
from app.i18n.marker import _
from app.services.commands.management import ManagementService
from app.ui.views.appeal_views import AppealButton, ReviewButton
from app.ui.views.setup_view import WelcomeView
from app.utils.helpers.reason_autocomplete import reason_autocomplete


class Management(commands.Cog):
    def __init__(self, bot: Carbon):
        self.bot = bot
        self.service = ManagementService(self.bot)

    purge = app_commands.Group(
        name="purge",
        description=app_commands.locale_str(_("Delete messages in bulk.")),
        guild_only=True,
    )
    reason = app_commands.Group(
        name="reason",
        description=app_commands.locale_str(_("Manage shortcuts for common reasons.")),
        guild_only=True,
    )

    @purge.command(
        name="any", description=app_commands.locale_str(_("Delete any message type."))
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True)
    @app_commands.describe(
        count=app_commands.locale_str(_("The max number of messages to get deleted."))
    )
    async def _purge(self, interaction: discord.Interaction, count: int) -> None:
        await self.service._purge(interaction, count)

    @purge.command(
        name="bots",
        description=app_commands.locale_str(_("Delete messages sent by bots.")),
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True)
    @app_commands.describe(
        count=app_commands.locale_str(_("The max number of messages to get deleted."))
    )
    async def _purge_bots(self, interaction: discord.Interaction, count: int) -> None:
        await self.service._purge_bots(interaction, count)

    @purge.command(
        name="humans",
        description=app_commands.locale_str(_("Delete messages sent by humans.")),
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True)
    @app_commands.describe(
        count=app_commands.locale_str(_("The max number of messages to get deleted."))
    )
    async def _purge_humans(self, interaction: discord.Interaction, count: int) -> None:
        await self.service._purge_humans(interaction, count)

    @purge.command(
        name="embeds",
        description=app_commands.locale_str(_("Delete messages that contain embeds.")),
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True)
    @app_commands.describe(
        count=app_commands.locale_str(_("The max number of messages to get deleted."))
    )
    async def _purge_embeds(self, interaction: discord.Interaction, count: int) -> None:
        await self.service._purge_embeds(interaction, count)

    @purge.command(
        name="images",
        description=app_commands.locale_str(_("Delete messages that contain images.")),
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True)
    @app_commands.describe(
        count=app_commands.locale_str(_("The max number of messages to get deleted."))
    )
    async def _purge_images(self, interaction: discord.Interaction, count: int) -> None:
        await self.service._purge_images(interaction, count)

    @purge.command(
        name="invites",
        description=app_commands.locale_str(
            _("Delete messages that contain invite links.")
        ),
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True)
    @app_commands.describe(
        count=app_commands.locale_str(_("The max number of messages to get deleted."))
    )
    async def _purge_invite(self, interaction: discord.Interaction, count: int) -> None:
        await self.service._purge_invites(interaction, count)

    @app_commands.command(
        name="set-modlog-channel",
        description=app_commands.locale_str(
            _("Set a channel to receive moderation logs.")
        ),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(
        channel=app_commands.locale_str(_("The channel to receive logs."))
    )
    async def set_modlog_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel | None
    ) -> None:
        assert isinstance(interaction.channel, discord.TextChannel)
        channel = channel or interaction.channel
        await self.service._set_modlog_channel(interaction, channel)

    @app_commands.command(
        name="setup",
        description=app_commands.locale_str(_("Set up logs, DMs and appeals.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup_panel(self, interaction: discord.Interaction) -> None:
        await self.service._setup(interaction)

    @app_commands.command(
        name="appeal-questions",
        description=app_commands.locale_str(_("Choose what the appeal form asks.")),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def appeal_questions(self, interaction: discord.Interaction) -> None:
        await self.service._appeal_questions(interaction)

    @reason.command(
        name="add", description=app_commands.locale_str(_("Add a reason shortcut."))
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(
        name=app_commands.locale_str(_("What you will type, such as spam.")),
        text=app_commands.locale_str(_("The full reason it stands for.")),
    )
    async def _reason_add(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 1, 30],
        text: app_commands.Range[str, 1, 500],
    ) -> None:
        await self.service._reason_add(interaction, name, text)

    @reason.command(
        name="remove",
        description=app_commands.locale_str(_("Remove a reason shortcut.")),
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.autocomplete(name=reason_autocomplete)
    @app_commands.describe(name=app_commands.locale_str(_("The shortcut to remove.")))
    async def _reason_remove(self, interaction: discord.Interaction, name: str) -> None:
        await self.service._reason_remove(interaction, name)

    @reason.command(
        name="list", description=app_commands.locale_str(_("See every shortcut."))
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    async def _reason_list(self, interaction: discord.Interaction) -> None:
        await self.service._reason_list(interaction)

    @app_commands.command(
        name="lock",
        description=app_commands.locale_str(
            _("Stop members from sending messages in a channel.")
        ),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_roles=True)
    @app_commands.describe(
        channel=app_commands.locale_str(
            _("The channel to lock. (Defaults to this one)")
        ),
        reason=app_commands.locale_str(_("Your reason to lock it. (Optional)")),
    )
    async def lock(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        reason: app_commands.Range[str, 1, 500] = "No reason provided.",
    ) -> None:
        await self.service._lock(interaction, channel, reason)

    @app_commands.command(
        name="unlock",
        description=app_commands.locale_str(
            _("Let members send messages in a channel again.")
        ),
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_roles=True)
    @app_commands.describe(
        channel=app_commands.locale_str(
            _("The channel to unlock. (Defaults to this one)")
        ),
        reason=app_commands.locale_str(_("Your reason to unlock it. (Optional)")),
    )
    async def unlock(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        reason: app_commands.Range[str, 1, 500] = "No reason provided.",
    ) -> None:
        await self.service._unlock(interaction, channel, reason)


async def setup(bot: Carbon):
    # Buttons that must keep working after a restart.
    bot.add_view(WelcomeView(bot))
    bot.add_dynamic_items(AppealButton, ReviewButton)
    await bot.add_cog(Management(bot))

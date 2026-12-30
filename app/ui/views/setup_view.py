import contextlib
from typing import TYPE_CHECKING

import discord
from discord import ButtonStyle, Interaction, ui

from app.db.cache.guild_cache import GuildCache
from app.db.services.appeal_service import AppealService
from app.db.services.modsettings_service import ModSettingsService
from app.db.session import session_maker
from app.i18n.context import ExecutionContext
from app.i18n.marker import _
from app.utils.core.embed import Embed

if TYPE_CHECKING:
    from app.bot import Carbon


class SetupView(ui.View):
    """One panel with every setting. Each choice saves right away."""

    def __init__(self, bot: "Carbon", interaction: Interaction) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        assert interaction.guild is not None
        self.interaction = interaction
        self.guild_id = interaction.guild.id
        self.log_channel_id: int | None = None
        self.appeal_channel_id: int | None = None
        self.dm_enabled = True
        self.appeals_enabled = True

    async def load(self) -> Embed:
        """Reads the settings, then updates the controls to match."""
        async with session_maker() as session, session.begin():
            mod = await ModSettingsService.get_guild_config(session, self.guild_id)
            appeal = await AppealService.get_config(session, self.guild_id)
            self.log_channel_id = mod.log_channel_id
            self.dm_enabled = mod.is_dm_enabled
            self.appeal_channel_id = appeal.log_channel_id
            self.appeals_enabled = appeal.is_enabled

        self.mod_log.default_values = self._selected(self.log_channel_id)
        self.appeals.default_values = self._selected(self.appeal_channel_id)
        self.toggle_dm.label = (
            _("Turn DMs off") if self.dm_enabled else _("Turn DMs on")
        )
        self.toggle_appeals.label = (
            _("Turn appeals off") if self.appeals_enabled else _("Turn appeals on")
        )
        return self._build_embed()

    @staticmethod
    def _selected(channel_id: int | None) -> list[discord.SelectDefaultValue]:
        if channel_id is None:
            return []
        return [
            discord.SelectDefaultValue(
                id=channel_id, type=discord.SelectDefaultValueType.channel
            )
        ]

    def _build_embed(self) -> Embed:
        def channel(channel_id: int | None) -> str:
            return f"<#{channel_id}>" if channel_id else _("Not set")

        def switch(enabled: bool) -> str:
            return _("On") if enabled else _("Off")

        embed = self.bot.embed_factory._build(
            _("Pick your channels below. Every change is saved right away.")
        )
        embed.set_title_i18n(_("Carbon Setup"))
        embed.add_field_i18n(_("Mod logs"), channel(self.log_channel_id))
        embed.add_field_i18n(_("Appeals channel"), channel(self.appeal_channel_id))
        embed.add_field_i18n(
            _("DM members about actions"), switch(self.dm_enabled), inline=False
        )
        embed.add_field_i18n(_("Appeals"), switch(self.appeals_enabled), inline=False)
        if self.appeals_enabled and not self.dm_enabled:
            embed.set_footer_i18n(
                _("Appeals need DMs on, because the Appeal button is in the DM.")
            )
        elif self.appeals_enabled and self.appeal_channel_id is None:
            embed.set_footer_i18n(_("Appeals start once you pick an appeals channel."))
        return embed

    async def interaction_check(self, interaction: Interaction) -> bool:
        ExecutionContext.set_context(interaction)
        return True

    async def on_timeout(self) -> None:
        for item in self.children:
            if isinstance(item, (ui.Button, ui.ChannelSelect)):
                item.disabled = True
        with contextlib.suppress(discord.HTTPException):
            await self.interaction.edit_original_response(view=self)

    async def refresh(self, interaction: Interaction) -> None:
        await interaction.response.edit_message(embed=await self.load(), view=self)

    async def _picked_channel(
        self, interaction: Interaction, select: ui.ChannelSelect
    ) -> tuple[bool, int | None]:
        """Whether the choice can be used, and the channel id (None clears it)."""
        if not select.values:
            return True, None
        assert interaction.guild is not None
        channel = interaction.guild.get_channel(select.values[0].id)
        if channel:
            allowed = channel.permissions_for(interaction.guild.me)
            if allowed.view_channel and allowed.send_messages and allowed.embed_links:
                return True, channel.id
        await interaction.response.send_message(
            embed=self.bot.embed_factory.error_embed(
                _("I can't send messages with embeds in that channel.")
            ),
            ephemeral=True,
        )
        return False, None

    @ui.select(
        cls=ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder=_("Mod log channel"),
        min_values=0,
        row=0,
    )
    async def mod_log(self, interaction: Interaction, select: ui.ChannelSelect) -> None:
        usable, channel_id = await self._picked_channel(interaction, select)
        if not usable:
            return
        async with session_maker() as session, session.begin():
            await GuildCache.set_modlog_channel_id(
                self.bot, session, self.guild_id, channel_id
            )
        await self.refresh(interaction)

    @ui.select(
        cls=ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder=_("Appeals channel"),
        min_values=0,
        row=1,
    )
    async def appeals(self, interaction: Interaction, select: ui.ChannelSelect) -> None:
        usable, channel_id = await self._picked_channel(interaction, select)
        if not usable:
            return
        async with session_maker() as session, session.begin():
            config = await AppealService.get_config(session, self.guild_id)
            config.log_channel_id = channel_id
        await self.refresh(interaction)

    @ui.button(style=ButtonStyle.secondary, label=_("Turn DMs off"), row=2)
    async def toggle_dm(self, interaction: Interaction, _button: ui.Button) -> None:
        async with session_maker() as session, session.begin():
            await GuildCache.set_dm_enabled(
                self.bot, session, self.guild_id, not self.dm_enabled
            )
        await self.refresh(interaction)

    @ui.button(style=ButtonStyle.secondary, label=_("Turn appeals off"), row=2)
    async def toggle_appeals(
        self, interaction: Interaction, _button: ui.Button
    ) -> None:
        async with session_maker() as session, session.begin():
            config = await AppealService.get_config(session, self.guild_id)
            config.is_enabled = not self.appeals_enabled
        await self.refresh(interaction)


class WelcomeView(ui.View):
    """The button in the welcome message. It keeps working after a restart."""

    def __init__(self, bot: "Carbon") -> None:
        super().__init__(timeout=None)
        self.bot = bot

    @ui.button(
        label=_("Start setup"), style=ButtonStyle.success, custom_id="carbon:setup"
    )
    async def start(self, interaction: Interaction, _button: ui.Button) -> None:
        ExecutionContext.set_context(interaction)
        assert interaction.guild is not None
        if not interaction.permissions.manage_guild:
            await interaction.response.send_message(
                embed=self.bot.error_embeds.missing_perms_embed(_("Manage Server")),
                ephemeral=True,
            )
            return
        view = SetupView(self.bot, interaction)
        await interaction.response.send_message(
            embed=await view.load(), view=view, ephemeral=True
        )

from collections.abc import Callable

import discord

import app.utils.checks.purge_checks as purge_checks
from app.bot import Carbon
from app.db.cache.guild_cache import GuildCache
from app.db.services.modsettings_service import ModSettingsService
from app.db.session import session_maker
from app.i18n.marker import _
from app.services.modlog import send_mod_log
from app.ui.views.setup_view import SetupView

# Discord shows at most 25 suggestions.
MAX_SHORTCUTS = 25


class ManagementService:
    def __init__(self, bot: Carbon) -> None:
        self.bot = bot

    # PURGE COMMAND GROUP
    async def _delete_messages(
        self,
        interaction: discord.Interaction,
        count: int,
        check: Callable[[discord.Message], bool] | None = None,
    ) -> None:
        assert isinstance(interaction.channel, discord.TextChannel)
        assert interaction.guild is not None
        await interaction.response.defer(ephemeral=True)
        if count <= 0 or count > 100:
            embed = self.bot.embed_factory.error_embed(
                _("The message count must be between 1 and 100.")
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        if check is None:
            deleted = len(await interaction.channel.purge(limit=count))
        else:
            deleted = 0
            async for message in interaction.channel.history(limit=500):
                if check(message):
                    await message.delete()
                    deleted += 1

                    if deleted >= count:
                        break

        embed = self.bot.embed_factory.success_embed(
            _("Deleted %(count)s messages."), count=deleted
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        if deleted:
            await send_mod_log(
                self.bot,
                interaction.guild,
                self.bot.log_embeds.purge_messages_embed(
                    deleted, interaction.user, interaction.channel
                ),
            )

    async def _purge(self, interaction: discord.Interaction, count: int) -> None:
        await self._delete_messages(interaction, count)

    async def _purge_bots(self, interaction: discord.Interaction, count: int) -> None:
        await self._delete_messages(interaction, count, purge_checks.is_author_bot)

    async def _purge_humans(self, interaction: discord.Interaction, count: int) -> None:
        await self._delete_messages(interaction, count, purge_checks.is_author_human)

    async def _purge_embeds(self, interaction: discord.Interaction, count: int) -> None:
        await self._delete_messages(
            interaction, count, purge_checks.does_message_contain_embed
        )

    async def _purge_images(self, interaction: discord.Interaction, count: int) -> None:
        await self._delete_messages(interaction, count, purge_checks.is_image_attached)

    async def _purge_invites(
        self, interaction: discord.Interaction, count: int
    ) -> None:
        await self._delete_messages(interaction, count, purge_checks.is_invite_included)

    async def _set_modlog_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        async with session_maker() as session, session.begin():
            assert interaction.guild is not None
            await GuildCache.set_modlog_channel_id(
                self.bot, session, interaction.guild.id, channel.id
            )
        embed = self.bot.embed_factory.success_embed(
            _("Successfully set %(channel_mention)s to receive moderation logs."),
            channel_mention=channel.mention,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    async def _setup(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        await interaction.response.defer(ephemeral=True)
        view = SetupView(self.bot, interaction.guild.id)
        await interaction.followup.send(
            embed=await view.load(), view=view, ephemeral=True
        )

    # REASON SHORTCUTS
    async def _reason_add(
        self, interaction: discord.Interaction, name: str, reason: str
    ) -> None:
        assert interaction.guild is not None
        await interaction.response.defer(ephemeral=True)
        name = name.strip().lower()
        async with session_maker() as session, session.begin():
            config = await ModSettingsService.get_guild_config(
                session, interaction.guild.id
            )
            others = [a for a in config.reason_aliases if a["name"] != name]
            full = len(others) >= MAX_SHORTCUTS
            if name and not full:
                config.reason_aliases = [*others, {"name": name, "reason": reason}]

        if not name:
            embed = self.bot.embed_factory.error_embed(_("The name can't be empty."))
        elif full:
            embed = self.bot.embed_factory.error_embed(
                _("A server can have up to %(count)s shortcuts."), count=MAX_SHORTCUTS
            )
        else:
            embed = self.bot.embed_factory.success_embed(
                _("Use `%(name)s` as a reason for: %(reason)s"),
                name=name,
                reason=reason,
            )
        await interaction.followup.send(embed=embed, ephemeral=True)

    async def _reason_remove(self, interaction: discord.Interaction, name: str) -> None:
        assert interaction.guild is not None
        await interaction.response.defer(ephemeral=True)
        name = name.strip().lower()
        async with session_maker() as session, session.begin():
            config = await ModSettingsService.get_guild_config(
                session, interaction.guild.id
            )
            others = [a for a in config.reason_aliases if a["name"] != name]
            found = len(others) != len(config.reason_aliases)
            config.reason_aliases = others

        if found:
            embed = self.bot.embed_factory.success_embed(
                _("Removed the shortcut `%(name)s`."), name=name
            )
        else:
            embed = self.bot.embed_factory.error_embed(
                _("There is no shortcut called `%(name)s`."), name=name
            )
        await interaction.followup.send(embed=embed, ephemeral=True)

    async def _reason_list(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        await interaction.response.defer(ephemeral=True)
        async with session_maker() as session, session.begin():
            config = await ModSettingsService.get_guild_config(
                session, interaction.guild.id
            )
            aliases = config.reason_aliases

        embed = self.bot.embed_factory._build()
        embed.set_title_i18n(_("Reason Shortcuts"))
        if aliases:
            # 25 shortcuts of 150 characters stay under the 4096 limit.
            embed.description = "\n".join(
                f"> `{alias['name']}` {discord.utils.escape_markdown(alias['reason'])[:120]}"
                for alias in aliases
            )
        else:
            embed.set_description_i18n(
                _("None yet. Add one with `/reason add`, then type its name.")
            )
        await interaction.followup.send(embed=embed, ephemeral=True)

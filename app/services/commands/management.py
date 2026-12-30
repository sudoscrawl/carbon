from collections.abc import Callable
from contextlib import suppress

import discord

import app.utils.checks.purge_checks as purge_checks
from app.bot import Carbon
from app.db.cache.guild_cache import GuildCache
from app.db.services.appeal_service import AppealService
from app.db.services.modsettings_service import ModSettingsService
from app.db.session import session_maker
from app.i18n.marker import _
from app.services.modlog import send_mod_log
from app.ui.views.appeal_views import DEFAULT_QUESTIONS, QuestionsModal
from app.ui.views.setup_view import SetupView
from app.utils.confs.enums import ModLogAction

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
            messages = await interaction.channel.purge(limit=count)
        else:
            matched = 0

            def wanted(message: discord.Message) -> bool:
                nonlocal matched
                if matched >= count or not check(message):
                    return False
                matched += 1
                return True

            messages = await interaction.channel.purge(limit=500, check=wanted)
        deleted = len(messages)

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

    async def _appeal_questions(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        async with session_maker() as session, session.begin():
            config = await AppealService.get_config(session, interaction.guild.id)
            questions = [q["label"] for q in config.questions] or DEFAULT_QUESTIONS
        await interaction.response.send_modal(
            QuestionsModal(interaction.guild.id, questions)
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

    # CHANNEL LOCKS
    async def _channel_error(
        self, interaction: discord.Interaction, msgid: str
    ) -> None:
        await interaction.followup.send(
            embed=self.bot.embed_factory.error_embed(msgid), ephemeral=True
        )

    async def _lock(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None,
        reason: str,
    ) -> None:
        await self._set_lock(interaction, channel, reason, lock=True)

    async def _unlock(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None,
        reason: str,
    ) -> None:
        await self._set_lock(interaction, channel, reason, lock=False)

    async def _set_lock(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None,
        reason: str,
        *,
        lock: bool,
    ) -> None:
        guild = interaction.guild
        assert guild is not None
        assert isinstance(interaction.user, discord.Member)
        await interaction.response.defer(ephemeral=True)

        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await self._channel_error(
                interaction, _("Only text channels can be locked.")
            )
            return
        if not target.permissions_for(interaction.user).manage_channels:
            await self._channel_error(interaction, _("You can't manage that channel."))
            return

        overwrite = target.overwrites_for(guild.default_role)
        if lock == (overwrite.send_messages is False):
            await self._channel_error(
                interaction,
                _("This channel is already locked.")
                if lock
                else _("This channel is not locked."),
            )
            return

        action = ModLogAction.LOCK if lock else ModLogAction.UNLOCK
        notice_embed = self.bot.log_embeds.channel_embed(
            action, target, interaction.user, reason
        )
        notice: discord.Message | None = None
        try:
            if lock:
                # Once locked, the bot may not be able to post here itself.
                notice = await target.send(embed=notice_embed)
            async with session_maker() as session, session.begin():
                config = await ModSettingsService.get_guild_config(session, guild.id)
                await session.refresh(config, with_for_update=True)
                locked = dict(config.locked_channels)
                if lock:
                    locked[str(target.id)] = overwrite.send_messages
                    overwrite.send_messages = False
                else:
                    overwrite.send_messages = locked.pop(str(target.id), None)
                config.locked_channels = locked
                await target.set_permissions(
                    guild.default_role,
                    overwrite=None if overwrite.is_empty() else overwrite,
                    reason=f"{interaction.user.name} : {reason}"[:512],
                )
        except Exception as e:
            self.bot.logger.error(f"{action.name} failed: {e}")
            if notice:
                with suppress(discord.HTTPException):
                    await notice.delete()
            await self._channel_error(
                interaction,
                _("I don't have permission to do that.")
                if isinstance(e, discord.Forbidden)
                else _("Something went wrong."),
            )
            return

        if not lock:
            with suppress(discord.HTTPException):
                await target.send(embed=notice_embed)
        embed = self.bot.embed_factory.success_embed(
            _("Locked %(channel)s.") if lock else _("Unlocked %(channel)s."),
            channel=target.mention,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        await send_mod_log(self.bot, guild, notice_embed)

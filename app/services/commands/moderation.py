from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import timedelta

import discord
import pendulum

from app.bot import Carbon
from app.db.cache.guild_cache import GuildCache
from app.db.services.appeal_service import AppealService
from app.db.services.caselog_service import CaseLogService
from app.db.services.modsettings_service import ModSettingsService
from app.db.session import session_maker
from app.i18n.marker import _
from app.services.modlog import send_mod_log
from app.ui.views.appeal_views import APPEALABLE, AppealButton
from app.utils.confs.enums import ActionType, ModLogAction
from app.utils.core.embed import Embed
from app.utils.helpers.check_target import TargetChecker
from app.utils.helpers.parse_time import parse_duration_to_timedelta

MAX_TIMEOUT = timedelta(days=28)


class ModCmdService:
    def __init__(self, bot: Carbon) -> None:
        self.bot = bot

    def validate_my_guy(
        self, interaction: discord.Interaction, target: discord.Member
    ) -> Embed | None:
        return TargetChecker(self.bot, interaction, target).validate()

    async def _send_error(self, interaction: discord.Interaction, msgid: str) -> None:
        await interaction.followup.send(
            embed=self.bot.embed_factory.error_embed(msgid), ephemeral=True
        )

    @staticmethod
    def _audit_reason(interaction: discord.Interaction, reason: str) -> str:
        return f"{interaction.user.name} : {reason}"[:512]

    async def _punish(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        action_type: ActionType,
        log_action: ModLogAction,
        reason: str,
        success: str,
        act: Callable[[str], Awaitable[object]] | None = None,
        duration: timedelta | None = None,
    ) -> None:
        """Checks roles, opens a case, sends the DM, acts, then logs.

        The DM goes out before the action, because the bot usually can't message
        someone it no longer shares a server with.
        """
        guild = interaction.guild
        assert guild is not None

        refusal = self.validate_my_guy(interaction, target)
        if refusal is not None:
            await interaction.followup.send(embed=refusal, ephemeral=True)
            return

        case_id: int | None = None
        dm_enabled: bool | None = False
        can_appeal = False
        try:
            async with session_maker() as session, session.begin():
                reason = await ModSettingsService.expand_reason(
                    session, guild.id, reason
                )
                new_case_id = await CaseLogService.create_new_case(
                    session,
                    guild.id,
                    target.id,
                    interaction.user.id,
                    action_type,
                    reason,
                    int(duration.total_seconds()) if duration else 0,
                )
            case_id = new_case_id
        except Exception as e:
            # A database outage must not stop a moderator from removing someone.
            self.bot.logger.error(f"Saving a {action_type} case failed: {e}")
            if act is None:
                await self._send_error(interaction, _("Something went wrong."))
                return

        try:
            async with session_maker() as session, session.begin():
                dm_enabled = await GuildCache.get_if_dm_enabled(
                    self.bot, session, guild.id
                )
                if case_id and action_type in APPEALABLE:
                    can_appeal = await AppealService.is_open(session, guild.id)
        except Exception as e:
            self.bot.logger.error(f"Reading the DM setting failed: {e}")

        duration_text = (
            pendulum.duration(seconds=duration.total_seconds()).in_words()
            if duration
            else None
        )

        dm: discord.Message | None = None
        dm_failed = False
        if dm_enabled:
            view = discord.utils.MISSING
            if can_appeal and case_id:
                view = discord.ui.View(timeout=None).add_item(AppealButton(case_id))
            try:
                dm = await target.send(
                    embed=self.bot.log_embeds.dm_notification_embed(
                        log_action, guild, reason, duration_text
                    ),
                    view=view,
                )
            except discord.HTTPException:
                dm_failed = True

        if act is not None:
            try:
                await act(self._audit_reason(interaction, reason))
            except Exception as e:
                self.bot.logger.error(f"{action_type} failed: {e}")
                await self._undo(dm, guild.id, case_id)
                await self._send_error(
                    interaction,
                    _("I don't have permission to do that.")
                    if isinstance(e, discord.Forbidden)
                    else _("Something went wrong."),
                )
                return

        embed = self.bot.embed_factory.success_embed(
            success, user_mention=target.name, duration=duration_text
        )
        if case_id:
            embed.set_footer_i18n(_("Case #%(case_id)s"), case_id=case_id)
        else:
            embed.add_field_i18n(_("Notice"), _("The case could not be saved."))
        if dm_failed:
            embed.add_field_i18n(_("Notice"), _("The user did not receive a DM."))
        await interaction.followup.send(embed=embed, ephemeral=True)

        await send_mod_log(
            self.bot,
            guild,
            self.bot.log_embeds.action_on_user(
                log_action, target, interaction.user, reason, duration_text, case_id
            ),
        )

    async def _undo(
        self, dm: discord.Message | None, guild_id: int, case_id: int | None
    ) -> None:
        """Takes back the DM and the case when the action itself failed."""
        if dm:
            with suppress(discord.HTTPException):
                await dm.delete()
        if case_id:
            try:
                async with session_maker() as session, session.begin():
                    await CaseLogService.delete_case(session, guild_id, case_id)
            except Exception as e:
                self.bot.logger.error(f"Removing case {case_id} failed: {e}")

    async def _kick(
        self, interaction: discord.Interaction, target: discord.Member, reason: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        await self._punish(
            interaction,
            target,
            ActionType.KICK,
            ModLogAction.KICK,
            reason,
            _("**%(user_mention)s** was kicked."),
            lambda audit: target.kick(reason=audit),
        )

    async def _ban(
        self, interaction: discord.Interaction, target: discord.Member, reason: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        await self._punish(
            interaction,
            target,
            ActionType.BAN,
            ModLogAction.BAN,
            reason,
            _("**%(user_mention)s** was banned."),
            lambda audit: target.ban(reason=audit),
        )

    async def _timeout(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        duration: str,
        reason: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        parsed_duration = parse_duration_to_timedelta(self.bot, duration)
        if isinstance(parsed_duration, Embed):
            await interaction.followup.send(embed=parsed_duration, ephemeral=True)
            return

        td = timedelta(seconds=parsed_duration.total_seconds())
        if td > MAX_TIMEOUT:
            await self._send_error(
                interaction, _("A timeout can't be longer than 28 days.")
            )
            return

        await self._punish(
            interaction,
            target,
            ActionType.TIMEOUT,
            ModLogAction.TIMEOUT,
            reason,
            _("**%(user_mention)s** was timed out for %(duration)s."),
            lambda audit: target.timeout(td, reason=audit),
            td,
        )

    async def _warn(
        self, interaction: discord.Interaction, target: discord.Member, reason: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        await self._punish(
            interaction,
            target,
            ActionType.WARN,
            ModLogAction.WARN,
            reason,
            _("**%(user_mention)s** was warned."),
        )

    async def _unban(
        self, interaction: discord.Interaction, user_id: str, reason: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        assert guild is not None

        case_id: int | None = None
        try:
            async with session_maker() as session, session.begin():
                reason = await ModSettingsService.expand_reason(
                    session, guild.id, reason
                )
        except Exception as e:
            self.bot.logger.error(f"Reading reason shortcuts failed: {e}")

        try:
            user = await self.bot.fetch_user(int(user_id))
            await guild.unban(user, reason=self._audit_reason(interaction, reason))
        except (ValueError, discord.NotFound):
            await self._send_error(interaction, _("User not found."))
            return
        except discord.Forbidden:
            await self._send_error(
                interaction, _("I don't have permission to unban this user.")
            )
            return
        except Exception as e:
            self.bot.logger.error(f"Unban command failed : {e}")
            await self._send_error(interaction, _("Something went wrong."))
            return

        embed = self.bot.embed_factory.success_embed(
            _("**%(user_name)s** was unbanned."), user_name=user.name
        )
        try:
            async with session_maker() as session, session.begin():
                new_case_id = await CaseLogService.create_new_case(
                    session,
                    guild.id,
                    user.id,
                    interaction.user.id,
                    ActionType.UNBAN,
                    reason,
                )
            case_id = new_case_id
            embed.set_footer_i18n(_("Case #%(case_id)s"), case_id=case_id)
        except Exception as e:
            self.bot.logger.error(f"Saving an unban case failed: {e}")
            embed.add_field_i18n(_("Notice"), _("The case could not be saved."))
        await interaction.followup.send(embed=embed, ephemeral=True)

        await send_mod_log(
            self.bot,
            guild,
            self.bot.log_embeds.action_on_user(
                ModLogAction.UNBAN, user, interaction.user, reason, case_id=case_id
            ),
        )

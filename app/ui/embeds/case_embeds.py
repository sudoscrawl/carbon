import discord
import pendulum
from discord.utils import format_dt

from app.db.models.case_edits import CaseEdit
from app.db.models.case_logs import CaseLog
from app.i18n.marker import _
from app.utils.confs.enums import ActionType, ModLogAction
from app.utils.consts.branding import GRAY
from app.utils.core.embed import Embed
from app.utils.helpers.embed_factory import EmbedFactory

ACTIONS = {
    ActionType.BAN: ModLogAction.BAN,
    ActionType.KICK: ModLogAction.KICK,
    ActionType.TIMEOUT: ModLogAction.TIMEOUT,
    ActionType.WARN: ModLogAction.WARN,
    ActionType.UNBAN: ModLogAction.UNBAN,
}
COUNT_LABELS = {
    ActionType.WARN: _("Warnings: %(count)s"),
    ActionType.TIMEOUT: _("Timeouts: %(count)s"),
    ActionType.KICK: _("Kicks: %(count)s"),
    ActionType.BAN: _("Bans: %(count)s"),
}
SHOWN_EDITS = 5


class CaseEmbed(EmbedFactory):
    def record_summary(self, counts: dict[ActionType, int]) -> str:
        parts = [
            self.i18n.gettext(label, count=counts[action])
            for action, label in COUNT_LABELS.items()
            if counts.get(action)
        ]
        return " • ".join(parts) or self.i18n.gettext(_("Nothing on record."))

    def case_embed(
        self,
        case: CaseLog,
        target: discord.abc.User,
        counts: dict[ActionType, int],
        edits: list[CaseEdit],
        page: int,
        pages: int,
    ) -> Embed:
        action = ACTIONS[case.action_type]
        embed = self._build(color=action.color)
        embed.set_title_i18n(_("Record of %(user)s"), user=target.name)
        embed.description = f"> {self.record_summary(counts)}"
        embed.set_thumbnail(url=target.display_avatar.url)

        embed.add_field_i18n(_("Case"), _("#%(case_id)s"), case_id=case.case_id)
        embed.add_field_i18n(_("Action"), action.title)
        embed.add_field_i18n(
            _("Moderator"), _("<@%(mod_id)s>"), mod_id=case.moderator_id
        )
        embed.add_field_i18n(
            _("Reason"),
            _("%(reason)s"),
            reason=case.reason or "-",
            inline=False,
        )
        embed.add_field_i18n(
            _("Issued"), _("%(date)s"), date=format_dt(case.created_at, "f")
        )
        if case.duration:
            embed.add_field_i18n(
                _("Duration"),
                _("%(duration)s"),
                duration=pendulum.duration(seconds=case.duration).in_words(),
            )
        if edits:
            lines = [
                f"{format_dt(edit.edited_at, 'R')} <@{edit.edited_by}>: "
                f"{discord.utils.escape_markdown((edit.old_reason or '-')[:80])}"
                for edit in edits[:SHOWN_EDITS]
            ]
            embed.add_field_i18n(
                _("Earlier reasons"),
                _("%(edits)s"),
                edits="\n".join(lines),
                inline=False,
            )
        embed.set_footer_i18n(_("Page %(page)s of %(pages)s"), page=page, pages=pages)
        return embed

    def case_deleted_embed(self, case: CaseLog, moderator: discord.abc.User) -> Embed:
        embed = self._build(
            _(
                "**Case:** #%(case_id)s (%(action)s)\n> **User:** <@%(target_id)s> ( %(target_id)s )\n> **Reason:** %(reason)s\n> **Deleted by:** %(mod)s"
            ),
            color=GRAY,
            case_id=case.case_id,
            action=case.action_type.value,
            target_id=case.target_id,
            reason=case.reason or "-",
            mod=moderator.mention,
        )
        return embed.set_title_i18n(ModLogAction.CASE_DELETE.title)

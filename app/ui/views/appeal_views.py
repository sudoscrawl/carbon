import re
from datetime import timedelta
from typing import TYPE_CHECKING, Self, cast

import discord
from discord import ButtonStyle, Interaction, ui
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appeal_logs import AppealLog
from app.db.models.case_logs import CaseLog
from app.db.services.appeal_service import AppealService
from app.db.services.caselog_service import CaseLogService
from app.db.session import session_maker
from app.i18n.context import ExecutionContext
from app.i18n.marker import _
from app.services.modlog import send_mod_log
from app.utils.checks.case_access import case_refusal
from app.utils.confs.enums import ActionType, AppealStatus, ModLogAction

if TYPE_CHECKING:
    from app.bot import Carbon

# A kick has nothing left to undo.
APPEALABLE = {ActionType.BAN, ActionType.TIMEOUT, ActionType.WARN}
DEFAULT_QUESTIONS = [_("Why should we reverse this?")]
# Discord allows five inputs per form and 45 characters per label.
MAX_QUESTIONS = 5
MAX_QUESTION_LENGTH = 45
# Five full answers still fit in one embed, which holds 6000 characters.
MAX_ANSWER_LENGTH = 800


def carbon(interaction: Interaction) -> "Carbon":
    return cast("Carbon", interaction.client)


async def reply_error(interaction: Interaction, msgid: str) -> None:
    embed = carbon(interaction).embed_factory.error_embed(msgid)
    if interaction.response.is_done():
        await interaction.followup.send(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def appeal_refusal(
    session: AsyncSession, case: CaseLog | None, user_id: int
) -> str | None:
    """Why this case can't be appealed by this user, or None if it can."""
    if case is None or case.target_id != user_id or case.action_type not in APPEALABLE:
        return _("This case no longer exists.")
    if not await AppealService.is_open(session, case.guild_id):
        return _("This server isn't taking appeals right now.")
    if await AppealService.get_for_case(session, case.case_id):
        return _("You have already appealed this case.")
    if await is_outdated(session, case):
        return _("A newer case replaced this one.")
    return None


async def is_outdated(session: AsyncSession, case: CaseLog) -> bool:
    """Approving an old ban must not lift a newer one."""
    return case.action_type != ActionType.WARN and await CaseLogService.has_newer(
        session, case
    )


async def reverse_case(
    session: AsyncSession, guild: discord.Guild, case: CaseLog, reviewer_id: int
) -> None:
    """Undoes the action behind an approved appeal. Warnings stay on record."""
    reason = f"Appeal approved for case #{case.case_id}"
    if case.action_type == ActionType.BAN:
        try:
            await guild.unban(discord.Object(case.target_id), reason=reason)
        except discord.NotFound:
            return  # Someone already unbanned them.
        await CaseLogService.create_new_case(
            session,
            guild.id,
            case.target_id,
            reviewer_id,
            ActionType.UNBAN,
            reason,
        )
    elif case.action_type == ActionType.TIMEOUT:
        try:
            member = await guild.fetch_member(case.target_id)
        except discord.NotFound:
            return  # They left the server.
        ends_at = case.created_at + timedelta(seconds=case.duration or 0)
        until = member.timed_out_until
        # Leave a timeout alone if it was given by hand after this one.
        if until and abs(until - ends_at) < timedelta(minutes=1):
            await member.timeout(None, reason=reason)


class AppealButton(
    ui.DynamicItem[ui.Button], template=r"carbon:appeal:(?P<case_id>\d+)"
):
    """The button in the DM. The case id is in it, so it survives restarts."""

    def __init__(self, case_id: int) -> None:
        super().__init__(
            ui.Button(
                label=_("Appeal"),
                style=ButtonStyle.primary,
                custom_id=f"carbon:appeal:{case_id}",
            )
        )
        self.case_id = case_id

    @classmethod
    async def from_custom_id(
        cls, _interaction: Interaction, _item: ui.Item, match: re.Match[str]
    ) -> Self:
        return cls(int(match["case_id"]))

    async def callback(self, interaction: Interaction) -> None:
        ExecutionContext.set_context(interaction)
        async with session_maker() as session, session.begin():
            case = await session.get(CaseLog, self.case_id)
            refusal = await appeal_refusal(session, case, interaction.user.id)
            questions = DEFAULT_QUESTIONS
            if refusal is None and case is not None:
                config = await AppealService.get_config(session, case.guild_id)
                questions = [q["label"] for q in config.questions] or questions
        if refusal is not None:
            await reply_error(interaction, refusal)
            return
        await interaction.response.send_modal(AppealModal(self.case_id, questions))


class AppealModal(ui.Modal, title=_("Appeal")):
    def __init__(self, case_id: int, questions: list[str]) -> None:
        super().__init__()
        self.case_id = case_id
        self.inputs = {
            question: ui.TextInput(
                label=question,
                style=discord.TextStyle.paragraph,
                max_length=MAX_ANSWER_LENGTH,
            )
            for question in questions
        }
        for text_input in self.inputs.values():
            self.add_item(text_input)

    async def on_submit(self, interaction: Interaction) -> None:
        ExecutionContext.set_context(interaction)
        await interaction.response.defer(ephemeral=True, thinking=True)
        bot = carbon(interaction)
        answers = {question: item.value for question, item in self.inputs.items()}

        appeal_id: int | None = None
        channel_id: int | None = None
        counts: dict[ActionType, int] = {}
        async with session_maker() as session, session.begin():
            case = await session.get(CaseLog, self.case_id)
            refusal = await appeal_refusal(session, case, interaction.user.id)
            if refusal is None and case is not None:
                appeal_id = await AppealService.create(
                    session,
                    case.guild_id,
                    interaction.user.id,
                    case.case_id,
                    answers,
                )
                config = await AppealService.get_config(session, case.guild_id)
                channel_id = config.log_channel_id
                counts = await CaseLogService.count_by_action(
                    session, case.guild_id, case.target_id
                )
        if refusal is not None or case is None:
            await reply_error(interaction, refusal or _("This case no longer exists."))
            return
        if appeal_id is None or channel_id is None:
            await reply_error(interaction, _("You have already appealed this case."))
            return

        # The card shows what came before, not the case being appealed.
        counts[case.action_type] -= 1
        try:
            guild = bot.get_guild(case.guild_id)
            if guild is None:
                raise LookupError(f"guild {case.guild_id} is unavailable")
            channel = guild.get_channel(channel_id) or await guild.fetch_channel(
                channel_id
            )
            if not isinstance(channel, discord.TextChannel):
                raise LookupError(f"channel {channel_id} is not a text channel")
            await channel.send(
                embed=bot.case_embeds.appeal_embed(
                    case, interaction.user, counts, answers
                ),
                view=review_view(appeal_id),
            )
        except Exception as e:
            bot.logger.error(f"Posting appeal {appeal_id} failed: {e}")
            # Without a card nobody can review it, so let them try again.
            async with session_maker() as session, session.begin():
                appeal = await session.get(AppealLog, appeal_id)
                if appeal:
                    await session.delete(appeal)
            await reply_error(
                interaction, _("Your appeal could not be sent. Please try again later.")
            )
            return

        await interaction.followup.send(
            embed=bot.embed_factory.success_embed(
                _("Your appeal was sent. You'll get a message once it's reviewed.")
            ),
            ephemeral=True,
        )


def review_view(appeal_id: int) -> ui.View:
    view = ui.View(timeout=None)
    view.add_item(ReviewButton("approve", appeal_id))
    view.add_item(ReviewButton("decline", appeal_id))
    return view


class ReviewButton(
    ui.DynamicItem[ui.Button],
    template=r"carbon:review:(?P<choice>approve|decline):(?P<appeal_id>\d+)",
):
    def __init__(self, choice: str, appeal_id: int) -> None:
        approve = choice == "approve"
        super().__init__(
            ui.Button(
                label=_("Approve") if approve else _("Decline"),
                style=ButtonStyle.success if approve else ButtonStyle.danger,
                custom_id=f"carbon:review:{choice}:{appeal_id}",
            )
        )
        self.approve = approve
        self.appeal_id = appeal_id

    @classmethod
    async def from_custom_id(
        cls, _interaction: Interaction, _item: ui.Item, match: re.Match[str]
    ) -> Self:
        return cls(match["choice"], int(match["appeal_id"]))

    async def callback(self, interaction: Interaction) -> None:
        ExecutionContext.set_context(interaction)
        if self.approve:
            await interaction.response.defer()
            await settle(interaction, self.appeal_id, AppealStatus.APPROVED)
            return

        async with session_maker() as session:
            refusal, _case = await review_refusal(session, interaction, self.appeal_id)
        if refusal is not None:
            await reply_error(interaction, refusal)
            return
        await interaction.response.send_modal(DeclineModal(self.appeal_id))


class DeclineModal(ui.Modal, title=_("Decline appeal")):
    def __init__(self, appeal_id: int) -> None:
        super().__init__()
        self.appeal_id = appeal_id
        self.note = ui.TextInput(
            label=_("Note for the user (optional)"),
            style=discord.TextStyle.paragraph,
            required=False,
            max_length=500,
        )
        self.add_item(self.note)

    async def on_submit(self, interaction: Interaction) -> None:
        ExecutionContext.set_context(interaction)
        await interaction.response.defer()
        await settle(
            interaction, self.appeal_id, AppealStatus.DECLINED, self.note.value
        )


async def review_refusal(
    session: AsyncSession, interaction: Interaction, appeal_id: int
) -> tuple[str | None, CaseLog | None]:
    """Why this moderator can't settle the appeal, and the case behind it."""
    assert interaction.guild is not None
    appeal = await AppealService.get(session, interaction.guild.id, appeal_id)
    case = await session.get(CaseLog, appeal.case_id) if appeal else None
    if appeal is None or case is None:
        return _("This case no longer exists."), None
    refusal = case_refusal(interaction, case)
    if refusal is None and appeal.status != AppealStatus.PENDING:
        refusal = _("This appeal was already reviewed.")
    return refusal, case


async def settle(
    interaction: Interaction,
    appeal_id: int,
    status: AppealStatus,
    note: str = "",
) -> None:
    """Saves the decision, undoes the action if approved, and tells the user."""
    guild = interaction.guild
    assert guild is not None
    bot = carbon(interaction)
    approved = status == AppealStatus.APPROVED

    try:
        # A failed unban raises, which also rolls the decision back.
        async with session_maker() as session, session.begin():
            refusal, case = await review_refusal(session, interaction, appeal_id)
            if (
                refusal is None
                and case is not None
                and approved
                and await is_outdated(session, case)
            ):
                refusal = _("A newer case replaced this one, so it can't be approved.")
            if refusal is None and not await AppealService.review(
                session, appeal_id, status, interaction.user.id
            ):
                refusal = _("This appeal was already reviewed.")
            if refusal is None and case is not None and approved:
                await reverse_case(session, guild, case, interaction.user.id)
    except discord.Forbidden:
        await reply_error(interaction, _("I don't have permission to undo this."))
        return
    except Exception as e:
        bot.logger.error(f"Reviewing appeal {appeal_id} failed: {e}")
        await reply_error(interaction, _("Something went wrong."))
        return
    if refusal is not None or case is None:
        await reply_error(interaction, refusal or _("This case no longer exists."))
        return

    if interaction.message and interaction.message.embeds:
        await interaction.edit_original_response(
            embed=bot.case_embeds.settled_embed(
                interaction.message.embeds[0], approved, interaction.user, note
            ),
            view=None,
        )

    user = await bot.fetch_user(case.target_id)
    try:
        await user.send(
            embed=bot.case_embeds.appeal_result_embed(
                case.action_type, guild, approved, note
            )
        )
    except discord.HTTPException:
        await interaction.followup.send(
            embed=bot.embed_factory._build(_("The user did not receive a DM.")),
            ephemeral=True,
        )
    await send_mod_log(
        bot,
        guild,
        bot.log_embeds.action_on_user(
            ModLogAction.APPEAL_APPROVED if approved else ModLogAction.APPEAL_DECLINED,
            user,
            interaction.user,
            note or case.reason or "-",
            case_id=case.case_id,
        ),
    )


class QuestionsModal(ui.Modal, title=_("Appeal questions")):
    def __init__(self, guild_id: int, questions: list[str]) -> None:
        super().__init__()
        self.guild_id = guild_id
        self.inputs = [
            ui.TextInput(
                label=_("Question"),
                default=questions[i] if i < len(questions) else None,
                required=False,
                max_length=MAX_QUESTION_LENGTH,
            )
            for i in range(MAX_QUESTIONS)
        ]
        for text_input in self.inputs:
            self.add_item(text_input)

    async def on_submit(self, interaction: Interaction) -> None:
        ExecutionContext.set_context(interaction)
        # Answers are stored by question, so each one must be different.
        questions = list(
            dict.fromkeys(i.value.strip() for i in self.inputs if i.value.strip())
        )
        async with session_maker() as session, session.begin():
            config = await AppealService.get_config(session, self.guild_id)
            config.questions = [{"label": question} for question in questions]

        factory = carbon(interaction).embed_factory
        embed = factory.success_embed(
            _("Saved the appeal questions.")
            if questions
            else _("Appeals will use the default question.")
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

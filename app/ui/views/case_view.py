import contextlib
from typing import TYPE_CHECKING

import discord
from discord import ButtonStyle, Interaction, ui

from app.db.models.case_logs import CaseLog
from app.db.services.appeal_service import AppealService
from app.db.services.caselog_service import CaseLogService
from app.db.session import session_maker
from app.i18n.context import ExecutionContext
from app.i18n.marker import _
from app.services.modlog import send_mod_log
from app.utils.checks.case_access import case_refusal
from app.utils.core.embed import Embed

if TYPE_CHECKING:
    from app.bot import Carbon


class CaseView(ui.View):
    """Pages through cases, with editing and deleting on the page itself."""

    def __init__(
        self,
        bot: "Carbon",
        interaction: Interaction,
        target: discord.abc.User,
        cases: list[CaseLog],
    ) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        self.interaction = interaction
        self.target = target
        self.cases = cases
        self.index = 0
        self.confirming = False
        self._sync_buttons()

    @property
    def case(self) -> CaseLog:
        return self.cases[self.index]

    def _sync_buttons(self) -> None:
        self.previous.disabled = self.index == 0
        self.next.disabled = self.index == len(self.cases) - 1
        self.delete.label = _("Confirm delete") if self.confirming else _("Delete")

    async def build_embed(self) -> Embed:
        async with session_maker() as session:
            counts = await CaseLogService.count_by_action(
                session, self.case.guild_id, self.case.target_id
            )
            edits = await CaseLogService.get_edits(session, self.case.case_id)
            appeal = await AppealService.get_for_case(session, self.case.case_id)
        return self.bot.case_embeds.case_embed(
            self.case,
            self.target,
            counts,
            edits,
            appeal.status if appeal else None,
            self.index + 1,
            len(self.cases),
        )

    async def refresh(self, interaction: Interaction) -> None:
        self._sync_buttons()
        await interaction.response.edit_message(
            embed=await self.build_embed(), view=self
        )

    async def _refused(self, interaction: Interaction) -> bool:
        refusal = case_refusal(interaction, self.case)
        if refusal is None:
            return False
        await interaction.response.send_message(
            embed=self.bot.embed_factory.error_embed(refusal), ephemeral=True
        )
        return True

    async def interaction_check(self, interaction: Interaction) -> bool:
        ExecutionContext.set_context(interaction)
        return True

    async def on_timeout(self) -> None:
        for item in self.children:
            if isinstance(item, ui.Button):
                item.disabled = True
        with contextlib.suppress(discord.HTTPException):
            await self.interaction.edit_original_response(view=self)

    @ui.button(label=_("Previous"), style=ButtonStyle.secondary)
    async def previous(self, interaction: Interaction, _button: ui.Button) -> None:
        self.index = max(0, self.index - 1)
        self.confirming = False
        await self.refresh(interaction)

    @ui.button(label=_("Next"), style=ButtonStyle.secondary)
    async def next(self, interaction: Interaction, _button: ui.Button) -> None:
        self.index = min(len(self.cases) - 1, self.index + 1)
        self.confirming = False
        await self.refresh(interaction)

    @ui.button(label=_("Edit"), style=ButtonStyle.primary)
    async def edit(self, interaction: Interaction, _button: ui.Button) -> None:
        if not await self._refused(interaction):
            await interaction.response.send_modal(EditReasonModal(self))

    @ui.button(label=_("Delete"), style=ButtonStyle.danger)
    async def delete(self, interaction: Interaction, _button: ui.Button) -> None:
        if await self._refused(interaction):
            return
        if not self.confirming:
            self.confirming = True
            await self.refresh(interaction)
            return

        assert interaction.guild is not None
        case = self.case
        async with session_maker() as session, session.begin():
            await CaseLogService.delete_case(session, case.guild_id, case.case_id)

        self.confirming = False
        self.cases.pop(self.index)
        if self.cases:
            self.index = min(self.index, len(self.cases) - 1)
            await self.refresh(interaction)
        else:
            self.stop()
            await interaction.response.edit_message(
                embed=self.bot.embed_factory.success_embed(
                    _("Case #%(case_id)s was deleted."), case_id=case.case_id
                ),
                view=None,
            )

        await send_mod_log(
            self.bot,
            interaction.guild,
            self.bot.case_embeds.case_deleted_embed(case, interaction.user),
        )


class EditReasonModal(ui.Modal, title=_("Edit reason")):
    def __init__(self, view: CaseView) -> None:
        super().__init__()
        self.view = view
        # Paging while the form is open must not change which case is edited.
        self.case = view.case
        self.reason = ui.TextInput(
            label=_("New reason"),
            style=discord.TextStyle.paragraph,
            default=(view.case.reason or "")[:500],
            max_length=500,
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: Interaction) -> None:
        ExecutionContext.set_context(interaction)
        old = self.case
        async with session_maker() as session, session.begin():
            case = await CaseLogService.edit_reason(
                session,
                old.guild_id,
                old.case_id,
                self.reason.value,
                interaction.user.id,
            )
        if case is None:
            await interaction.response.send_message(
                embed=self.view.bot.embed_factory.error_embed(
                    _("This case no longer exists.")
                ),
                ephemeral=True,
            )
            return
        if old in self.view.cases:
            self.view.cases[self.view.cases.index(old)] = case
        await self.view.refresh(interaction)

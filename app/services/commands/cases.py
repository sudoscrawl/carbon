import discord

from app.bot import Carbon
from app.db.models.case_logs import CaseLog
from app.db.services.caselog_service import CaseLogService
from app.db.session import session_maker
from app.i18n.marker import _
from app.ui.views.case_view import CaseView


class CaseService:
    def __init__(self, bot: Carbon) -> None:
        self.bot = bot

    async def _show(
        self,
        interaction: discord.Interaction,
        target: discord.abc.User,
        cases: list[CaseLog],
    ) -> None:
        view = CaseView(self.bot, interaction, target, cases)
        await interaction.followup.send(
            embed=await view.build_embed(), view=view, ephemeral=True
        )

    async def _history(
        self,
        interaction: discord.Interaction,
        user: discord.User | discord.Member,
    ) -> None:
        assert interaction.guild is not None
        await interaction.response.defer(ephemeral=True)
        async with session_maker() as session:
            cases = await CaseLogService.get_cases_for(
                session, interaction.guild.id, user.id
            )
        if not cases:
            embed = self.bot.embed_factory._build(
                _("**%(user)s** has a clean record."), user=user.name
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return
        await self._show(interaction, user, cases)

    async def _case(self, interaction: discord.Interaction, number: int) -> None:
        assert interaction.guild is not None
        await interaction.response.defer(ephemeral=True)
        async with session_maker() as session:
            case = await CaseLogService.get_case(session, interaction.guild.id, number)
        if case is None:
            embed = self.bot.embed_factory.error_embed(
                _("There is no case #%(case_id)s in this server."), case_id=number
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return
        target = await self.bot.fetch_user(case.target_id)
        await self._show(interaction, target, [case])

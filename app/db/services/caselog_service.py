from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.case_edits import CaseEdit
from app.db.models.case_logs import CaseLog
from app.db.services.guild_service import GuildService
from app.utils.confs.enums import ActionType


class CaseLogService:
    """Case ids are shared by all servers, so every lookup also takes a guild id."""

    @staticmethod
    async def create_new_case(
        session: AsyncSession,
        guild_id: int,
        target_id: int,
        moderator_id: int,
        action_type: ActionType,
        reason: str,
        duration: int = 0,
    ) -> int:
        await GuildService.get_or_create(session, guild_id)
        case = CaseLog(
            guild_id=guild_id,
            target_id=target_id,
            moderator_id=moderator_id,
            action_type=action_type,
            reason=reason,
            duration=duration,
        )
        session.add(case)

        await session.flush()
        return case.case_id

    @staticmethod
    async def get_case(
        session: AsyncSession, guild_id: int, case_id: int
    ) -> CaseLog | None:
        result = await session.execute(
            select(CaseLog).where(
                CaseLog.case_id == case_id, CaseLog.guild_id == guild_id
            )
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def get_cases_for(
        session: AsyncSession, guild_id: int, target_id: int
    ) -> list[CaseLog]:
        """A member's cases, newest first."""
        result = await session.execute(
            select(CaseLog)
            .where(CaseLog.guild_id == guild_id, CaseLog.target_id == target_id)
            .order_by(CaseLog.case_id.desc())
        )
        return list(result.scalars())

    @staticmethod
    async def count_by_action(
        session: AsyncSession, guild_id: int, target_id: int
    ) -> dict[ActionType, int]:
        result = await session.execute(
            select(CaseLog.action_type, func.count())
            .where(CaseLog.guild_id == guild_id, CaseLog.target_id == target_id)
            .group_by(CaseLog.action_type)
        )
        return dict(result.all())

    @staticmethod
    async def has_newer(session: AsyncSession, case: CaseLog) -> bool:
        """Whether the same person got the same action again after this case."""
        result = await session.execute(
            select(CaseLog.case_id)
            .where(
                CaseLog.guild_id == case.guild_id,
                CaseLog.target_id == case.target_id,
                CaseLog.action_type == case.action_type,
                CaseLog.case_id > case.case_id,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    @staticmethod
    async def edit_reason(
        session: AsyncSession,
        guild_id: int,
        case_id: int,
        new_reason: str,
        editor_id: int,
    ) -> CaseLog | None:
        result = await session.execute(
            select(CaseLog)
            .where(CaseLog.case_id == case_id, CaseLog.guild_id == guild_id)
            .with_for_update()
        )
        case = result.scalar_one_or_none()
        if case is None:
            return None

        session.add(
            CaseEdit(
                case_id=case_id,
                old_reason=case.reason,
                new_reason=new_reason,
                edited_by=editor_id,
            )
        )
        case.reason = new_reason
        case.updated_by = editor_id
        await session.flush()
        await session.refresh(case)
        return case

    @staticmethod
    async def get_edits(session: AsyncSession, case_id: int) -> list[CaseEdit]:
        """A case's edits, newest first."""
        result = await session.execute(
            select(CaseEdit)
            .where(CaseEdit.case_id == case_id)
            .order_by(CaseEdit.id.desc())
        )
        return list(result.scalars())

    @staticmethod
    async def delete_case(session: AsyncSession, guild_id: int, case_id: int) -> None:
        await session.execute(
            delete(CaseLog).where(
                CaseLog.case_id == case_id, CaseLog.guild_id == guild_id
            )
        )

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appeal_logs import AppealLog
from app.db.models.appeal_settings import AppealSettings
from app.db.services.guild_service import GuildService
from app.utils.confs.enums import AppealStatus


class AppealService:
    @staticmethod
    async def get_config(session: AsyncSession, guild_id: int) -> AppealSettings:
        config = await session.get(AppealSettings, guild_id)
        if config is None:
            await GuildService.get_or_create(session, guild_id)
            await session.execute(
                insert(AppealSettings)
                .values(guild_id=guild_id)
                .on_conflict_do_nothing()
            )
            config = await session.get_one(AppealSettings, guild_id)
        return config

    @staticmethod
    async def is_open(session: AsyncSession, guild_id: int) -> bool:
        """Whether this server takes appeals and has somewhere to send them."""
        config = await session.get(AppealSettings, guild_id)
        return bool(config and config.is_enabled and config.log_channel_id)

    @staticmethod
    async def create(
        session: AsyncSession,
        guild_id: int,
        user_id: int,
        case_id: int,
        responses: dict[str, str],
    ) -> int | None:
        """Saves an appeal, or returns None if this case already has one."""
        appeal = AppealLog(
            guild_id=guild_id,
            user_id=user_id,
            case_id=case_id,
            status=AppealStatus.PENDING,
            responses=responses,
        )
        try:
            async with session.begin_nested():
                session.add(appeal)
        except IntegrityError:
            return None
        return appeal.appeal_id

    @staticmethod
    async def get(
        session: AsyncSession, guild_id: int, appeal_id: int
    ) -> AppealLog | None:
        result = await session.execute(
            select(AppealLog).where(
                AppealLog.appeal_id == appeal_id, AppealLog.guild_id == guild_id
            )
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def get_for_case(session: AsyncSession, case_id: int) -> AppealLog | None:
        result = await session.execute(
            select(AppealLog).where(AppealLog.case_id == case_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def review(
        session: AsyncSession, appeal_id: int, status: AppealStatus, reviewer_id: int
    ) -> bool:
        """Settles a pending appeal. False if someone else already did."""
        result = await session.execute(
            update(AppealLog)
            .where(
                AppealLog.appeal_id == appeal_id,
                AppealLog.status == AppealStatus.PENDING,
            )
            .values(status=status, reviewed_by=reviewer_id, reviewed_at=func.now())
            .returning(AppealLog.appeal_id)
        )
        return result.scalar_one_or_none() is not None

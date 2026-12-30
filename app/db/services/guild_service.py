import pendulum
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.guild import Guild


class GuildService:
    @staticmethod
    async def get_or_create(session: AsyncSession, guild_id: int) -> Guild:
        result = await session.execute(select(Guild).where(Guild.id == guild_id))
        guild = result.scalar_one_or_none()

        if guild:
            return guild

        # Two commands can get here together, so the second insert does nothing.
        await session.execute(
            insert(Guild)
            .values(id=guild_id, joined_at=pendulum.now("UTC"))
            .on_conflict_do_nothing()
        )
        result = await session.execute(select(Guild).where(Guild.id == guild_id))
        return result.scalar_one()

    @staticmethod
    async def del_guild(session: AsyncSession, guild_id: int) -> None:
        result = await session.execute(select(Guild).where(Guild.id == guild_id))
        guild = result.scalar_one()

        if guild.is_premium:
            return

        await session.delete(guild)

        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()

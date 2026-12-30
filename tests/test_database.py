import asyncio
import os

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.models.guild import Guild
from app.db.services.appeal_service import AppealService
from app.db.services.caselog_service import CaseLogService
from app.db.services.modsettings_service import ModSettingsService
from app.utils.confs.enums import ActionType

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif("TEST_DB_URL" not in os.environ, reason="needs TEST_DB_URL"),
]


@pytest_asyncio.fixture
async def session():
    """A session whose changes are thrown away after the test."""
    engine = create_async_engine(os.environ["TEST_DB_URL"])
    async with engine.connect() as connection, connection.begin() as transaction:
        async with AsyncSession(connection, expire_on_commit=False) as session:
            yield session
        await transaction.rollback()
    await engine.dispose()


async def make_case(session, guild=1, action=ActionType.WARN):
    return await CaseLogService.create_new_case(session, guild, 5, 6, action, "spam")


async def test_cases_never_cross_servers(session):
    case_id = await make_case(session, guild=1)
    await make_case(session, guild=2)

    assert await CaseLogService.get_case(session, 2, case_id) is None
    assert await CaseLogService.edit_reason(session, 2, case_id, "x", 6) is None
    await CaseLogService.delete_case(session, 2, case_id)
    assert await CaseLogService.get_case(session, 1, case_id) is not None
    assert len(await CaseLogService.get_cases_for(session, 1, 5)) == 1


async def test_edit_keeps_the_old_reason(session):
    case_id = await make_case(session)

    case = await CaseLogService.edit_reason(session, 1, case_id, "raiding", 7)
    edits = await CaseLogService.get_edits(session, case_id)

    assert (case.reason, case.updated_by) == ("raiding", 7)
    assert [(e.old_reason, e.new_reason, e.edited_by) for e in edits] == [
        ("spam", "raiding", 7)
    ]
    assert edits[0].edited_at.tzinfo is not None


async def test_counts_and_newer_cases(session):
    old = await make_case(session, action=ActionType.BAN)
    await make_case(session, action=ActionType.UNBAN)
    new = await make_case(session, action=ActionType.BAN)

    counts = await CaseLogService.count_by_action(session, 1, 5)
    assert counts == {ActionType.BAN: 2, ActionType.UNBAN: 1}
    old_case = await CaseLogService.get_case(session, 1, old)
    new_case = await CaseLogService.get_case(session, 1, new)
    assert await CaseLogService.has_newer(session, old_case)
    assert not await CaseLogService.has_newer(session, new_case)


async def test_reason_shortcut_is_expanded(session):
    config = await ModSettingsService.get_guild_config(session, 1)
    config.reason_aliases = [{"name": "spam", "reason": "Spamming links"}]
    await session.flush()

    expand = ModSettingsService.expand_reason
    assert await expand(session, 1, " Spam ") == "Spamming links"
    assert await expand(session, 1, "spam again") == "spam again"


@pytest.mark.parametrize(
    "get_config", [ModSettingsService.get_guild_config, AppealService.get_config]
)
async def test_first_use_by_several_commands_at_once(get_config):
    guild_id = 987654321
    engine = create_async_engine(os.environ["TEST_DB_URL"])

    async def first_use():
        async with AsyncSession(engine) as session, session.begin():
            return (await get_config(session, guild_id)).guild_id

    try:
        results = await asyncio.gather(*[first_use() for _ in range(5)])
        assert results == [guild_id] * 5
    finally:
        async with AsyncSession(engine) as session, session.begin():
            guild = await session.get(Guild, guild_id)
            if guild:
                await session.delete(guild)
        await engine.dispose()

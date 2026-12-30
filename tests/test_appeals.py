"""The whole appeal, from the DM button to the review, on a real database."""

import os
from contextlib import asynccontextmanager
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import discord
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.bot import Carbon
from app.db.models.case_logs import CaseLog
from app.db.services.appeal_service import AppealService
from app.db.services.caselog_service import CaseLogService
from app.ui.views import appeal_views
from app.ui.views.appeal_views import AppealButton, AppealModal, ReviewButton
from app.ui.views.case_view import CaseView
from app.ui.views.setup_view import SetupView
from app.utils.confs.enums import ActionType, AppealStatus

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif("TEST_DB_URL" not in os.environ, reason="needs TEST_DB_URL"),
]
GUILD, USER, MOD, CHANNEL = 1, 5, 6, 77


@pytest_asyncio.fixture
async def maker():
    """Stands in for session_maker, and throws everything away after the test."""
    engine = create_async_engine(os.environ["TEST_DB_URL"])
    async with engine.connect() as connection, connection.begin() as transaction:

        @asynccontextmanager
        async def session_maker():
            async with AsyncSession(
                connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ) as session:
                yield session

        names = ("appeal_views", "case_view", "setup_view")
        patches = [
            patch(f"app.ui.views.{name}.session_maker", session_maker) for name in names
        ]
        with patch.object(appeal_views, "send_mod_log", AsyncMock()):
            for p in patches:
                p.start()
            yield session_maker
            for p in patches:
                p.stop()
        await transaction.rollback()
    await engine.dispose()


@pytest.fixture
def guild():
    guild = MagicMock(spec=discord.Guild, id=GUILD, owner_id=99, icon=None)
    guild.name = "Server"
    guild.get_channel.return_value = AsyncMock(spec=discord.TextChannel)
    return guild


@pytest.fixture
def bot(guild):
    bot = Carbon()
    bot.i18n.gettext = lambda msgid, locale_type=None, locale=None, **kw: msgid % kw
    bot.get_guild = Mock(return_value=guild)
    user = AsyncMock(spec=discord.User, id=USER)
    user.name = "alex"
    user.display_avatar.url = "https://example.com/a.png"
    bot.fetch_user = AsyncMock(return_value=user)
    return bot


def click(bot, user_id, guild=None, **permissions):
    interaction = MagicMock(spec=discord.Interaction, client=bot, guild=guild)
    interaction.response = AsyncMock()
    interaction.response.is_done = Mock(return_value=True)
    interaction.followup = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    interaction.message = Mock(embeds=[discord.Embed(title="New Appeal")])
    interaction.user = Mock(spec=discord.Member, id=user_id, mention=f"<@{user_id}>")
    interaction.user.name = "alex"
    interaction.user.display_avatar.url = "https://example.com/a.png"
    interaction.user.guild_permissions = discord.Permissions(**permissions)
    return interaction


def last_error(interaction):
    return interaction.followup.send.await_args.kwargs["embed"].description


async def open_case(maker, action=ActionType.BAN, duration=0):
    async with maker() as session, session.begin():
        config = await AppealService.get_config(session, GUILD)
        config.log_channel_id = CHANNEL
        return await CaseLogService.create_new_case(
            session, GUILD, USER, MOD, action, "100% spam", duration
        )


async def submit(bot, case_id, user_id=USER):
    interaction = click(bot, user_id)
    modal = AppealModal(case_id, ["Why should we reverse this?"])
    modal.children[0]._value = "It was 50% my fault"
    await modal.on_submit(interaction)
    return interaction


async def appeal_for(maker, case_id):
    async with maker() as session:
        return await AppealService.get_for_case(session, case_id)


async def test_approving_a_ban_unbans_and_tells_the_user(maker, bot, guild):
    case_id = await open_case(maker)
    await submit(bot, case_id)
    card = guild.get_channel.return_value.send.await_args.kwargs["embed"]
    assert any(f.value == "100% spam" for f in card.fields)
    assert any(f.value == "It was 50% my fault" for f in card.fields)
    assert "Nothing on record" in card.description
    appeal = await appeal_for(maker, case_id)

    interaction = click(bot, MOD, guild, ban_members=True)
    await ReviewButton("approve", appeal.appeal_id).callback(interaction)

    assert guild.unban.await_args.args[0].id == USER
    assert (await appeal_for(maker, case_id)).status == AppealStatus.APPROVED
    assert interaction.edit_original_response.await_args.kwargs["view"] is None
    bot.fetch_user.return_value.send.assert_awaited_once()
    async with maker() as session:
        cases = await CaseLogService.get_cases_for(session, GUILD, USER)
    assert [c.action_type for c in cases] == [ActionType.UNBAN, ActionType.BAN]


async def test_one_appeal_per_case_and_only_by_its_target(maker, bot):
    case_id = await open_case(maker)

    stranger = await submit(bot, case_id, user_id=123)
    assert "no longer exists" in last_error(stranger)

    await submit(bot, case_id)
    again = await submit(bot, case_id)
    assert "already appealed" in last_error(again)


async def test_database_refuses_a_second_appeal(maker):
    case_id = await open_case(maker)
    async with maker() as session, session.begin():
        assert await AppealService.create(session, GUILD, USER, case_id, {})
        assert await AppealService.create(session, GUILD, USER, case_id, {}) is None


async def test_reviewer_needs_the_permission(maker, bot, guild):
    case_id = await open_case(maker)
    await submit(bot, case_id)
    appeal = await appeal_for(maker, case_id)

    interaction = click(bot, MOD, guild, manage_messages=True)
    await ReviewButton("approve", appeal.appeal_id).callback(interaction)

    guild.unban.assert_not_awaited()
    assert "required permissions" in last_error(interaction)


async def test_failed_unban_leaves_the_appeal_open(maker, bot, guild):
    case_id = await open_case(maker)
    await submit(bot, case_id)
    appeal = await appeal_for(maker, case_id)
    guild.unban.side_effect = discord.Forbidden(Mock(status=403), "no")

    interaction = click(bot, MOD, guild, ban_members=True)
    await ReviewButton("approve", appeal.appeal_id).callback(interaction)

    assert (await appeal_for(maker, case_id)).status == AppealStatus.PENDING
    interaction.edit_original_response.assert_not_awaited()


async def test_old_appeal_cannot_lift_a_newer_ban(maker, bot, guild):
    case_id = await open_case(maker)
    await submit(bot, case_id)
    appeal = await appeal_for(maker, case_id)
    await open_case(maker)

    interaction = click(bot, MOD, guild, ban_members=True)
    await ReviewButton("approve", appeal.appeal_id).callback(interaction)

    guild.unban.assert_not_awaited()
    assert "newer case" in last_error(interaction)


async def test_unsent_card_lets_the_user_try_again(maker, bot, guild):
    case_id = await open_case(maker)
    guild.get_channel.return_value.send.side_effect = OSError

    await submit(bot, case_id)

    assert await appeal_for(maker, case_id) is None


async def test_only_the_matching_timeout_is_ended(maker, bot, guild):
    case_id = await open_case(maker, ActionType.TIMEOUT, duration=3600)
    member = AsyncMock(spec=discord.Member)
    guild.fetch_member = AsyncMock(return_value=member)
    async with maker() as session, session.begin():
        case = await session.get(CaseLog, case_id)
        ends_at = case.created_at + timedelta(hours=1)

        member.timed_out_until = ends_at + timedelta(days=1)
        await appeal_views.reverse_case(session, guild, case, MOD)
        member.timeout.assert_not_awaited()

        member.timed_out_until = ends_at + timedelta(seconds=2)
        await appeal_views.reverse_case(session, guild, case, MOD)
        member.timeout.assert_awaited_once()


async def test_buttons_are_found_again_after_a_restart(maker, bot):
    for item, custom_id in (
        (AppealButton(41), "carbon:appeal:41"),
        (ReviewButton("decline", 7), "carbon:review:decline:7"),
    ):
        match = item.template.fullmatch(custom_id)
        again = await type(item).from_custom_id(Mock(), Mock(), match)
        assert again.item.custom_id == custom_id


async def test_cards_render(maker, bot):
    case_id = await open_case(maker, ActionType.TIMEOUT, duration=5400)
    async with maker() as session, session.begin():
        case = await CaseLogService.edit_reason(session, GUILD, case_id, "raid", MOD)
    await submit(bot, case_id)
    view = CaseView(bot, Mock(), bot.fetch_user.return_value, [case])

    embed = await view.build_embed()
    values = {f.name: f.value for f in embed.fields}
    assert values["Reason"] == "raid"
    assert values["Duration"] == "1 hour 30 minutes"
    assert values["Appeal"] == "Waiting for review"
    assert "100% spam" in values["Earlier reasons"]

    embed = await SetupView(bot, Mock(guild=Mock(id=GUILD))).load()
    assert f"<#{CHANNEL}>" in [f.value for f in embed.fields]

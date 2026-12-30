from unittest.mock import AsyncMock, MagicMock, Mock, patch

import discord
import pytest

from app.i18n.manager import I18nManager
from app.services.commands.moderation import ModCmdService
from app.ui.embeds.log_embeds import LogEmbed
from app.utils.helpers.embed_factory import EmbedFactory

MODULE = "app.services.commands.moderation"


@pytest.fixture
def calls():
    """The order in which the DM and the action happened."""
    return []


@pytest.fixture
def service():
    i18n = I18nManager()
    i18n.gettext = lambda msgid, locale_type=None, locale=None, **kw: msgid % kw
    bot = Mock()
    bot.embed_factory = EmbedFactory(i18n)
    bot.log_embeds = LogEmbed(i18n)
    return ModCmdService(bot)


@pytest.fixture
def interaction():
    interaction = MagicMock(spec=discord.Interaction)
    interaction.response = AsyncMock()
    interaction.followup = AsyncMock()
    interaction.user = Mock(spec=discord.Member, id=2, mention="<@2>")
    interaction.user.name = "mod"
    interaction.user.top_role.position = 10
    guild = interaction.guild = Mock(spec=discord.Guild, id=1, owner_id=99, icon=None)
    guild.name = "Server"
    guild.me = Mock(spec=discord.Member, id=3)
    guild.me.top_role.position = 20
    return interaction


@pytest.fixture
def target(calls):
    target = Mock(spec=discord.Member, id=4, mention="<@4>")
    target.name = "alex"
    target.top_role.position = 5
    target.display_avatar.url = "https://example.com/a.png"
    target.send = AsyncMock(side_effect=lambda **_: calls.append("dm") or AsyncMock())
    target.ban = AsyncMock(side_effect=lambda **_: calls.append("ban"))
    target.timeout = AsyncMock()
    return target


@pytest.fixture
def db():
    with (
        patch(f"{MODULE}.session_maker", MagicMock()) as maker,
        patch(f"{MODULE}.CaseLogService", AsyncMock()) as cases,
        patch(f"{MODULE}.GuildCache", AsyncMock()) as cache,
        patch(f"{MODULE}.ModSettingsService", AsyncMock()) as settings,
        patch(f"{MODULE}.AppealService", AsyncMock()) as appeals,
        patch(f"{MODULE}.send_mod_log", AsyncMock()) as log,
    ):
        session = maker.return_value
        session.__aenter__.return_value.begin = MagicMock()
        cases.create_new_case.return_value = 41
        cache.get_if_dm_enabled.return_value = True
        appeals.is_open.return_value = True
        settings.expand_reason.side_effect = lambda _s, _g, reason: reason
        yield Mock(cases=cases, cache=cache, log=log)


def reply(interaction) -> discord.Embed:
    interaction.followup.send.assert_awaited_once()
    return interaction.followup.send.await_args.kwargs["embed"]


def forbidden():
    return discord.Forbidden(Mock(status=403, reason="no"), "no")


@pytest.mark.asyncio
async def test_higher_ranked_target_is_never_touched(service, interaction, target, db):
    target.top_role.position = 15

    await service._ban(interaction, target, "spam")

    target.ban.assert_not_awaited()
    target.send.assert_not_awaited()
    db.cases.create_new_case.assert_not_awaited()
    assert "Your role must be higher" in reply(interaction).description


@pytest.mark.asyncio
async def test_dm_is_sent_before_the_ban(service, interaction, target, db, calls):
    await service._ban(interaction, target, "spam")

    assert calls == ["dm", "ban"]
    button = target.send.await_args.kwargs["view"].children[0]
    assert button.item.custom_id == "carbon:appeal:41"
    assert "was banned" in reply(interaction).description
    db.log.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_ban_is_undone_and_reported(service, interaction, target, db):
    dm = AsyncMock()
    target.send = AsyncMock(return_value=dm)
    target.ban.side_effect = forbidden()

    await service._ban(interaction, target, "spam")

    dm.delete.assert_awaited_once()
    assert db.cases.delete_case.await_args.args[1:] == (1, 41)
    assert "permission" in reply(interaction).description
    db.log.assert_not_awaited()


@pytest.mark.asyncio
async def test_closed_dms_are_reported(service, interaction, target, db):
    target.send.side_effect = forbidden()

    await service._ban(interaction, target, "spam")

    target.ban.assert_awaited_once()
    assert any("did not receive" in f.value for f in reply(interaction).fields)


@pytest.mark.asyncio
async def test_ban_still_works_when_the_database_is_down(
    service, interaction, target, db
):
    db.cases.create_new_case.side_effect = OSError

    await service._ban(interaction, target, "spam")

    target.ban.assert_awaited_once()
    assert any("not be saved" in f.value for f in reply(interaction).fields)


@pytest.mark.asyncio
async def test_unsaved_warning_is_an_error(service, interaction, target, db):
    db.cases.create_new_case.side_effect = OSError

    await service._warn(interaction, target, "spam")

    target.send.assert_not_awaited()
    assert "Something went wrong" in reply(interaction).description


@pytest.mark.asyncio
async def test_timeout_over_28_days_is_refused(service, interaction, target, db):
    await service._timeout(interaction, target, "29d", "spam")

    target.timeout.assert_not_awaited()
    assert "28 days" in reply(interaction).description

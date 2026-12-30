from unittest.mock import AsyncMock, MagicMock, Mock, patch

import discord
import pytest

from app.services.commands.management import ManagementService

MODULE = "app.services.commands.management"


@pytest.fixture
def config():
    with (
        patch(f"{MODULE}.session_maker", MagicMock()) as maker,
        patch(f"{MODULE}.ModSettingsService", AsyncMock()) as settings,
        patch(f"{MODULE}.send_mod_log", AsyncMock()),
    ):
        session = maker.return_value.__aenter__.return_value
        session.begin = MagicMock()
        session.refresh = AsyncMock()
        config = settings.get_guild_config.return_value = Mock(locked_channels={})
        yield config


@pytest.fixture
def channel():
    channel = Mock(spec=discord.TextChannel, id=7)
    channel.overwrite = discord.PermissionOverwrite()
    channel.overwrites_for.side_effect = lambda _: discord.PermissionOverwrite(
        **dict(channel.overwrite)
    )

    async def set_permissions(_role, *, overwrite, reason):
        channel.overwrite = overwrite or discord.PermissionOverwrite()

    channel.set_permissions = AsyncMock(side_effect=set_permissions)
    return channel


async def run(name, channel):
    interaction = MagicMock(spec=discord.Interaction)
    interaction.response = AsyncMock()
    interaction.followup = AsyncMock()
    interaction.user = Mock(spec=discord.Member)
    service = ManagementService(Mock())
    await getattr(service, name)(interaction, channel, "raid")


@pytest.mark.asyncio
@pytest.mark.parametrize("before", [None, True])
async def test_unlock_restores_what_was_there(config, channel, before):
    channel.overwrite.update(send_messages=before, view_channel=True)

    await run("_lock", channel)
    assert channel.overwrite.send_messages is False
    assert channel.overwrite.view_channel is True

    await run("_unlock", channel)
    assert channel.overwrite.send_messages is before
    assert channel.overwrite.view_channel is True
    assert config.locked_channels == {}


@pytest.mark.asyncio
async def test_failed_lock_removes_its_notice(config, channel):
    channel.set_permissions.side_effect = discord.Forbidden(Mock(status=403), "no")

    await run("_lock", channel)

    channel.send.return_value.delete.assert_awaited_once()


@pytest.mark.asyncio
async def test_locking_twice_changes_nothing(config, channel):
    channel.overwrite.update(send_messages=False)

    await run("_lock", channel)

    channel.set_permissions.assert_not_awaited()

from unittest.mock import AsyncMock

import pytest

from app.bot import Carbon


@pytest.mark.asyncio
async def test_every_command_loads_and_fits_discords_limits():
    bot = Carbon()
    for name in ("general", "management", "misc", "moderation"):
        await bot.load_extension(f"app.modules.commands.{name}")
    for name in ("connections", "guild_events"):
        await bot.load_extension(f"app.modules.listeners.{name}")

    for command in bot.tree.walk_commands():
        assert len(command.description) <= 100, command.qualified_name
        for parameter in getattr(command, "parameters", []):
            assert len(str(parameter.description)) <= 100, command.qualified_name
            assert parameter.description != "…", command.qualified_name
    for command in bot.tree.get_commands():
        assert command.to_dict(bot.tree)


@pytest.mark.asyncio
async def test_startup_syncs_once_and_stops_on_a_broken_extension():
    bot = Carbon()
    bot.tree.sync = AsyncMock()
    await bot.setup_hook()
    bot.tree.sync.assert_awaited_once()

    broken = Carbon()
    broken.tree.sync = AsyncMock()
    broken.load_extension = AsyncMock(side_effect=ImportError)
    with pytest.raises(ImportError):
        await broken.setup_hook()
    broken.tree.sync.assert_not_awaited()

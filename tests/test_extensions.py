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

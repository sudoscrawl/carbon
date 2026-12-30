from unittest.mock import AsyncMock

import pytest

from app.bot import Carbon
from app.services.commands.general import GeneralService


@pytest.mark.asyncio
async def test_help_for_a_group_lists_its_subcommands():
    bot = Carbon()
    await bot.load_extension("app.modules.commands.misc")
    interaction = AsyncMock()

    await GeneralService(bot)._help(interaction, "avatar")

    embed = interaction.response.send_message.call_args.kwargs["embed"]
    assert [(field.name, field.value) for field in embed.fields[1:]] == [
        ("`/avatar get`", "Get avatar of a user."),
        ("`/avatar guild`", "Get the guild avatar of a user."),
        ("`/avatar user`", "Get the main avatar of a user."),
    ]

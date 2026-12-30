from unittest.mock import AsyncMock, MagicMock, Mock, patch

import discord
import pytest

from app.services.commands.management import ManagementService


@pytest.mark.asyncio
async def test_filtered_purge_stops_at_the_count():
    messages = [Mock(author=Mock(bot=i % 2 == 0)) for i in range(20)]

    async def purge(*, limit, check):
        return [m for m in messages[:limit] if check(m)]

    interaction = MagicMock(spec=discord.Interaction)
    interaction.response = AsyncMock()
    interaction.followup = AsyncMock()
    interaction.channel = Mock(spec=discord.TextChannel, purge=purge)
    bot = Mock()

    with patch("app.services.commands.management.send_mod_log", AsyncMock()):
        await ManagementService(bot)._purge_bots(interaction, 3)

    assert bot.embed_factory.success_embed.call_args.kwargs["count"] == 3

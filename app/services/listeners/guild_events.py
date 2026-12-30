import discord

from app.bot import Carbon
from app.db.cache.guild_cache import GuildCache
from app.db.services.guild_service import GuildService
from app.db.session import session_maker
from app.i18n.marker import _
from app.ui.views.setup_view import WelcomeView


class Service:
    def __init__(self, bot: Carbon) -> None:
        self.bot = bot

    async def _guild_join(self, guild: discord.Guild) -> None:
        async with session_maker() as session, session.begin():
            await GuildService.get_or_create(session, guild.id)

        await self._send_welcome(guild)

    async def _send_welcome(self, guild: discord.Guild) -> None:
        def can_post(channel: discord.TextChannel) -> bool:
            allowed = channel.permissions_for(guild.me)
            return (
                allowed.view_channel and allowed.send_messages and allowed.embed_links
            )

        channels = [guild.system_channel, *guild.text_channels]
        channel = next((c for c in channels if c and can_post(c)), None)
        if channel is None:
            return

        embed = self.bot.embed_factory._build(
            _("Pick a channel for mod logs and appeals, and you're ready."),
            locale=guild.preferred_locale,
        )
        embed.set_title_i18n(_("👋 Welcome to Carbon!"))
        embed.set_footer_i18n(_("Use /help to see every command."))
        await channel.send(embed=embed, view=WelcomeView(self.bot))

    async def _guild_leave(self, guild: discord.Guild) -> None:
        async with session_maker() as session, session.begin():
            await GuildService.del_guild(session, guild.id)
        await GuildCache.clear(self.bot, guild.id)

import discord

from app.bot import Carbon
from app.db.cache.guild_cache import GuildCache
from app.db.session import session_maker


async def send_mod_log(bot: Carbon, guild: discord.Guild, embed: discord.Embed) -> None:
    """Posts to the server's mod log channel. A failed log never fails the action."""
    try:
        async with session_maker() as session, session.begin():
            channel_id = await GuildCache.get_modlog_channel_id(bot, session, guild.id)
        if channel_id is None:
            return
        channel = guild.get_channel(channel_id) or await guild.fetch_channel(channel_id)
        if isinstance(channel, discord.TextChannel):
            await channel.send(embed=embed)
    except Exception as e:
        bot.logger.error(f"Mod log failed for guild {guild.id}: {e}")

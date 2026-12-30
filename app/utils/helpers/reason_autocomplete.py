import discord
from discord import app_commands

from app.db.services.modsettings_service import ModSettingsService
from app.db.session import session_maker


async def reason_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    """Offers this server's reason shortcuts."""
    if interaction.guild is None:
        return []
    async with session_maker() as session, session.begin():
        config = await ModSettingsService.get_guild_config(
            session, interaction.guild.id
        )
        aliases = config.reason_aliases
    return [
        app_commands.Choice(
            name=f"{alias['name']}: {alias['reason']}"[:100], value=alias["name"]
        )
        for alias in aliases
        if current.lower() in alias["name"]
    ][:25]

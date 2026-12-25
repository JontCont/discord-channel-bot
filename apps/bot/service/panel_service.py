import inspect
from typing import Any

import discord
from discord.ext import commands


def resolve_text_channel(guild: Any, target: str | None) -> discord.TextChannel | None:
    """Resolve a guild text channel by numeric ID (or <#id> mention) or exact name."""
    if guild is None or not isinstance(target, str):
        return None
    cleaned = target.strip()
    if not cleaned:
        return None
    raw_id = (
        cleaned[2:-1].strip()
        if cleaned.startswith("<#") and cleaned.endswith(">")
        else cleaned
    )
    text_channels = getattr(guild, "text_channels", ())
    try:
        iter(text_channels)
    except TypeError:
        text_channels = ()
    if raw_id.isdigit():
        channel_id = int(raw_id)
        get_channel = getattr(guild, "get_channel", None)
        if callable(get_channel):
            found = get_channel(channel_id)
            if isinstance(found, discord.TextChannel):
                return found
        for channel in text_channels:
            if getattr(channel, "id", None) == channel_id:
                return channel
    for channel in text_channels:
        if getattr(channel, "name", None) == cleaned:
            return channel
    return None


async def find_panel_message(
    bot: commands.Bot,
    channel: discord.TextChannel,
    *,
    embed_title: str | None = None,
    previous_titles: tuple[str, ...] = (),
    component_prefix: str | None = None,
    message_id: int | None = None,
) -> discord.Message | None:
    """Locate an existing bot panel message in pins or recent channel history."""
    def matches(message: discord.Message) -> bool:
        if message.author != bot.user:
            return False
        if message_id is not None and message.id == message_id:
            return True
        if component_prefix:
            ids = [
                component.custom_id
                for row in message.components
                if isinstance(row, discord.ActionRow)
                for component in row.children
                if isinstance(component, (discord.Button, discord.SelectMenu)) and component.custom_id
            ]
            if ids:
                return any(custom_id.startswith(component_prefix) for custom_id in ids)
        titles = tuple(title for title in (embed_title, *previous_titles) if title)
        if not titles:
            return False
        return any(item.title in titles for item in message.embeds)

    pins = channel.pins()
    if inspect.isawaitable(pins):
        pinned_messages = await pins
    else:
        pinned_messages = [message async for message in pins]
    message = next((item for item in pinned_messages if matches(item)), None)
    if message is None:
        async for item in channel.history(limit=100):
            if matches(item):
                message = item
                break
    return message


async def upsert_panel(
    bot: commands.Bot,
    channel: discord.TextChannel,
    embed: discord.Embed,
    view: discord.ui.View,
    *,
    previous_titles: tuple[str, ...] = (),
    component_prefix: str | None = None,
    message_id: int | None = None,
) -> discord.Message:
    if len(embed.description or "") > 4096 or len(embed) > 6000:
        raise ValueError("Panel text, including dynamic skill rows, exceeds Discord embed limits.")

    message = await find_panel_message(
        bot,
        channel,
        embed_title=embed.title,
        previous_titles=previous_titles,
        component_prefix=component_prefix,
        message_id=message_id,
    )
    if message is None:
        message = await channel.send(embed=embed, view=view)
    else:
        await message.edit(embed=embed, view=view)
    if not message.pinned:
        await message.pin(reason="Keep community panel accessible")
    return message

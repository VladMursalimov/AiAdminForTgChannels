"""Проверяет доступные поля full_chat для канала."""
import asyncio
from telethon import TelegramClient
from telethon.tl import functions
from config.settings import settings

async def main():
    client = TelegramClient(
        "parser_session",
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )
    await client.start()
    try:
        channel = await client.get_entity("goydaputinnews")
        print(f"Channel: {channel.id}, username={channel.username}")
        print(f"Channel attrs with 'link/mono/forum/direct/broadcast':")
        for attr in sorted(dir(channel)):
            if attr.startswith("_"):
                continue
            low = attr.lower()
            if any(k in low for k in ("link", "mono", "forum", "direct", "broadcast")):
                print(f"  {attr} = {getattr(channel, attr, '?')}")

        full = await client(functions.channels.GetFullChannelRequest(channel))
        fc = full.full_chat
        print(f"\nFullChat type: {type(fc).__name__}")
        print(f"FullChat attrs with 'link/mono/forum/direct/broadcast':")
        for attr in sorted(dir(fc)):
            if attr.startswith("_"):
                continue
            low = attr.lower()
            if any(k in low for k in ("link", "mono", "forum", "direct", "broadcast")):
                print(f"  {attr} = {getattr(fc, attr, '?')}")

        print(f"\nlinked_chat_id = {getattr(fc, 'linked_chat_id', 'NOT FOUND')}")

        # Try raw: dump all chats from full response
        print(f"\nChats in full response: {len(full.chats)}")
        for chat in full.chats:
            print(f"  id={chat.id} type={type(chat).__name__} username={getattr(chat, 'username', None)} megagroup={getattr(chat, 'megagroup', None)} forum={getattr(chat, 'forum', None)}")
    finally:
        await client.disconnect()

asyncio.run(main())

"""Диагностика поддержки monoforum в Telethon."""
import telethon
print("Telethon version:", telethon.__version__)

from telethon.tl.types import ChannelFull
fields = [f for f in dir(ChannelFull) if "mono" in f.lower() or "linked" in f.lower() or "direct" in f.lower()]
print("ChannelFull monoforum/linked fields:", fields)

from telethon.tl.types import Channel
fields2 = [f for f in dir(Channel) if "mono" in f.lower() or "linked" in f.lower() or "direct" in f.lower() or "broadcast_messages" in f.lower()]
print("Channel monoforum/linked fields:", fields2)

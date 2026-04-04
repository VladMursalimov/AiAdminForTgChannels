from pathlib import Path

from telethon import TelegramClient
from telethon.tl import functions
from telethon.tl.types import Message, InputPeerChannel, InputPeerUser

from config.bot_profile import BotProfile


def _get_temp_image_dir(images_dir: str) -> Path:
    temp_dir = Path(images_dir) / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    return temp_dir


class TelegramChannelParser:
    """Парсер Telegram каналов"""
    
    def __init__(self, channel_username: str, profile: BotProfile):
        self.channel_username = channel_username
        self.profile = profile
        self.client = TelegramClient(
            self.profile.parser_session_path,
            self.profile.telegram_api_id,
            self.profile.telegram_api_hash
        )

    async def _download_image(self, message: Message) -> str | None:
        """Сохраняет фото из Telegram поста локально и возвращает путь"""
        if not message.photo:
            return None

        image_dir = _get_temp_image_dir(self.profile.images_dir)
        image_path = image_dir / f"{self.channel_username}_{message.id}.jpg"

        downloaded_path = await self.client.download_media(message.photo, file=str(image_path))
        return downloaded_path
    
    async def fetch(self, limit: int = 10) -> list[dict]:
        """
        Получение последних сообщений из канала
        
        Args:
            limit: количество сообщений для получения
        
        Returns:
            list: список сообщений с полями title, content, original_id
        """
        news_items = []
        
        try:
            await self.client.start()
            
            async for message in self.client.iter_messages(
                self.channel_username,
                limit=limit
            ):
                if message.text:
                    image_url = await self._download_image(message)
                    item = {
                        'title': message.text[:50] + '...' if len(message.text) > 50 else message.text,
                        'content': message.text,
                        'link': f"https://t.me/{self.channel_username}/{message.id}",
                        'published': message.date.isoformat(),
                        'original_id': str(message.id),
                        'image_url': image_url
                    }
                    news_items.append(item)
            
            return news_items
        except Exception as e:
            print(f"Ошибка парсинга Telegram канала {self.channel_username}: {e}")
            return []
        finally:
            await self.client.disconnect()


class TelegramDMParser:
    """
    Парсер Direct Messages каналу (Monoforum).

    Читает сообщения, отправленные пользователями в DM канала.
    Канал должен иметь включённые Direct Messages (linked_monoforum_id).
    """

    def __init__(self, channel_username: str, profile: BotProfile):
        self.channel_username = channel_username
        self.profile = profile
        self.client = TelegramClient(
            self.profile.parser_session_path,
            self.profile.telegram_api_id,
            self.profile.telegram_api_hash,
        )

    async def _get_monoforum_id(self):
        """Получает ID и entity monoforum (DM-группы) по каналу."""
        channel = await self.client.get_entity(self.channel_username)

        # linked_monoforum_id находится на объекте Channel
        monoforum_id = getattr(channel, "linked_monoforum_id", None)
        if not monoforum_id:
            # Fallback: ищем в full response chats
            full = await self.client(functions.channels.GetFullChannelRequest(channel))
            for chat in full.chats:
                if getattr(chat, "monoforum", False):
                    monoforum_id = chat.id
                    break

        if not monoforum_id:
            print(f"⚠️ У канала @{self.channel_username} не включены Direct Messages (нет monoforum)")
            return None

        # Получаем entity по ID из chats
        try:
            monoforum_entity = await self.client.get_entity(monoforum_id)
        except Exception:
            # Если get_entity не сработает — ищем в full.chats
            full = await self.client(functions.channels.GetFullChannelRequest(channel))
            monoforum_entity = None
            for chat in full.chats:
                if chat.id == monoforum_id:
                    monoforum_entity = chat
                    break
            if not monoforum_entity:
                print(f"⚠️ Не удалось получить entity monoforum {monoforum_id}")
                return None

        return monoforum_entity

    async def _download_image(self, message: Message) -> str | None:
        """Сохраняет фото из DM-сообщения локально и возвращает путь."""
        if not message.photo:
            return None

        image_dir = _get_temp_image_dir(self.profile.images_dir)
        image_path = image_dir / f"dm_{self.channel_username}_{message.id}.jpg"

        downloaded_path = await self.client.download_media(message.photo, file=str(image_path))
        return downloaded_path

    async def fetch(self, limit: int = 20) -> list[dict]:
        """
        Получение последних DM-сообщений каналу.

        Returns:
            list: список сообщений с полями title, content, link, original_id и т.д.
        """
        news_items = []

        try:
            await self.client.start()

            monoforum_entity = await self._get_monoforum_id()
            if not monoforum_entity:
                return []

            monoforum_peer = InputPeerChannel(monoforum_entity.id, monoforum_entity.access_hash)

            result = await self.client(functions.messages.GetSavedDialogsRequest(
                exclude_pinned=False,
                offset_date=0,
                offset_id=0,
                offset_peer=InputPeerUser(0, 0),
                limit=50,
                hash=0,
                parent_peer=monoforum_peer,
            ))

            dialogs = getattr(result, "dialogs", [])
            users_map = {u.id: u for u in getattr(result, "users", [])}

            for dialog in dialogs:
                peer = dialog.peer
                user_id = getattr(peer, "user_id", None)
                if not user_id:
                    continue

                user = users_map.get(user_id)
                user_peer = InputPeerUser(user.id, user.access_hash) if user else InputPeerUser(user_id, 0)

                # Читаем последние сообщения этого пользователя
                history = await self.client(functions.messages.GetSavedHistoryRequest(
                    parent_peer=monoforum_peer,
                    peer=user_peer,
                    offset_id=0,
                    offset_date=0,
                    add_offset=0,
                    limit=limit,
                    max_id=0,
                    min_id=0,
                    hash=0,
                ))

                for msg in getattr(history, "messages", []):
                    if not isinstance(msg, Message):
                        continue
                    if not msg.message and not msg.photo:
                        continue

                    text = msg.message or ""
                    sender_name = ""
                    if user:
                        sender_name = (user.first_name or "") + (" " + user.last_name if user.last_name else "")

                    image_url = await self._download_image(msg)

                    title_text = text[:50] + "..." if len(text) > 50 else (text or "[фото]")
                    item = {
                        "title": title_text,
                        "content": f"[DM от {sender_name.strip() or user_id}]\n\n{text}" if text else f"[DM от {sender_name.strip() or user_id}] [фото]",
                        "link": f"https://t.me/c/{monoforum_entity.id}/{msg.id}",
                        "published": msg.date.isoformat(),
                        "original_id": f"dm_{monoforum_entity.id}_{msg.id}",
                        "image_url": image_url,
                    }
                    news_items.append(item)

            return news_items

        except Exception as e:
            print(f"Ошибка парсинга DM канала @{self.channel_username}: {e}")
            return []
        finally:
            await self.client.disconnect()

from pathlib import Path

from telethon import TelegramClient
from telethon.tl.types import Message

from config.bot_profile import BotProfile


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

        image_dir = Path(self.profile.images_dir)
        image_dir.mkdir(parents=True, exist_ok=True)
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

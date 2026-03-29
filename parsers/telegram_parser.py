from telethon import TelegramClient
from telethon.tl.types import Message
from config.settings import settings


class TelegramChannelParser:
    """Парсер Telegram каналов"""
    
    def __init__(self, channel_username: str):
        self.channel_username = channel_username
        self.client = TelegramClient(
            'parser_session',
            settings.telegram_api_id,
            settings.telegram_api_hash
        )
    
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
                if message.text and not message.media:
                    item = {
                        'title': message.text[:50] + '...' if len(message.text) > 50 else message.text,
                        'content': message.text,
                        'link': f"https://t.me/{self.channel_username}/{message.id}",
                        'published': message.date.isoformat(),
                        'original_id': str(message.id)
                    }
                    news_items.append(item)
            
            return news_items
        except Exception as e:
            print(f"Ошибка парсинга Telegram канала {self.channel_username}: {e}")
            return []
        finally:
            await self.client.disconnect()

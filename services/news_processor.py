import asyncio
from database.db import Database
from llm.ollama_client import OllamaClient
from parsers.rss_parser import RSSParser
from parsers.telegram_parser import TelegramChannelParser
from config.settings import settings
from prompts import TOPIC_PROMPT, STYLE_PROMPT


class NewsProcessor:
    """Обработчик новостей"""
    
    def __init__(self, db: Database, ollama: OllamaClient, bot=None):
        self.db = db
        self.ollama = ollama
        self.bot = bot
    
    async def process_all_sources(self) -> int:
        """
        Обработка всех активных источников
        
        Returns:
            int: количество обработанных новостей
        """
        sources = await self.db.get_active_sources()
        processed_count = 0
        
        for source in sources:
            source_dict = dict(source)
            source_id = source_dict['id']
            url = source_dict['url']
            source_type = source_dict['source_type']
            
            # Получаем новости из источника
            if source_type == 'rss':
                parser = RSSParser(url)
                news_items = await parser.fetch()
            elif source_type == 'telegram':
                channel_name = url.replace('https://t.me/', '').replace('@', '')
                parser = TelegramChannelParser(channel_name)
                news_items = await parser.fetch()
            else:
                continue
            
            # Обрабатываем каждую новость
            for item in news_items:
                # Проверяем, не обрабатывали ли уже эту новость
                exists = await self.db.check_news_exists(source_id, item['original_id'])
                if exists:
                    continue
                
                # Формируем полный текст для анализа
                full_content = f"{item['title']}\n\n{item['content']}"
                
                # Фильтруем через ИИ
                is_relevant, reason = self.ollama.filter_content(
                    full_content,
                    TOPIC_PROMPT
                )
                
                if is_relevant:
                    print(f"✅ Новость подходит: {item['title'][:50]}...")
                    print(f"   Причина: {reason}")
                    
                    # Генерируем саммари
                    summary = self.ollama.generate_summary(full_content, STYLE_PROMPT)
                    
                    # Сохраняем в БД
                    news_id = await self.db.add_news(
                        source_id,
                        item['original_id'],
                        item['title'],
                        full_content
                    )
                    await self.db.update_news_summary(news_id, summary)
                    
                    processed_count += 1
                else:
                    print(f"❌ Новость отклонена: {item['title'][:50]}...")
                    print(f"   Причина: {reason}")
        
        return processed_count
    
    async def publish_pending_news(self) -> int:
        """
        Публикация ожидающих новостей
        
        Returns:
            int: количество опубликованных новостей
        """
        unpublished = await self.db.get_unpublished_news()
        published_count = 0
        
        for news in unpublished:
            news_dict = dict(news)
            summary = news_dict['summary']
            news_id = news_dict['id']
            
            try:
                # Публикуем в Telegram
                message = await self.bot.send_message(
                    chat_id=settings.target_channel_id,
                    text=summary,
                    parse_mode='HTML'
                )
                
                # Отмечаем как опубликованную
                await self.db.mark_as_published(news_id, message.message_id)
                published_count += 1
                
                print(f"📢 Опубликовано: {news_dict['title'][:50]}...")
                
            except Exception as e:
                print(f"❌ Ошибка публикации: {e}")
        
        return published_count
    
    async def run_cycle(self):
        """Один цикл обработки и публикации"""
        print("\n🔄 Начало цикла обработки...")
        
        # Обработка источников
        processed = await self.process_all_sources()
        print(f"📥 Обработано новых новостей: {processed}")
        
        # Публикация
        if self.bot:
            published = await self.publish_pending_news()
            print(f"📢 Опубликовано: {published}")
        
        print("✅ Цикл завершён\n")

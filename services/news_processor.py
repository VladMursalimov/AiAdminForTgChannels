import asyncio
import html
import re
from database.db import Database
from llm.ollama_client import OllamaClient
from parsers.rss_parser import RSSParser
from parsers.telegram_parser import TelegramChannelParser
from config.settings import settings
from prompts import TOPIC_PROMPT, STYLE_PROMPT


class NewsProcessor:
    """Обработчик новостей"""

    PHOTO_CAPTION_LIMIT = 1024
    
    def __init__(self, db: Database, ollama: OllamaClient, bot=None):
        self.db = db
        self.ollama = ollama
        self.bot = bot

    def _format_link_html(self, label: str, url: str) -> str:
        safe_label = html.escape(label)
        safe_url = html.escape(url, quote=True)
        return f'<a href="{safe_url}">{safe_label}</a>'

    def _render_summary_for_telegram(self, summary: str, source_link: str | None = None) -> str:
        """Преобразует markdown-подобный ответ модели в HTML для Telegram"""
        text = summary.strip()
        text = re.sub(r'^```(?:markdown|md)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)

        placeholders: dict[str, str] = {}

        def store(fragment: str) -> str:
            key = f'TGHOLDER{len(placeholders)}X'
            placeholders[key] = fragment
            return key

        def replace_link(match: re.Match[str]) -> str:
            label = match.group(1).strip()
            url = match.group(2).strip()
            if label == url:
                label = 'Источник'
            return store(self._format_link_html(label, url))

        text = re.sub(r'\[([^\]]+)\]\((https?://[^\s)]+)\)', replace_link, text)
        text = re.sub(
            r'`([^`]+)`',
            lambda match: store(f'<code>{html.escape(match.group(1))}</code>'),
            text,
        )
        text = re.sub(
            r'\|\|(.+?)\|\|',
            lambda match: store(f'<tg-spoiler>{html.escape(match.group(1))}</tg-spoiler>'),
            text,
            flags=re.DOTALL,
        )
        text = re.sub(
            r'\*\*(.+?)\*\*',
            lambda match: store(f'<b>{html.escape(match.group(1))}</b>'),
            text,
            flags=re.DOTALL,
        )
        text = re.sub(
            r'__(.+?)__',
            lambda match: store(f'<u>{html.escape(match.group(1))}</u>'),
            text,
            flags=re.DOTALL,
        )
        text = re.sub(
            r'(?<!\*)\*([^*\n]+)\*(?!\*)',
            lambda match: store(f'<b>{html.escape(match.group(1))}</b>'),
            text,
        )
        text = re.sub(
            r'(?<!_)_([^_\n]+)_(?!_)',
            lambda match: store(f'<i>{html.escape(match.group(1))}</i>'),
            text,
        )

        text = html.escape(text)
        for key, value in placeholders.items():
            text = text.replace(key, value)

        if source_link and source_link not in summary:
            text = f'{text}\n\n{self._format_link_html("Источник", source_link)}'

        return text

    async def generate_and_store_summary(self, news_id: int, content: str) -> str:
        """Генерация и сохранение актуального текста поста"""
        summary = self.ollama.generate_summary(content, STYLE_PROMPT)
        await self.db.update_news_summary(news_id, summary)
        return summary

    async def publish_news_item(
        self,
        news_id: int,
        title: str,
        summary: str,
        source_link: str | None = None,
        image_url: str | None = None,
    ) -> bool:
        """Публикация одной новости в Telegram"""
        if not self.bot:
            return False

        try:
            rendered_summary = self._render_summary_for_telegram(summary, source_link)

            if image_url and len(rendered_summary) <= self.PHOTO_CAPTION_LIMIT:
                message = await self.bot.send_photo(
                    chat_id=settings.target_channel_id,
                    photo=image_url,
                    caption=rendered_summary,
                    parse_mode='HTML'
                )
            else:
                message = await self.bot.send_message(
                    chat_id=settings.target_channel_id,
                    text=rendered_summary,
                    parse_mode='HTML'
                )

            await self.db.mark_as_published(news_id, message.message_id)
            print(f"📢 Опубликовано: {title[:50]}...")
            return True
        except Exception as e:
            print(f"❌ Ошибка публикации: {e}")
            return False
    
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

                    # Сохраняем в БД
                    news_id = await self.db.add_news(
                        source_id,
                        item['original_id'],
                        item['title'],
                        full_content,
                        item.get('link'),
                        item.get('image_url'),
                    )

                    summary = await self.generate_and_store_summary(news_id, full_content)

                    if self.bot:
                        await self.publish_news_item(
                            news_id,
                            item['title'],
                            summary,
                            item.get('link'),
                            item.get('image_url')
                        )
                    
                    processed_count += 1
                else:
                    print(f"❌ Новость отклонена: {item['title'][:50]}...")
                    print(f"   Причина: {reason}")
                    await self.db.add_news(
                        source_id,
                        item['original_id'],
                        item['title'],
                        full_content,
                        item.get('link'),
                        item.get('image_url'),
                        is_rejected=True,
                        rejection_reason=reason,
                    )
        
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
            news_id = news_dict['id']
            summary = await self.generate_and_store_summary(news_id, news_dict['content'])

            if await self.publish_news_item(
                news_id,
                news_dict['title'],
                summary,
                news_dict.get('source_link'),
                news_dict.get('image_url')
            ):
                published_count += 1
        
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

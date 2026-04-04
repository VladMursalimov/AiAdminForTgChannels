import asyncio
import feedparser
from datetime import datetime
from bs4 import BeautifulSoup


class RSSParser:
    """Парсер RSS лент"""
    
    def __init__(self, url: str):
        self.url = url

    def _extract_image_url(self, entry) -> str | None:
        """Извлекает URL изображения из RSS entry, если он есть"""
        media_content = entry.get('media_content', [])
        for media in media_content:
            media_url = media.get('url')
            if media_url:
                return media_url

        media_thumbnail = entry.get('media_thumbnail', [])
        for thumbnail in media_thumbnail:
            thumbnail_url = thumbnail.get('url')
            if thumbnail_url:
                return thumbnail_url

        for link in entry.get('links', []):
            if link.get('rel') == 'enclosure' and str(link.get('type', '')).startswith('image/'):
                return link.get('href')

        for field in ('summary', 'description'):
            html = entry.get(field, '')
            if not html:
                continue

            soup = BeautifulSoup(html, 'html.parser')
            image = soup.find('img')
            if image and image.get('src'):
                return image['src']

        return None
    
    async def fetch(self) -> list[dict]:
        """
        Получение новостей из RSS
        
        Returns:
            list: список новостей с полями title, content, link, published
        """
        try:
            feed = await asyncio.get_event_loop().run_in_executor(None, feedparser.parse, self.url)
            news_items = []
            
            for entry in feed.entries:
                item = {
                    'title': entry.get('title', ''),
                    'content': entry.get('description', entry.get('summary', '')),
                    'link': entry.get('link', ''),
                    'published': entry.get('published', datetime.now().isoformat()),
                    'original_id': entry.get('id', entry.get('link', '')),
                    'image_url': self._extract_image_url(entry)
                }
                news_items.append(item)
            
            return news_items
        except Exception as e:
            print(f"Ошибка парсинга RSS {self.url}: {e}")
            return []

import feedparser
from datetime import datetime


class RSSParser:
    """Парсер RSS лент"""
    
    def __init__(self, url: str):
        self.url = url
    
    async def fetch(self) -> list[dict]:
        """
        Получение новостей из RSS
        
        Returns:
            list: список новостей с полями title, content, link, published
        """
        try:
            feed = feedparser.parse(self.url)
            news_items = []
            
            for entry in feed.entries:
                item = {
                    'title': entry.get('title', ''),
                    'content': entry.get('description', entry.get('summary', '')),
                    'link': entry.get('link', ''),
                    'published': entry.get('published', datetime.now().isoformat()),
                    'original_id': entry.get('id', entry.get('link', ''))
                }
                news_items.append(item)
            
            return news_items
        except Exception as e:
            print(f"Ошибка парсинга RSS {self.url}: {e}")
            return []

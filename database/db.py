import aiosqlite
from pathlib import Path


class Database:
    """Управление базой данных"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    
    async def init(self):
        """Инициализация БД"""
        async with aiosqlite.connect(self.db_path) as db:
            # Таблица источников
            await db.execute("""
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Таблица новостей
            await db.execute("""
                CREATE TABLE IF NOT EXISTS news (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id INTEGER,
                    original_id TEXT,
                    title TEXT,
                    content TEXT,
                    source_link TEXT,
                    image_url TEXT,
                    summary TEXT,
                    is_rejected INTEGER DEFAULT 0,
                    rejection_reason TEXT,
                    is_published INTEGER DEFAULT 0,
                    published_message_id INTEGER,
                    published_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (source_id) REFERENCES sources(id)
                )
            """)

            # Добавляем колонку для изображений в уже существующую БД
            cursor = await db.execute("PRAGMA table_info(news)")
            columns = [row[1] for row in await cursor.fetchall()]
            if 'source_link' not in columns:
                await db.execute("ALTER TABLE news ADD COLUMN source_link TEXT")
            if 'image_url' not in columns:
                await db.execute("ALTER TABLE news ADD COLUMN image_url TEXT")
            if 'is_rejected' not in columns:
                await db.execute("ALTER TABLE news ADD COLUMN is_rejected INTEGER DEFAULT 0")
            if 'rejection_reason' not in columns:
                await db.execute("ALTER TABLE news ADD COLUMN rejection_reason TEXT")
            
            # Таблица опубликованных постов для редактирования
            await db.execute("""
                CREATE TABLE IF NOT EXISTS published_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    news_id INTEGER,
                    message_id INTEGER NOT NULL,
                    content TEXT,
                    can_edit INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (news_id) REFERENCES news(id)
                )
            """)
            
            await db.commit()
    
    async def add_source(self, name: str, url: str, source_type: str) -> int:
        """Добавить источник"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "INSERT INTO sources (name, url, source_type) VALUES (?, ?, ?)",
                (name, url, source_type)
            )
            await db.commit()
            return cursor.lastrowid
    
    async def get_active_sources(self) -> list:
        """Получить активные источники"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM sources WHERE is_active = 1"
            )
            return await cursor.fetchall()
    
    async def add_news(
        self,
        source_id: int,
        original_id: str,
        title: str,
        content: str,
        source_link: str | None = None,
        image_url: str | None = None,
        is_rejected: bool = False,
        rejection_reason: str | None = None,
    ) -> int:
        """Добавить новость"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """INSERT INTO news (
                       source_id, original_id, title, content, source_link, image_url, is_rejected, rejection_reason
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    source_id,
                    original_id,
                    title,
                    content,
                    source_link,
                    image_url,
                    int(is_rejected),
                    rejection_reason,
                )
            )
            await db.commit()
            return cursor.lastrowid
    
    async def update_news_summary(self, news_id: int, summary: str):
        """Обновить саммари новости"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE news SET summary = ? WHERE id = ?",
                (summary, news_id)
            )
            await db.commit()
    
    async def get_unpublished_news(self) -> list:
        """Получить неопубликованные новости с саммари"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """SELECT * FROM news 
                   WHERE is_published = 0 AND is_rejected = 0
                   ORDER BY created_at ASC"""
            )
            return await cursor.fetchall()
    
    async def mark_as_published(self, news_id: int, message_id: int):
        """Отметить новость как опубликованную"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """UPDATE news 
                   SET is_published = 1, published_message_id = ?, published_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (message_id, news_id)
            )
            await db.execute(
                """INSERT INTO published_posts (news_id, message_id) VALUES (?, ?)""",
                (news_id, message_id)
            )
            await db.commit()
    
    async def get_published_post(self, message_id: int) -> dict:
        """Получить опубликованный пост"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM published_posts WHERE message_id = ?",
                (message_id,)
            )
            row = await cursor.fetchone()
            return dict(row) if row else None
    
    async def update_published_post(self, message_id: int, new_content: str):
        """Обновить контент опубликованного поста"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE published_posts SET content = ? WHERE message_id = ?",
                (new_content, message_id)
            )
            await db.commit()
    
    async def check_news_exists(self, source_id: int, original_id: str) -> bool:
        """Проверить существование новости"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT 1 FROM news WHERE source_id = ? AND original_id = ?",
                (source_id, original_id)
            )
            return await cursor.fetchone() is not None

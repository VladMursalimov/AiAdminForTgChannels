from pathlib import Path

import aiosqlite

from config.bot_profile import BotProfile, slugify
from config.settings import settings
from prompts import CORRECTION_PROMPT, STYLE_PROMPT, TOPIC_PROMPT


class Database:
    """Управление общей мультибот-базой данных."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    async def _get_columns(self, db: aiosqlite.Connection, table_name: str) -> set[str]:
        cursor = await db.execute(f"PRAGMA table_info({table_name})")
        rows = await cursor.fetchall()
        return {row[1] for row in rows}

    async def _ensure_column(self, db: aiosqlite.Connection, table_name: str, column_sql: str, column_name: str):
        columns = await self._get_columns(db, table_name)
        if column_name not in columns:
            await db.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_sql}")

    async def _bootstrap_default_bot(self, db: aiosqlite.Connection) -> int:
        cursor = await db.execute("SELECT id FROM bots ORDER BY id LIMIT 1")
        row = await cursor.fetchone()
        if row:
            return int(row[0])

        cursor = await db.execute(
            """
            INSERT INTO bots (
                name, slug, is_active, telegram_bot_token, telegram_api_id, telegram_api_hash,
                target_channel_id, check_interval_minutes, openrouter_api_key, openrouter_base_url,
                openrouter_model, openrouter_site_url, openrouter_app_name, openrouter_timeout_seconds,
                topic_prompt, style_prompt, correction_prompt, parser_session_path, images_dir
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Default Bot",
                slugify("Default Bot"),
                1,
                settings.telegram_bot_token,
                settings.telegram_api_id,
                settings.telegram_api_hash,
                settings.target_channel_id,
                settings.check_interval_minutes,
                "",
                "",
                "",
                "",
                "",
                None,
                TOPIC_PROMPT,
                STYLE_PROMPT,
                CORRECTION_PROMPT,
                "parser_session.session",
                "data/images",
            ),
        )
        return cursor.lastrowid

    async def init(self):
        """Инициализация и миграция БД на мультибот-схему."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS bots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    slug TEXT NOT NULL UNIQUE,
                    is_active INTEGER DEFAULT 1,
                    telegram_bot_token TEXT,
                    telegram_api_id INTEGER,
                    telegram_api_hash TEXT,
                    target_channel_id INTEGER,
                    check_interval_minutes INTEGER DEFAULT 15,
                    openrouter_api_key TEXT,
                    openrouter_base_url TEXT DEFAULT 'https://openrouter.ai/api/v1',
                    openrouter_model TEXT DEFAULT 'openai/gpt-4o-mini',
                    openrouter_site_url TEXT,
                    openrouter_app_name TEXT DEFAULT 'AiAdminForTgChannels',
                    openrouter_timeout_seconds INTEGER DEFAULT 90,
                    topic_prompt TEXT,
                    style_prompt TEXT,
                    correction_prompt TEXT,
                    parser_session_path TEXT DEFAULT 'parser_session.session',
                    images_dir TEXT DEFAULT 'data/images',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_id INTEGER NOT NULL DEFAULT 1,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (bot_id) REFERENCES bots(id)
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS news (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_id INTEGER NOT NULL DEFAULT 1,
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
                    FOREIGN KEY (bot_id) REFERENCES bots(id),
                    FOREIGN KEY (source_id) REFERENCES sources(id)
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS published_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_id INTEGER NOT NULL DEFAULT 1,
                    news_id INTEGER,
                    message_id INTEGER NOT NULL,
                    content TEXT,
                    can_edit INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (bot_id) REFERENCES bots(id),
                    FOREIGN KEY (news_id) REFERENCES news(id)
                )
                """
            )

            await self._ensure_column(db, "sources", "bot_id INTEGER NOT NULL DEFAULT 1", "bot_id")
            await self._ensure_column(db, "news", "bot_id INTEGER NOT NULL DEFAULT 1", "bot_id")
            await self._ensure_column(db, "news", "source_link TEXT", "source_link")
            await self._ensure_column(db, "news", "image_url TEXT", "image_url")
            await self._ensure_column(db, "news", "is_rejected INTEGER DEFAULT 0", "is_rejected")
            await self._ensure_column(db, "news", "rejection_reason TEXT", "rejection_reason")
            await self._ensure_column(db, "published_posts", "bot_id INTEGER NOT NULL DEFAULT 1", "bot_id")

            default_bot_id = await self._bootstrap_default_bot(db)

            await db.execute("UPDATE sources SET bot_id = ? WHERE bot_id IS NULL OR bot_id = 0", (default_bot_id,))
            await db.execute("UPDATE news SET bot_id = ? WHERE bot_id IS NULL OR bot_id = 0", (default_bot_id,))
            await db.execute(
                """
                UPDATE published_posts
                SET bot_id = COALESCE(
                    (SELECT news.bot_id FROM news WHERE news.id = published_posts.news_id),
                    ?
                )
                WHERE bot_id IS NULL OR bot_id = 0
                """,
                (default_bot_id,),
            )
            await db.commit()

            # Одноразовая миграция: сбросить OpenRouter-настройки,
            # скопированные из .env при создании ботов,
            # чтобы они всегда брались из .env актуально.
            row = await db.execute("PRAGMA table_info(bots)")
            cols = {r[1] for r in await row.fetchall()}
            if "or_settings_cleared" not in cols:
                await db.execute("ALTER TABLE bots ADD COLUMN or_settings_cleared INTEGER DEFAULT 0")
                await db.execute(
                    """
                    UPDATE bots
                    SET openrouter_api_key = '',
                        openrouter_base_url = '',
                        openrouter_model = '',
                        openrouter_site_url = '',
                        openrouter_app_name = '',
                        openrouter_timeout_seconds = NULL,
                        or_settings_cleared = 1
                    """
                )
                await db.commit()

    async def get_active_bots(self) -> list[BotProfile]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute("SELECT * FROM bots WHERE is_active = 1 ORDER BY id")
            rows = await cursor.fetchall()
            return [BotProfile.from_row(row) for row in rows]

    async def get_all_bots(self) -> list[BotProfile]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute("SELECT * FROM bots ORDER BY id")
            rows = await cursor.fetchall()
            return [BotProfile.from_row(row) for row in rows]

    async def add_source(self, bot_id: int, name: str, url: str, source_type: str) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "INSERT INTO sources (bot_id, name, url, source_type) VALUES (?, ?, ?, ?)",
                (bot_id, name, url, source_type),
            )
            await db.commit()
            return cursor.lastrowid

    async def get_active_sources(self, bot_id: int) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM sources WHERE bot_id = ? AND is_active = 1",
                (bot_id,),
            )
            return await cursor.fetchall()

    async def add_news(
        self,
        bot_id: int,
        source_id: int,
        original_id: str,
        title: str,
        content: str,
        source_link: str | None = None,
        image_url: str | None = None,
        is_rejected: bool = False,
        rejection_reason: str | None = None,
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO news (
                    bot_id, source_id, original_id, title, content, source_link, image_url, is_rejected, rejection_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    bot_id,
                    source_id,
                    original_id,
                    title,
                    content,
                    source_link,
                    image_url,
                    int(is_rejected),
                    rejection_reason,
                ),
            )
            await db.commit()
            return cursor.lastrowid

    async def update_news_summary(self, news_id: int, summary: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE news SET summary = ? WHERE id = ?", (summary, news_id))
            await db.commit()

    async def get_unpublished_news(self, bot_id: int) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT * FROM news
                WHERE bot_id = ? AND is_published = 0 AND is_rejected = 0
                ORDER BY created_at ASC
                """,
                (bot_id,),
            )
            return await cursor.fetchall()

    async def mark_as_published(self, news_id: int, message_id: int, bot_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                UPDATE news
                SET is_published = 1, published_message_id = ?, published_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (message_id, news_id),
            )
            await db.execute(
                "INSERT INTO published_posts (bot_id, news_id, message_id) VALUES (?, ?, ?)",
                (bot_id, news_id, message_id),
            )
            await db.commit()

    async def update_news_image_url(self, news_id: int, image_url: str | None):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE news SET image_url = ? WHERE id = ?", (image_url, news_id))
            await db.commit()

    async def get_published_post(self, bot_id: int, message_id: int) -> dict | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM published_posts WHERE bot_id = ? AND message_id = ?",
                (bot_id, message_id),
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def update_published_post(self, bot_id: int, message_id: int, new_content: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE published_posts SET content = ? WHERE bot_id = ? AND message_id = ?",
                (new_content, bot_id, message_id),
            )
            await db.commit()

    async def check_news_exists(self, bot_id: int, source_id: int, original_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT 1 FROM news WHERE bot_id = ? AND source_id = ? AND original_id = ?",
                (bot_id, source_id, original_id),
            )
            return await cursor.fetchone() is not None

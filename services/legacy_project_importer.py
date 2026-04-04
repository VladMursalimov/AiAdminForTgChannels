import re
import shutil
import sqlite3
from pathlib import Path

from dotenv import dotenv_values

from config.bot_profile import slugify
from config.settings import settings


PROMPT_NAMES = ("TOPIC_PROMPT", "STYLE_PROMPT", "CORRECTION_PROMPT")


def _load_prompts(prompts_path: Path) -> dict[str, str]:
    if not prompts_path.exists():
        return {name: "" for name in PROMPT_NAMES}

    content = prompts_path.read_text(encoding="utf-8")
    prompts: dict[str, str] = {}
    for name in PROMPT_NAMES:
        pattern = rf"{name}\s*=\s*\"\"\"(.*?)\"\"\""
        match = re.search(pattern, content, flags=re.DOTALL)
        prompts[name] = match.group(1).strip("\n") if match else ""
    return prompts


def _table_exists(connection: sqlite3.Connection, table_name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _unique_slug(connection: sqlite3.Connection, base_slug: str) -> str:
    candidate = base_slug
    index = 2
    while connection.execute("SELECT 1 FROM bots WHERE slug = ?", (candidate,)).fetchone():
        candidate = f"{base_slug}-{index}"
        index += 1
    return candidate


def _row_value(row: sqlite3.Row, key: str, default=None):
    return row[key] if key in row.keys() else default


def _copy_tree(source: Path, destination: Path):
    if not source.exists():
        return

    destination.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        target = destination / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)


def import_legacy_project(shared_db_path: str, legacy_project_path: str, bot_name: str | None = None) -> dict[str, int | str]:
    legacy_root = Path(legacy_project_path).resolve()
    if not legacy_root.exists():
        raise FileNotFoundError(f"Папка не найдена: {legacy_root}")

    shared_db = Path(shared_db_path).resolve()
    project_root = shared_db.parent.parent

    env_values = dotenv_values(legacy_root / ".env")
    prompts = _load_prompts(legacy_root / "prompts" / "default_prompts.py")
    profile_name = bot_name or legacy_root.name

    shared_connection = sqlite3.connect(shared_db)
    shared_connection.row_factory = sqlite3.Row
    legacy_db_path = legacy_root / "data" / "bot.db"
    legacy_connection = sqlite3.connect(legacy_db_path) if legacy_db_path.exists() else None
    if legacy_connection is not None:
        legacy_connection.row_factory = sqlite3.Row

    try:
        slug = _unique_slug(shared_connection, slugify(profile_name))
        session_rel_path = Path("data") / "bots" / slug / "parser_session.session"
        images_rel_dir = Path("data") / "bots" / slug / "images"

        source_session = legacy_root / "parser_session.session"
        if source_session.exists():
            session_target = project_root / session_rel_path
            session_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_session, session_target)

        _copy_tree(legacy_root / "data" / "images", project_root / images_rel_dir)

        cursor = shared_connection.execute(
            """
            INSERT INTO bots (
                name, slug, is_active, telegram_bot_token, telegram_api_id, telegram_api_hash,
                target_channel_id, check_interval_minutes, openrouter_api_key, openrouter_base_url,
                openrouter_model, openrouter_site_url, openrouter_app_name, openrouter_timeout_seconds,
                topic_prompt, style_prompt, correction_prompt, parser_session_path, images_dir
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile_name,
                slug,
                1,
                env_values.get("TELEGRAM_BOT_TOKEN"),
                int(env_values["TELEGRAM_API_ID"]) if env_values.get("TELEGRAM_API_ID") else None,
                env_values.get("TELEGRAM_API_HASH"),
                int(env_values["TARGET_CHANNEL_ID"]) if env_values.get("TARGET_CHANNEL_ID") else None,
                int(env_values.get("CHECK_INTERVAL_MINUTES", settings.check_interval_minutes)),
                env_values.get("OPENROUTER_API_KEY") or settings.openrouter_api_key,
                env_values.get("OPENROUTER_BASE_URL") or settings.openrouter_base_url,
                env_values.get("OPENROUTER_MODEL") or env_values.get("OLLAMA_MODEL") or settings.openrouter_model,
                env_values.get("OPENROUTER_SITE_URL") or settings.openrouter_site_url,
                env_values.get("OPENROUTER_APP_NAME") or settings.openrouter_app_name,
                int(env_values.get("OPENROUTER_TIMEOUT_SECONDS", settings.openrouter_timeout_seconds)),
                prompts.get("TOPIC_PROMPT", ""),
                prompts.get("STYLE_PROMPT", ""),
                prompts.get("CORRECTION_PROMPT", ""),
                session_rel_path.as_posix(),
                images_rel_dir.as_posix(),
            ),
        )
        bot_id = int(cursor.lastrowid)

        imported_sources = 0
        imported_news = 0
        imported_posts = 0

        source_id_map: dict[int, int] = {}
        news_id_map: dict[int, int] = {}

        if legacy_connection is not None and _table_exists(legacy_connection, "sources"):
            for source in legacy_connection.execute("SELECT * FROM sources ORDER BY id"):
                new_cursor = shared_connection.execute(
                    """
                    INSERT INTO sources (bot_id, name, url, source_type, is_active, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bot_id,
                        source["name"],
                        source["url"],
                        source["source_type"],
                        source["is_active"],
                        source["created_at"],
                    ),
                )
                source_id_map[int(source["id"])] = int(new_cursor.lastrowid)
                imported_sources += 1

        if legacy_connection is not None and _table_exists(legacy_connection, "news"):
            for news in legacy_connection.execute("SELECT * FROM news ORDER BY id"):
                image_url = _row_value(news, "image_url")
                if image_url:
                    image_name = Path(image_url).name
                    image_url = (images_rel_dir / image_name).as_posix()

                new_cursor = shared_connection.execute(
                    """
                    INSERT INTO news (
                        bot_id, source_id, original_id, title, content, source_link, image_url, summary,
                        is_rejected, rejection_reason, is_published, published_message_id, published_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bot_id,
                        source_id_map.get(int(news["source_id"])) if _row_value(news, "source_id") is not None else None,
                        _row_value(news, "original_id"),
                        _row_value(news, "title"),
                        _row_value(news, "content"),
                        _row_value(news, "source_link"),
                        image_url,
                        _row_value(news, "summary"),
                        _row_value(news, "is_rejected", 0),
                        _row_value(news, "rejection_reason"),
                        _row_value(news, "is_published", 0),
                        _row_value(news, "published_message_id"),
                        _row_value(news, "published_at"),
                        _row_value(news, "created_at"),
                    ),
                )
                news_id_map[int(news["id"])] = int(new_cursor.lastrowid)
                imported_news += 1

        if legacy_connection is not None and _table_exists(legacy_connection, "published_posts"):
            for post in legacy_connection.execute("SELECT * FROM published_posts ORDER BY id"):
                mapped_news_id = news_id_map.get(int(post["news_id"])) if _row_value(post, "news_id") is not None else None
                shared_connection.execute(
                    """
                    INSERT INTO published_posts (bot_id, news_id, message_id, content, can_edit, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bot_id,
                        mapped_news_id,
                        _row_value(post, "message_id"),
                        _row_value(post, "content"),
                        _row_value(post, "can_edit", 1),
                        _row_value(post, "created_at"),
                    ),
                )
                imported_posts += 1

        shared_connection.commit()
        return {
            "bot_id": bot_id,
            "bot_name": profile_name,
            "slug": slug,
            "imported_sources": imported_sources,
            "imported_news": imported_news,
            "imported_posts": imported_posts,
        }
    finally:
        shared_connection.close()
        if legacy_connection is not None:
            legacy_connection.close()
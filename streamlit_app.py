import re
import sqlite3
from pathlib import Path

import streamlit as st
from telegram import Bot

from config.settings import Settings
from llm.openrouter_client import OpenRouterClient
from prompts import STYLE_PROMPT
from services.news_processor import NewsProcessor


ROOT_DIR = Path(__file__).resolve().parent
DB_PATH = ROOT_DIR / "data" / "bot.db"
ENV_PATH = ROOT_DIR / ".env"
PROMPTS_PATH = ROOT_DIR / "prompts" / "default_prompts.py"
LOGS_DIR = ROOT_DIR / "logs"

PROMPT_FIELDS = ["TOPIC_PROMPT", "STYLE_PROMPT", "CORRECTION_PROMPT"]
ENV_FIELDS = [
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_API_ID",
    "TELEGRAM_API_HASH",
    "TARGET_CHANNEL_ID",
    "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL",
    "OPENROUTER_BASE_URL",
    "OPENROUTER_SITE_URL",
    "OPENROUTER_APP_NAME",
    "OPENROUTER_TIMEOUT_SECONDS",
    "CHECK_INTERVAL_MINUTES",
    "DATABASE_PATH",
]


def ensure_schema() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            source_type TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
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
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS published_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            news_id INTEGER,
            message_id INTEGER NOT NULL,
            content TEXT,
            can_edit INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (news_id) REFERENCES news(id)
        )
        """
    )

    columns = {row[1] for row in cursor.execute("PRAGMA table_info(news)").fetchall()}
    if "source_link" not in columns:
        cursor.execute("ALTER TABLE news ADD COLUMN source_link TEXT")
    if "image_url" not in columns:
        cursor.execute("ALTER TABLE news ADD COLUMN image_url TEXT")
    if "is_rejected" not in columns:
        cursor.execute("ALTER TABLE news ADD COLUMN is_rejected INTEGER DEFAULT 0")
    if "rejection_reason" not in columns:
        cursor.execute("ALTER TABLE news ADD COLUMN rejection_reason TEXT")

    conn.commit()
    conn.close()


def fetch_all(query: str, params: tuple = ()) -> list[sqlite3.Row]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def execute(query: str, params: tuple = ()) -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(query, params)
    conn.commit()
    conn.close()


def parse_env_file() -> tuple[list[str], dict[str, str]]:
    if not ENV_PATH.exists():
        return [], {}

    lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    values: dict[str, str] = {}
    for line in lines:
        if not line or line.strip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return lines, values


def save_env_values(updated_values: dict[str, str]) -> None:
    original_lines, current_values = parse_env_file()
    merged = {**current_values, **updated_values}

    if not original_lines:
        new_lines = [f"{key}={merged.get(key, '')}" for key in ENV_FIELDS]
        ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        return

    remaining = merged.copy()
    result_lines: list[str] = []

    for line in original_lines:
        if not line or line.strip().startswith("#") or "=" not in line:
            result_lines.append(line)
            continue

        key, _ = line.split("=", 1)
        key = key.strip()
        if key in merged:
            result_lines.append(f"{key}={merged[key]}")
            remaining.pop(key, None)
        else:
            result_lines.append(line)

    for key in ENV_FIELDS:
        if key in remaining:
            result_lines.append(f"{key}={remaining.pop(key)}")

    for key, value in remaining.items():
        result_lines.append(f"{key}={value}")

    ENV_PATH.write_text("\n".join(result_lines) + "\n", encoding="utf-8")


def load_prompts() -> dict[str, str]:
    content = PROMPTS_PATH.read_text(encoding="utf-8")
    prompts: dict[str, str] = {}
    for name in PROMPT_FIELDS:
        pattern = rf"{name}\s*=\s*\"\"\"(.*?)\"\"\""
        match = re.search(pattern, content, flags=re.DOTALL)
        prompts[name] = match.group(1).strip("\n") if match else ""
    return prompts


def save_prompts(updated_prompts: dict[str, str]) -> None:
    content = PROMPTS_PATH.read_text(encoding="utf-8")
    for name, value in updated_prompts.items():
        pattern = rf"({name}\s*=\s*\"\"\")(.*?)(\"\"\")"
        replacement = f'\\1\n{value.strip()}\n\\3'
        content, count = re.subn(pattern, replacement, content, flags=re.DOTALL)
        if count == 0:
            raise ValueError(f"Не удалось сохранить {name}")
    PROMPTS_PATH.write_text(content, encoding="utf-8")


def read_log_tail(log_path: Path, line_limit: int) -> str:
    if not log_path.exists():
        return "Файл лога пока не создан"

    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return "Лог пуст"

    return "\n".join(lines[-line_limit:])


def get_stats() -> dict[str, int]:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    stats = {
        "sources": cursor.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
        "active_sources": cursor.execute("SELECT COUNT(*) FROM sources WHERE is_active = 1").fetchone()[0],
        "queued_news": cursor.execute("SELECT COUNT(*) FROM news WHERE is_published = 0 AND is_rejected = 0").fetchone()[0],
        "rejected_news": cursor.execute("SELECT COUNT(*) FROM news WHERE is_rejected = 1").fetchone()[0],
        "published_news": cursor.execute("SELECT COUNT(*) FROM news WHERE is_published = 1").fetchone()[0],
    }
    conn.close()
    return stats


def manual_publish_news(news_row: sqlite3.Row) -> tuple[bool, str]:
    settings = Settings()
    if not settings.telegram_bot_token or not settings.target_channel_id:
        return False, "В .env не хватает TELEGRAM_BOT_TOKEN или TARGET_CHANNEL_ID"

    llm = OpenRouterClient()
    processor = NewsProcessor(db=None, ollama=llm, bot=None)
    summary = llm.generate_summary(news_row["content"], STYLE_PROMPT)
    rendered_summary = processor._render_summary_for_telegram(summary, news_row["source_link"])
    bot = Bot(token=settings.telegram_bot_token)

    async def _publish() -> int:
        if news_row["image_url"] and len(rendered_summary) <= processor.PHOTO_CAPTION_LIMIT:
            message = await bot.send_photo(
                chat_id=settings.target_channel_id,
                photo=news_row["image_url"],
                caption=rendered_summary,
                parse_mode="HTML",
            )
        else:
            message = await bot.send_message(
                chat_id=settings.target_channel_id,
                text=rendered_summary,
                parse_mode="HTML",
            )
        return message.message_id

    try:
        message_id = __import__("asyncio").run(_publish())
    except Exception as exc:
        return False, f"Не удалось опубликовать: {exc}"

    execute(
        "UPDATE news SET summary = ?, is_rejected = 0, rejection_reason = NULL, is_published = 1, published_message_id = ?, published_at = CURRENT_TIMESTAMP WHERE id = ?",
        (summary, message_id, news_row["id"]),
    )
    execute(
        "INSERT INTO published_posts (news_id, message_id, content) VALUES (?, ?, ?)",
        (news_row["id"], message_id, summary),
    )
    return True, "Новость опубликована"


def render_sources_tab() -> None:
    st.subheader("Источники")
    sources = fetch_all("SELECT * FROM sources ORDER BY created_at DESC, id DESC")

    with st.form("add_source_form", clear_on_submit=True):
        st.markdown("Добавить источник")
        name = st.text_input("Название")
        url = st.text_input("URL или Telegram-ссылка")
        source_type = st.selectbox("Тип", ["rss", "telegram"])
        submitted = st.form_submit_button("Добавить источник")
        if submitted:
            if not name.strip() or not url.strip():
                st.error("Нужно заполнить название и URL")
            else:
                execute(
                    "INSERT INTO sources (name, url, source_type) VALUES (?, ?, ?)",
                    (name.strip(), url.strip(), source_type),
                )
                st.success("Источник добавлен")
                st.rerun()

    if not sources:
        st.info("Источников пока нет")
        return

    for source in sources:
        with st.expander(f"#{source['id']} · {source['name']} · {source['source_type']}"):
            col1, col2 = st.columns([3, 1])
            with col1:
                edited_name = st.text_input("Название", value=source["name"], key=f"name_{source['id']}")
                edited_url = st.text_input("URL", value=source["url"], key=f"url_{source['id']}")
                edited_type = st.selectbox(
                    "Тип",
                    ["rss", "telegram"],
                    index=0 if source["source_type"] == "rss" else 1,
                    key=f"type_{source['id']}",
                )
                is_active = st.checkbox(
                    "Активен",
                    value=bool(source["is_active"]),
                    key=f"active_{source['id']}",
                )
            with col2:
                if st.button("Сохранить", key=f"save_source_{source['id']}"):
                    execute(
                        "UPDATE sources SET name = ?, url = ?, source_type = ?, is_active = ? WHERE id = ?",
                        (edited_name.strip(), edited_url.strip(), edited_type, int(is_active), source["id"]),
                    )
                    st.success("Источник обновлён")
                    st.rerun()
                if st.button("Удалить", key=f"delete_source_{source['id']}"):
                    execute("DELETE FROM sources WHERE id = ?", (source["id"],))
                    st.success("Источник удалён")
                    st.rerun()


def render_prompts_tab() -> None:
    st.subheader("Промпты")
    prompts = load_prompts()
    updated_prompts: dict[str, str] = {}

    for prompt_name in PROMPT_FIELDS:
        updated_prompts[prompt_name] = st.text_area(
            prompt_name,
            value=prompts.get(prompt_name, ""),
            height=260 if prompt_name == "STYLE_PROMPT" else 180,
        )

    if st.button("Сохранить промпты"):
        save_prompts(updated_prompts)
        st.success("Промпты сохранены")
        st.rerun()


def render_settings_tab() -> None:
    st.subheader("Настройки .env")
    _, env_values = parse_env_file()
    updates: dict[str, str] = {}

    for field in ENV_FIELDS:
        current_value = env_values.get(field, "")
        input_type = "default"
        if "TOKEN" in field or "HASH" in field:
            input_type = "password"
        updates[field] = st.text_input(field, value=current_value, type=input_type)

    if st.button("Сохранить настройки"):
        save_env_values(updates)
        st.success(".env обновлён")
        st.rerun()


def render_news_tab() -> None:
    st.subheader("Очередь и история")
    stats = get_stats()
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Источники", stats["sources"])
    col2.metric("Активные", stats["active_sources"])
    col3.metric("В очереди", stats["queued_news"])
    col4.metric("Отклонено", stats["rejected_news"])
    col5.metric("Опубликовано", stats["published_news"])

    st.markdown("Опасные операции")
    allow_danger = st.checkbox("Подтверждаю, что понимаю последствия")
    danger_col1, danger_col2, danger_col3 = st.columns(3)

    if danger_col1.button("Сбросить список публикаций", disabled=not allow_danger):
        execute("DELETE FROM published_posts")
        execute("UPDATE news SET is_published = 0, published_message_id = NULL, published_at = NULL")
        st.success("История публикаций сброшена")
        st.rerun()

    if danger_col2.button("Очистить очередь", disabled=not allow_danger):
        execute("DELETE FROM news WHERE is_published = 0 AND is_rejected = 0")
        st.success("Очередь очищена")
        st.rerun()

    if danger_col3.button("Удалить все новости", disabled=not allow_danger):
        execute("DELETE FROM published_posts")
        execute("DELETE FROM news")
        st.success("Все новости удалены")
        st.rerun()

    st.markdown("Последние новости")
    news_rows = fetch_all(
        """
        SELECT id, title, source_link, is_published, is_rejected, rejection_reason, created_at, published_at
        FROM news
        WHERE is_rejected = 0
        ORDER BY created_at DESC, id DESC
        LIMIT 50
        """
    )

    if not news_rows:
        st.info("Новостей пока нет")
        return

    for row in news_rows:
        state = "published" if row["is_published"] else "queued"
        with st.expander(f"#{row['id']} · {state} · {row['title'][:90]}"):
            st.write(f"Создано: {row['created_at']}")
            st.write(f"Опубликовано: {row['published_at'] or '-'}")
            st.write(f"Ссылка: {row['source_link'] or '-'}")
            action_col1, action_col2 = st.columns(2)
            if action_col1.button("Вернуть в очередь", key=f"requeue_{row['id']}"):
                execute(
                    "UPDATE news SET is_published = 0, is_rejected = 0, rejection_reason = NULL, published_message_id = NULL, published_at = NULL WHERE id = ?",
                    (row["id"],),
                )
                execute("DELETE FROM published_posts WHERE news_id = ?", (row["id"],))
                st.success("Новость возвращена в очередь")
                st.rerun()
            if action_col2.button("Удалить запись", key=f"delete_news_{row['id']}"):
                execute("DELETE FROM published_posts WHERE news_id = ?", (row["id"],))
                execute("DELETE FROM news WHERE id = ?", (row["id"],))
                st.success("Запись удалена")
                st.rerun()

    st.markdown("Отклонённые новости")
    rejected_rows = fetch_all(
        """
        SELECT id, title, source_link, image_url, content, rejection_reason, created_at
        FROM news
        WHERE is_rejected = 1
        ORDER BY created_at DESC, id DESC
        LIMIT 100
        """
    )

    if not rejected_rows:
        st.info("Отклонённых новостей пока нет")
        return

    for row in rejected_rows:
        with st.expander(f"#{row['id']} · rejected · {row['title'][:90]}"):
            st.write(f"Создано: {row['created_at']}")
            st.write(f"Причина: {row['rejection_reason'] or '-'}")
            st.write(f"Ссылка: {row['source_link'] or '-'}")
            st.text_area("Контент", value=row["content"], height=180, key=f"rejected_content_{row['id']}", disabled=True)
            action_col1, action_col2, action_col3 = st.columns(3)
            if action_col1.button("В очередь", key=f"approve_rejected_{row['id']}"):
                execute(
                    "UPDATE news SET is_rejected = 0, rejection_reason = NULL, is_published = 0, published_message_id = NULL, published_at = NULL WHERE id = ?",
                    (row["id"],),
                )
                st.success("Новость перемещена в очередь")
                st.rerun()
            if action_col2.button("Опубликовать сейчас", key=f"publish_rejected_{row['id']}"):
                ok, message = manual_publish_news(row)
                if ok:
                    st.success(message)
                    st.rerun()
                st.error(message)
            if action_col3.button("Удалить отклонённую", key=f"delete_rejected_{row['id']}"):
                execute("DELETE FROM news WHERE id = ?", (row["id"],))
                st.success("Отклонённая новость удалена")
                st.rerun()


def render_logs_tab() -> None:
    st.subheader("Логи")
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    log_files = sorted([path.name for path in LOGS_DIR.glob("*.log")])
    if not log_files:
        st.info("В папке logs пока нет .log файлов")
        return

    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        selected_log = st.selectbox("Файл лога", log_files, index=0)
    with col2:
        line_limit = st.selectbox("Строк", [50, 100, 200, 500], index=2)
    with col3:
        st.write("")
        if st.button("Обновить лог"):
            st.rerun()

    log_path = LOGS_DIR / selected_log
    st.caption(f"Файл: {log_path}")
    st.text_area(
        "Содержимое",
        value=read_log_tail(log_path, int(line_limit)),
        height=500,
        disabled=True,
    )

    if st.button("Показать весь файл"):
        st.text_area(
            "Полный лог",
            value=log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else "Файл не найден",
            height=700,
            disabled=True,
            key=f"full_{selected_log}",
        )


def main() -> None:
    st.set_page_config(page_title="AI Admin Manager", page_icon="🎛️", layout="wide")
    ensure_schema()

    st.title("AI Admin Manager")
    st.caption("Управление источниками, промптами, настройками и очередью публикаций")

    sources_tab, prompts_tab, settings_tab, news_tab, logs_tab = st.tabs(
        ["Источники", "Промпты", ".env", "Очередь", "Логи"]
    )

    with sources_tab:
        render_sources_tab()

    with prompts_tab:
        render_prompts_tab()

    with settings_tab:
        render_settings_tab()

    with news_tab:
        render_news_tab()

    with logs_tab:
        render_logs_tab()


if __name__ == "__main__":
    main()
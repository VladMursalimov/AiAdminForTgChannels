import asyncio
import sqlite3
from pathlib import Path

import streamlit as st
from telegram import Bot

from config.bot_profile import BotProfile, slugify
from config.settings import Settings
from database.db import Database
from llm.openrouter_client import OpenRouterClient
from services.legacy_project_importer import import_legacy_project
from services.news_processor import NewsProcessor


ROOT_DIR = Path(__file__).resolve().parent
DB_PATH = ROOT_DIR / "data" / "bot.db"
LOGS_DIR = ROOT_DIR / "logs"


def ensure_schema() -> None:
    asyncio.run(Database(str(DB_PATH)).init())


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def fetch_all(query: str, params: tuple = ()) -> list[sqlite3.Row]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def execute(query: str, params: tuple = (), many: list[tuple] | None = None) -> None:
    conn = get_connection()
    if many is not None:
        conn.executemany(query, many)
    else:
        conn.execute(query, params)
    conn.commit()
    conn.close()


def get_bots() -> list[sqlite3.Row]:
    return fetch_all("SELECT * FROM bots ORDER BY id")


def get_bot(bot_id: int) -> sqlite3.Row | None:
    rows = fetch_all("SELECT * FROM bots WHERE id = ?", (bot_id,))
    return rows[0] if rows else None


def get_selected_bot_id() -> int | None:
    bots = get_bots()
    if not bots:
        return None

    if "selected_bot_id" not in st.session_state:
        st.session_state.selected_bot_id = bots[0]["id"]

    bot_ids = [bot["id"] for bot in bots]
    if st.session_state.selected_bot_id not in bot_ids:
        st.session_state.selected_bot_id = bot_ids[0]
    return st.session_state.selected_bot_id


def get_stats(bot_id: int) -> dict[str, int]:
    conn = get_connection()
    cursor = conn.cursor()
    stats = {
        "sources": cursor.execute("SELECT COUNT(*) FROM sources WHERE bot_id = ?", (bot_id,)).fetchone()[0],
        "active_sources": cursor.execute(
            "SELECT COUNT(*) FROM sources WHERE bot_id = ? AND is_active = 1",
            (bot_id,),
        ).fetchone()[0],
        "queued_news": cursor.execute(
            "SELECT COUNT(*) FROM news WHERE bot_id = ? AND is_published = 0 AND is_rejected = 0",
            (bot_id,),
        ).fetchone()[0],
        "rejected_news": cursor.execute(
            "SELECT COUNT(*) FROM news WHERE bot_id = ? AND is_rejected = 1",
            (bot_id,),
        ).fetchone()[0],
        "published_news": cursor.execute(
            "SELECT COUNT(*) FROM news WHERE bot_id = ? AND is_published = 1",
            (bot_id,),
        ).fetchone()[0],
    }
    conn.close()
    return stats


def read_log_tail(log_path: Path, line_limit: int) -> str:
    if not log_path.exists():
        return "Файл лога пока не создан"

    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return "Лог пуст"

    return "\n".join(lines[-line_limit:])


def manual_publish_news(bot_row: sqlite3.Row, news_row: sqlite3.Row) -> tuple[bool, str]:
    profile = BotProfile.from_row(bot_row)
    if not profile.telegram_bot_token or not profile.target_channel_id:
        return False, "У бота не заполнены TELEGRAM_BOT_TOKEN или TARGET_CHANNEL_ID"

    llm = OpenRouterClient(profile)
    processor = NewsProcessor(db=None, ollama=llm, profile=profile, bot=None)
    summary = llm.generate_summary(news_row["content"], profile.style_prompt)
    rendered_summary = processor._render_summary_for_telegram(summary, news_row["source_link"])
    bot = Bot(token=profile.telegram_bot_token)

    async def _publish() -> int:
        if news_row["image_url"] and len(rendered_summary) <= processor.PHOTO_CAPTION_LIMIT:
            message = await bot.send_photo(
                chat_id=profile.target_channel_id,
                photo=news_row["image_url"],
                caption=rendered_summary,
                parse_mode="HTML",
            )
        else:
            message = await bot.send_message(
                chat_id=profile.target_channel_id,
                text=rendered_summary,
                parse_mode="HTML",
            )
        return message.message_id

    try:
        message_id = asyncio.run(_publish())
    except Exception as exc:
        return False, f"Не удалось опубликовать: {exc}"

    execute(
        "UPDATE news SET summary = ?, is_rejected = 0, rejection_reason = NULL, is_published = 1, published_message_id = ?, published_at = CURRENT_TIMESTAMP WHERE bot_id = ? AND id = ?",
        (summary, message_id, profile.id, news_row["id"]),
    )
    execute(
        "INSERT INTO published_posts (bot_id, news_id, message_id, content) VALUES (?, ?, ?, ?)",
        (profile.id, news_row["id"], message_id, summary),
    )
    return True, "Новость опубликована"


def render_bots_tab(selected_bot_id: int | None) -> None:
    st.subheader("Боты")
    bots = get_bots()

    st.markdown("Импорт существующего проекта")
    with st.form("import_project_form"):
        project_path = st.text_input("Путь к проекту", value=r"D:\AiAdminForTgChannels2")
        import_name = st.text_input("Название бота", value="")
        if st.form_submit_button("Импортировать проект"):
            try:
                result = import_legacy_project(str(DB_PATH), project_path, import_name or None)
                st.session_state.selected_bot_id = result["bot_id"]
                st.success(
                    f"Импортирован бот {result['bot_name']}: источников {result['imported_sources']}, "
                    f"новостей {result['imported_news']}, постов {result['imported_posts']}"
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Импорт не удался: {exc}")

    st.markdown("Создать нового бота")
    with st.form("create_bot_form"):
        name = st.text_input("Название нового бота")
        if st.form_submit_button("Создать"):
            if not name.strip():
                st.error("Название обязательно")
            else:
                app_settings = Settings()
                base_slug = slugify(name)
                existing_slugs = {bot["slug"] for bot in bots}
                slug = base_slug
                index = 2
                while slug in existing_slugs:
                    slug = f"{base_slug}-{index}"
                    index += 1
                execute(
                    """
                    INSERT INTO bots (
                        name, slug, is_active, check_interval_minutes, openrouter_base_url,
                        openrouter_model, openrouter_app_name, openrouter_timeout_seconds,
                        parser_session_path, images_dir, topic_prompt, style_prompt, correction_prompt
                    ) VALUES (?, ?, 1, 15, ?, ?, ?, 90, ?, ?, '', '', '')
                    """,
                    (
                        name.strip(),
                        slug,
                        app_settings.openrouter_base_url,
                        app_settings.openrouter_model,
                        app_settings.openrouter_app_name,
                        f"data/bots/{slug}/parser_session.session",
                        f"data/bots/{slug}/images",
                    ),
                )
                st.success("Бот создан")
                st.rerun()

    if not selected_bot_id:
        st.info("Ботов пока нет")
        return

    bot_row = get_bot(selected_bot_id)
    if not bot_row:
        st.info("Выберите бота")
        return

    st.markdown("Настройки выбранного бота")
    with st.form("edit_bot_form"):
        name = st.text_input("Название", value=bot_row["name"])
        slug = st.text_input("Slug", value=bot_row["slug"])
        is_active = st.checkbox("Активен", value=bool(bot_row["is_active"]))
        telegram_bot_token = st.text_input("TELEGRAM_BOT_TOKEN", value=bot_row["telegram_bot_token"] or "", type="password")
        telegram_api_id = st.text_input("TELEGRAM_API_ID", value=str(bot_row["telegram_api_id"] or ""))
        telegram_api_hash = st.text_input("TELEGRAM_API_HASH", value=bot_row["telegram_api_hash"] or "", type="password")
        target_channel_id = st.text_input("TARGET_CHANNEL_ID", value=str(bot_row["target_channel_id"] or ""))
        check_interval_minutes = st.number_input(
            "CHECK_INTERVAL_MINUTES",
            min_value=1,
            value=int(bot_row["check_interval_minutes"] or 15),
        )
        openrouter_api_key = st.text_input("OPENROUTER_API_KEY", value=bot_row["openrouter_api_key"] or "", type="password")
        openrouter_model = st.text_input("OPENROUTER_MODEL", value=bot_row["openrouter_model"] or "")
        openrouter_base_url = st.text_input("OPENROUTER_BASE_URL", value=bot_row["openrouter_base_url"] or "")
        openrouter_site_url = st.text_input("OPENROUTER_SITE_URL", value=bot_row["openrouter_site_url"] or "")
        openrouter_app_name = st.text_input("OPENROUTER_APP_NAME", value=bot_row["openrouter_app_name"] or "")
        openrouter_timeout_seconds = st.number_input(
            "OPENROUTER_TIMEOUT_SECONDS",
            min_value=10,
            value=int(bot_row["openrouter_timeout_seconds"] or 90),
        )
        parser_session_path = st.text_input("parser_session_path", value=bot_row["parser_session_path"] or "")
        images_dir = st.text_input("images_dir", value=bot_row["images_dir"] or "")

        if st.form_submit_button("Сохранить настройки бота"):
            normalized_slug = slugify(slug)
            existing = fetch_all("SELECT id FROM bots WHERE slug = ? AND id != ?", (normalized_slug, selected_bot_id))
            if existing:
                st.error("Такой slug уже используется другим ботом")
                return
            execute(
                """
                UPDATE bots SET
                    name = ?, slug = ?, is_active = ?, telegram_bot_token = ?, telegram_api_id = ?, telegram_api_hash = ?,
                    target_channel_id = ?, check_interval_minutes = ?, openrouter_api_key = ?, openrouter_model = ?,
                    openrouter_base_url = ?, openrouter_site_url = ?, openrouter_app_name = ?, openrouter_timeout_seconds = ?,
                    parser_session_path = ?, images_dir = ?
                WHERE id = ?
                """,
                (
                    name.strip(),
                    normalized_slug,
                    int(is_active),
                    telegram_bot_token or None,
                    int(telegram_api_id) if telegram_api_id.strip() else None,
                    telegram_api_hash or None,
                    int(target_channel_id) if target_channel_id.strip() else None,
                    int(check_interval_minutes),
                    openrouter_api_key or None,
                    openrouter_model or None,
                    openrouter_base_url or None,
                    openrouter_site_url or None,
                    openrouter_app_name or None,
                    int(openrouter_timeout_seconds),
                    parser_session_path or None,
                    images_dir or None,
                    selected_bot_id,
                ),
            )
            st.success("Настройки бота сохранены")
            st.rerun()


def render_sources_tab(bot_id: int | None) -> None:
    st.subheader("Источники")
    if not bot_id:
        st.info("Выберите бота")
        return

    sources = fetch_all(
        "SELECT * FROM sources WHERE bot_id = ? ORDER BY created_at DESC, id DESC",
        (bot_id,),
    )

    with st.form("add_source_form", clear_on_submit=True):
        st.markdown("Добавить источник")
        name = st.text_input("Название")
        url = st.text_input("URL или Telegram-ссылка")
        source_type = st.selectbox("Тип", ["rss", "telegram", "telegram_dm"])
        submitted = st.form_submit_button("Добавить источник")
        if submitted:
            if not name.strip() or not url.strip():
                st.error("Нужно заполнить название и URL")
            else:
                execute(
                    "INSERT INTO sources (bot_id, name, url, source_type) VALUES (?, ?, ?, ?)",
                    (bot_id, name.strip(), url.strip(), source_type),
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
                    ["rss", "telegram", "telegram_dm"],
                    index=["rss", "telegram", "telegram_dm"].index(source["source_type"]) if source["source_type"] in ["rss", "telegram", "telegram_dm"] else 0,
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
                        "UPDATE sources SET name = ?, url = ?, source_type = ?, is_active = ? WHERE bot_id = ? AND id = ?",
                        (edited_name.strip(), edited_url.strip(), edited_type, int(is_active), bot_id, source["id"]),
                    )
                    st.success("Источник обновлён")
                    st.rerun()
                if st.button("Удалить", key=f"delete_source_{source['id']}"):
                    execute("DELETE FROM sources WHERE bot_id = ? AND id = ?", (bot_id, source["id"]))
                    st.success("Источник удалён")
                    st.rerun()


def render_prompts_tab(bot_id: int | None) -> None:
    st.subheader("Промпты")
    if not bot_id:
        st.info("Выберите бота")
        return

    bot_row = get_bot(bot_id)
    if not bot_row:
        st.info("Бот не найден")
        return

    topic_prompt = st.text_area("TOPIC_PROMPT", value=bot_row["topic_prompt"] or "", height=180)
    style_prompt = st.text_area("STYLE_PROMPT", value=bot_row["style_prompt"] or "", height=260)
    correction_prompt = st.text_area("CORRECTION_PROMPT", value=bot_row["correction_prompt"] or "", height=180)

    if st.button("Сохранить промпты"):
        execute(
            "UPDATE bots SET topic_prompt = ?, style_prompt = ?, correction_prompt = ? WHERE id = ?",
            (topic_prompt, style_prompt, correction_prompt, bot_id),
        )
        st.success("Промпты сохранены")
        st.rerun()


def render_news_tab(bot_id: int | None) -> None:
    st.subheader("Очередь и история")
    if not bot_id:
        st.info("Выберите бота")
        return

    bot_row = get_bot(bot_id)
    if not bot_row:
        st.info("Бот не найден")
        return

    stats = get_stats(bot_id)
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
        execute("DELETE FROM published_posts WHERE bot_id = ?", (bot_id,))
        execute(
            "UPDATE news SET is_published = 0, published_message_id = NULL, published_at = NULL WHERE bot_id = ?",
            (bot_id,),
        )
        st.success("История публикаций сброшена")
        st.rerun()

    if danger_col2.button("Очистить очередь", disabled=not allow_danger):
        execute("DELETE FROM news WHERE bot_id = ? AND is_published = 0 AND is_rejected = 0", (bot_id,))
        st.success("Очередь очищена")
        st.rerun()

    if danger_col3.button("Удалить все новости", disabled=not allow_danger):
        execute("DELETE FROM published_posts WHERE bot_id = ?", (bot_id,))
        execute("DELETE FROM news WHERE bot_id = ?", (bot_id,))
        st.success("Все новости удалены")
        st.rerun()

    st.markdown("Последние новости")
    news_rows = fetch_all(
        """
        SELECT id, title, source_link, is_published, is_rejected, rejection_reason, created_at, published_at
        FROM news
        WHERE bot_id = ? AND is_rejected = 0
        ORDER BY created_at DESC, id DESC
        LIMIT 50
        """,
        (bot_id,),
    )

    if not news_rows:
        st.info("Новостей пока нет")
    else:
        for row in news_rows:
            state = "published" if row["is_published"] else "queued"
            with st.expander(f"#{row['id']} · {state} · {row['title'][:90]}"):
                st.write(f"Создано: {row['created_at']}")
                st.write(f"Опубликовано: {row['published_at'] or '-'}")
                st.write(f"Ссылка: {row['source_link'] or '-'}")
                action_col1, action_col2 = st.columns(2)
                if action_col1.button("Вернуть в очередь", key=f"requeue_{row['id']}"):
                    execute(
                        "UPDATE news SET is_published = 0, is_rejected = 0, rejection_reason = NULL, published_message_id = NULL, published_at = NULL WHERE bot_id = ? AND id = ?",
                        (bot_id, row["id"]),
                    )
                    execute("DELETE FROM published_posts WHERE bot_id = ? AND news_id = ?", (bot_id, row["id"]))
                    st.success("Новость возвращена в очередь")
                    st.rerun()
                if action_col2.button("Удалить запись", key=f"delete_news_{row['id']}"):
                    execute("DELETE FROM published_posts WHERE bot_id = ? AND news_id = ?", (bot_id, row["id"]))
                    execute("DELETE FROM news WHERE bot_id = ? AND id = ?", (bot_id, row["id"]))
                    st.success("Запись удалена")
                    st.rerun()

    st.markdown("Отклонённые новости")
    rejected_rows = fetch_all(
        """
        SELECT id, title, source_link, image_url, content, rejection_reason, created_at
        FROM news
        WHERE bot_id = ? AND is_rejected = 1
        ORDER BY created_at DESC, id DESC
        LIMIT 100
        """,
        (bot_id,),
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
                    "UPDATE news SET is_rejected = 0, rejection_reason = NULL, is_published = 0, published_message_id = NULL, published_at = NULL WHERE bot_id = ? AND id = ?",
                    (bot_id, row["id"]),
                )
                st.success("Новость перемещена в очередь")
                st.rerun()
            if action_col2.button("Опубликовать сейчас", key=f"publish_rejected_{row['id']}"):
                ok, message = manual_publish_news(bot_row, row)
                if ok:
                    st.success(message)
                    st.rerun()
                st.error(message)
            if action_col3.button("Удалить отклонённую", key=f"delete_rejected_{row['id']}"):
                execute("DELETE FROM news WHERE bot_id = ? AND id = ?", (bot_id, row["id"]))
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

    selected_bot_id = get_selected_bot_id()

    st.title("AI Admin Manager")
    bots = get_bots()
    if bots:
        selected_bot_id = st.selectbox(
            "Выбранный бот",
            options=[bot["id"] for bot in bots],
            index=[bot["id"] for bot in bots].index(selected_bot_id),
            format_func=lambda bot_id: f"#{bot_id} · {get_bot(bot_id)['name']}",
        )
        st.session_state.selected_bot_id = selected_bot_id
    st.caption("Управление несколькими ботами, их источниками, промптами и очередями")

    bots_tab, sources_tab, prompts_tab, news_tab, logs_tab = st.tabs(
        ["Боты", "Источники", "Промпты", "Очередь", "Логи"]
    )

    with bots_tab:
        render_bots_tab(selected_bot_id)

    with sources_tab:
        render_sources_tab(selected_bot_id)

    with prompts_tab:
        render_prompts_tab(selected_bot_id)

    with news_tab:
        render_news_tab(selected_bot_id)

    with logs_tab:
        render_logs_tab()


if __name__ == "__main__":
    main()
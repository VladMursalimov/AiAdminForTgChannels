import re
from dataclasses import dataclass, fields


def slugify(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower())
    normalized = normalized.strip("-")
    return normalized or "bot"


@dataclass(slots=True)
class BotProfile:
    id: int | None = None
    name: str = ""
    slug: str = ""
    is_active: bool = True
    telegram_bot_token: str | None = None
    telegram_api_id: int | None = None
    telegram_api_hash: str | None = None
    target_channel_id: int | None = None
    check_interval_minutes: int = 15
    openrouter_api_key: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_site_url: str | None = None
    openrouter_app_name: str = "AiAdminForTgChannels"
    openrouter_timeout_seconds: int = 90
    topic_prompt: str = ""
    style_prompt: str = ""
    correction_prompt: str = ""
    parser_session_path: str = "parser_session.session"
    images_dir: str = "data/images"

    @classmethod
    def from_row(cls, row):
        data = dict(row)
        data["is_active"] = bool(data.get("is_active", 1))
        allowed_fields = {field.name for field in fields(cls)}
        filtered_data = {key: value for key, value in data.items() if key in allowed_fields}
        return cls(**filtered_data)
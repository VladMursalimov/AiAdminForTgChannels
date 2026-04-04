from pydantic_settings import BaseSettings
from pydantic import AliasChoices, Field
from typing import Optional


class Settings(BaseSettings):
    """Настройки приложения"""
    
    # Telegram Bot
    telegram_bot_token: Optional[str] = Field(default=None, description="Telegram Bot Token")
    
    # Telegram API для парсинга
    telegram_api_id: Optional[int] = Field(default=None, description="Telegram API ID")
    telegram_api_hash: Optional[str] = Field(default=None, description="Telegram API Hash")
    
    # OpenRouter
    openrouter_api_key: Optional[str] = Field(default=None, description="OpenRouter API Key")
    openrouter_base_url: str = Field(default="https://openrouter.ai/api/v1", description="OpenRouter API base URL")
    openrouter_model: str = Field(
        default="openai/gpt-4o-mini",
        validation_alias=AliasChoices("OPENROUTER_MODEL", "OLLAMA_MODEL"),
        description="Модель OpenRouter",
    )
    openrouter_site_url: Optional[str] = Field(default=None, description="HTTP-Referer для OpenRouter")
    openrouter_app_name: str = Field(default="AiAdminForTgChannels", description="Название приложения для OpenRouter")
    openrouter_timeout_seconds: int = Field(default=90, description="Таймаут запросов к OpenRouter")

    # Локальная Ollama для тестов
    use_local_ollama: bool = Field(default=False, description="Использовать локальную Ollama вместо OpenRouter")
    ollama_host: str = Field(default="http://localhost:11434", description="Адрес Ollama")

    # Совместимость со старыми именами переменных
    ollama_model: str = Field(default="openai/gpt-4o-mini", validation_alias="OLLAMA_MODEL", description="Legacy alias")
    
    # Канал для публикаций
    target_channel_id: Optional[int] = Field(default=None, description="ID целевого канала")
    
    # Интервал проверки (минуты)
    check_interval_minutes: int = Field(default=15, description="Интервал проверки источников")
    
    # База данных
    database_path: str = Field(default="./data/bot.db", description="Путь к БД")
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


settings = Settings()

from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional


class Settings(BaseSettings):
    """Настройки приложения"""
    
    # Telegram Bot
    telegram_bot_token: Optional[str] = Field(default=None, description="Telegram Bot Token")
    
    # Telegram API для парсинга
    telegram_api_id: Optional[int] = Field(default=None, description="Telegram API ID")
    telegram_api_hash: Optional[str] = Field(default=None, description="Telegram API Hash")
    
    # Ollama
    ollama_host: str = Field(default="http://localhost:11434", description="Ollama хост")
    ollama_model: str = Field(default="llama3.2", description="Модель Ollama")
    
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

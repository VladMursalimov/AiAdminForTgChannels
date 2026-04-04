#!/usr/bin/env python3
"""
Telegram AI Admin Bot - Главный файл запуска

ИИ-администратор для Telegram канала с использованием OpenRouter.
Парсит новости из RSS и Telegram каналов, фильтрует через LLM и публикует релевантный контент.
"""

import asyncio
import signal
from pathlib import Path

from config.settings import settings
from database.db import Database
from llm.openrouter_client import OpenRouterClient
from bot.bot import TelegramBot
from services.news_processor import NewsProcessor


class Application:
    """Основное приложение"""
    
    def __init__(self):
        self.db = Database(settings.database_path)
        self.llm = OpenRouterClient()
        self.bot = None
        self.processor = None
        self.running = True
    
    async def initialize(self):
        """Инициализация компонентов"""
        print("🚀 Инициализация приложения...")
        
        # Инициализация БД
        await self.db.init()
        print("✅ База данных готова")
        
        # Проверка подключения к OpenRouter
        try:
            self.llm.client.list()
            print(f"✅ OpenRouter подключен (модель: {settings.openrouter_model})")
        except Exception as e:
            print(f"⚠️ Warning: OpenRouter может быть недоступен: {e}")
        
        # Создание бота
        self.bot = TelegramBot(self.db, self.llm)
        await self.bot.setup()
        print("✅ Telegram бот готов")
        
        # Создание процессора новостей
        self.processor = NewsProcessor(self.db, self.llm, self.bot.bot)
        print("✅ Процессор новостей готов")
        
        print("\n✨ Приложение готово к работе!\n")
    
    async def run_scheduler(self):
        """Планировщик периодических задач"""
        interval_seconds = settings.check_interval_minutes * 60
        
        while self.running:
            try:
                await self.processor.run_cycle()
            except Exception as e:
                print(f"❌ Ошибка в цикле обработки: {e}")
            
            # Ждём следующий интервал
            for _ in range(interval_seconds):
                if not self.running:
                    break
                await asyncio.sleep(1)
    
    def setup_signal_handlers(self):
        """Настройка обработчиков сигналов"""
        def signal_handler(signum, frame):
            print("\n🛑 Получен сигнал остановки...")
            self.running = False
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
    
    async def run(self):
        """Запуск приложения"""
        self.setup_signal_handlers()
        
        await self.initialize()
        await self.bot.start_polling()
        
        try:
            await self.run_scheduler()
        finally:
            await self.bot.stop_polling()
            print("👋 Приложение остановлено")


async def main():
    """Точка входа"""
    app = Application()
    await app.run()


if __name__ == "__main__":
    asyncio.run(main())

#!/usr/bin/env python3
"""
Telegram AI Admin Bot - Главный файл запуска

ИИ-администратор для Telegram канала с использованием OpenRouter.
Парсит новости из RSS и Telegram каналов, фильтрует через LLM и публикует релевантный контент.
"""

import asyncio
import signal

from config.bot_profile import BotProfile
from config.settings import settings
from database.db import Database
from llm.openrouter_client import OpenRouterClient
from bot.bot import TelegramBot
from services.news_processor import NewsProcessor


class BotRuntime:
    """Рантайм одного бота внутри общего процесса."""

    def __init__(self, db: Database, profile: BotProfile):
        self.db = db
        self.profile = profile
        self.llm = OpenRouterClient(profile)
        self.bot = TelegramBot(self.db, self.llm, self.profile)
        self.processor = NewsProcessor(self.db, self.llm, self.profile, None)

    async def initialize(self):
        try:
            self.llm.client.check_connection()
            backend = "Ollama (локальная)" if settings.use_local_ollama else "OpenRouter"
            print(f"✅ [{self.profile.name}] {backend} подключен (модель: {self.llm.model})")
        except Exception as exc:
            print(f"⚠️ [{self.profile.name}] OpenRouter может быть недоступен: {exc}")

        await self.bot.setup()
        self.processor.bot = self.bot.bot
        print(f"✅ [{self.profile.name}] Telegram бот готов")

    async def run_scheduler(self, running_flag_getter):
        interval_seconds = max(self.profile.check_interval_minutes, 1) * 60
        while running_flag_getter():
            try:
                await self.processor.run_cycle()
            except Exception as exc:
                print(f"❌ [{self.profile.name}] Ошибка в цикле обработки: {exc}")

            for _ in range(interval_seconds):
                if not running_flag_getter():
                    break
                await asyncio.sleep(1)


class Application:
    """Основное приложение"""
    
    def __init__(self):
        self.db = Database(settings.database_path)
        self.runtimes: list[BotRuntime] = []
        self.running = True
    
    async def initialize(self):
        """Инициализация компонентов"""
        print("🚀 Инициализация приложения...")
        
        # Инициализация БД
        await self.db.init()
        print("✅ База данных готова")

        profiles = await self.db.get_active_bots()
        if not profiles:
            raise RuntimeError("Нет активных ботов в общей базе")

        self.runtimes = [BotRuntime(self.db, profile) for profile in profiles]
        for runtime in self.runtimes:
            await runtime.initialize()
        
        print("\n✨ Приложение готово к работе!\n")
    
    def setup_signal_handlers(self):
        """Настройка обработчиков сигналов"""
        def signal_handler(signum, frame):
            print("\n🛑 Получен сигнал остановки...")
            self.running = False
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
    
    async def _staggered_scheduler(self, idx: int, runtime: BotRuntime):
        """Запуск планировщика бота с задержкой, чтобы не перегружать API."""
        if idx > 0:
            delay = idx * 30
            print(f"⏳ [{runtime.profile.name}] Старт планировщика через {delay}с...")
            await asyncio.sleep(delay)
        await runtime.run_scheduler(lambda: self.running)

    async def run(self):
        """Запуск приложения"""
        self.setup_signal_handlers()
        
        await self.initialize()
        for runtime in self.runtimes:
            await runtime.bot.start_polling()

        scheduler_tasks = [
            asyncio.create_task(self._staggered_scheduler(idx, runtime))
            for idx, runtime in enumerate(self.runtimes)
        ]
        
        try:
            while self.running:
                await asyncio.sleep(1)
        finally:
            for task in scheduler_tasks:
                task.cancel()
            await asyncio.gather(*scheduler_tasks, return_exceptions=True)

            for runtime in self.runtimes:
                await runtime.bot.stop_polling()
            print("👋 Приложение остановлено")


async def main():
    """Точка входа"""
    app = Application()
    await app.run()


if __name__ == "__main__":
    asyncio.run(main())

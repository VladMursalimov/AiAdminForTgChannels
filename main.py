#!/usr/bin/env python3
"""
Telegram AI Admin Bot - Главный файл запуска

ИИ-администратор для Telegram канала с использованием локальной Ollama.
Парсит новости из RSS и Telegram каналов, фильтрует через LLM и публикует релевантный контент.
"""

import asyncio
import signal
from pathlib import Path

from config.settings import settings
from database.db import Database
from llm.ollama_client import OllamaClient
from bot.bot import TelegramBot
from services.news_processor import NewsProcessor


class Application:
    """Основное приложение"""
    
    def __init__(self):
        self.db = Database(settings.database_path)
        self.ollama = OllamaClient()
        self.bot = None
        self.processor = None
        self.running = True
    
    async def initialize(self):
        """Инициализация компонентов"""
        print("🚀 Инициализация приложения...")
        
        # Инициализация БД
        await self.db.init()
        print("✅ База данных готова")
        
        # Проверка подключения к Ollama
        try:
            # Пробуем сделать простой запрос для проверки
            self.ollama.client.list()
            print(f"✅ Ollama подключена (модель: {settings.ollama_model})")
        except Exception as e:
            print(f"⚠️ Warning: Ollama может быть недоступна: {e}")
        
        # Создание бота
        self.bot = TelegramBot(self.db, self.ollama)
        await self.bot.setup()
        print("✅ Telegram бот готов")
        
        # Создание процессора новостей
        self.processor = NewsProcessor(self.db, self.ollama, self.bot.bot)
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
        
        # Запускаем бота и планировщик параллельно
        bot_task = asyncio.create_task(self.bot.application.run_polling(
            allowed_updates=['message'],
            drop_pending_updates=True
        ))
        
        scheduler_task = asyncio.create_task(self.run_scheduler())
        
        # Ждём завершения (по сигналу остановки)
        done, pending = await asyncio.wait(
            [bot_task, scheduler_task],
            return_when=asyncio.FIRST_COMPLETED
        )
        
        # Отмена оставшихся задач
        for task in pending:
            task.cancel()
        
        print("👋 Приложение остановлено")


async def main():
    """Точка входа"""
    app = Application()
    await app.run()


if __name__ == "__main__":
    asyncio.run(main())

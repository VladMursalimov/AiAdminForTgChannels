import asyncio

from telegram import Update, Bot
from telegram.error import NetworkError, TimedOut
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

from config.bot_profile import BotProfile
from database.db import Database
from llm.openrouter_client import OpenRouterClient


class TelegramBot:
    """Telegram бот для управления каналом"""
    
    def __init__(self, db: Database, llm: OpenRouterClient, profile: BotProfile):
        self.db = db
        self.llm = llm
        self.profile = profile
        self.bot = Bot(token=self.profile.telegram_bot_token)
        self.application = None
    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик команды /start"""
        await update.message.reply_text(
            "👋 Привет! Я ИИ-администратор вашего Telegram канала.\n\n"
            "Доступные команды:\n"
            "/add_source <name> <url> <type> - Добавить источник (rss, telegram или telegram_dm)\n"
            "/check - Проверить источники на новые новости\n"
            "/edit <message_id> <исправление> - Исправить опубликованный пост\n"
            "/status - Показать статус системы"
        )
    
    async def add_source_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Добавление источника"""
        if len(context.args) < 3:
            await update.message.reply_text(
                "❌ Использование: /add_source <название> <url> <тип>\n"
                "Тип: rss, telegram или telegram_dm"
            )
            return
        
        name, url, source_type = context.args[0], context.args[1], context.args[2]
        
        if source_type not in ['rss', 'telegram', 'telegram_dm']:
            await update.message.reply_text("❌ Тип должен быть 'rss', 'telegram' или 'telegram_dm'")
            return
        
        try:
            source_id = await self.db.add_source(self.profile.id, name, url, source_type)
            await update.message.reply_text(f"✅ Источник '{name}' добавлен (ID: {source_id})")
        except Exception as e:
            await update.message.reply_text(f"❌ Ошибка: {e}")
    
    async def check_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Ручная проверка источников"""
        await update.message.reply_text("🔄 Запуск проверки источников...")
        # Логика проверки будет вызываться из основного цикла
        from services.news_processor import NewsProcessor
        processor = NewsProcessor(self.db, self.llm, self.profile, self.bot)
        count = await processor.process_all_sources()
        await update.message.reply_text(f"✅ Обработка завершена. Найдено и обработано новостей: {count}")
    
    async def edit_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Редактирование опубликованного поста"""
        if len(context.args) < 2:
            await update.message.reply_text(
                "❌ Использование: /edit <message_id> <что исправить>"
            )
            return
        
        try:
            message_id = int(context.args[0])
            correction_request = ' '.join(context.args[1:])
            
            # Получаем пост из БД
            post = await self.db.get_published_post(self.profile.id, message_id)
            if not post:
                await update.message.reply_text("❌ Пост не найден в базе")
                return
            
            # Генерируем исправление через ИИ
            original_content = post.get('content', '')
            if not original_content:
                # Если контента нет в БД, пробуем получить из Telegram
                try:
                    msg = await self.bot.get_message(self.profile.target_channel_id, message_id)
                    original_content = msg.text
                except:
                    await update.message.reply_text("❌ Не удалось получить содержимое поста")
                    return
            
            corrected_content = self.llm.check_and_fix_post(
                original_content,
                f"{correction_request}. {self.profile.correction_prompt}"
            )
            
            # Редактируем сообщение в Telegram
            try:
                await self.bot.edit_message_text(
                    chat_id=self.profile.target_channel_id,
                    message_id=message_id,
                    text=corrected_content
                )
                
                # Обновляем в БД
                await self.db.update_published_post(self.profile.id, message_id, corrected_content)
                
                await update.message.reply_text("✅ Пост успешно обновлён")
            except Exception as e:
                await update.message.reply_text(f"❌ Ошибка редактирования в Telegram: {e}")
                
        except ValueError:
            await update.message.reply_text("❌ message_id должен быть числом")
        except Exception as e:
            await update.message.reply_text(f"❌ Ошибка: {e}")
    
    async def status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать статус системы"""
        sources = await self.db.get_active_sources(self.profile.id)
        unpublished = await self.db.get_unpublished_news(self.profile.id)
        
        status = (
            f"📊 Статус системы\n\n"
            f"Бот: {self.profile.name}\n"
            f"Активных источников: {len(sources)}\n"
            f"Ожидают публикации: {len(unpublished)}\n"
            f"Модель OpenRouter: {self.profile.openrouter_model}\n"
            f"Целевой канал: {self.profile.target_channel_id}"
        )
        await update.message.reply_text(status)
    
    async def setup(self):
        """Настройка бота"""
        self.application = Application.builder().token(self.profile.telegram_bot_token).build()
        
        # Добавляем обработчики команд
        self.application.add_handler(CommandHandler("start", self.start_command))
        self.application.add_handler(CommandHandler("add_source", self.add_source_command))
        self.application.add_handler(CommandHandler("check", self.check_command))
        self.application.add_handler(CommandHandler("edit", self.edit_command))
        self.application.add_handler(CommandHandler("status", self.status_command))

    async def start_polling(self):
        """Асинхронный запуск polling внутри уже работающего event loop"""
        if self.application is None:
            await self.setup()

        last_error = None
        for attempt in range(1, 6):
            try:
                await self.application.initialize()
                await self.application.start()
                await self.application.updater.start_polling(
                    allowed_updates=Update.ALL_TYPES,
                    drop_pending_updates=True
                )
                return
            except (TimedOut, NetworkError) as exc:
                last_error = exc
                print(f"⚠️ Ошибка запуска Telegram polling (попытка {attempt}/5): {exc}")
                if attempt == 5:
                    break
                await self.stop_polling()
                await self.setup()
                await asyncio.sleep(min(attempt * 3, 15))

        raise last_error

    async def stop_polling(self):
        """Корректная остановка polling и освобождение ресурсов"""
        if self.application is None:
            return

        if self.application.updater and self.application.updater.running:
            await self.application.updater.stop()

        if self.application.running:
            await self.application.stop()

        await self.application.shutdown()
    
    async def run(self):
        """Запуск бота"""
        await self.setup()
        await self.application.run_polling(allowed_updates=Update.ALL_TYPES)

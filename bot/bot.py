from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from config.settings import settings
from database.db import Database
from llm.ollama_client import OllamaClient
from prompts import TOPIC_PROMPT, STYLE_PROMPT, CORRECTION_PROMPT


class TelegramBot:
    """Telegram бот для управления каналом"""
    
    def __init__(self, db: Database, ollama: OllamaClient):
        self.db = db
        self.ollama = ollama
        self.bot = Bot(token=settings.telegram_bot_token)
        self.application = None
    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик команды /start"""
        await update.message.reply_text(
            "👋 Привет! Я ИИ-администратор вашего Telegram канала.\n\n"
            "Доступные команды:\n"
            "/add_source <name> <url> <type> - Добавить источник (rss или telegram)\n"
            "/check - Проверить источники на новые новости\n"
            "/edit <message_id> <исправление> - Исправить опубликованный пост\n"
            "/status - Показать статус системы"
        )
    
    async def add_source_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Добавление источника"""
        if len(context.args) < 3:
            await update.message.reply_text(
                "❌ Использование: /add_source <название> <url> <тип>\n"
                "Тип: rss или telegram"
            )
            return
        
        name, url, source_type = context.args[0], context.args[1], context.args[2]
        
        if source_type not in ['rss', 'telegram']:
            await update.message.reply_text("❌ Тип должен быть 'rss' или 'telegram'")
            return
        
        try:
            source_id = await self.db.add_source(name, url, source_type)
            await update.message.reply_text(f"✅ Источник '{name}' добавлен (ID: {source_id})")
        except Exception as e:
            await update.message.reply_text(f"❌ Ошибка: {e}")
    
    async def check_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Ручная проверка источников"""
        await update.message.reply_text("🔄 Запуск проверки источников...")
        # Логика проверки будет вызываться из основного цикла
        from services.news_processor import NewsProcessor
        processor = NewsProcessor(self.db, self.ollama, self.bot)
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
            post = await self.db.get_published_post(message_id)
            if not post:
                await update.message.reply_text("❌ Пост не найден в базе")
                return
            
            # Генерируем исправление через ИИ
            original_content = post.get('content', '')
            if not original_content:
                # Если контента нет в БД, пробуем получить из Telegram
                try:
                    msg = await self.bot.get_message(settings.target_channel_id, message_id)
                    original_content = msg.text
                except:
                    await update.message.reply_text("❌ Не удалось получить содержимое поста")
                    return
            
            corrected_content = self.ollama.check_and_fix_post(
                original_content,
                f"{correction_request}. {CORRECTION_PROMPT}"
            )
            
            # Редактируем сообщение в Telegram
            try:
                await self.bot.edit_message_text(
                    chat_id=settings.target_channel_id,
                    message_id=message_id,
                    text=corrected_content
                )
                
                # Обновляем в БД
                await self.db.update_published_post(message_id, corrected_content)
                
                await update.message.reply_text("✅ Пост успешно обновлён")
            except Exception as e:
                await update.message.reply_text(f"❌ Ошибка редактирования в Telegram: {e}")
                
        except ValueError:
            await update.message.reply_text("❌ message_id должен быть числом")
        except Exception as e:
            await update.message.reply_text(f"❌ Ошибка: {e}")
    
    async def status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать статус системы"""
        sources = await self.db.get_active_sources()
        unpublished = await self.db.get_unpublished_news()
        
        status = (
            f"📊 Статус системы\n\n"
            f"Активных источников: {len(sources)}\n"
            f"Ожидают публикации: {len(unpublished)}\n"
            f"Модель Ollama: {settings.ollama_model}\n"
            f"Целевой канал: {settings.target_channel_id}"
        )
        await update.message.reply_text(status)
    
    async def setup(self):
        """Настройка бота"""
        self.application = Application.builder().token(settings.telegram_bot_token).build()
        
        # Добавляем обработчики команд
        self.application.add_handler(CommandHandler("start", self.start_command))
        self.application.add_handler(CommandHandler("add_source", self.add_source_command))
        self.application.add_handler(CommandHandler("check", self.check_command))
        self.application.add_handler(CommandHandler("edit", self.edit_command))
        self.application.add_handler(CommandHandler("status", self.status_command))
    
    async def run(self):
        """Запуск бота"""
        await self.setup()
        await self.application.run_polling(allowed_updates=Update.ALL_TYPES)

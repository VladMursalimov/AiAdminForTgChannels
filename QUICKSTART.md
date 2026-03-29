# Быстрый старт

## 1. Установка зависимостей

```bash
pip install -r requirements.txt
```

## 2. Настройка Ollama

Установите Ollama: https://ollama.ai/

Запустите нужную модель (например, llama3.2):
```bash
ollama pull llama3.2
ollama serve
```

## 3. Настройка Telegram

### Для бота:
1. Создайте бота через @BotFather
2. Получите токен
3. Добавьте бота в администраторы вашего канала

### Для парсинга каналов:
1. Зайдите на my.telegram.org
2. Получите API ID и API Hash

## 4. Конфигурация

Скопируйте `.env.example` в `.env`:
```bash
cp .env.example .env
```

Заполните `.env` своими данными:
- TELEGRAM_BOT_TOKEN - токен от @BotFather
- TELEGRAM_API_ID - API ID из my.telegram.org
- TELEGRAM_API_HASH - API Hash из my.telegram.org
- TARGET_CHANNEL_ID - ID канала (можно узнать через @userinfobot)
- OLLAMA_MODEL - название модели (по умолчанию llama3.2)

## 5. Запуск

```bash
python main.py
```

## 6. Использование

После запуска бот будет:
1. Проверять источники каждые 15 минут (настраивается в .env)
2. Фильтровать новости через ИИ по заданной теме
3. Публиковать релевантный контент в канал

### Команды бота:

- `/start` - справка
- `/add_source <name> <url> <type>` - добавить источник (rss или telegram)
- `/check` - ручная проверка источников
- `/edit <message_id> <исправление>` - исправить опубликованный пост
- `/status` - статус системы

### Примеры:

Добавить RSS ленту:
```
/add_source MoscowNews https://moscow-news.ru/rss rss
```

Добавить Telegram канал:
```
/add_source CityEvents https://t.me/city_events telegram
```

Исправить пост:
```
/edit 12345 Измени время мероприятия на 19:00
```

## 7. Настройка промптов

Отредактируйте `prompts/default_prompts.py` чтобы изменить:
- TOPIC_PROMPT - тема канала и критерии фильтрации
- STYLE_PROMPT - стиль публикаций
- CORRECTION_PROMPT - правила исправления постов

## Примечания

- Убедитесь, что Ollama запущена перед стартом бота
- Для парсинга приватных каналов нужен аккаунт с доступом к ним
- Первые запуски могут быть медленными из-за загрузки модели

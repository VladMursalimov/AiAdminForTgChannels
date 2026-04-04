# Быстрый старт

## 1. Установка зависимостей

Рекомендуемый запуск под WSL:

```bash
cd /mnt/d/AiAdminForTgChannels
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Настройка OpenRouter

1. Зарегистрируйтесь на https://openrouter.ai/
2. Создайте API key в панели OpenRouter
3. Выберите модель, например `openai/gpt-4o-mini` или любую другую доступную в OpenRouter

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
- TARGET_CHANNEL_ID - ID канала в формате `-100...` (можно узнать через @userinfobot)
- OPENROUTER_API_KEY - API ключ OpenRouter
- OPENROUTER_MODEL - идентификатор модели OpenRouter
- OPENROUTER_BASE_URL - адрес API, обычно `https://openrouter.ai/api/v1`
- OPENROUTER_SITE_URL - необязательный `HTTP-Referer` для OpenRouter
- OPENROUTER_APP_NAME - необязательное имя приложения для OpenRouter
- OPENROUTER_TIMEOUT_SECONDS - таймаут запросов к API
- CHECK_INTERVAL_MINUTES - интервал проверки источников в минутах
- DATABASE_PATH - путь к SQLite базе

## 5. Запуск

```bash
source .venv/bin/activate
python main.py
```

### Веб-панель управления

```bash
source .venv/bin/activate
streamlit run streamlit_app.py
```

После запуска откройте адрес, который покажет Streamlit в терминале.

### Быстрый запуск в Windows

Из проводника Windows можно запускать без ручного входа в консоль:

- `start_bot.cmd`
- `start_manager.cmd`
- `start_all.cmd`
- `stop_services.cmd`

Они запускают WSL-команды автоматически, используют `.venv` проекта и пишут логи в `logs/`.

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

- Убедитесь, что `OPENROUTER_API_KEY` задан и у выбранной модели есть доступ
- Для парсинга приватных каналов нужен аккаунт с доступом к ним
- Время ответа зависит от выбранной модели и провайдера в OpenRouter

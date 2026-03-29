import ollama
from config.settings import settings


class OllamaClient:
    """Клиент для работы с локальной Ollama"""
    
    def __init__(self):
        self.host = settings.ollama_host
        self.model = settings.ollama_model
        self.client = ollama.Client(host=self.host)
    
    def filter_content(self, content: str, topic_prompt: str) -> tuple[bool, str]:
        """
        Фильтрация контента по теме
        
        Returns:
            tuple: (подходит ли контент, причина решения)
        """
        prompt = f"""
Ты - фильтр новостей для Telegram канала.

ТЕМА КАНАЛА:
{topic_prompt}

НОВОСТЬ ДЛЯ АНАЛИЗА:
{content}

Задача: Определи, соответствует ли новость теме канала.
Ответь в формате JSON:
{{
    "relevant": true/false,
    "reason": "краткое объяснение решения"
}}

Отвечай ТОЛЬКО JSON без дополнительного текста.
"""
        try:
            response = self.client.generate(
                model=self.model,
                prompt=prompt,
                stream=False
            )
            return self._parse_filter_response(response['response'])
        except Exception as e:
            print(f"Ошибка фильтрации: {e}")
            return False, "Ошибка при анализе"
    
    def _parse_filter_response(self, response: str) -> tuple[bool, str]:
        """Парсинг ответа фильтра"""
        import json
        try:
            # Очистка от markdown
            response = response.strip()
            if response.startswith('```'):
                response = response.split('```')[1]
                if response.startswith('json'):
                    response = response[4:]
            response = response.strip()
            
            data = json.loads(response)
            return data.get('relevant', False), data.get('reason', '')
        except:
            return False, "Не удалось распарсить ответ"
    
    def generate_summary(self, content: str, style_prompt: str = "") -> str:
        """
        Генерация краткого саммари новости
        
        Args:
            content: исходный текст новости
            style_prompt: дополнительные требования к стилю
        
        Returns:
            str: саммари новости
        """
        prompt = f"""
Ты - редактор Telegram канала. Создай краткое и информативное сообщение для публикации.

ОРИГИНАЛЬНЫЙ ТЕКСТ:
{content}

{f"ТРЕБОВАНИЯ К СТИЛЮ:\n{style_prompt}" if style_prompt else ""}

Требования:
1. Заголовок должен быть цепляющим
2. Текст должен быть кратким (2-4 абзаца)
3. Используй эмодзи где уместно
4. Сохрани важную информацию
5. Пиши в стиле новостного канала

Создай готовый пост для Telegram.
"""
        try:
            response = self.client.generate(
                model=self.model,
                prompt=prompt,
                stream=False
            )
            return response['response'].strip()
        except Exception as e:
            print(f"Ошибка генерации саммари: {e}")
            return content
    
    def check_and_fix_post(self, original_post: str, correction_request: str) -> str:
        """
        Исправление опубликованного поста
        
        Args:
            original_post: оригинальный текст поста
            correction_request: что нужно исправить
        
        Returns:
            str: исправленный пост
        """
        prompt = f"""
Ты - редактор Telegram канала. Нужно исправить опубликованный пост.

ОРИГИНАЛЬНЫЙ ПОСТ:
{original_post}

ЧТО НУЖНО ИСПРАВИТЬ/ДОБАВИТЬ:
{correction_request}

Важно:
1. Сохрани структуру и стиль оригинала
2. Внеси только необходимые изменения
3. Убедись, что текст остаётся читаемым

Предоставь исправленную версию поста.
"""
        try:
            response = self.client.generate(
                model=self.model,
                prompt=prompt,
                stream=False
            )
            return response['response'].strip()
        except Exception as e:
            print(f"Ошибка исправления поста: {e}")
            return original_post

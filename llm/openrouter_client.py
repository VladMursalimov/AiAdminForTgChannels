import json
from typing import Any

import requests

from config.settings import settings


class OpenRouterClient:
    """Клиент для работы с OpenRouter."""

    def __init__(self):
        self.base_url = settings.openrouter_base_url.rstrip("/")
        self.api_key = settings.openrouter_api_key
        self.model = settings.openrouter_model
        self.timeout = settings.openrouter_timeout_seconds
        self.client = self

    def _build_headers(self) -> dict[str, str]:
        if not self.api_key:
            raise ValueError("Не задан OPENROUTER_API_KEY")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if settings.openrouter_site_url:
            headers["HTTP-Referer"] = settings.openrouter_site_url
        if settings.openrouter_app_name:
            headers["X-OpenRouter-Title"] = settings.openrouter_app_name
        return headers

    def _extract_content(self, data: dict[str, Any]) -> str:
        choices = data.get("choices") or []
        if not choices:
            raise ValueError("OpenRouter не вернул choices")

        message = choices[0].get("message") or {}
        content = message.get("content", "")
        if isinstance(content, str):
            return content.strip()

        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
            return "\n".join(part for part in parts if part).strip()

        raise ValueError("Не удалось извлечь текст ответа OpenRouter")

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        response = requests.request(
            method=method,
            url=f"{self.base_url}{path}",
            headers=self._build_headers(),
            json=payload,
            timeout=self.timeout,
        )

        try:
            data = response.json()
        except ValueError as exc:
            raise ValueError(f"OpenRouter вернул не-JSON ответ: {response.text[:500]}") from exc

        if response.ok:
            return data

        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            message = error.get("message") or str(error)
        else:
            message = str(error or data)
        raise ValueError(f"OpenRouter API error {response.status_code}: {message}")

    def _chat_completion(self, prompt: str, response_format: dict[str, Any] | None = None) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "stream": False,
        }
        if response_format:
            payload["response_format"] = response_format

        data = self._request("POST", "/chat/completions", payload)
        return self._extract_content(data)

    def list(self) -> dict[str, Any]:
        """Совместимый метод проверки доступности API."""
        return self._request("GET", "/models")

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
            response = self._chat_completion(prompt)
            return self._parse_filter_response(response)
        except Exception as exc:
            print(f"Ошибка фильтрации: {exc}")
            return False, "Ошибка при анализе"

    def _parse_filter_response(self, response: str) -> tuple[bool, str]:
        """Парсинг ответа фильтра."""
        try:
            response = response.strip()
            if response.startswith("```"):
                response = response.split("```")[1]
                if response.startswith("json"):
                    response = response[4:]
            response = response.strip()

            data = json.loads(response)
            return data.get("relevant", False), data.get("reason", "")
        except Exception:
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
            return self._chat_completion(prompt).strip()
        except Exception as exc:
            print(f"Ошибка генерации саммари: {exc}")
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
            return self._chat_completion(prompt).strip()
        except Exception as exc:
            print(f"Ошибка исправления поста: {exc}")
            return original_post
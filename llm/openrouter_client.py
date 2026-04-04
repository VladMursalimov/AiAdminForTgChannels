import json
import time
from typing import Any

import requests

from config.bot_profile import BotProfile
from config.settings import settings


class RetryableAPIError(Exception):
    """Временная ошибка API (429, 5xx, timeout) — можно повторить позже."""
    pass


class OpenRouterClient:
    """Клиент для работы с OpenRouter."""

    def __init__(self, config: BotProfile | Any | None = None):
        self.config = config or settings
        self.timeout = self._get_config_value("openrouter_timeout_seconds") or settings.openrouter_timeout_seconds
        self.client = self

        # Если включена локальная Ollama — подключаемся к ней
        if settings.use_local_ollama:
            self.base_url = settings.ollama_host.rstrip("/") + "/v1"
            self.api_key = "ollama"  # Ollama принимает любой ключ
            self.model = settings.ollama_model
            print(f"🔧 Используется локальная Ollama: {self.base_url} (модель: {self.model})")
        else:
            self.base_url = (self._get_config_value("openrouter_base_url") or settings.openrouter_base_url).rstrip("/")
            self.api_key = self._get_config_value("openrouter_api_key") or settings.openrouter_api_key
            self.model = self._get_config_value("openrouter_model") or settings.openrouter_model

    def _get_config_value(self, attribute_name: str):
        if self.config is None:
            return None

        value = getattr(self.config, attribute_name, None)
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def _build_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
        }
        if not settings.use_local_ollama:
            if not self.api_key:
                raise ValueError("Не задан OPENROUTER_API_KEY")
            headers["Authorization"] = f"Bearer {self.api_key}"
            site_url = self._get_config_value("openrouter_site_url") or settings.openrouter_site_url
            app_name = self._get_config_value("openrouter_app_name") or settings.openrouter_app_name
            if site_url:
                headers["HTTP-Referer"] = site_url
            if app_name:
                headers["X-OpenRouter-Title"] = app_name
        else:
            headers["Authorization"] = f"Bearer {self.api_key}"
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

    MAX_RETRIES = 5
    RETRY_BACKOFF_BASE = 10  # seconds

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        last_exc: Exception | None = None

        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                response = requests.request(
                    method=method,
                    url=f"{self.base_url}{path}",
                    headers=self._build_headers(),
                    json=payload,
                    timeout=self.timeout,
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_exc = RetryableAPIError(f"Сетевая ошибка: {exc}")
                self._backoff(attempt)
                continue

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

            if response.status_code in (429, 502, 503, 504):
                last_exc = RetryableAPIError(f"OpenRouter API error {response.status_code}: {message}")
                self._backoff(attempt)
                continue

            raise ValueError(f"OpenRouter API error {response.status_code}: {message}")

        raise last_exc  # type: ignore[misc]

    def _backoff(self, attempt: int) -> None:
        delay = self.RETRY_BACKOFF_BASE * attempt
        print(f"⏳ OpenRouter retry {attempt}/{self.MAX_RETRIES}, ожидание {delay}с...")
        time.sleep(delay)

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

    def check_connection(self) -> dict[str, Any]:
        """Совместимый метод проверки доступности API."""
        return self._request("GET", "/models")

    def filter_content(self, content: str, topic_prompt: str) -> tuple[bool, str]:
        """
        Фильтрация контента по теме (одна новость).

        Returns:
            tuple: (подходит ли контент, причина решения)
        """
        results = self.filter_content_batch([content], topic_prompt)
        return results[0]

    def filter_content_batch(
        self, items: list[str], topic_prompt: str
    ) -> list[tuple[bool, str]]:
        """
        Пакетная фильтрация нескольких новостей одним запросом к LLM.

        Args:
            items: список текстов новостей
            topic_prompt: описание темы канала

        Returns:
            list[tuple[bool, str]]: для каждой новости (подходит, причина)
        """
        if not items:
            return []

        numbered = "\n\n".join(
            f"--- НОВОСТЬ #{i+1} ---\n{text}" for i, text in enumerate(items)
        )

        prompt = f"""Ты - фильтр новостей для Telegram канала.

ТЕМА КАНАЛА:
{topic_prompt}

НОВОСТИ ДЛЯ АНАЛИЗА ({len(items)} шт.):
{numbered}

Задача: Определи для КАЖДОЙ новости, соответствует ли она теме канала.
Ответь в формате JSON-массива, по одному объекту на новость, в том же порядке:
[
  {{"id": 1, "relevant": true, "reason": "краткое объяснение"}},
  {{"id": 2, "relevant": false, "reason": "краткое объяснение"}}
]

Отвечай ТОЛЬКО JSON-массивом без дополнительного текста.
"""
        try:
            response = self._chat_completion(prompt)
            return self._parse_batch_filter_response(response, len(items))
        except RetryableAPIError as exc:
            print(f"Ошибка пакетной фильтрации (временная): {exc}")
            raise
        except Exception as exc:
            print(f"Ошибка пакетной фильтрации: {exc}")
            return [(False, "Ошибка при анализе")] * len(items)

    def _parse_batch_filter_response(
        self, response: str, expected_count: int
    ) -> list[tuple[bool, str]]:
        """Парсинг ответа пакетного фильтра."""
        try:
            response = response.strip()
            if response.startswith("```"):
                response = response.split("```")[1]
                if response.startswith("json"):
                    response = response[4:]
            response = response.strip()

            data = json.loads(response)
            if not isinstance(data, list):
                data = [data]

            results: list[tuple[bool, str]] = []
            for i in range(expected_count):
                if i < len(data) and isinstance(data[i], dict):
                    results.append(
                        (data[i].get("relevant", False), data[i].get("reason", ""))
                    )
                else:
                    results.append((False, "Нет ответа от LLM"))
            return results
        except Exception:
            return [(False, "Не удалось распарсить ответ")] * expected_count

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
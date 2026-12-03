"""Compatibility helpers for newer Telegram Bot API methods.

python-telegram-bot 21.9 predates Rich Messages and HTML Widgets. This module
uses the official HTTPS Bot API for those optional message types and falls back
to the already-supported PTB ``send_message`` method when Telegram rejects the
new method or a request fails. Widget queries are deliberately disabled here,
so the existing polling framework does not need to parse Bot API 10.4 updates.
"""

import asyncio
import json
import logging
from typing import Any

import requests

logger = logging.getLogger(__name__)
API_BASE = "https://api.telegram.org/bot"


def _post_bot_api(token: str, method: str, payload: dict[str, Any]) -> Any:
    """Synchronously call one official Bot API method without logging secrets."""
    response = requests.post(
        f"{API_BASE}{token}/{method}", json=payload, timeout=(4, 12)
    )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not body.get("ok"):
        error_code = body.get("error_code", "unknown") if isinstance(body, dict) else "invalid_response"
        raise RuntimeError(f"Telegram API rejected {method} (code {error_code})")
    return body.get("result")


def _form_value(value: Any) -> str:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _post_bot_api_multipart(
    token: str, method: str, payload: dict[str, Any], files: dict[str, Any]
) -> Any:
    """Call a Bot API method with multipart/form-data attachments."""
    data = {key: _form_value(value) for key, value in payload.items() if value is not None}
    response = requests.post(
        f"{API_BASE}{token}/{method}", data=data, files=files, timeout=(4, 30)
    )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not body.get("ok"):
        error_code = body.get("error_code", "unknown") if isinstance(body, dict) else "invalid_response"
        raise RuntimeError(f"Telegram API rejected {method} (code {error_code})")
    return body.get("result")


async def _try_bot_api(token: str, method: str, payload: dict[str, Any]) -> Any | None:
    if not token:
        logger.warning("Cannot call Telegram Bot API %s: bot token is not configured", method)
        return None
    try:
        return await asyncio.to_thread(_post_bot_api, token, method, payload)
    except Exception as exc:
        # Requests exceptions can include the request URL, which contains the
        # bot token. Log only the method and exception class, never the text.
        logger.warning("Telegram Bot API %s failed (%s); using fallback", method, type(exc).__name__)
        return None


async def _try_bot_api_multipart(
    token: str, method: str, payload: dict[str, Any], files: dict[str, Any]
) -> Any | None:
    if not token:
        logger.warning("Cannot call Telegram Bot API %s: bot token is not configured", method)
        return None
    try:
        return await asyncio.to_thread(_post_bot_api_multipart, token, method, payload, files)
    except Exception as exc:
        # Never log request details because the URL contains the bot token.
        logger.warning("Telegram Bot API %s multipart failed (%s); using fallback", method, type(exc).__name__)
        return None


async def send_rich_or_fallback(
    *,
    bot,
    token: str,
    chat_id: int,
    rich_html: str,
    fallback_text: str,
    reply_markup=None,
    private_chat: bool = False,
    widget_html: str | None = None,
) -> str:
    """Send an HTML card with embedded action buttons, then a PTB fallback.

    ``reply_markup`` may be a PTB keyboard or its already-serialized dictionary.
    Callback and URL buttons are written as Rich Message ``tg-button`` rows,
    rather than attached as a separate keyboard beneath the message.
    The returned value is one of ``"widget"``, ``"rich"`` or ``"fallback"``.
    """
    markup = reply_markup.to_dict() if hasattr(reply_markup, "to_dict") else reply_markup
    try:
        from rich_messages import inline_keyboard_to_rich_html

        button_html = inline_keyboard_to_rich_html(reply_markup)
    except Exception:
        button_html = None
    if button_html is None:
        # Never send a visually incomplete card after dropping an essential
        # action; use the classic PTB keyboard/text path instead.
        await bot.send_message(chat_id=chat_id, text=fallback_text, reply_markup=reply_markup)
        return "fallback"
    rich_html = f"{rich_html}{button_html}"

    # Interactive cards belong in Rich Messages: widgets require a separate
    # widget_query lifecycle and, in production, work only in private chats.
    # Static widgets remain available for standalone content without controls.
    if private_chat and widget_html and markup is None:
        payload = {
            "chat_id": int(chat_id),
            "html": widget_html,
            "allow_queries": False,
        }
        result = await _try_bot_api(token, "sendWidget", payload)
        if result is not None:
            return "widget"

    payload = {
        "chat_id": int(chat_id),
        "rich_message": {"html": rich_html},
    }
    result = await _try_bot_api(token, "sendRichMessage", payload)
    if result is not None:
        return "rich"

    legacy_sender = getattr(bot, "send_legacy_message", None)
    if legacy_sender:
        await legacy_sender(chat_id=chat_id, text=fallback_text, reply_markup=reply_markup)
    else:
        await bot.send_message(chat_id=chat_id, text=fallback_text, reply_markup=reply_markup)
    return "fallback"

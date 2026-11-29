"""Compatibility helpers for newer Telegram Bot API methods.

python-telegram-bot 21.9 predates Rich Messages and HTML Widgets. This module
uses the official HTTPS Bot API for those optional message types and falls back
to the already-supported PTB ``send_message`` method when Telegram rejects the
new method or a request fails. Widget queries are deliberately disabled here,
so the existing polling framework does not need to parse Bot API 10.4 updates.
"""

import asyncio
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
    """Send a widget in private chats, otherwise a rich message, then plain text.

    ``reply_markup`` may be a PTB keyboard or its already-serialized dictionary.
    The returned value is one of ``"widget"``, ``"rich"`` or ``"fallback"``.
    """
    markup = reply_markup.to_dict() if hasattr(reply_markup, "to_dict") else reply_markup

    if private_chat and widget_html:
        payload = {
            "chat_id": int(chat_id),
            "html": widget_html,
            "allow_queries": False,
        }
        if markup is not None:
            payload["reply_markup"] = markup
        result = await _try_bot_api(token, "sendWidget", payload)
        if result is not None:
            return "widget"

    payload = {
        "chat_id": int(chat_id),
        "rich_message": {"html": rich_html},
    }
    if markup is not None:
        payload["reply_markup"] = markup
    result = await _try_bot_api(token, "sendRichMessage", payload)
    if result is not None:
        return "rich"

    await bot.send_message(chat_id=chat_id, text=fallback_text, reply_markup=reply_markup)
    return "fallback"

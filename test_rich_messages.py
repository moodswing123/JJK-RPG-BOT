"""Offline regression tests for the shared Telegram Rich Message adapter."""

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from rich_messages import (
    RichMessageBot,
    inline_keyboard_to_rich_html,
    render_rich_card,
)
from telegram_api import send_rich_or_fallback
from commands.battle import build_battle_commands

ROOT = Path(__file__).parent


def extract_async_function(name, namespace):
    source = (ROOT / "bot.py").read_text()
    tree = ast.parse(source)
    node = next(
        n for n in tree.body
        if isinstance(n, ast.AsyncFunctionDef) and n.name == name
    )
    isolated = ast.Module(body=[node], type_ignores=[])
    code = compile("from __future__ import annotations\n" + ast.unparse(isolated), name, "exec")
    exec(code, namespace)
    return namespace[name]


def test_rich_html_rendering_and_sanitization():
    card = render_rich_card(
        "PROFILE\nHP: 100 | CE: 45\nATK: 12 | DEF: 9\n<script>steal()</script><img src=x onerror=1>",
    )
    assert "<h3>PROFILE</h3>" in card
    assert "<table>" in card and "<th>HP</th>" in card
    assert "<script>" not in card and "</script>" not in card
    assert "<img" not in card and "&lt;img" in card

    markdown_card = render_rich_card(
        "PLAYER CARD\n\n**Rank:** Grade 1\n\n[profile](javascript:alert(1))",
        parse_mode="Markdown",
    )
    assert "<strong>Rank:</strong>" in markdown_card
    assert "javascript:" not in markdown_card
    assert "<a>profile</a>" in markdown_card

    html_card = render_rich_card(
        "HTML CARD\n\n<b>safe</b><script>secret()</script><a href=\"https://example.com\">link</a>",
        parse_mode="HTML",
    )
    assert "<b>safe</b>" in html_card
    assert "secret()" not in html_card
    assert 'href="https://example.com"' in html_card


def test_inline_keyboard_mapping_or_safe_fallback():
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("Accept", callback_data="pvp_accept_10_20"),
        InlineKeyboardButton("Community", url="https://t.me/example"),
    ]])
    buttons = inline_keyboard_to_rich_html(markup)
    assert buttons.startswith("<tg-button-row>")
    assert 'type="callback_data"' in buttons and 'data="pvp_accept_10_20"' in buttons
    assert 'type="url"' in buttons and 'url="https://t.me/example"' in buttons
    assert render_rich_card("CHALLENGE\nAccept?", reply_markup=markup).endswith(buttons)

    unsupported = {"inline_keyboard": [[{"text": "Unsupported", "login_url": {"url": "https://example.com"}}]]}
    assert inline_keyboard_to_rich_html(unsupported) is None
    assert render_rich_card("Needs fallback", reply_markup=unsupported) is None


def test_pvp_decline_is_restricted_to_target_and_callback_routes_both_ids():
    class Query:
        def __init__(self, user_id):
            self.from_user = SimpleNamespace(id=user_id)
            self.answer = AsyncMock()
            self.edit_message_text = AsyncMock()

    handler = extract_async_function("handle_pvp_decline", {})

    async def check_decline():
        wrong = Query(99)
        await handler(SimpleNamespace(callback_query=wrong), None, 10, 20)
        wrong.answer.assert_awaited_once()
        assert wrong.answer.await_args.kwargs.get("show_alert") is True
        wrong.edit_message_text.assert_not_awaited()

        right = Query(20)
        await handler(SimpleNamespace(callback_query=right), None, 10, 20)
        right.answer.assert_awaited_once()
        right.edit_message_text.assert_awaited_once()

    asyncio.run(check_decline())

    routed = AsyncMock()
    dispatch = extract_async_function("_dispatch_button_callback", {"handle_pvp_decline": routed})

    async def check_route():
        query = SimpleNamespace(data="pvp_decline_10_20")
        await dispatch(SimpleNamespace(callback_query=query), SimpleNamespace())
        routed.assert_awaited_once_with(
            SimpleNamespace(callback_query=query), dispatch_context, 10, 20
        )

    dispatch_context = SimpleNamespace()
    asyncio.run(check_route())


def test_callback_wrapper_acknowledges_unexpected_exceptions():
    dispatch = AsyncMock(side_effect=ValueError("bad callback"))
    wrapper = extract_async_function(
        "button_callback", {"_dispatch_button_callback": dispatch, "logger": SimpleNamespace(exception=Mock())}
    )
    query = SimpleNamespace(answer=AsyncMock())

    async def run():
        await wrapper(SimpleNamespace(callback_query=query), SimpleNamespace())
        query.answer.assert_awaited_once()
        assert query.answer.await_args.kwargs.get("show_alert") is True

    asyncio.run(run())


def test_stale_character_page_answers_once_with_an_alert():
    class Query:
        data = "chars_page_9_all"
        from_user = SimpleNamespace(id=25)
        answer = AsyncMock()

    class Database:
        def get_player(self, user_id):
            return {"user_id": user_id}

        def get_all_characters(self):
            return []

        def player_owns_character(self, user_id, character_id):
            return False

    callback = extract_async_function("characters_page_callback", {"db": Database()})
    query = Query()

    async def run():
        await callback(
            SimpleNamespace(callback_query=query),
            SimpleNamespace(user_data={}),
        )
        query.answer.assert_awaited_once()
        assert query.answer.await_args.kwargs.get("show_alert") is True

    asyncio.run(run())


def test_pve_battle_start_is_blocked_by_active_pvp():
    class Database:
        def get_player(self, user_id):
            return {"user_id": user_id, "character_id": 1}

        def get_active_pvp_battle(self, user_id, chat_id):
            return {"battle_id": 321}

    class Game:
        def generate_cursed_spirit(self, player):
            raise AssertionError("PvE encounter was started during active PvP")

    battle_command, _ = build_battle_commands(Database(), Game(), lambda value: str(value))
    reply_text = AsyncMock()
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=20),
        effective_chat=SimpleNamespace(id=-100),
        effective_message=SimpleNamespace(reply_text=reply_text),
    )
    context = SimpleNamespace(args=[], user_data={})

    async def run():
        await battle_command(update, context)
        reply_text.assert_awaited_once()
        assert "PvP" in reply_text.await_args.args[0]

    asyncio.run(run())


async def test_interactive_cards_skip_widgets_and_embed_controls():
    bot = SimpleNamespace(send_message=AsyncMock())
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("Verify", callback_data="fj:verify")
    ]])
    with patch("telegram_api._try_bot_api", new=AsyncMock(return_value={"message_id": 1})) as api_call:
        result = await send_rich_or_fallback(
            bot=bot,
            token="test-token",
            chat_id=77,
            rich_html="<h2>Access</h2>",
            fallback_text="Access",
            reply_markup=markup,
            private_chat=True,
            widget_html="<html>static</html>",
        )
    assert result == "rich"
    api_call.assert_awaited_once()
    assert api_call.await_args.args[1] == "sendRichMessage"
    payload = api_call.await_args.args[2]
    assert "reply_markup" not in payload
    assert "tg-button-row" in payload["rich_message"]["html"]


async def test_rich_send_edit_and_ptb_fallback():
    bot = RichMessageBot("123456:ABC")
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("Continue", callback_data="start_battle")
    ]])
    api_result = {"message_id": 1, "date": 1730000000, "chat": {"id": 7, "type": "private"}}

    with patch("rich_messages._try_bot_api", new=AsyncMock(return_value=api_result)) as api_call, \
         patch("rich_messages.Message.de_json", return_value="rich-send"):
        result = await bot.send_message(
            chat_id=7, text="DASHBOARD\nHP: 20 | CE: 12", reply_markup=markup
        )
    assert result == "rich-send"
    assert api_call.await_args.args[1] == "sendRichMessage"
    send_payload = api_call.await_args.args[2]
    assert "reply_markup" not in send_payload
    assert "tg-button-row" in send_payload["rich_message"]["html"]

    with patch("rich_messages._try_bot_api", new=AsyncMock(return_value=api_result)) as api_call, \
         patch("rich_messages.Message.de_json", return_value="rich-edit"):
        result = await bot.edit_message_text(
            "DASHBOARD\nHP: 18 | CE: 12", chat_id=7, message_id=1, reply_markup=markup
        )
    assert result == "rich-edit"
    assert api_call.await_args.args[1] == "editMessageText"
    edit_payload = api_call.await_args.args[2]
    assert edit_payload["chat_id"] == 7 and edit_payload["message_id"] == 1
    assert "inline_message_id" not in edit_payload
    assert "tg-button-row" in edit_payload["rich_message"]["html"]

    with patch("rich_messages._try_bot_api", new=AsyncMock(return_value=None)), \
         patch.object(Bot, "send_message", new=AsyncMock(return_value="legacy")) as legacy:
        result = await bot.send_message(chat_id=7, text="Fallback card", reply_markup=markup)
    assert result == "legacy"
    legacy.assert_awaited_once()


def run():
    test_rich_html_rendering_and_sanitization()
    test_inline_keyboard_mapping_or_safe_fallback()
    test_pvp_decline_is_restricted_to_target_and_callback_routes_both_ids()
    test_callback_wrapper_acknowledges_unexpected_exceptions()
    test_stale_character_page_answers_once_with_an_alert()
    test_pve_battle_start_is_blocked_by_active_pvp()
    asyncio.run(test_interactive_cards_skip_widgets_and_embed_controls())
    asyncio.run(test_rich_send_edit_and_ptb_fallback())
    print("Rich Message rendering, callback repair, API payload, and PTB fallback tests passed")


if __name__ == "__main__":
    run()

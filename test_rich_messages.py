"""Offline regression tests for the shared Telegram Rich Message adapter."""

import ast
import asyncio
import builtins
import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from rich_messages import (
    RichMessageBot,
    inline_keyboard_to_rich_html,
    render_rich_card,
)
from telegram_api import send_rich_or_fallback
from commands.battle import build_battle_commands
from commands.wallet import build_wallet_command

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


def test_markdown_pipe_tables_render_as_safe_html_tables_in_all_paths():
    text = (
        "CHARACTER\n\n"
        "| ⚔️ ATK | 🛡️ DEF | 💨 SPD |\n"
        "| :--- | ---: | :---: |\n"
        "| 500 | 400 | 300 |\n"
        "| ❤️ Max HP | ⚡ Max CE |\n"
        "| --- | --- |\n"
        "| 650 | 500 |"
    )
    for parse_mode in (None, "Markdown"):
        card = render_rich_card(text, parse_mode=parse_mode)
        assert card.count("<table>") == 2
        assert "<th>⚔️ ATK</th>" in card and "<td>500</td>" in card
        assert "<th>❤️ Max HP</th>" in card and "<td>650</td>" in card
        assert "| :---" not in card and "| --- |" not in card

    unsafe_table = (
        "CELL\n\n| Label | Value |\n| --- | --- |\n"
        "| Name | <script>alert(1)</script> & safe |"
    )
    original_import = builtins.__import__

    def without_markdown(name, *args, **kwargs):
        if name == "markdown":
            raise ImportError("simulated optional parser absence")
        return original_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=without_markdown):
        fallback = render_rich_card(unsafe_table, parse_mode="Markdown")
    assert "<table>" in fallback and "<td>Name</td>" in fallback
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; safe" in fallback
    assert "<script>" not in fallback


def test_inline_keyboard_mapping_or_safe_fallback():
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("Accept", callback_data="pvp_accept_10_20"),
        InlineKeyboardButton("Community", url="https://t.me/example"),
    ]])
    buttons = inline_keyboard_to_rich_html(markup)
    assert buttons.startswith("<tg-button-row>")
    assert 'type="callback_data"' in buttons and 'data="pvp_accept_10_20"' in buttons
    assert 'type="url"' in buttons and 'url="https://t.me/example"' in buttons
    assert buttons in render_rich_card("CHALLENGE\nAccept?", reply_markup=markup)

    unsupported = {"inline_keyboard": [[{"text": "Unsupported", "login_url": {"url": "https://example.com"}}]]}
    assert inline_keyboard_to_rich_html(unsupported) is None
    assert render_rich_card("Needs fallback", reply_markup=unsupported) is None


def test_pvp_decline_is_restricted_to_target_and_callback_routes_both_ids():
    class Query:
        def __init__(self, user_id, photo=None):
            self.from_user = SimpleNamespace(id=user_id)
            self.answer = AsyncMock()
            self.edit_message_text = AsyncMock()
            self.edit_message_caption = AsyncMock()
            self.edit_message_reply_markup = AsyncMock()
            self.message = SimpleNamespace(photo=photo, reply_text=AsyncMock())

    edit_card = extract_async_function("_edit_or_send_card", {"logger": SimpleNamespace(info=Mock())})
    handler = extract_async_function(
        "handle_pvp_decline",
        {"_edit_or_send_card": edit_card, "_safe_telegram_caption": lambda text: text},
    )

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

        photo = Query(20, photo=[object()])
        await handler(SimpleNamespace(callback_query=photo), None, 10, 20)
        photo.edit_message_caption.assert_awaited_once()
        assert photo.edit_message_caption.await_args.kwargs.get("reply_markup") is None
        photo.edit_message_text.assert_not_awaited()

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


def test_characters_button_replaces_the_invoking_menu_card():
    from telegram import InlineKeyboardMarkup

    edit_card = AsyncMock()
    user = SimpleNamespace(id=71, username="yuji", first_name="Yuji")
    query = SimpleNamespace(answer=AsyncMock(), message=SimpleNamespace())
    update = SimpleNamespace(effective_user=user, callback_query=query)
    database = SimpleNamespace(
        get_player=Mock(return_value={"user_id": user.id}),
        get_or_create_player=Mock(),
        get_all_characters=Mock(return_value=[{"id": 1}]),
        player_owns_character=Mock(return_value=False),
    )
    handler = extract_async_function(
        "characters_command",
        {
            "db": database,
            "_build_char_page": Mock(return_value=("Roster card", InlineKeyboardMarkup([]), {"id": 1})),
            "_character_image_source": Mock(return_value="character-art"),
            "_send_personal_photo_card": edit_card,
            "_send_personal_card": AsyncMock(),
            "logger": SimpleNamespace(error=Mock()),
        },
    )
    context = SimpleNamespace(args=[], user_data={})

    async def run():
        await handler(update, context)
        edit_card.assert_awaited_once_with(
            update, context, "Roster card", "character-art",
            reply_markup=edit_card.await_args.kwargs["reply_markup"]
        )

    asyncio.run(run())


def test_characters_callback_routes_to_replacing_command():
    query = SimpleNamespace(data="choose_char", answer=AsyncMock())
    update = SimpleNamespace(callback_query=query)
    context = SimpleNamespace(args=["stale"])
    characters = AsyncMock()
    dispatch = extract_async_function(
        "_dispatch_button_callback", {"characters_command": characters}
    )

    async def run():
        await dispatch(update, context)
        query.answer.assert_awaited_once()
        characters.assert_awaited_once_with(update, context)
        assert context.args == []

    asyncio.run(run())


def test_personal_card_sends_sensitive_content_only_to_private_chat():
    user = SimpleNamespace(id=505)
    group_message = SimpleNamespace(reply_text=AsyncMock())
    update = SimpleNamespace(
        effective_chat=SimpleNamespace(type="supergroup"),
        effective_user=user,
        effective_message=group_message,
        callback_query=None,
    )
    sent = SimpleNamespace(message_id=77, chat_id=user.id)
    bot = SimpleNamespace(send_message=AsyncMock(return_value=sent))
    helper = extract_async_function(
        "_send_personal_card",
        {
            "_edit_or_send_card": AsyncMock(),
            "logger": SimpleNamespace(info=Mock()),
        },
    )

    async def run():
        await helper(update, SimpleNamespace(bot=bot), "PRIVATE BALANCE: 9999")
        bot.send_message.assert_awaited_once()
        assert bot.send_message.await_args.kwargs["chat_id"] == user.id
        assert "PRIVATE BALANCE: 9999" in bot.send_message.await_args.kwargs["text"]
        group_message.reply_text.assert_awaited_once()
        assert "9999" not in group_message.reply_text.await_args.args[0]

    asyncio.run(run())


def test_wallet_balance_is_not_replied_to_a_group():
    user = SimpleNamespace(id=606)
    group_message = SimpleNamespace(reply_text=AsyncMock())
    update = SimpleNamespace(
        effective_user=user,
        effective_chat=SimpleNamespace(type="group"),
        effective_message=group_message,
    )
    bot = SimpleNamespace(send_message=AsyncMock())
    handler = build_wallet_command(
        SimpleNamespace(get_player=Mock(return_value={
            "display_name": "Yuji", "yen": 9999, "level": 3, "rank": "Grade 2"
        })),
        None,
        lambda amount: f"{amount:,}",
    )

    async def run():
        await handler(update, SimpleNamespace(bot=bot))
        bot.send_message.assert_awaited_once()
        assert bot.send_message.await_args.kwargs["chat_id"] == user.id
        assert "9,999" in bot.send_message.await_args.kwargs["text"]
        group_message.reply_text.assert_awaited_once()
        assert "9,999" not in group_message.reply_text.await_args.args[0]

    asyncio.run(run())


def test_private_rich_cards_get_navigation_and_battle_actions_only_in_private():
    nav = render_rich_card("PROFILE\nHP: 100 | CE: 50", private_chat=True)
    assert 'data="nav:home"' in nav and 'data="nav:characters"' in nav
    assert "nav:profile" in nav and "<table>" in nav

    battle = render_rich_card("CURSED SPIRIT APPEARS!\nHP: 90", private_chat=True)
    assert 'data="battle:attack"' in battle
    assert 'data="battle:moves"' in battle and 'data="battle:flee"' in battle

    group_card = render_rich_card("CURSED SPIRIT APPEARS!\nHP: 90", private_chat=False)
    assert "battle:attack" not in group_card and "nav:home" not in group_card


def test_group_shop_purchase_does_not_edit_shared_card_or_expose_balance():
    query = SimpleNamespace(
        from_user=SimpleNamespace(id=88),
        message=SimpleNamespace(chat=SimpleNamespace(type="supergroup")),
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
    )
    bot = SimpleNamespace(send_message=AsyncMock())
    database = SimpleNamespace(
        get_player=Mock(return_value={"user_id": 88}),
        purchase_shop_item=Mock(return_value={
            "ok": True,
            "item": {"name": "Healing Elixir", "description": "Restores HP"},
            "remaining": 1234,
        }),
    )
    handler = extract_async_function(
        "handle_purchase",
        {
            "db": database,
            "image_gen": None,
            "format_yen": lambda value: f"{value:,}",
            "_edit_or_send_card": AsyncMock(),
            "logger": SimpleNamespace(info=Mock(), warning=Mock()),
        },
    )
    context = SimpleNamespace(bot=bot)

    async def run():
        await handler(SimpleNamespace(callback_query=query), context, 5)
        query.edit_message_text.assert_not_awaited()
        query.answer.assert_awaited_once()
        bot.send_message.assert_awaited_once()
        assert bot.send_message.await_args.kwargs["chat_id"] == 88
        assert "1,234" in bot.send_message.await_args.kwargs["text"]

    asyncio.run(run())


def test_personal_pagination_rejects_another_players_callback():
    dispatch = extract_async_function("_dispatch_button_callback", {})
    query = SimpleNamespace(
        data="inv_page_1_101",
        from_user=SimpleNamespace(id=202),
        answer=AsyncMock(),
    )

    async def run():
        await dispatch(SimpleNamespace(callback_query=query), SimpleNamespace())
        query.answer.assert_awaited_once()
        assert query.answer.await_args.kwargs.get("show_alert") is True

    asyncio.run(run())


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
    fallback_markup = legacy.await_args.kwargs["reply_markup"]
    callback_data = [b.callback_data for row in fallback_markup.inline_keyboard for b in row]
    assert "nav:home" in callback_data


async def test_rich_photo_send_edit_and_attached_fallback_controls():
    bot = RichMessageBot("123456:ABC")
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("Accept", callback_data="pvp_accept_1_2")
    ]])
    api_result = {"message_id": 9, "date": 1730000000, "chat": {"id": 7, "type": "private"}}

    with patch("rich_messages._try_bot_api_multipart", new=AsyncMock(return_value=api_result)) as api_call, \
         patch("rich_messages.Message.de_json", return_value="rich-photo"):
        result = await bot.send_photo(
            chat_id=7, photo=io.BytesIO(b"png-data"), caption="PVP CHALLENGE\n\nAccept?",
            reply_markup=markup, parse_mode="Markdown",
        )
    assert result == "rich-photo"
    assert api_call.await_args.args[1] == "sendRichMessage"
    send_payload = api_call.await_args.args[2]
    send_files = api_call.await_args.args[3]
    assert send_payload["rich_message"]["media"][0]["media"]["media"] == "attach://main_photo"
    assert "tg://photo?id=main_photo" in send_payload["rich_message"]["html"]
    assert "tg-button-row" in send_payload["rich_message"]["html"]
    assert "main_photo" in send_files

    with patch("rich_messages._try_bot_api_multipart", new=AsyncMock(return_value=api_result)) as api_call, \
         patch("rich_messages.Message.de_json", return_value="edited-photo"):
        result = await bot.edit_message_media(
            InputMediaPhoto(
                media=io.BytesIO(b"new-png"), caption="BATTLE\nRound 2",
                parse_mode="Markdown",
            ),
            chat_id=7, message_id=9, reply_markup=markup,
        )
    assert result == "edited-photo"
    assert api_call.await_args.args[1] == "editMessageText"
    edit_payload = api_call.await_args.args[2]
    assert edit_payload["chat_id"] == 7 and edit_payload["message_id"] == 9
    assert "tg-button-row" in edit_payload["rich_message"]["html"]
    assert "tg://photo?id=main_photo" in edit_payload["rich_message"]["html"]

    with patch("rich_messages._try_bot_api_multipart", new=AsyncMock(return_value=None)), \
         patch.object(Bot, "send_photo", new=AsyncMock(return_value="legacy-photo")) as legacy:
        result = await bot.send_photo(
            chat_id=7, photo=io.BytesIO(b"png-data"), caption="BATTLE", reply_markup=markup
        )
    assert result == "legacy-photo"
    fallback_markup = legacy.await_args.kwargs["reply_markup"]
    rows = fallback_markup.get("inline_keyboard", []) if isinstance(fallback_markup, dict) else fallback_markup.inline_keyboard
    fallback_data = [
        button.get("callback_data") if isinstance(button, dict) else button.callback_data
        for row in rows for button in row
    ]
    assert "pvp_accept_1_2" in fallback_data and "battle:attack" in fallback_data


def test_wallet_and_pve_battle_restore_image_delivery():
    wallet_image = io.BytesIO(b"wallet-image")
    wallet_message = SimpleNamespace(
        reply_photo=AsyncMock(return_value=SimpleNamespace(message_id=4)),
        reply_text=AsyncMock(),
    )
    wallet_handler = build_wallet_command(
        SimpleNamespace(get_player=Mock(return_value={
            "display_name": "Yuji", "yen": 5000, "level": 5, "rank": "Grade 2"
        })),
        SimpleNamespace(generate_wallet_image=Mock(return_value=wallet_image)),
        lambda value: f"{value:,}",
    )
    wallet_update = SimpleNamespace(
        effective_user=SimpleNamespace(id=10),
        effective_chat=SimpleNamespace(type="private"),
        effective_message=wallet_message,
    )

    battle_photo = AsyncMock(return_value=SimpleNamespace(message_id=8))
    battle_message = SimpleNamespace(reply_photo=battle_photo, reply_text=AsyncMock())
    player = {
        "user_id": 11, "character_id": 1, "hp": 100, "max_hp": 100,
        "cursed_energy": 50, "max_cursed_energy": 50, "attack": 10,
        "defense": 8, "speed": 10,
    }
    spirit = {
        "name": "Finger Bearer", "grade": "Grade 2", "hp": 80,
        "attack": 8, "defense": 6, "speed": 7, "reward": 100, "xp": 40,
    }
    battle_image = Mock(return_value=io.BytesIO(b"battle-image"))
    battle_command, _ = build_battle_commands(
        SimpleNamespace(
            get_player=Mock(return_value=player),
            get_active_pvp_battle=Mock(return_value=None),
            get_character=Mock(return_value={"attacks": []}),
        ),
        SimpleNamespace(generate_cursed_spirit=Mock(return_value=spirit)),
        lambda value: f"{value:,}",
        SimpleNamespace(generate_pvp_battle_display=battle_image),
    )
    battle_update = SimpleNamespace(
        effective_user=SimpleNamespace(id=11),
        effective_chat=SimpleNamespace(id=-100),
        effective_message=battle_message,
    )
    battle_context = SimpleNamespace(args=[], user_data={})

    async def run():
        await wallet_handler(wallet_update, SimpleNamespace(bot=SimpleNamespace()))
        wallet_message.reply_photo.assert_awaited_once()
        assert wallet_message.reply_photo.await_args.kwargs["photo"] is wallet_image

        await battle_command(battle_update, battle_context)
        battle_photo.assert_awaited_once()
        assert battle_photo.await_args.kwargs["photo"].getvalue() == b"battle-image"
        assert battle_context.user_data["pve_battle"]["hud_message"] == {
            "chat_id": -100, "message_id": 8
        }
        assert battle_message.reply_text.await_count == 0

    asyncio.run(run())


def run():
    test_rich_html_rendering_and_sanitization()
    test_markdown_pipe_tables_render_as_safe_html_tables_in_all_paths()
    test_inline_keyboard_mapping_or_safe_fallback()
    test_pvp_decline_is_restricted_to_target_and_callback_routes_both_ids()
    test_characters_button_replaces_the_invoking_menu_card()
    test_characters_callback_routes_to_replacing_command()
    test_personal_card_sends_sensitive_content_only_to_private_chat()
    test_wallet_balance_is_not_replied_to_a_group()
    test_private_rich_cards_get_navigation_and_battle_actions_only_in_private()
    test_group_shop_purchase_does_not_edit_shared_card_or_expose_balance()
    test_personal_pagination_rejects_another_players_callback()
    test_callback_wrapper_acknowledges_unexpected_exceptions()
    test_stale_character_page_answers_once_with_an_alert()
    test_pve_battle_start_is_blocked_by_active_pvp()
    asyncio.run(test_interactive_cards_skip_widgets_and_embed_controls())
    asyncio.run(test_rich_send_edit_and_ptb_fallback())
    asyncio.run(test_rich_photo_send_edit_and_attached_fallback_controls())
    test_wallet_and_pve_battle_restore_image_delivery()
    print("Rich Message rendering, navigation, media-safe callbacks, group privacy, and PTB fallback tests passed")


if __name__ == "__main__":
    run()

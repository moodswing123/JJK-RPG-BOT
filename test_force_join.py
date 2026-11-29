"""Offline tests for force-join, donation parsing, and Bot API fallback paths."""

import ast
import asyncio
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from commands.clan_donation import parse_clan_donation_args
from force_join import (
    FORCE_JOIN_SLOT_COUNT,
    is_chat_member,
    parse_force_join_input,
    public_join_url,
    validate_slot_number,
)
from telegram_api import send_rich_or_fallback

ROOT = Path(__file__).parent


# Pure validation: exactly four slots, public and private inputs, and strict URLs.
assert FORCE_JOIN_SLOT_COUNT == 4
assert [validate_slot_number(n) for n in range(1, 5)] == [1, 2, 3, 4]
for bad_slot in (0, 5, -1, "not-a-number"):
    try:
        validate_slot_number(bad_slot)
    except (ValueError, TypeError):
        pass
    else:
        raise AssertionError(f"invalid slot accepted: {bad_slot!r}")

parsed = parse_force_join_input("@jujutsu_updates | | Jujutsu Updates")
assert parsed == {
    "chat_ref": "@jujutsu_updates",
    "invite_url": "",
    "display_name": "Jujutsu Updates",
}
private = parse_force_join_input("-1001234567890 | https://t.me/+inviteCode | Private group")
assert private["chat_ref"] == "-1001234567890"
assert private["invite_url"] == "https://t.me/+inviteCode"
assert public_join_url("@jujutsu_updates") == "https://t.me/jujutsu_updates"
for bad in ("", "channel", "@", "@invalid name", "--123", "@x | http://t.me/x"):
    try:
        parse_force_join_input(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(f"invalid force-join input accepted: {bad!r}")

# Telegram membership statuses: active restricted membership counts; left/kicked do not.
assert is_chat_member("creator")
assert is_chat_member("administrator")
assert is_chat_member("member")
assert is_chat_member("restricted", True)
assert not is_chat_member("restricted", False)
assert not is_chat_member("left")
assert not is_chat_member("kicked")
assert not is_chat_member(None)

# Donation parser regression: /clan donate <amount> @member and legacy arg form.
assert parse_clan_donation_args(["donate", "125", "@sorcerer"]) == (125, "sorcerer")
assert parse_clan_donation_args(["125", "sorcerer"]) == (125, "sorcerer")
assert parse_clan_donation_args(["@sorcerer", "125"]) == (125, "sorcerer")
for bad_args in (["donate"], ["donate", "0", "@sorcerer"],
                 ["donate", "10", "20"], ["donate", "ten", "@sorcerer"]):
    try:
        parse_clan_donation_args(bad_args)
    except ValueError:
        pass
    else:
        raise AssertionError(f"invalid donation args accepted: {bad_args!r}")


# Execute isolated async handler ASTs without importing bot.py or connecting to PostgreSQL.
def extract_async_function(name, namespace):
    source = (ROOT / "bot.py").read_text()
    tree = ast.parse(source)
    node = next(
        n for n in tree.body
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name == name
    )
    isolated = ast.Module(body=[node], type_ignores=[])
    code = compile("from __future__ import annotations\n" + ast.unparse(isolated), name, "exec")
    exec(code, namespace)
    return namespace[name]


class FakeQuery:
    def __init__(self, data, user_id=77):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.answers = []

    async def answer(self, *args, **kwargs):
        self.answers.append((args, kwargs))


async def test_unauthorized_admin_callback():
    query = FakeQuery("fj:manage")
    update = SimpleNamespace(callback_query=query)
    context = SimpleNamespace(user_data={}, application=SimpleNamespace(bot_data={}))
    namespace = {"is_admin": lambda uid: False}
    handler = extract_async_function("force_join_callback", namespace)
    await handler(update, context)
    assert query.answers and query.answers[0][1].get("show_alert") is True


async def test_cancel_clears_pending_configuration():
    message = SimpleNamespace(text="/cancel", caption=None, reply_text=AsyncMock())
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=77),
        effective_message=message,
        effective_chat=SimpleNamespace(type="private"),
    )
    context = SimpleNamespace(user_data={
        "force_join_config_slot": 2,
        "force_join_pending_chat": {"chat_id": -1001},
    })
    handler = extract_async_function(
        "force_join_config_input", {"is_admin": lambda uid: True}
    )
    await handler(update, context)
    assert "force_join_config_slot" not in context.user_data
    assert "force_join_pending_chat" not in context.user_data
    message.reply_text.assert_awaited_once()


async def test_admin_confirmation_tokens_are_single_use_and_stale_safe():
    namespace = {"secrets": __import__("secrets"), "time": __import__("time")}
    issue = extract_async_function("_issue_force_join_confirmation", namespace)
    consume = extract_async_function("_consume_force_join_confirmation", namespace)
    context = SimpleNamespace(user_data={})
    old_token = issue(context, "enable_all")
    new_token = issue(context, "enable_all")
    assert not consume(context, "enable_all", old_token)
    assert consume(context, "enable_all", new_token)
    assert not consume(context, "enable_all", new_token)


class FakeBot:
    id = 999

    async def get_chat(self, chat_ref):
        return SimpleNamespace(id=-100123, username="jujutsu_updates", title="Jujutsu Updates")

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(status="administrator")


async def test_configuration_requires_bot_admin_and_saves_disabled():
    saved = []

    class FakeDatabase:
        def save_force_join_slot(self, *args, **kwargs):
            saved.append((args, kwargs))
            return True

    bot = FakeBot()
    context = SimpleNamespace(
        bot=bot,
        application=SimpleNamespace(bot_data={"force_join_cache": {"old": (1, True)}}),
    )
    namespace = {
        "parse_force_join_input": parse_force_join_input,
        "public_join_url": public_join_url,
        "db": FakeDatabase(),
    }
    handler = extract_async_function("_validate_and_save_force_join_slot", namespace)
    label, chat_id = await handler(context, 1, "@jujutsu_updates", "", "")
    assert label == "Jujutsu Updates" and chat_id == -100123
    assert saved[0][1]["enabled"] is False
    assert "force_join_cache" not in context.application.bot_data

    # A regular bot member cannot verify users and must not be persisted.
    class NonAdminBot(FakeBot):
        async def get_chat_member(self, chat_id, user_id):
            return SimpleNamespace(status="member")

    context.bot = NonAdminBot()
    before = len(saved)
    try:
        await handler(context, 2, "@jujutsu_updates", "", "")
    except ValueError as exc:
        assert "administrator" in str(exc)
    else:
        raise AssertionError("configuration succeeded without bot administrator rights")
    assert len(saved) == before


async def test_native_api_fallbacks():
    bot = SimpleNamespace(send_message=AsyncMock())
    # Private chat tries widget and rich message, then falls back to PTB.
    with patch("telegram_api._try_bot_api", new=AsyncMock(return_value=None)) as api_call:
        result = await send_rich_or_fallback(
            bot=bot,
            token="test-token",
            chat_id=77,
            rich_html="<h2>Test</h2>",
            fallback_text="Test fallback",
            private_chat=True,
            widget_html="<html><body>Test</body></html>",
        )
    assert result == "fallback"
    assert [call.args[1] for call in api_call.await_args_list] == ["sendWidget", "sendRichMessage"]
    assert api_call.await_args_list[1].args[2]["rich_message"] == {"html": "<h2>Test</h2>"}
    bot.send_message.assert_awaited_once_with(
        chat_id=77, text="Test fallback", reply_markup=None
    )

    # Successful private widget path returns without using the legacy method.
    bot.send_message.reset_mock()
    with patch("telegram_api._try_bot_api", new=AsyncMock(return_value={"message_id": 1})) as api_call:
        result = await send_rich_or_fallback(
            bot=bot,
            token="test-token",
            chat_id=77,
            rich_html="<h2>Test</h2>",
            fallback_text="Test fallback",
            private_chat=True,
            widget_html="<html><body>Test</body></html>",
        )
    assert result == "widget"
    api_call.assert_awaited_once()
    assert api_call.await_args.args[1] == "sendWidget"
    bot.send_message.assert_not_awaited()

    # Group chats must not attempt the private-only HTML widget method.
    with patch("telegram_api._try_bot_api", new=AsyncMock(return_value={"message_id": 2})) as api_call:
        result = await send_rich_or_fallback(
            bot=bot,
            token="test-token",
            chat_id=-100,
            rich_html="<h2>Group</h2>",
            fallback_text="Group fallback",
            private_chat=False,
            widget_html="<html><body>Static</body></html>",
        )
    assert result == "rich"
    api_call.assert_awaited_once()
    assert api_call.await_args.args[1] == "sendRichMessage"


async def test_additive_bulk_slot_update_count():
    class FakeCursor:
        sql = ""

        def execute(self, sql, params):
            self.sql = sql
            self.params = params
            return self

        def fetchall(self):
            return [{"slot": 1}, {"slot": 2}, {"slot": 3}, {"slot": 4}]

    cursor = FakeCursor()

    @contextmanager
    def connection():
        yield cursor

    database_module = __import__("database")
    db = database_module.Database.__new__(database_module.Database)
    db._conn = connection
    assert db.set_all_force_join_slots_enabled(True) == 4
    assert "WHERE chat_id IS NOT NULL" in cursor.sql
    assert "RETURNING slot" in cursor.sql
    assert cursor.params == (True,)
    assert db.set_all_force_join_slots_enabled(False) == 4
    assert cursor.params == (False,)


async def run_async_tests():
    await test_unauthorized_admin_callback()
    await test_cancel_clears_pending_configuration()
    await test_admin_confirmation_tokens_are_single_use_and_stale_safe()
    await test_configuration_requires_bot_admin_and_saves_disabled()
    await test_native_api_fallbacks()
    await test_additive_bulk_slot_update_count()


asyncio.run(run_async_tests())

# Static integration checks: group -1 guard sees commands and callbacks before dispatch.
bot_source = (ROOT / "bot.py").read_text()
database_source = (ROOT / "database.py").read_text()
assert "TypeHandler(Update, banned_user_guard), group=-1" in bot_source
assert "force_join_config_input," in bot_source
assert "data.startswith(('fj:', 'admin:'))" in bot_source
assert "send_rich_or_fallback(" in bot_source
assert "parse_clan_donation_args(context.args)" in bot_source
assert "slot SMALLINT PRIMARY KEY CHECK (slot BETWEEN 1 AND 4)" in database_source
assert "SELECT generate_series(1, 4)" in database_source
assert "ON CONFLICT (slot) DO NOTHING" in database_source
print("force-join, donation parser, callback security, and Bot API fallback tests passed")

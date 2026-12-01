# JJK RPG Bot Rich Message follow-up report

**Project:** JJK-RPG-BOT
**Baseline:** `4fdeac6` (`origin/main`)
**Status:** Follow-up implementation and local regression suite complete. Production Telegram, PostgreSQL, and Railway validation were not performed.

## Summary

The bot now routes normal text sends and text edits through the shared Rich Message adapter. The adapter wraps existing command output in a branded HTML card, uses HTML tables for compact metric rows where detected, places supported callback/URL actions inside the Rich Message, and falls back to ordinary PTB text and inline keyboards when Rich Message delivery is unsupported or rejected. No gameplay engine, player-data schema, database contents, PostgreSQL migration, or Railway configuration was changed in this follow-up.

The Characters menu button now invokes the roster handler with clean arguments and replaces the current private text card. Personal account screens are delivered by DM when invoked in groups. Group shop purchases retain the shared catalog and send the receipt/balance privately. PvE/PvP battle cards, wallet, start, profile, character roster and gear pages use text-first Rich Message-compatible delivery instead of image captions.

## Rich Message behavior and fallback

`RichMessageBot` attempts Telegram `sendRichMessage` for text sends and `editMessageText` for text-card edits. Supported existing inline callback and URL controls are rendered as Rich Message button rows. Private messages also receive contextual Home/Characters/Shop/Profile navigation; private battle and move cards receive Attack/Moves/Flee actions. Personal navigation and battle quick actions are not injected into group messages. In the PTB fallback, equivalent private actions are merged into the existing inline keyboard; group functionality remains usable without widgets.

The existing static-widget helper remains separate and optional. Essential interactions use callback data, not WidgetQuery updates. The text-first card migration removed the active photo-send paths from bot and command handlers. Caption-edit fallbacks remain only for safely handling legacy photo-backed messages already present in chats.

## Repairs and privacy changes

- Characters button: clears stale command arguments and routes to `/characters`; in private chats the roster replaces the menu card rather than creating an unrelated second message.
- Character paging, selection, shop purchase, PvP accept/decline, battle quick actions, and help navigation keep their existing callback handlers and gameplay operations. Photo-backed PvP decline remains safe through `editMessageCaption` with the old keyboard removed.
- Inventory, gear, and techniques pages now have owner-bound pagination callback data. Profile, wallet, stats, rank, mission progress, character roster, inventory, gear, and techniques content is sent privately when invoked in a group; group callbacks replace personal content with a neutral notice when possible.
- Group shop purchases leave the shared Buy controls intact and send the buyer-specific receipt and remaining balance to the buyer's private chat.
- Added `/techniques [page]` pagination and corrected command-help aliases/instructions, including the `/admin unban @user` syntax.
- PvE start and PvP acceptance display text-first cards and retain battle HUD message references. The existing battle engine and database-backed progression remain in use.

## Verification

All eleven direct-run regression scripts passed:

1. `test_force_join.py`
2. `test_gear_command.py`
3. `test_gear_command_runtime.py`
4. `test_gear_purchase_behavior.py`
5. `test_gemini_debugger.py`
6. `test_gemini_fallback.py`
7. `test_item_aliases_behavior.py`
8. `test_railway_startup_import.py`
9. `test_railway_startup_manifest.py`
10. `test_requested_bot_fixes.py`
11. `test_rich_messages.py`

Python compilation also passed for all 29 Python source files without writing bytecode. The Rich Message regression script covers HTML/Markdown rendering and sanitization, metric tables, inline-button mapping, Rich Message send/edit payloads, PTB fallback keyboard merging, Characters callback routing, photo-backed PvP decline, private action controls, group shop privacy, owner-bound pagination, and private delivery of player-specific cards and wallet balances. Force-join regression tests continue to cover the existing four-slot bounds, configuration validation, membership checking, authorization, Bot API fallback, and additive behavior.

## Modified files in this follow-up

- `bot.py` — text-first screens, Characters/navigation callback fixes, private group delivery for personal cards, owner-bound pagination, private purchase/selection receipts, techniques pagination, and help instructions.
- `rich_messages.py` — private contextual navigation/battle controls and resilient PTB fallback keyboard merging.
- `commands/battle.py` — text-first PvE battle card and HUD reference.
- `commands/wallet.py` — text-first wallet card and private group delivery.
- `test_rich_messages.py` — Rich Message, callback, privacy, and fallback regression coverage.
- `UPGRADE_REPORT.md` and `CHANGELOG_UPGRADE.md` — this follow-up’s status, test results, scope, and compatibility notes.

**New source files:** None in this follow-up. The four-slot force-join system and related files were already present in the baseline.

## Repaired commands and button flows

- Characters menu button and `/characters [page|owned]` roster navigation.
- `/inventory` and bag pagination; `/gear` catalog pagination; `/techniques [page]` pagination, with callback ownership checks.
- Private Home, Characters, Shop, and Profile navigation; private battle Attack, Moves, and Flee shortcuts.
- Group shop purchase receipt privacy and group character selection receipt privacy.
- `/profile`, `/wallet`, `/stats`/`/s`, `/rank`, and `/missions` privacy when invoked in a group.
- PvP decline on legacy photo-backed challenges, PvP acceptance text-card transition, and the existing PvE/PvP guards.
- Existing help-page navigation, command aliases, `/admin unban` instructions, and callback acknowledgement behavior.

## Compatibility and remaining limitations

- No live Telegram Bot API request was made. Rich Message rendering, callback delivery, bot permissions, membership checks against real channels, and client-specific display remain unverified. Unsupported/rejected Rich Message calls fall back to PTB messages and inline keyboards.
- No production PostgreSQL migration, production-data access, or Railway deployment was performed. The follow-up changes no database schema or stored player data; existing force-join setup remains additive and limited to exactly four configurable slots.
- Telegram cannot DM a user who has not started the bot or blocked it. In that case the bot posts only a neutral instruction in the group; the private card is not disclosed there.
- The test suite is offline and does not establish real-client visual fidelity. Existing long command content remains authored by its original handlers inside a common card frame rather than being rewritten into a separate bespoke layout for every game feature.
- The repository's `.env` is tracked upstream. It was not read or included in the delivery ZIP. If it contains active credentials, rotate them and consider removing it from repository history.

## Telegram references

- [Bot API Rich Messages](https://core.telegram.org/bots/api/rich-messages.md)
- [sendRichMessage](https://core.telegram.org/bots/api/methods/sendrichmessage.md)
- [RichMessageButton](https://core.telegram.org/bots/api/types/richmessagebutton.md)
- [Telegram HTML Widgets](https://core.telegram.org/bots/widgets)
- [editMessageText](https://core.telegram.org/bots/api/methods/editmessagetext.md)
- [WidgetQuery](https://core.telegram.org/bots/api/types/widgetquery.md)

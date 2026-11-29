# JJK RPG Bot upgrade report

**Author:** Manus AI

## Delivery status

The follow-up implements a bot-wide Rich Message path for text replies and callback edits, embeds supported actions in the HTML message, and repairs several callback and battle-start defects. The earlier four-slot force-join flow and `/clan donate` repair remain in the project. Existing gameplay, PostgreSQL storage, commands, aliases, permissions, and Railway configuration were preserved; no player data migration or database reset was added in this follow-up.

## Rich Message design

The application now uses a shared Rich Message renderer for PTB text sends and edits. It builds a branded card, translates Markdown to HTML, sanitizes HTML input, and promotes compact metric rows to tables. Supported callback and URL controls are placed in Rich Message button rows. Telegram's Rich Message API defines the HTML message structure and button types, while `editMessageText` is used for text-card updates [1] [2] [3] [5].

Buttons that can be represented use the existing callback-data path, so the project does not depend on WidgetQuery updates for interaction. If Telegram rejects a Rich Message, or a keyboard contains a button type the adapter cannot safely map, the bot falls back to PTB text with the original inline keyboard. The existing static HTML Widget is reserved for content with no interactive controls; Telegram documents Widgets as a separate query lifecycle and private-chat feature [4] [6].

Photo-based screens still use their existing photo captions and conventional inline keyboards. Rich Message conversion covers text sends and text edits, not photo captions. Unsupported Rich Message clients or API requests therefore use the established PTB fallback.

## Repairs

- Character paging retains the `owned` or `all` filter. Stale roster pages receive an alert, and the callback is answered once. Character selection recalculates player stats and reapplies artifact bonuses.
- Inventory page buttons edit the current inventory message where possible. Gear page buttons edit the current text card or fall back to a replacement message. Gear usage instructions now match `/gear equip <name>` and `/equip <item name or number>` behavior.
- PvP decline buttons include both participant IDs and can only be used by the challenged recipient. Malformed legacy decline payloads are rejected. PvP checks prevent a participant already in active PvP from opening a PvE or bot battle, issuing another PvP challenge, or accepting a second PvP battle.
- Help-page edit failures now produce a replacement message instead of failing silently. Callback exceptions trigger a best-effort alert so Telegram's button spinner is not left unresolved.

## Verification

Python compilation passed for the bot, battle module, Rich Message/API modules, project helpers, and test scripts. All eleven direct-run test scripts passed: `test_force_join.py`, `test_gear_command.py`, `test_gear_command_runtime.py`, `test_gear_purchase_behavior.py`, `test_gemini_debugger.py`, `test_gemini_fallback.py`, `test_item_aliases_behavior.py`, `test_railway_startup_import.py`, `test_railway_startup_manifest.py`, `test_requested_bot_fixes.py`, and `test_rich_messages.py`.

The Rich Message tests exercise plain-text and Markdown/HTML rendering, metric tables, sanitization, supported and unsupported keyboard mapping, send/edit payloads, PTB fallback, callback routing and acknowledgement, recipient-only PvP decline, stale character pagination, and the active-PvP/PvE start guard. The existing force-join tests continue to cover four-slot bounds, configuration validation, membership status handling, authorization, Bot API fallback, and additive bulk updates.

No live Telegram request was made. The PostgreSQL migration was not run against a production database, and no Railway deployment or client-rendering test was performed. The tests establish local behavior only; they do not prove Telegram-side Rich Message rendering, permissions, channel membership, PostgreSQL availability, or deployment success.

## Files changed in this follow-up

**Modified:** `bot.py` (global bot adapter plus character, inventory, gear, PvP, help, and callback repairs); `commands/battle.py` (active-PvP guard for PvE starts); `telegram_api.py` (embedded controls and safe PTB fallback); `requirements.txt` (Markdown renderer dependency); `CHANGELOG_UPGRADE.md`; `UPGRADE_REPORT.md`.

**New:** `rich_messages.py` (shared HTML renderer and PTB bot adapter); `test_rich_messages.py` (offline Rich Message and button regression tests).

The earlier upgrade's files remain part of the project: `database.py`, `force_join.py`, `commands/clan_donation.py`, `test_force_join.py`, and `MIGRATIONS.md`. The four-slot migration is additive and inserts missing slot rows 1–4 without deleting player records. See `MIGRATIONS.md` for configuration details.

## Repaired commands and button flows

- `/characters owned` pagination and character selection callbacks.
- Inventory (`/inventory`/bag) pagination callbacks.
- Gear catalog pagination and `/gear` usage guidance.
- `/battle` and `/ch bot` starts while the player has an active PvP battle.
- `/ch` challenge creation, PvP accept, and PvP decline authorization/state checks.
- Help-page navigation and general callback-error acknowledgement.
- `/clan donate <amount> @member` and `/admin` force-join management remain repaired from the earlier upgrade.

## Remaining limitations and security note

Live Telegram API validation, PostgreSQL migration testing, and Railway deployment validation remain outstanding. Rich Message support depends on Telegram accepting the new API method. Text cards fall back to regular PTB messages, while photo and caption flows retain conventional keyboards. The user's original cloned repository contains a tracked `.env` file. It was not read or included in the project ZIP. If it contains active credentials, rotate them and consider removing that tracked file from repository history; a future `.gitignore` rule alone does not remove it from prior commits.

## References

[1]: https://core.telegram.org/bots/api/rich-messages.md "Telegram Bot API Rich Messages"
[2]: https://core.telegram.org/bots/api/methods/sendrichmessage.md "Telegram Bot API sendRichMessage method"
[3]: https://core.telegram.org/bots/api/types/richmessagebutton.md "Telegram Bot API RichMessageButton type"
[4]: https://core.telegram.org/bots/widgets "Telegram HTML Widgets"
[5]: https://core.telegram.org/bots/api/methods/editmessagetext.md "Telegram Bot API editMessageText method"
[6]: https://core.telegram.org/bots/api/types/widgetquery.md "Telegram Bot API WidgetQuery type"

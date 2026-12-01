# JJK RPG Bot upgrade changelog

## Follow-up: bot-wide Rich Message cards, callback repairs, and private personal screens

- Routed text sends and text-card edits through the shared Rich Message renderer. It builds branded HTML cards from existing command content, turns compact metric rows into tables, and embeds supported inline callback/URL buttons in the card. Rich Message failure uses regular PTB text and inline keyboards.
- Added private-chat navigation actions (Home, Characters, Shop, Profile) and contextual battle controls (Attack, Moves, Flee). Equivalent controls merge into PTB fallback keyboards; no essential group flow depends on Telegram HTML Widgets.
- Repaired the Characters menu button to clear stale arguments and replace the current private menu card with the roster. Character selection, paging, PvP accept/decline, help navigation, and battle transitions continue through the existing handlers.
- Changed start, profile, roster, PvP challenge/accept, PvE battle, gear and wallet screens to text-first Rich Message-compatible output. Kept caption editing only as a compatibility path for old photo-backed messages.
- Made profile, wallet, stats, rank, missions, characters, inventory, gear, and techniques details private when invoked from group chats. Group shop purchases retain the shared catalog and send buyer-specific receipts/balances by private message; character selection receipts are also private.
- Bound inventory, gear and techniques pagination callbacks to the originating user; added `/techniques [page]`. Improved gear-card message tracking when private fallback messages replace legacy cards.
- Corrected command help aliases and `/admin unban @user` usage. No database schema, player records, game combat calculations, or Railway configuration were changed.
- Added offline regressions for Rich Message HTML and sanitization, tables, callback and PTB fallback controls, the Characters callback, legacy-photo PvP decline, private navigation/battle actions, group shop privacy, owner-bound page controls, and private personal-card/wallet delivery.

### Verification and boundaries

All eleven direct-run project tests passed, and Python compilation passed for 29 source files. No live Telegram API/client test, production PostgreSQL migration, production-data access, or Railway deployment was performed. Rich Message failure falls back to ordinary PTB text and inline keyboards. Telegram cannot DM users who have not started the bot or have blocked it; in that case the group receives only a neutral private-chat instruction.

The earlier force-join and clan-donation upgrade remains in place: exactly four configurable PostgreSQL-backed force-join slots, membership enforcement with admin/owner exemptions, fail-closed Telegram/configuration errors, and the `/clan donate` parsing fix. No player data is reset or migrated by this follow-up.

## Telegram references

- [Bot API Rich Messages](https://core.telegram.org/bots/api/rich-messages.md)
- [sendRichMessage](https://core.telegram.org/bots/api/methods/sendrichmessage.md)
- [RichMessageButton](https://core.telegram.org/bots/api/types/richmessagebutton.md)
- [Telegram HTML Widgets](https://core.telegram.org/bots/widgets)
- [editMessageText](https://core.telegram.org/bots/api/methods/editmessagetext.md)
- [WidgetQuery](https://core.telegram.org/bots/api/types/widgetquery.md)

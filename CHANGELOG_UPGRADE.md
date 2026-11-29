# JJK RPG Bot upgrade changelog

## Implemented

- Added four fixed PostgreSQL-backed force-join slots, seeded additively on startup and constrained to slot numbers 1–4. Existing player, economy, clan, and battle records are untouched.
- Added `/admin` dashboard navigation and `/admin forcejoin` management for reviewing, configuring, enabling, disabling, and clearing slots. Bulk changes and clears use expiring, single-use confirmations.
- Added channel/group validation through Telegram `getChat` and `getChatMember`. The bot must be an administrator or creator before a slot can be saved. Public channels can use their public link; private chats require an HTTPS Telegram invite link. Newly saved slots start disabled.
- Added a global update guard for force-join checks, with administrator/owner exemption, a 30-second membership cache, cache refresh on verification, fail-closed API/database errors, and a retry button.
- Added cancellation and forwarded channel-post support for the setup conversation. Configuration messages are completed in the bot's private chat.
- Fixed `/clan donate <amount> @member` parsing so the `donate` verb is not treated as a recipient. Invalid or ambiguous amounts are rejected.
- Added a Telegram Bot API compatibility helper. It attempts a static Bot API 10.4 HTML widget for the admin dashboard in private chats, uses Rich Messages where the chat supports them, and falls back to the existing PTB message method. Widget queries are disabled; existing group controls do not depend on widgets.
- Added focused offline tests covering slot bounds, channel input validation, membership statuses, authorization, bot-admin validation, callback replay protection, donation parsing, API fallback, and bulk slot update counts.

## Compatibility and deployment

- Preserved `python-telegram-bot==21.9`; this release does not expose the Bot API 10.1 Rich Message or 10.4 Widget methods. The small adapter calls Telegram's official HTTPS methods directly and does not add a package dependency.
- Left the Railway `Procfile`, `railway.json`, `start.sh`, and environment-variable model unchanged. No force-join environment variable or manual database record is required.
- `requirements.txt` is unchanged because the adapter uses the already-declared `requests` dependency.

## Known scope limits

- The project-wide command and game-system audit requested in the original project prompt is incomplete. Only the clan donation parsing defect identified during this work was repaired; the other RPG systems were preserved and their behavior was not comprehensively re-audited.
- The admin dashboard now provides force-join management and a link to existing admin commands. It does not implement the prompt's separate player search, economy, diagnostics, or administrator-management panels.
- The widget is a static status card. Bot API widget queries are intentionally disabled; interactivity continues through existing inline-keyboard callbacks.
- No live Telegram API call or production PostgreSQL migration was performed. Those require deployment-side verification.

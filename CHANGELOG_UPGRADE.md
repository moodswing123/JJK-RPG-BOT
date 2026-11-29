# JJK RPG Bot upgrade changelog

## Follow-up: bot-wide Rich Message cards and callback repairs

- Added a shared Rich Message renderer and installed it as the bot's PTB `Bot` implementation. Text sends and text edits now attempt a branded HTML card across command replies, callback updates, and group replies. Markdown and HTML are sanitized for the supported Rich Message subset; compact metric rows such as `HP: 100 | CE: 45` are presented as HTML tables.
- Converted supported inline callback, URL, Web App, and copy-text controls into Telegram Rich Message button rows within the message. Callback-data controls continue through the bot's existing callback handlers. Unsupported buttons and Rich Message API failures fall back to PTB's normal text and inline keyboard behavior; interactive controls do not rely on HTML Widgets.
- Kept static HTML Widget usage limited to private-chat content that has no interactive keyboard. Existing photo media and captions remain on their established PTB send/edit paths, with their conventional inline keyboards.
- Repaired owned-character pagination so the owned/all filter survives page changes, stale page callbacks receive a clear alert, and the callback is acknowledged only once. Character selection also recalculates derived stats and reapplies artifact bonuses after equipping or purchasing.
- Changed inventory pagination to edit its current message instead of sending an accumulating series of pages. Gear pagination now prefers editing its current text card, and the gear catalog's `/equip` guidance matches the command's accepted name-or-number syntax.
- Restricted PvP decline callbacks to the challenged opponent and rejected malformed legacy decline buttons. Added active-PvP checks that prevent PvE and bot-battle starts, new PvP challenges, or PvP acceptance when a participant is already in an active PvP battle.
- Replaced silent help-page edit failures with a replacement card and added a last-resort callback alert when a callback handler raises unexpectedly.
- Added offline tests for Rich HTML rendering and sanitization, metric tables, button conversion and unsupported-button fallback, Rich Message send/edit payloads, PTB fallback, recipient-only PvP decline, callback routing/acknowledgement, stale character pages, active-PvP battle guards, and the interactive-card/widget boundary.

## Earlier upgrade retained

- Added exactly four fixed PostgreSQL-backed force-join slots, seeded additively without replacing player or game data. The admin dashboard supports slot review, configuration, enabling, disabling, and clearing with expiring single-use confirmations.
- Added Telegram channel/group validation. A slot can only be saved when the bot is an administrator or creator. Membership checks are global for player-facing commands and callbacks, administrators and the owner are exempt, and Telegram or configuration errors fail closed.
- Fixed `/clan donate <amount> @member` parsing and retained the repository's game systems, aliases, permissions, PostgreSQL access, and Railway deployment setup.

## Compatibility and verification boundaries

The project retains `python-telegram-bot==21.9`. `Markdown>=3.7,<4` is now declared for Markdown-to-HTML conversion. Rich Messages and widgets are called through Telegram's official Bot API methods, with PTB fallback paths. Rich Message callback buttons are defined by Telegram as part of its Rich Message HTML format [1] [2] [3].

No live Telegram API call, production PostgreSQL migration, or Railway deployment was performed. Photo-based screens still use regular photo captions and conventional inline keyboards because the Rich Message sender handles text messages, not photo captions. Unsupported Rich button types also fall back to regular inline keyboards.

## References

[1]: https://core.telegram.org/bots/api/rich-messages.md "Telegram Bot API Rich Messages"
[2]: https://core.telegram.org/bots/api/methods/sendrichmessage.md "Telegram Bot API sendRichMessage method"
[3]: https://core.telegram.org/bots/api/types/richmessagebutton.md "Telegram Bot API RichMessageButton type"
[4]: https://core.telegram.org/bots/widgets "Telegram HTML Widgets"
[5]: https://core.telegram.org/bots/api/methods/editmessagetext.md "Telegram Bot API editMessageText method"
[6]: https://core.telegram.org/bots/api/types/widgetquery.md "Telegram Bot API WidgetQuery type"

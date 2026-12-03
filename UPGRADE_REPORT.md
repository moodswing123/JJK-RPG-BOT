# JJK RPG Bot Rich Message follow-up report

**Project:** JJK-RPG-BOT
**Baseline:** `4fdeac6` (`origin/main`)
**Status:** Rich Message integration, roster rebalance, and the image-regression correction are implemented and locally tested. Production Telegram, PostgreSQL, and Railway validation were not performed.

## Summary

The bot now routes normal text sends and text edits through the shared Rich Message adapter. The adapter wraps existing command output in a branded HTML card, uses HTML tables for compact metric rows where detected, places supported callback/URL actions inside the Rich Message, and falls back to ordinary PTB text and inline keyboards when Rich Message delivery is unsupported or rejected. No gameplay engine, player-data schema, database contents, PostgreSQL migration, or Railway configuration was changed in the original Rich Message follow-up.

The Characters menu button now invokes the roster handler with clean arguments and replaces the current private card. Personal account screens are delivered by DM when invoked in groups. Group shop purchases retain the shared catalog and send the receipt/balance privately. An intermediate text-first conversion unnecessarily removed prior image paths; the correction documented below restores image-backed welcome, profile, roster, gear, wallet, purchase, battle-start, PvP-challenge, and battle-HUD screens while retaining Rich Message formatting and inline controls.

## Rich Message behavior and fallback

`RichMessageBot` attempts Telegram `sendRichMessage` for text and photo sends and uses Rich Message-aware edits for text and photo updates. Supported existing inline callback and URL controls are rendered inside the Rich Message alongside media. Private messages also receive contextual Home/Characters/Shop/Profile navigation; private battle and move cards receive Attack/Moves/Flee actions. Personal navigation and battle quick actions are not injected into group messages. If Rich Message delivery is unsupported or rejected, PTB photo sends/edits retain the ordinary inline keyboard on the same message; group functionality remains usable without widgets.

The existing static-widget helper remains separate and optional. Essential interactions use callback data, not WidgetQuery updates. The initial text-first migration removed active photo-send paths from bot and command handlers; this was an unnecessary regression, not a Telegram Rich Message limitation. The media correction below adds multipart uploads and media blocks while preserving inline controls in the same message. Caption-edit fallbacks remain available for safely handling legacy photo-backed messages.

## Repairs and privacy changes

- Characters button: clears stale command arguments and routes to `/characters`; in private chats the roster replaces the menu card rather than creating an unrelated second message.
- Character paging, selection, shop purchase, PvP accept/decline, battle quick actions, and help navigation keep their existing callback handlers and gameplay operations. Photo-backed PvP decline remains safe through `editMessageCaption` with the old keyboard removed.
- Inventory, gear, and techniques pages now have owner-bound pagination callback data. Profile, wallet, stats, rank, mission progress, character roster, inventory, gear, and techniques content is sent privately when invoked in a group; group callbacks replace personal content with a neutral notice when possible.
- Group shop purchases leave the shared Buy controls intact and send the buyer-specific receipt and remaining balance to the buyer's private chat.
- Added `/techniques [page]` pagination and corrected command-help aliases/instructions, including the `/admin unban @user` syntax.
- PvE start and PvP acceptance display image-backed Rich Message cards when image generation succeeds, preserve battle HUD message references, and fall back to text/photo delivery when needed. The existing battle engine and database-backed progression remain in use.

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

## Follow-up: restore image-backed Rich Messages (December 3, 2026)

The images disappeared because the intermediate Rich Message migration replaced photo sends and media edits with text-only send/edit calls. That removal was not necessary: Telegram Rich Messages support media blocks together with HTML and embedded buttons.

The correction adds multipart Bot API uploads and photo-aware Rich Message send/edit handling. Local images are attached with `attach://` media references; supported HTTP(S) sources and Telegram file IDs are also accepted. The restored image paths include faction welcome, profile and character pages, gear catalog, wallet, purchase confirmation, PvE/PvP battle starts, accepted PvP challenges, and persistent battle HUD updates. Callback and navigation controls remain embedded in the Rich Message; if Rich Message delivery fails, PTB media delivery keeps the existing inline keyboard attached to the photo. Text fallback remains available when image generation or delivery fails.

Verification after this correction: all 12 repository `test_*.py` scripts passed independently; `python3 -m unittest discover -v` passed with 13 invariant cases and repository regression checks; all 30 Python sources compiled in memory; and `git diff --check` passed. The tests cover multipart photo payloads, sanitized photo references, embedded controls, PTB photo fallback keyboards, and wallet/PvE image delivery. No live Telegram request, production database operation, or Railway deployment was performed.

Files changed for this correction: `telegram_api.py` (multipart request support), `rich_messages.py` (photo-aware Rich Message send/edit and PTB fallback), `bot.py`, `commands/battle.py`, and `commands/wallet.py` (restored image paths), and `test_rich_messages.py` (offline regressions).


## Follow-up: roster and combat rebalance (December 3, 2026)

This update implements a provisional combat rebalance across the 25-character catalog while preserving player accounts, ownership, currency, inventory, and other saved progress. **The roster research remains partial:** only Yuji Itadori has an individual cited review. The other 24 entries were not individually researched, and no complete anime-feat ranking is claimed. See the [partial synthesis](/home/ubuntu/JJK-RPG-BOT-research/synthesis.md) and [Yuji research note](/home/ubuntu/JJK-RPG-BOT-research/characters/01-yuji.md). The Yuji note cites the [official anime character profile](https://jujutsukaisen.jp/character/shibuyajihen.php) and [official episode 1 synopsis](https://jujutsukaisen.jp/episodes/01.php); it separately labels later manga abilities. No additional research workflow was launched.

### 1. Character and move rebalance

The final idempotent character-catalog migration runs after the legacy roster seeds and Gojo/Sukuna ability migrations. It normalizes move multipliers, rewrites misleading damage descriptions, and removes legacy fixed damage ranges and instant-win overrides. Multiplier values are differentiated by character and move rather than set uniformly; the runtime additionally bounds move scale and applies character passives once through the shared combat pipeline. The passives now cover Yuji Itadori, Megumi Fushiguro, Nobara Kugisaki, Satoru Gojo, Ryomen Sukuna, Yuta Okkotsu, Kinji Hakari, Aoi Todo, Choso, Hiromi Higuruma, Maki Zenin, Toge Inumaki, Panda, Jogo, Mahito, Dagon, Hanami, Junpei Yoshino, Arata Nitta, Kento Nanami, Shoko Ieiri, Mitsuki Bakugo Parallel, Sukuna’s Vessel (Ancient), Geto (Cursed), and Escanor. Gojo, Sukuna, and the Ancient Vessel retain elite multipliers/passives, while domains and signature moves no longer bypass damage limits. Yuji’s third move is changed from the unsupported Mahoraga reference to “Focused Follow-Up.” Escanor retains his exceptional seeded base stats.

### 2. Universal stat ceilings

Player and character catalog stats are clamped to Attack 600, Defense 600, Speed 500, Max HP 2,000, and Max Cursed Energy 1,500. Current HP and CE are bounded by their corresponding maxima. Startup repair also clamps saved PvP HP/CE snapshots and generated PvE/practice opponents. Player-table check constraints provide a final database guard after the additive migration. Equipment/artifact stat additions, direct admin stat changes, character changes, healing, XP-level gains, API equipment updates, and recalculation use bounded paths. Existing inventory and owned characters are not deleted.

### 3. Level and XP progression

Combat level is constrained to 1–100. XP required to advance from level `L` is `ceil(100 + 12 × L + 1.5 × L²)`, recalculated from the current level rather than compounded. Per-level gains are Attack +3, Defense +2, Speed +1, Max HP +8, and Max CE +4, each capped absolutely. At level 100, additional XP is retained up to the database integer limit and does not increase combat level or stats. No new mastery/cosmetic conversion for post-cap XP was added.

### 4. Escanor’s Sunshine

Sunshine is battle-round based, not tied to real-world time. Escanor starts below peak, rises on rounds 2–3, reaches a two-round peak on rounds 4–5, then enters exhaustion from round 6 onward. The One: Ultimate is peak-only, capped at 55% of target maximum HP, subject to defense/guard/dodge, and limited to once per battle. It has a five-minute ultimate cooldown; exhaustion reduces his damage and speed and increases damage taken. PvP use is stored on the battle row so it survives restarts.

### 5. Tactical combat and domains

PvP, PvE, practice/bot battles, and the admin simulator use the bounded shared damage pipeline. Defense has diminishing returns and is never invulnerability. Fast/heavy/defensive move choices provide a bounded counter bonus; guard reduces normal hits to 35% and domain hits to 55%; dodge uses a finite speed-weighted 30–65% chance. Speed determines initiative for one action, not repeated turns or permanent immunity. Domain access remains milestone-gated and domains use a 45% per-hit cap with guard counterplay. Initiative and interruption handling avoid duplicate enemy turns, and an interrupted move is not charged or granted effects.

### 6. Files changed

`config.py`, `game_engine.py`, `database.py`, `bot.py`, and `web_api.py` contain the balance, cap, progression, migration, and combat changes. `test_requested_bot_fixes.py` removes obsolete instant-win expectations. `test_rebalance_invariants.py` adds the new focused invariant tests. This report and `CHANGELOG_UPGRADE.md` document the work.

### 7. Tests and results

All 12 repository `test_*.py` scripts passed when executed independently. `python3 -m unittest discover -v` passed with 13 invariant test cases, and the existing top-level regression checks also passed during discovery. `python3 -m py_compile config.py game_engine.py database.py bot.py web_api.py expansion_system.py test_requested_bot_fixes.py test_rebalance_invariants.py` passed. `git diff --check` passed. The new tests cover the roster-normalization migration using a fake database, caps and XP curve, level-100 behavior, API/direct-stat bounds, shared damage and passives, domains, Sunshine, PvE/practice opponent caps, defense/dodge, and a deterministic weaker-build win from guard timing and move counters.

### 8. Database and account safety

Schema changes are additive (`stat_bonuses` and per-player PvP Escanor-use flags); the roster/stat migrations are idempotent and do not delete accounts or owned items. The PostgreSQL migration has **not** been run against a live or test database in this session. The SQL statements and migration behavior were reviewed and the catalog transform was exercised with an isolated fake database; production compatibility still needs deployment-side validation.

### 9. Research coverage and confidence

The only character-specific evidence note is for Yuji. It distinguishes early anime evidence from manga-end abilities and explicitly cautions against treating team-assisted Sukuna pressure as solo parity. The other 24 characters—including Gojo and Sukuna—have not received individual reviews in this task. The global mechanics and numerical roster weights are therefore a provisional engineering balance pass based on the existing repository data, not a fully sourced character-by-character canon audit. Mitsuki Bakugo Parallel and Escanor also need project-specific/version provenance before canon ranking.

### 10. Release status and remaining validation

No production database migration, bot deployment, or live Telegram battle was performed. Tests are offline; they do not validate PostgreSQL execution, live PvP concurrency, or game feel with players. The completed source changes are delivered in the repository separately from any production rollout.

## Follow-up: Rich Message tables, faster practice fights, and domain unlock adjustments (December 4, 2026)

This follow-up addresses the table layout shown by the user and three balance/progression requests. It is separate from the earlier Rich Message image restoration and partial roster balance work; it does not claim that every bot screen has been redesigned.

### Rich Message tables

Markdown pipe-table blocks are now recognized before either Rich Message HTML rendering path, including when no parse mode is provided and when the optional Python-Markdown package is unavailable. Header/body cells are converted into real `<table>`, `<tr>`, `<th>`, and `<td>` elements; alignment separators are omitted. Multiple adjacent tables with differing column counts are supported. Cell content is HTML-escaped and the generated result still passes through the existing Rich HTML sanitizer. Inline callback buttons remain embedded with the Rich Message and the existing PTB fallback retains the inline keyboard.

### Combat and domain progression

Roster move multipliers receive a 15% increase from their fixed migration baselines, with a 3.0 move-multiplier ceiling. Bot-practice player attacks additionally receive a bot-mode-only 1.10 multiplier before the pre-existing competitive damage cap; opponent damage, PvP-specific logic, and damage caps are not raised by that extra bonus.

Domain requirements are centralized and eased to Level 80, 400 total wins, 75 PvP wins, 20 combo milestones, and 8 Perfect/Black Flash moments. All five remain required for ordinary players. The first domain still unlocks automatically only when the player meets the level and milestone requirements; later refinement levels retain the existing 500-win cadence. Status text, command gates, clash checks, and database win progression use the shared configuration values.

### Bot owner domain

If `OWNER_ID` is configured to a positive ID, startup equips the owner’s existing domain when the account already exists; `/start` also ensures the grant immediately after creating or refreshing the owner’s account. If no domain exists, the bot creates a default owner domain and equips it without charging yen. The operation is idempotent, fails closed when owner configuration is absent/zero or the account is missing, preserves an existing domain name and power, and does not alter wins, battle milestones, or player stats. The configured owner bypasses ordinary domain eligibility gates to make the automatically equipped domain usable; no configured owner ID is emitted in logs or user-facing text.

### Verification and deployment status

The follow-up passed all 12 repository `test_*.py` scripts, `python3 -m unittest discover -v` (16 invariant cases plus the discovered repository regression checks), in-memory compilation of all 30 Python files, and `git diff --check`. New regressions cover aligned/adjacent table rendering, optional-parser fallback, escaped table cells, roster multiplier ceilings, bounded practice damage, domain unlock/refinement boundaries, and owner-only/idempotent/free owner-domain behavior including unset configuration and preservation of an existing domain.

No live Telegram client test, production PostgreSQL operation/migration, or Railway deployment was performed. Production owner initialization and first-start behavior therefore remain deployment-side validation items.

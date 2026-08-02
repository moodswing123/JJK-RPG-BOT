# Jujutsu Kaisen Telegram Game Bot

An RPG Telegram bot set in the Jujutsu Kaisen universe. Players can choose
characters, battle cursed spirits, challenge each other to PvP, earn yen,
learn techniques, and climb the ranks. The expansion layer adds techniques,
domains, vows, RCT, Black Flash, curse evolution, gear, shikigami, raids,
story, clans, missions, crafting, trading, cosmetics-ready collections, and
endgame modes without replacing the original systems.

## Stack
- **Language:** Python 3.13+
- **Bot framework:** python-telegram-bot 21.9
- **Database:** SQLite, with additive startup migrations
- **Images:** Pillow (PIL)

## Required Secrets (Replit Secrets)
Add these in the **Secrets** tab before running:

| Key | Description |
|-----|-------------|
| `BOT_TOKEN` | Your Telegram bot token from @BotFather |
| `OWNER_ID` | Your Telegram user ID (numeric) |

## Running the bot
```bash
python bot.py
```

## Key Commands

### Player commands
- `/start` — Register and get started
- `/profile` — View your stats
- `/characters` — Browse characters (paginated, one per page)
- `/battle` — Fight a cursed spirit (PvE)
- `/ch @user` — Challenge another player to PvP
- `/ch bot` — Fight the bot AI
- `/a` — Show your equipped moves (in battle)
- `/a <move>` — Execute a move in battle
- `/flee` — Escape a PvE battle
- `/shop` `/daily` `/heal` `/energy` `/rank` `/leaderboard`
- `/technique` `/domain` `/maximum` `/rct` `/blackflash` `/vow`
- `/origin` `/restriction` `/evolve` `/school` `/reputation`
- `/gear` `/shikigami` `/raid` `/event` `/story` `/npc` `/quests`
- `/clan` `/craft` `/materials` `/enchant` `/market` `/culling`
- `/prestige` `/achievements` `/titles` `/weather` `/endgame`

### Admin commands (bot owner + admins)
- `/admin recalc all` — Recalculate all player stats
- `/admin recalc @user` — Recalculate one player's stats

### Owner-only commands (dot prefix)
- `.addyen @user <amount>` / `.removeyen @user <amount>`
- `.setrank @user <rank>` / `.removerank @user`
- `.addlevel @user <amount>` / `.removelevel @user <amount>`

## File structure
- `bot.py` — All Telegram handlers and main entry point
- `database.py` — SQLite database layer and legacy schema
- `game_engine.py` — Combat calculations
- `image_generator.py` — Pillow-based character/battle images
- `config.py` — Config and env vars
- `utils.py` — Helper utilities
- `expansion_system.py` — Additive JJK systems, migrations, seeds, and services

## User preferences
- Bot token and owner ID must be set as Replit Secrets, not in .env

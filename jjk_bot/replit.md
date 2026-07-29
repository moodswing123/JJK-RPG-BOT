# Jujutsu Kaisen Telegram Game Bot

An RPG Telegram bot set in the Jujutsu Kaisen universe. Players can choose characters, battle cursed spirits, challenge each other to PvP, earn yen, learn techniques, and climb the ranks.

## Stack
- **Language:** Python 3.12
- **Bot framework:** python-telegram-bot 20.7
- **Database:** MongoDB (via pymongo)
- **Images:** Pillow (PIL)

## Required Secrets (Replit Secrets)
Add these in the **Secrets** tab before running:

| Key | Description |
|-----|-------------|
| `BOT_TOKEN` | Your Telegram bot token from @BotFather |
| `OWNER_ID` | Your Telegram user ID (numeric) |
| `MONGODB_URI` | MongoDB connection string (e.g. `mongodb+srv://...`) |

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

### Admin commands (bot owner + admins)
- `/admin recalc all` — Recalculate all player stats
- `/admin recalc @user` — Recalculate one player's stats

### Owner-only commands (dot prefix)
- `.addyen @user <amount>` / `.removeyen @user <amount>`
- `.setrank @user <rank>` / `.removerank @user`
- `.addlevel @user <amount>` / `.removelevel @user <amount>`

## File structure
- `bot.py` — All Telegram handlers and main entry point
- `database.py` — MongoDB database layer
- `game_engine.py` — Combat calculations
- `image_generator.py` — Pillow-based character/battle images
- `config.py` — Config and env vars
- `utils.py` — Helper utilities

## User preferences
- Bot token and owner ID must be set as Replit Secrets, not in .env

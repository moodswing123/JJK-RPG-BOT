"""
Configuration file for JJK Bot
"""

import os
from dotenv import load_dotenv

load_dotenv()

# Bot Configuration
# The Flask API does not need the Telegram token, but bot.py still requires it
# when the Telegram worker starts. Keep the token optional at import time so
# Vercel can load the API function without receiving a bot-only secret.
BOT_TOKEN = os.getenv('BOT_TOKEN')

OWNER_ID = int(os.getenv('OWNER_ID', '0'))

# Admin IDs — owner is always an admin; add more comma-separated IDs if needed
_extra_admins = os.getenv('ADMIN_IDS', '')
ADMIN_IDS = {OWNER_ID} | {int(x) for x in _extra_admins.split(',') if x.strip().isdigit()}

# PostgreSQL (Neon) connection string
POSTGRES_URL = os.getenv('POSTGRES_URL') or os.getenv('DATABASE_URL')
if not POSTGRES_URL:
    raise RuntimeError("POSTGRES_URL environment variable is not set. Add it as a Secret.")

# Game Settings
DAILY_REWARD_YEN = 100000
DAILY_REWARD_XP = 100
HEAL_COST = 500

# Ranks
RANKS = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']

# Cursed Spirit Grades
SPIRIT_GRADES = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']

# Max level
MAX_LEVEL = 100

# Starting stats for new players
STARTING_STATS = {
    'hp': 100,
    'max_hp': 100,
    'cursed_energy': 50,
    'max_cursed_energy': 50,
    'attack': 10,
    'defense': 5,
    'speed': 10,
    'yen': 5000,
    'level': 1,
    'xp': 0,
    'rank': 'Grade 4'
}

# Per-level stat gains (used by recalc)
LEVEL_GAIN_ATK = 5
LEVEL_GAIN_DEF = 3
LEVEL_GAIN_SPD = 2
LEVEL_GAIN_HP = 10
LEVEL_GAIN_CE = 5

# Combat balance constants. Keep these in one place so PvE, PvP, and practice
# opponents use the same tunable rules.
BOT_ATTACK_MULTIPLIER = 0.80
BOT_DEFENSE_MULTIPLIER = 0.80
BOT_SPEED_MULTIPLIER = 0.85
BOT_CE_MULTIPLIER = 0.80
BOT_DAMAGE_MULTIPLIER = 0.80
DAMAGE_VARIANCE_MIN = 0.90
DAMAGE_VARIANCE_MAX = 1.10
CRIT_CHANCE = 0.05
CRIT_MULTIPLIER = 1.60
# Top-tier character passives and persistent ultimate-domain cooldown.
SUKUNA_DAMAGE_MULTIPLIER = 1.10
SUKUNA_DEFENSE_PENETRATION = 0.12
GOJO_DAMAGE_REDUCTION = 0.12
GOJO_DODGE_CHANCE = 0.08
JOJO_CRIT_BONUS = 0.03
ULTIMATE_DOMAIN_COOLDOWN_SECONDS = 300
ULTIMATE_DOMAIN_DAMAGE = 999999999
# Explicit user-requested ultimate-domain display/effect value. This is only
# used by the validated Sukuna/Gojo PvE and practice-bot domain moves.

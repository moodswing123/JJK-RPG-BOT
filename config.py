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

# Combat balance. Keep these values in one place so PvE, bot battles, and PvP
# use the same model instead of drifting apart as individual handlers evolve.
BOT_ATTACK_MULTIPLIER = 0.80
BOT_DEFENSE_MULTIPLIER = 0.80
BOT_SPEED_MULTIPLIER = 0.85
BOT_CE_MULTIPLIER = 0.80
BOT_HP_MULTIPLIER = 0.92
BOT_DAMAGE_MULTIPLIER = 0.80

DAMAGE_VARIANCE_MIN = 0.90
DAMAGE_VARIANCE_MAX = 1.10
DEFENSE_FACTOR = 0.65
CRIT_CHANCE = 0.05
CRIT_MULTIPLIER = 1.60

# These are persisted by name in the existing techniques JSON column. Keeping
# the unlock rules in configuration avoids a schema migration while still
# making every hidden technique's condition explicit and testable.
HIDDEN_TECHNIQUE_RULES = {
    'World Cutting Slash': {
        'character_names': ('Ryomen Sukuna', "Sukuna's Vessel (Ancient)"),
        'level': 30,
        'ce_cost': 70,
        'damage_multiplier': 4.2,
        'description': 'A spatial cut that severs the battlefield itself.',
        'domain': False,
    },
    'Divine Flame: Kamino': {
        'character_names': ('Ryomen Sukuna', "Sukuna's Vessel (Ancient)"),
        'level': 50,
        'ce_cost': 85,
        'damage_multiplier': 4.6,
        'description': 'Sukuna’s maximum flame technique.',
        'domain': False,
    },
    'Malevolent Shrine: Open Domain': {
        'character_names': ('Ryomen Sukuna', "Sukuna's Vessel (Ancient)"),
        'level': 60,
        'ce_cost': 110,
        'damage_multiplier': 1.0,
        'description': 'Ultimate domain. With valid activation, instantly defeats a PvE target.',
        'domain': True,
        'instant_defeat': True,
        'cooldown_turns': 8,
    },
    'Star Platinum: Time Stop': {
        'character_names': ('JoJo',),
        'level': 30,
        'ce_cost': 75,
        'damage_multiplier': 4.0,
        'description': 'JoJo freezes a moment and lands an unavoidable precision strike.',
        'domain': False,
    },
    'ORA ORA: Maximum Barrage': {
        'character_names': ('JoJo',),
        'level': 50,
        'ce_cost': 90,
        'damage_multiplier': 4.5,
        'description': 'A focused barrage that rewards JoJo’s speed.',
        'domain': False,
    },
    'Domain Expansion: Stardust Overdrive': {
        'character_names': ('JoJo',),
        'level': 60,
        'ce_cost': 110,
        'damage_multiplier': 1.0,
        'description': 'Ultimate domain. With valid activation, instantly defeats a PvE target.',
        'domain': True,
        'instant_defeat': True,
        'cooldown_turns': 8,
    },
}

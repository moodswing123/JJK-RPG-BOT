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
BOT_WIN_RATE = float(os.getenv('BOT_WIN_RATE', '0.12'))
BOT_STRONG_MULTIPLIER = float(os.getenv('BOT_STRONG_MULTIPLIER', '1.50'))
DAMAGE_VARIANCE_MIN = 0.90
DAMAGE_VARIANCE_MAX = 1.10
CRIT_CHANCE = 0.05
CRIT_MULTIPLIER = 1.60
# Top-tier character passives and persistent ultimate-domain cooldown.
SUKUNA_DAMAGE_MULTIPLIER = 1.75
SUKUNA_DEFENSE_PENETRATION = 0.35
GOJO_DAMAGE_REDUCTION = 0.35
GOJO_DODGE_CHANCE = 0.20
JOJO_CRIT_BONUS = 0.10
ULTIMATE_DOMAIN_COOLDOWN_SECONDS = 300
ULTIMATE_DOMAIN_DAMAGE = 99999999
DOMAIN_MIN_LEVEL = 90
GOJO_MOVE_MULTIPLIER = 1.35
SUKUNA_MOVE_MULTIPLIER = 1.35
# Explicit user-requested ultimate-domain display/effect value. This is only
# used by validated Sukuna/Gojo PvE, practice-bot, and PvP domain moves.

# Optional replacement art for every character. Empty values intentionally
# fall back to the existing generated images.
CHARACTER_IMAGE_URLS = {
    1: os.getenv('CHARACTER_IMAGE_URL_YUJI_ITADORI', '').strip(),
    2: os.getenv('CHARACTER_IMAGE_URL_MEGUMI_FUSHIGURO', '').strip(),
    3: os.getenv('CHARACTER_IMAGE_URL_NOBARA_KUGISAKI', '').strip(),
    4: os.getenv('CHARACTER_IMAGE_URL_SATORU_GOJO', '').strip(),
    5: os.getenv('CHARACTER_IMAGE_URL_RYOMEN_SUKUNA', '').strip(),
    6: os.getenv('CHARACTER_IMAGE_URL_YUTA_OKKOTSU', '').strip(),
    7: os.getenv('CHARACTER_IMAGE_URL_KINJI_HAKARI', '').strip(),
    8: os.getenv('CHARACTER_IMAGE_URL_AOI_TODO', '').strip(),
    9: os.getenv('CHARACTER_IMAGE_URL_CHOSO', '').strip(),
    10: os.getenv('CHARACTER_IMAGE_URL_HIROMI_HIGURUMA', '').strip(),
    11: os.getenv('CHARACTER_IMAGE_URL_MAKI_ZENIN', '').strip(),
    12: os.getenv('CHARACTER_IMAGE_URL_TOGE_INUMAKI', '').strip(),
    13: os.getenv('CHARACTER_IMAGE_URL_PANDA', '').strip(),
    14: os.getenv('CHARACTER_IMAGE_URL_JOGO', '').strip(),
    15: os.getenv('CHARACTER_IMAGE_URL_MAHITO', '').strip(),
    16: os.getenv('CHARACTER_IMAGE_URL_DAGON', '').strip(),
    17: os.getenv('CHARACTER_IMAGE_URL_HANAMI', '').strip(),
    18: os.getenv('CHARACTER_IMAGE_URL_JUNPEI_YOSHINO', '').strip(),
    19: os.getenv('CHARACTER_IMAGE_URL_ARATA_NITTA', '').strip(),
    20: os.getenv('CHARACTER_IMAGE_URL_KENTO_NANAMI', '').strip(),
    21: os.getenv('CHARACTER_IMAGE_URL_SHOKO_IEIRI', '').strip(),
    22: os.getenv('CHARACTER_IMAGE_URL_MITSUKI_BAKUGO_PARALLEL', '').strip(),
    23: os.getenv('CHARACTER_IMAGE_URL_SUKUNA_S_VESSEL_ANCIENT', '').strip(),
    24: os.getenv('CHARACTER_IMAGE_URL_GETO_CURSED', '').strip(),
    25: os.getenv('CHARACTER_IMAGE_URL_ESCANOR', '').strip(),
}

# Optional Telegram-compatible GIF URLs for signature Gojo/Sukuna moves.
# Empty values fall back to the generated battle animation.
BATTLE_GIF_URLS = {
    'gojo_hollow_purple': os.getenv('BATTLE_GIF_URL_GOJO_HOLLOW_PURPLE', '').strip(),
    'gojo_domain': os.getenv('BATTLE_GIF_URL_GOJO_DOMAIN', '').strip(),
    'gojo_limitless_blue': os.getenv('BATTLE_GIF_URL_GOJO_LIMITLESS_BLUE', '').strip(),
    'sukuna_dismantle': os.getenv('BATTLE_GIF_URL_SUKUNA_DISMANTLE', '').strip(),
    'sukuna_cleave': os.getenv('BATTLE_GIF_URL_SUKUNA_CLEAVE', '').strip(),
    'sukuna_domain': os.getenv('BATTLE_GIF_URL_SUKUNA_DOMAIN', '').strip(),
    'sukuna_fire_arrow': os.getenv('BATTLE_GIF_URL_SUKUNA_FIRE_ARROW', '').strip(),
    'sukuna_world_cutting_slash': os.getenv('BATTLE_GIF_URL_SUKUNA_WORLD_CUTTING_SLASH', '').strip(),
}

# Optional public image URLs for the one-item-per-page gear catalog.
GEAR_IMAGE_URLS = {
    'sacred_axe_rita': os.getenv('GEAR_IMAGE_URL_SACRED_AXE_RITA', '').strip(),
    'playful_cloud': os.getenv('GEAR_IMAGE_URL_PLAYFUL_CLOUD', '').strip(),
    'split_soul_katana': os.getenv('GEAR_IMAGE_URL_SPLIT_SOUL_KATANA', '').strip(),
    'inverted_spear_of_heaven': os.getenv('GEAR_IMAGE_URL_INVERTED_SPEAR_OF_HEAVEN', '').strip(),
    'dragon_bone': os.getenv('GEAR_IMAGE_URL_DRAGON_BONE', '').strip(),
    'chain_of_a_thousand_miles': os.getenv('GEAR_IMAGE_URL_CHAIN_OF_A_THOUSAND_MILES', '').strip(),
    'black_rope': os.getenv('GEAR_IMAGE_URL_BLACK_ROPE', '').strip(),
    'tokyo_jujutsu_robes': os.getenv('GEAR_IMAGE_URL_TOKYO_JUJUTSU_ROBES', '').strip(),
    'simple_domain_vestments': os.getenv('GEAR_IMAGE_URL_SIMPLE_DOMAIN_VESTMENTS', '').strip(),
    'disaster_curse_mantle': os.getenv('GEAR_IMAGE_URL_DISASTER_CURSE_MANTLE', '').strip(),
    'heavenly_body_wraps': os.getenv('GEAR_IMAGE_URL_HEAVENLY_BODY_WRAPS', '').strip(),
}

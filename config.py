"""
Configuration file for JJK Bot
"""

import os
import math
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

# Combat progression and hard caps. These caps apply after every permanent
# bonus, including equipment and legacy-data repair.
MAX_LEVEL = 100
STAT_CAPS = {
    'attack': 600,
    'defense': 600,
    'speed': 500,
    'max_hp': 2000,
    'max_cursed_energy': 1500,
}
XP_CURVE_BASE = 100
XP_CURVE_LINEAR = 12
XP_CURVE_QUADRATIC = 1.5


def xp_required_for_level(level: int) -> int:
    """XP needed to advance from this level; bounded to the combat level cap."""
    level = max(1, min(MAX_LEVEL, int(level or 1)))
    return int(math.ceil(XP_CURVE_BASE + XP_CURVE_LINEAR * level +
                         XP_CURVE_QUADRATIC * level * level))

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
LEVEL_GAIN_ATK = 3
LEVEL_GAIN_DEF = 2
LEVEL_GAIN_SPD = 1
LEVEL_GAIN_HP = 8
LEVEL_GAIN_CE = 4

# Combat balance constants. Keep these in one place so PvE, PvP, and practice
# opponents use the same tunable rules.
BOT_ATTACK_MULTIPLIER = 0.80
BOT_DEFENSE_MULTIPLIER = 0.80
BOT_SPEED_MULTIPLIER = 0.85
BOT_CE_MULTIPLIER = 0.80
BOT_DAMAGE_MULTIPLIER = 0.80
BOT_WIN_RATE = float(os.getenv('BOT_WIN_RATE', '0.12'))
BOT_STRONG_MULTIPLIER = float(os.getenv('BOT_STRONG_MULTIPLIER', '1.50'))
# A modest roster move bump plus this bot-only outgoing bonus reduces long
# practice fights without raising player-to-player damage.
ROSTER_MOVE_DAMAGE_BOOST = 1.15
BOT_FIGHT_PLAYER_DAMAGE_MULTIPLIER = 1.10
# Battle yen payouts are intentionally reduced by 40%; XP is unchanged.
BATTLE_YEN_MULTIPLIER = float(os.getenv('BATTLE_YEN_MULTIPLIER', '0.60'))
DAMAGE_VARIANCE_MIN = 0.90
DAMAGE_VARIANCE_MAX = 1.10
CRIT_CHANCE = 0.05
CRIT_MULTIPLIER = 1.60
# Bounded character passives. Move strength is defined by roster move data and
# each passive is applied once in GameEngine.calculate_damage.
SUKUNA_DAMAGE_MULTIPLIER = 1.18
SUKUNA_DEFENSE_PENETRATION = 0.12
GOJO_DAMAGE_REDUCTION = 0.22
GOJO_DODGE_CHANCE = 0.10
JOJO_CRIT_BONUS = 0.05
ULTIMATE_DOMAIN_COOLDOWN_SECONDS = 300
ULTIMATE_DOMAIN_DAMAGE = 0  # legacy compatibility only; no instant-win path
GOJO_MOVE_MULTIPLIER = 1.0
SUKUNA_MOVE_MULTIPLIER = 1.0
DEFAULT_DAMAGE_CAP_RATIO = 0.35
DOMAIN_DAMAGE_CAP_RATIO = 0.45
ESCANOR_PEAK_DAMAGE_CAP_RATIO = 0.55
# Domain requirements are eased from the initial launch thresholds. Refinement
# progress after the first unlock remains on its existing 500-win cycle.
DOMAIN_MIN_LEVEL = 80
DOMAIN_UNLOCK_WINS = 400
DOMAIN_REFINEMENT_WINS = 500
DOMAIN_MIN_PVP_WINS = 75
DOMAIN_MIN_COMBO_MILESTONES = 20
DOMAIN_MIN_PERFECT_MOMENTS = 8
SUNSHINE_CYCLE_ROUNDS = 9
SUNSHINE_PEAK_START_ROUND = 4
SUNSHINE_PEAK_DURATION_ROUNDS = 2
# One peak finisher per battle; the persistent domain cooldown discourages chaining.
SUNSHINE_PEAK_MULTIPLIER = 1.55
SUNSHINE_RISING_MULTIPLIER = 1.12
SUNSHINE_EXHAUSTION_MULTIPLIER = 0.70
SUNSHINE_EXHAUSTION_DAMAGE_TAKEN = 1.20
TACTICAL_GUARD_DAMAGE_RATIO = 0.35
TACTICAL_DODGE_BASE_CHANCE = 0.30
TACTICAL_DODGE_MAX_CHANCE = 0.65
TACTICAL_DOMAIN_GUARD_RATIO = 0.55


def sunshine_state(round_number: int) -> tuple[str, float]:
    """Return Escanor's battle-local dawn, rise, short peak, or exhaustion."""
    try:
        phase_round = max(1, int(round_number or 1))
    except (TypeError, ValueError, OverflowError):
        phase_round = 1
    if SUNSHINE_PEAK_START_ROUND <= phase_round < SUNSHINE_PEAK_START_ROUND + SUNSHINE_PEAK_DURATION_ROUNDS:
        return 'peak', SUNSHINE_PEAK_MULTIPLIER
    if phase_round in (2, 3):
        return 'rising', SUNSHINE_RISING_MULTIPLIER
    if phase_round >= SUNSHINE_PEAK_START_ROUND + SUNSHINE_PEAK_DURATION_ROUNDS:
        return 'exhausted', SUNSHINE_EXHAUSTION_MULTIPLIER
    return 'dawn', .86
# Explicit user-requested ultimate-domain display/effect value. This is used
# by validated Gojo, Sukuna, and Escanor domain-equivalent moves.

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

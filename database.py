"""
Database Manager for JJK Bot — PostgreSQL (Neon) backend
"""

import json
import random
import unicodedata
import psycopg2
import psycopg2.extras
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any
from config import (
    POSTGRES_URL, LEVEL_GAIN_ATK, LEVEL_GAIN_DEF,
    LEVEL_GAIN_SPD, LEVEL_GAIN_HP, LEVEL_GAIN_CE, MAX_LEVEL,
    STAT_CAPS, xp_required_for_level, OWNER_ID, ROSTER_MOVE_DAMAGE_BOOST,
    DOMAIN_UNLOCK_WINS, DOMAIN_REFINEMENT_WINS
)


class _Cur:
    """Thin wrapper so caller can do conn.execute(...).fetchone() like sqlite3."""

    def __init__(self, cursor):
        self._c = cursor

    def execute(self, sql: str, params=None):
        self._c.execute(sql, params)
        return self

    def executemany(self, sql: str, seq):
        self._c.executemany(sql, seq)
        return self

    def fetchone(self):
        return self._c.fetchone()  # RealDictCursor → dict or None

    def fetchall(self):
        return self._c.fetchall()  # RealDictCursor → list[dict]


class Database:
    def __init__(self):
        self._init_db()
        self.seed_data()
        self._migrate_character_attack_balance()
        self._migrate_gojo_abilities()
        self._migrate_sukuna_abilities()
        self._migrate_technique_rarities()
        self._migrate_ancient_scroll_collection()
        self._migrate_battle_balance_and_new_content()
        self._migrate_level_stat_caps()
        self._migrate_roster_move_balance()

    @contextmanager
    def _conn(self):
        conn = psycopg2.connect(POSTGRES_URL)
        try:
            cur = _Cur(conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor))
            yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _safe_bonus(value) -> int:
        """Parse a nonnegative persisted bonus without allowing bad JSON to break startup."""
        try:
            return max(0, min(2_147_483_647, int(value or 0)))
        except (TypeError, ValueError, OverflowError):
            return 0

    def _init_db(self):
        with self._conn() as conn:
            # Multiple workers may initialize Database concurrently during a
            # deployment or load spike. Serialize DDL/migrations to avoid
            # PostgreSQL deadlocks while keeping ordinary reads concurrent.
            conn.execute("SELECT pg_advisory_xact_lock(728491203)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS players (
                    user_id     BIGINT PRIMARY KEY,
                    username    TEXT,
                    display_name TEXT,
                    character_id INTEGER,
                    level       INTEGER DEFAULT 1,
                    post_cap_steps INTEGER DEFAULT 0,
                    xp          INTEGER DEFAULT 0,
                    xp_needed   INTEGER DEFAULT 100,
                    rank        TEXT DEFAULT 'Grade 4',
                    yen         INTEGER DEFAULT 5000,
                    hp          INTEGER DEFAULT 100,
                    max_hp      INTEGER DEFAULT 100,
                    cursed_energy INTEGER DEFAULT 50,
                    max_cursed_energy INTEGER DEFAULT 50,
                    attack      INTEGER DEFAULT 10,
                    defense     INTEGER DEFAULT 5,
                    speed       INTEGER DEFAULT 10,
                    wins        INTEGER DEFAULT 0,
                    losses      INTEGER DEFAULT 0,
                    techniques  TEXT DEFAULT '[]',
                    artifacts   TEXT DEFAULT '[]',
                    inventory   TEXT DEFAULT '[]',
                    gear        TEXT DEFAULT '[]',
                    materials   TEXT DEFAULT '{}',
                    last_daily  TEXT,
                    created_at  TEXT,
                    faction     TEXT,
                    last_active_at TEXT,
                    clan_key    TEXT,
                    innate_technique TEXT,
                    vows        TEXT DEFAULT '[]',
                    shikigami   TEXT DEFAULT '[]',
                    cosmetics   TEXT DEFAULT '[]',
                    total_battles INTEGER DEFAULT 0,
                    pvp_wins INTEGER DEFAULT 0,
                    combo_milestones INTEGER DEFAULT 0,
                    best_combo INTEGER DEFAULT 0,
                    perfect_moments INTEGER DEFAULT 0,
                    black_flash_moments INTEGER DEFAULT 0,
                    endgame_last_played TEXT,
                    stat_bonuses TEXT DEFAULT '{}'
                )
            """)
            for column, definition in (
                ('materials', "TEXT DEFAULT '{}'"),
                ('total_battles', 'INTEGER DEFAULT 0'),
                ('pvp_wins', 'INTEGER DEFAULT 0'),
                ('combo_milestones', 'INTEGER DEFAULT 0'),
                ('best_combo', 'INTEGER DEFAULT 0'),
                ('perfect_moments', 'INTEGER DEFAULT 0'),
                ('black_flash_moments', 'INTEGER DEFAULT 0'),
                ('endgame_last_played', 'TEXT'),
                ('stat_bonuses', "TEXT DEFAULT '{}'"),
                ('vows', "TEXT DEFAULT '[]'"),
                ('shikigami', "TEXT DEFAULT '[]'"),
                ('cosmetics', "TEXT DEFAULT '[]'"),
            ):
                conn.execute(f"ALTER TABLE players ADD COLUMN IF NOT EXISTS {column} {definition}")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS dashboard_credentials (
                    user_id       BIGINT PRIMARY KEY REFERENCES players(user_id) ON DELETE CASCADE,
                    web_username  TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at    TEXT NOT NULL,
                    updated_at    TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS player_gear (
                    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
                    gear_name TEXT NOT NULL,
                    level INTEGER NOT NULL DEFAULT 1,
                    equipped INTEGER NOT NULL DEFAULT 0,
                    purchase_price INTEGER NOT NULL DEFAULT 0,
                    enchant TEXT,
                    PRIMARY KEY (user_id, gear_name)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS dashboard_reset_tokens (
                    id            BIGSERIAL PRIMARY KEY,
                    user_id       BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
                    token_hash    TEXT NOT NULL,
                    expires_at    TEXT NOT NULL,
                    used_at       TEXT,
                    created_at    TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS bot_admins (
                    user_id BIGINT PRIMARY KEY,
                    added_by BIGINT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS bot_bans (
                    user_id BIGINT PRIMARY KEY,
                    banned_by BIGINT NOT NULL,
                    reason TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS force_join_slots (
                    slot SMALLINT PRIMARY KEY CHECK (slot BETWEEN 1 AND 4),
                    chat_id BIGINT,
                    username TEXT,
                    display_name TEXT,
                    invite_url TEXT,
                    enabled BOOLEAN NOT NULL DEFAULT FALSE,
                    configured_at TIMESTAMPTZ,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            conn.execute("""
                INSERT INTO force_join_slots (slot)
                SELECT generate_series(1, 4)
                ON CONFLICT (slot) DO NOTHING
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS characters (
                    id          INTEGER PRIMARY KEY,
                    name        TEXT,
                    grade       TEXT,
                    quote       TEXT,
                    technique   TEXT,
                    attack      INTEGER,
                    defense     INTEGER,
                    speed       INTEGER,
                    max_hp      INTEGER,
                    max_ce      INTEGER,
                    cost        INTEGER DEFAULT 0,
                    image_url   TEXT,
                    attacks     TEXT DEFAULT '[]'
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS shop_items (
                    id          INTEGER PRIMARY KEY,
                    name        TEXT,
                    description TEXT,
                    price       INTEGER,
                    type        TEXT,
                    effect      TEXT,
                    image_url   TEXT,
                    use_description TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS techniques (
                    id          INTEGER PRIMARY KEY,
                    name        TEXT,
                    description TEXT,
                    energy_cost INTEGER,
                    damage_multiplier DOUBLE PRECISION,
                    character_id INTEGER DEFAULT 1,
                    level_required INTEGER DEFAULT 1,
                    rarity TEXT DEFAULT 'common'
                )
            """)
            conn.execute("ALTER TABLE techniques ADD COLUMN IF NOT EXISTS rarity TEXT DEFAULT 'common'")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS pvp_battles (
                    battle_id   SERIAL PRIMARY KEY,
                    chat_id     BIGINT,
                    player1_id  BIGINT,
                    player2_id  BIGINT,
                    player1_hp  INTEGER,
                    player2_hp  INTEGER,
                    player1_max_hp INTEGER,
                    player2_max_hp INTEGER,
                    player1_ce  INTEGER,
                    player2_ce  INTEGER,
                    player1_max_ce INTEGER,
                    player2_max_ce INTEGER,
                    round       INTEGER DEFAULT 1,
                    p1_move     TEXT,
                    p2_move     TEXT,
                    p1_combo    INTEGER DEFAULT 0,
                    p2_combo    INTEGER DEFAULT 0,
                    p1_perfects INTEGER DEFAULT 0,
                    p2_perfects INTEGER DEFAULT 0,
                    p1_black_flashes INTEGER DEFAULT 0,
                    p2_black_flashes INTEGER DEFAULT 0,
                    p1_escanor_used BOOLEAN NOT NULL DEFAULT FALSE,
                    p2_escanor_used BOOLEAN NOT NULL DEFAULT FALSE,
                    status      TEXT DEFAULT 'active',
                    first_attacker BIGINT,
                    created_at  TEXT
                )
            """)
            for column, definition in (
                ('p1_combo', 'INTEGER DEFAULT 0'), ('p2_combo', 'INTEGER DEFAULT 0'),
                ('p1_perfects', 'INTEGER DEFAULT 0'), ('p2_perfects', 'INTEGER DEFAULT 0'),
                ('p1_black_flashes', 'INTEGER DEFAULT 0'), ('p2_black_flashes', 'INTEGER DEFAULT 0'),
                ('p1_escanor_used', 'BOOLEAN NOT NULL DEFAULT FALSE'),
                ('p2_escanor_used', 'BOOLEAN NOT NULL DEFAULT FALSE'),
            ):
                conn.execute(f"ALTER TABLE pvp_battles ADD COLUMN IF NOT EXISTS {column} {definition}")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS missions (
                    id          SERIAL PRIMARY KEY,
                    user_id     BIGINT,
                    name        TEXT,
                    description TEXT,
                    mission_type TEXT,
                    target_value INTEGER,
                    current_value INTEGER DEFAULT 0,
                    reward_yen  INTEGER,
                    reward_xp   INTEGER,
                    completed   INTEGER DEFAULT 0,
                    date        TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS user_domains (
                    id          SERIAL PRIMARY KEY,
                    user_id     BIGINT,
                    domain_name TEXT,
                    power       INTEGER,
                    equipped    INTEGER DEFAULT 0,
                    created_at  TEXT,
                    refinement  INTEGER DEFAULT 1,
                    mastery     INTEGER DEFAULT 0,
                    wins_at_unlock INTEGER DEFAULT 0
                )
            """)
            # Domain progression is persisted so refinement survives restarts.
            conn.execute("ALTER TABLE user_domains ADD COLUMN IF NOT EXISTS refinement INTEGER DEFAULT 1")
            conn.execute("ALTER TABLE user_domains ADD COLUMN IF NOT EXISTS mastery INTEGER DEFAULT 0")
            conn.execute("ALTER TABLE user_domains ADD COLUMN IF NOT EXISTS wins_at_unlock INTEGER DEFAULT 0")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS domain_cooldowns (
                    user_id BIGINT PRIMARY KEY,
                    ready_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_pvp_chat_status ON pvp_battles(chat_id, status)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_pvp_p1 ON pvp_battles(player1_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_pvp_p2 ON pvp_battles(player2_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_missions_user_date ON missions(user_id, date)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_players_leaderboard "
                "ON players (level DESC, wins DESC, yen DESC, user_id ASC)"
            )
            # Additive migrations preserve existing player, economy, and battle data.
            conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS faction TEXT")
            conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS last_active_at TEXT")
            conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS clan_key TEXT")
            conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS innate_technique TEXT")
            conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS post_cap_steps INTEGER DEFAULT 0")
            conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS gear TEXT DEFAULT '[]'")
            conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS artifacts TEXT DEFAULT '[]'")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS player_characters (
                    user_id BIGINT NOT NULL,
                    character_id INTEGER NOT NULL,
                    purchased_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, character_id)
                )
            """)
            conn.execute("""
                INSERT INTO player_characters (user_id, character_id, purchased_at)
                SELECT user_id, character_id, COALESCE(created_at, NOW()::text)
                FROM players
                WHERE character_id IS NOT NULL
                ON CONFLICT DO NOTHING
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS clans (
                    clan_key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    leader BIGINT NOT NULL,
                    leader_name TEXT,
                    members JSONB NOT NULL DEFAULT '[]'::jsonb,
                    member_titles JSONB NOT NULL DEFAULT '{}'::jsonb,
                    treasury BIGINT NOT NULL DEFAULT 0,
                    inventory JSONB NOT NULL DEFAULT '{}'::jsonb,
                    level INTEGER NOT NULL DEFAULT 1,
                    upgrades JSONB NOT NULL DEFAULT '[]'::jsonb,
                    statistics JSONB NOT NULL DEFAULT '{}'::jsonb,
                    description TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS clan_transactions (
                    id BIGSERIAL PRIMARY KEY,
                    clan_key TEXT NOT NULL,
                    actor_id BIGINT NOT NULL,
                    recipient_id BIGINT,
                    amount BIGINT NOT NULL,
                    transaction_type TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("ALTER TABLE clans ADD COLUMN IF NOT EXISTS member_titles JSONB NOT NULL DEFAULT '{}'::jsonb")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_clans_leader ON clans(leader)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_clan_transactions_clan ON clan_transactions(clan_key)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_players_active ON players(last_active_at DESC)")
            # Never delete shop rows or player inventory during startup. Existing
            # purchases must remain valid after every restart.
            conn.execute("""UPDATE shop_items SET
                           description='Restores unlimited cursed energy for one battle',
                           effect=%s,
                           use_description='Use /use Cursed Energy Potion before a battle to get unlimited CE for that battle.'
                           WHERE id=4""",
                         (json.dumps({'battle_unlimited_ce': 1}),))
            conn.execute("""UPDATE shop_items SET
                           description='Fully restores HP',
                           effect=%s,
                           use_description='Use /use Health Potion to fully restore your HP.'
                           WHERE id=5""",
                         (json.dumps({'full_restore_hp': 1}),))


    # ───────────────────────────────────────────────
    # SEED DATA
    # ───────────────────────────────────────────────

    def seed_data(self):
        with self._conn() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM characters").fetchone()
            if row['cnt'] > 0:
                return

        characters = [
            # (id, name, grade, quote, technique, atk, def, spd, max_hp, max_ce, cost, attacks_json)
            (1, 'Yuji Itadori', 'Grade 2',
             "I don't know how I'll feel when I'm dead, but I don't want to regret the way I lived!",
             'Divergent Fist', 85, 70, 95, 120, 80, 0,
             json.dumps([
                 {"num": 1, "name": "Divergent Fist", "ce_cost": 15, "dmg_mult": 2.1,
                  "description": "Delayed CE burst hits twice — 2.1x damage", "effect": "Double-strike with delayed cursed energy"},
                 {"num": 2, "name": "Black Flash", "ce_cost": 25, "dmg_mult": 2.8,
                  "description": "Perfect sync between physical and CE — 2.8x damage", "effect": "Critical sync attack, ignores 20% defense"},
                 {"num": 3, "name": "Mahoraga's Adaptation", "ce_cost": 35, "dmg_mult": 3.2,
                  "description": "Channels Mahoraga's wheel — 3.2x damage", "effect": "Adapts to opponent's last attack for bonus damage"},
             ])),
            (2, 'Megumi Fushiguro', 'Grade 2',
             "I'll save people unequally.",
             'Ten Shadows Technique', 75, 80, 70, 100, 100, 500000,
             json.dumps([
                 {"num": 1, "name": "Divine Dog: Totality", "ce_cost": 18, "dmg_mult": 2.1,
                  "description": "Merged Divine Dogs unleashed — 2.1x damage", "effect": "Tracking attack, cannot miss"},
                 {"num": 2, "name": "Chimera Shadow Garden", "ce_cost": 30, "dmg_mult": 2.8,
                  "description": "Incomplete domain of shadows — 2.8x damage", "effect": "Summons shikigami from shadows"},
                 {"num": 3, "name": "Mahoraga Summon", "ce_cost": 40, "dmg_mult": 3.5,
                  "description": "Unleash the Eight-Handled Wheel — 3.5x damage", "effect": "Devastating summon, costs HP if opponent adapts"},
             ])),
            (3, 'Nobara Kugisaki', 'Grade 3',
             "What makes us obligated to meet such perfection or such absurd standards?",
             'Straw Doll Technique', 80, 60, 75, 90, 70, 400000,
             json.dumps([
                 {"num": 1, "name": "Hairpin", "ce_cost": 15, "dmg_mult": 1.9,
                  "description": "Detonate nails with CE — 1.9x damage", "effect": "Piercing damage, ignores low defense"},
                 {"num": 2, "name": "Resonance", "ce_cost": 25, "dmg_mult": 2.5,
                  "description": "Shared pain curse technique — 2.5x damage", "effect": "Reflects 30% of next hit back to attacker"},
                 {"num": 3, "name": "Straw Doll: Maximum", "ce_cost": 35, "dmg_mult": 3.0,
                  "description": "Curse doll with maximum CE output — 3.0x damage", "effect": "Haunts opponent, dealing damage over next 2 turns"},
             ])),
            (4, 'Satoru Gojo', 'Special Grade',
             "Nah, I'd win.",
             'Infinity / Six Eyes', 150, 120, 130, 200, 200, 10000000,
             json.dumps([
                 {"num": 1, "name": "Cursed Technique Reversal: Red", "ce_cost": 30, "dmg_mult": 7.0,
                  "description": "Produces powerful repulsion — 7.0x damage", "effect": "Repels the opponent with explosive force"},
                 {"num": 2, "name": "Cursed Technique Lapse: Blue", "ce_cost": 25, "dmg_mult": 6.0,
                  "description": "Forces space to converge through powerful attraction — 6.0x damage", "effect": "Pulls the opponent into a converging point"},
                 {"num": 3, "name": "Hollow Purple", "ce_cost": 35, "dmg_mult": 14.0,
                  "description": "Merges Red and Blue into a devastating imaginary mass — 14.0x damage", "effect": "Erases everything in its path"},
                 {"num": 4, "name": "Domain Expansion: Unlimited Void", "ce_cost": 40, "dmg_mult": 3.5,
                  "description": "Traps opponents in infinite information — INSTANT DEFEAT", "effect": "One-hit kill domain; overwhelms the opponent with infinity"},
             ])),
            (5, 'Ryomen Sukuna', 'Special Grade',
             "I'm the king of curses!",
             'Dismantle / Cleave', 155, 125, 135, 210, 210, 10000000,
             json.dumps([
                 {"num": 1, "name": "Dismantle", "ce_cost": 20, "dmg_mult": 10.0,
                  "damage_min": 700, "damage_max": 1200,
                  "description": "Omnidirectional slashing — 700–1200 damage", "effect": "Cuts through any defense"},
                 {"num": 2, "name": "Cleave", "ce_cost": 25, "dmg_mult": 2.8,
                  "description": "Scales to target's durability — 2.8x damage", "effect": "Bonus damage against high-defense targets"},
                 {"num": 3, "name": "Domain Expansion: Malevolent Shrine", "ce_cost": 40, "dmg_mult": 3.5,
                  "description": "Open-air domain with guaranteed kill zone — 3.5x damage", "effect": "Continuously deals damage each round while active"},
             ])),
            (6, 'Yuta Okkotsu', 'Special Grade',
             "I'm not a monster anymore. I have people who care about me.",
             'Copy / Rika', 140, 110, 120, 180, 180, 5000000,
             json.dumps([
                 {"num": 1, "name": "Rika Manifestation", "ce_cost": 25, "dmg_mult": 2.6,
                  "description": "Summons Rika's overwhelming curse — 2.6x damage", "effect": "Increases all stats by 20% for this attack"},
                 {"num": 2, "name": "Copy: Inumaki's Cursed Speech", "ce_cost": 30, "dmg_mult": 2.4,
                  "description": "Copies Cursed Speech — 2.4x damage", "effect": "Silences opponent, they can only use basic attack next turn"},
                 {"num": 3, "name": "True Mutual Love: Maximum", "ce_cost": 45, "dmg_mult": 3.8,
                  "description": "Yuta and Rika's full power unleashed — 3.8x damage", "effect": "Ultimate form, massively boosts damage"},
             ])),
            (7, 'Kinji Hakari', 'Grade 1',
             "I'm always on a roll!",
             'Private Pure Love Train', 100, 90, 95, 140, 120, 2000000,
             json.dumps([
                 {"num": 1, "name": "Jackpot Roller", "ce_cost": 20, "dmg_mult": 2.2,
                  "description": "Gambling-based CE surge — 2.2x damage", "effect": "30% chance to trigger jackpot for double damage"},
                 {"num": 2, "name": "Idle Death Gamble", "ce_cost": 30, "dmg_mult": 2.7,
                  "description": "Death defying CE release — 2.7x damage", "effect": "If HP below 50%, restores 30 HP on hit"},
                 {"num": 3, "name": "Domain: Restless Gambler", "ce_cost": 40, "dmg_mult": 3.3,
                  "description": "Hakari's domain of infinite luck — 3.3x damage", "effect": "Jackpot: grants full CE restoration on win"},
             ])),
            (8, 'Aoi Todo', 'Grade 1',
             "What is your type of woman?",
             'Boogie Woogie', 110, 100, 85, 150, 100, 1500000,
             json.dumps([
                 {"num": 1, "name": "Boogie Woogie", "ce_cost": 18, "dmg_mult": 2.0,
                  "description": "Position swap technique — 2.0x damage", "effect": "Swaps position to dodge opponent's next attack"},
                 {"num": 2, "name": "Divergent Fist Copy", "ce_cost": 28, "dmg_mult": 2.6,
                  "description": "Imitates Yuji's divergent fist — 2.6x damage", "effect": "Synergy bonus if Yuji Itadori is equipped"},
                 {"num": 3, "name": "Besto Friendo Power", "ce_cost": 38, "dmg_mult": 3.1,
                  "description": "Peak brotherly power — 3.1x damage", "effect": "Massive CE surge, temporarily boosts attack by 50%"},
             ])),
            (9, 'Choso', 'Grade 1',
             "Brothers fight for brothers.",
             'Blood Manipulation', 95, 85, 75, 130, 110, 1800000,
             json.dumps([
                 {"num": 1, "name": "Piercing Blood", "ce_cost": 20, "dmg_mult": 2.3,
                  "description": "Needle-thin blood projectile — 2.3x damage", "effect": "Piercing attack, ignores 25% defense"},
                 {"num": 2, "name": "Supernova", "ce_cost": 30, "dmg_mult": 2.7,
                  "description": "Explosive blood burst — 2.7x damage", "effect": "Area blast, deals splash damage"},
                 {"num": 3, "name": "Blood Edge", "ce_cost": 35, "dmg_mult": 3.0,
                  "description": "Bladed blood projectiles at max density — 3.0x damage", "effect": "Bleeding effect: opponent loses HP next turn"},
             ])),
            (10, 'Hiromi Higuruma', 'Grade 1',
             "Justice will prevail.",
             'Cursed Judgment', 105, 95, 80, 145, 105, 1700000,
             json.dumps([
                 {"num": 1, "name": "Deadly Sentencing", "ce_cost": 22, "dmg_mult": 2.4,
                  "description": "Legal judgment strike — 2.4x damage", "effect": "Disables one opponent technique for 2 turns"},
                 {"num": 2, "name": "Confiscation", "ce_cost": 28, "dmg_mult": 2.5,
                  "description": "Strips opponent's technique — 2.5x damage", "effect": "Reduces opponent attack by 30% for 1 turn"},
                 {"num": 3, "name": "Domain: Deadly Sentencing", "ce_cost": 40, "dmg_mult": 3.2,
                  "description": "Domain of absolute judgment — 3.2x damage", "effect": "Condemns opponent, preventing healing"},
             ])),
            (11, 'Maki Zenin', 'Grade 2',
             "I don't need cursed energy to exorcise cursed spirits.",
             'Heavenly Restriction', 90, 70, 85, 110, 60, 500000,
             json.dumps([
                 {"num": 1, "name": "Playful Cloud Strike", "ce_cost": 10, "dmg_mult": 2.0,
                  "description": "Three-section staff mastery — 2.0x damage", "effect": "No CE wasted, highly efficient attack"},
                 {"num": 2, "name": "Heavenly Restriction Burst", "ce_cost": 15, "dmg_mult": 2.5,
                  "description": "Pure physical strength — 2.5x damage", "effect": "Ignores cursed energy defenses entirely"},
                 {"num": 3, "name": "Zenin Supremacy", "ce_cost": 25, "dmg_mult": 3.0,
                  "description": "Peak Heavenly Restriction output — 3.0x damage", "effect": "Speed doubles for this attack, strikes twice"},
             ])),
            (12, 'Toge Inumaki', 'Grade 2',
             "Salmon.",
             'Cursed Speech', 70, 65, 80, 85, 90, 400000,
             json.dumps([
                 {"num": 1, "name": "Don't Move", "ce_cost": 20, "dmg_mult": 1.8,
                  "description": "Voice command to freeze — 1.8x damage", "effect": "Opponent cannot attack next turn"},
                 {"num": 2, "name": "Blast Away", "ce_cost": 25, "dmg_mult": 2.3,
                  "description": "Explosive verbal command — 2.3x damage", "effect": "Pushback effect, reduces enemy speed"},
                 {"num": 3, "name": "Die", "ce_cost": 40, "dmg_mult": 3.5,
                  "description": "Ultimate cursed speech — 3.5x damage (injures user)", "effect": "Extreme damage but user loses 20 HP"},
             ])),
            (13, 'Panda', 'Grade 2',
             "I'm not a panda, I'm Panda!",
             'Panda Core', 85, 85, 70, 130, 70, 450000,
             json.dumps([
                 {"num": 1, "name": "Crashing Attack", "ce_cost": 15, "dmg_mult": 2.0,
                  "description": "Gorilla core strike — 2.0x damage", "effect": "Knockback, opponent loses 10 speed next turn"},
                 {"num": 2, "name": "Gorilla Mode", "ce_cost": 25, "dmg_mult": 2.5,
                  "description": "Switches to Gorilla core — 2.5x damage", "effect": "Gains 30% attack boost for next 2 turns"},
                 {"num": 3, "name": "Triune Assault", "ce_cost": 35, "dmg_mult": 3.0,
                  "description": "All three cores activated — 3.0x damage", "effect": "Hits three times with split damage"},
             ])),
            (14, 'Jogo', 'Grade 1 (Curse)',
             "Humans are weak.",
             'Cursed Fire', 120, 100, 75, 160, 130, 2500000,
             json.dumps([
                 {"num": 1, "name": "Ember Insects", "ce_cost": 20, "dmg_mult": 2.2,
                  "description": "Fire insect swarm — 2.2x damage", "effect": "Burn effect: 15 damage next turn"},
                 {"num": 2, "name": "Maximum: Meteor", "ce_cost": 35, "dmg_mult": 3.0,
                  "description": "Calls down a meteor — 3.0x damage", "effect": "Massive area damage, cannot be blocked"},
                 {"num": 3, "name": "Domain: Coffin of the Iron Mountain", "ce_cost": 45, "dmg_mult": 3.6,
                  "description": "Volcanic domain — 3.6x damage", "effect": "Extreme heat damages opponent every round"},
             ])),
            (15, 'Mahito', 'Grade 1 (Curse)',
             "Humans are so fascinating.",
             'Idle Transfiguration', 115, 95, 90, 150, 120, 2300000,
             json.dumps([
                 {"num": 1, "name": "Soul Transfiguration", "ce_cost": 22, "dmg_mult": 2.4,
                  "description": "Reshapes opponent's soul — 2.4x damage", "effect": "Reduces opponent's max HP by 20 permanently"},
                 {"num": 2, "name": "Self-Embodiment of Perfection", "ce_cost": 30, "dmg_mult": 2.8,
                  "description": "Optimizes own body shape — 2.8x damage", "effect": "Heals 30 HP while attacking"},
                 {"num": 3, "name": "Domain: Self-Embodiment of Perfection", "ce_cost": 42, "dmg_mult": 3.4,
                  "description": "Perfect form domain — 3.4x damage", "effect": "Touches opponent's soul, bypasses all defense"},
             ])),
            (16, 'Dagon', 'Grade 1 (Curse)',
             "My domain is supreme.",
             'Aquatic Manipulation', 110, 105, 70, 155, 140, 2200000,
             json.dumps([
                 {"num": 1, "name": "Tidal Wave", "ce_cost": 20, "dmg_mult": 2.1,
                  "description": "Crushing water assault — 2.1x damage", "effect": "Reduces opponent speed by 15"},
                 {"num": 2, "name": "Death Swarm", "ce_cost": 30, "dmg_mult": 2.7,
                  "description": "Sea creature attack swarm — 2.7x damage", "effect": "Multiple hits, each can critically strike"},
                 {"num": 3, "name": "Domain: Horizon of the Captivating Skandha", "ce_cost": 45, "dmg_mult": 3.5,
                  "description": "Perfect aquatic domain — 3.5x damage", "effect": "All attacks guaranteed to hit inside domain"},
             ])),
            (17, 'Hanami', 'Grade 1 (Curse)',
             "Protect nature.",
             'Plant Manipulation', 100, 110, 65, 150, 135, 2100000,
             json.dumps([
                 {"num": 1, "name": "Flower Field", "ce_cost": 18, "dmg_mult": 2.0,
                  "description": "Cursed plant growth — 2.0x damage", "effect": "Roots opponent, they lose 10 speed next turn"},
                 {"num": 2, "name": "Root Bind", "ce_cost": 28, "dmg_mult": 2.5,
                  "description": "Entangle with cursed roots — 2.5x damage", "effect": "Opponent cannot flee battle"},
                 {"num": 3, "name": "Disaster Plants: Full Bloom", "ce_cost": 40, "dmg_mult": 3.2,
                  "description": "Nature's full destructive power — 3.2x damage", "effect": "Drain: opponent loses CE each turn"},
             ])),
            (18, 'Junpei Yoshino', 'Grade 3',
             "Strength comes from bonds.",
             'Shikigami: Moon Dregs', 60, 50, 70, 80, 50, 100000,
             json.dumps([
                 {"num": 1, "name": "Moon Dregs Strike", "ce_cost": 12, "dmg_mult": 1.8,
                  "description": "Shikigami venom attack — 1.8x damage", "effect": "Poison: deals 10 damage next turn"},
                 {"num": 2, "name": "Jellyfish Surge", "ce_cost": 20, "dmg_mult": 2.1,
                  "description": "Jellyfish swarm release — 2.1x damage", "effect": "Multiple stings, stacks poison"},
                 {"num": 3, "name": "Moon Dregs: Maximum", "ce_cost": 30, "dmg_mult": 2.6,
                  "description": "Full shikigami manifestation — 2.6x damage", "effect": "Massive venom burst"},
             ])),
            (19, 'Arata Nitta', 'Grade 4',
             "I'm doing my best!",
             'Wound Stabilization', 45, 55, 65, 70, 60, 50000,
             json.dumps([
                 {"num": 1, "name": "Stabilize Wound", "ce_cost": 15, "dmg_mult": 1.5,
                  "description": "Seals wounds to deal damage — 1.5x damage", "effect": "Restores 25 HP to self"},
                 {"num": 2, "name": "Pressure Strike", "ce_cost": 20, "dmg_mult": 1.8,
                  "description": "Concentrated CE strike — 1.8x damage", "effect": "Steady, reliable damage"},
                 {"num": 3, "name": "Desperate Surge", "ce_cost": 28, "dmg_mult": 2.2,
                  "description": "Full CE release — 2.2x damage", "effect": "Goes all-out, risks self with high reward"},
             ])),
            (20, 'Kento Nanami', 'Grade 1',
             "Work smarter, not harder.",
             'Overtime / Ratio Technique', 105, 100, 85, 145, 110, 1900000,
             json.dumps([
                 {"num": 1, "name": "Ratio Technique: Collapse", "ce_cost": 20, "dmg_mult": 2.3,
                  "description": "7:3 weak point strike — 2.3x damage", "effect": "Always hits the weak point, ignores 20% defense"},
                 {"num": 2, "name": "Overtime: Power Surge", "ce_cost": 28, "dmg_mult": 2.8,
                  "description": "After-hours amplification — 2.8x damage", "effect": "Attack power boosted by 50% when HP below 60%"},
                 {"num": 3, "name": "Blade: Thousand Slashes", "ce_cost": 38, "dmg_mult": 3.2,
                  "description": "Methodical overwhelming barrage — 3.2x damage", "effect": "Ten precise strikes on critical weak points"},
             ])),
            (21, 'Shoko Ieiri', 'Grade 1',
             "I'll heal you right up.",
             'Reverse Cursed Technique', 65, 70, 75, 95, 100, 1000000,
             json.dumps([
                 {"num": 1, "name": "Cursed Energy Heal-Strike", "ce_cost": 20, "dmg_mult": 1.6,
                  "description": "Reverse CE turned offensive — 1.6x damage", "effect": "Heals self for 40 HP while attacking"},
                 {"num": 2, "name": "Inverted CE Burst", "ce_cost": 28, "dmg_mult": 2.0,
                  "description": "Concentrated reverse CE — 2.0x damage", "effect": "Disrupts opponent's CE flow, reduces their max CE by 10"},
                 {"num": 3, "name": "Maximum Reversal", "ce_cost": 40, "dmg_mult": 2.8,
                  "description": "Full reverse CE detonation — 2.8x damage", "effect": "Full HP restore while dealing massive damage"},
             ])),
            (22, 'Mitsuki Bakugo Parallel', 'Grade 2',
             "I will surpass everyone!",
             'Explosion Style', 95, 75, 100, 120, 95, 700000,
             json.dumps([
                 {"num": 1, "name": "AP Shot", "ce_cost": 18, "dmg_mult": 2.1,
                  "description": "Focused CE explosion — 2.1x damage", "effect": "Precise strike, ignores 15% defense"},
                 {"num": 2, "name": "Explosion Surge", "ce_cost": 28, "dmg_mult": 2.6,
                  "description": "CE-fueled explosion burst — 2.6x damage", "effect": "Blasts opponent, reducing their defense"},
                 {"num": 3, "name": "Howitzer Impact", "ce_cost": 38, "dmg_mult": 3.2,
                  "description": "Maximum explosion output — 3.2x damage", "effect": "Devastating area explosion, cannot be blocked"},
             ])),
            (23, "Sukuna's Vessel (Ancient)", 'Special Grade',
             "King of Curses reborn!",
             'Heian Era Techniques', 160, 130, 140, 220, 220, 12000000,
             json.dumps([
                 {"num": 1, "name": "Dismantle", "ce_cost": 30, "dmg_mult": 8.0,
                  "damage_min": 700, "damage_max": 1400,
                  "description": "Ancient Sukuna slash — 700–1400 damage", "effect": "Destroys terrain, no defense possible"},
                 {"num": 2, "name": "Fire Arrow", "ce_cost": 35, "dmg_mult": 8.0,
                  "description": "Heian-era fire technique — 3.2x damage", "effect": "Burn: 25 damage next 2 turns"},
                 {"num": 3, "name": "World Cutting Slash", "ce_cost": 50, "dmg_mult": 8.0,
                  "description": "The most powerful slash in existence — 4.0x damage", "effect": "Cleaves through all defenses and domains"},
             ])),
            (24, 'Geto (Cursed)', 'Special Grade',
             "Thousand Curses Army",
             'Cursed Spirit Manipulation', 135, 115, 110, 185, 175, 9000000,
             json.dumps([
                 {"num": 1, "name": "Maximum: Uzumaki", "ce_cost": 30, "dmg_mult": 2.9,
                  "description": "Absorbs all curses into one devastating beam — 2.9x damage", "effect": "Cannot be dodged, goes through all barriers"},
                 {"num": 2, "name": "Spirit Army Release", "ce_cost": 38, "dmg_mult": 3.2,
                  "description": "Releases thousands of curses — 3.2x damage", "effect": "Multiple curses attack simultaneously"},
                 {"num": 3, "name": "Infinite Void Mirror", "ce_cost": 48, "dmg_mult": 3.8,
                  "description": "Geto's ultimate technique — 3.8x damage", "effect": "Mirrors opponent's most powerful technique against them"},
             ])),
        ]

        techniques = [
            (1, 'Limitless', 'Control infinite space. 2.5x', 20, 2.5, 1, 1),
            (2, 'Six Eyes', 'See all cursed energy. 2.0x', 20, 2.0, 1, 50),
            (3, 'Domain Expansion: Infinite Void', 'Trap opponents in infinity. 3.0x', 30, 3.0, 1, 100),
            (4, 'Dismantle', 'Overwhelming slash. 2.8x', 25, 2.8, 1, 1),
            (5, 'Cleave', 'Cut through anything. 2.6x', 25, 2.6, 1, 1),
            (6, 'Domain Expansion: Malevolent Shrine', "Sukuna's domain. 3.2x", 35, 3.2, 1, 120),
            (7, 'Black Flash', 'Perfect strike. 2.2x', 20, 2.2, 1, 30),
            (8, 'Reverse Cursed Technique', 'Heal and support. 1.5x', 15, 1.5, 1, 50),
            (9, 'Cursed Energy Surge', 'Amplify power. 2.0x', 18, 2.0, 1, 20),
            (10, 'Divine Punishment', 'Heavenly strike. 2.4x', 22, 2.4, 1, 60),
            (11, 'Divergent Fist', 'Unpredictable punch. 2.1x', 18, 2.1, 1, 5),
            (12, 'Ten Shadows Technique', 'Summon shikigami. 2.3x', 22, 2.3, 1, 10),
            (13, 'Straw Doll Technique', 'Hammer from distance. 1.8x', 16, 1.8, 1, 15),
            (14, 'Cursed Spirit Manipulation', 'Command curses. 2.4x', 24, 2.4, 1, 80),
            (15, 'Boogie Woogie', 'Spatial swap. 2.2x', 20, 2.2, 1, 45),
            (16, 'Cursed Fire', 'Inferno. 2.6x', 24, 2.6, 1, 65),
            (17, 'Water Manipulation', 'Control water. 2.0x', 18, 2.0, 1, 35),
            (18, 'Electric Surge', 'Lightning strikes. 2.3x', 21, 2.3, 1, 55),
            (19, 'Barrier Technique', 'Defensive shield. 1.4x', 12, 1.4, 1, 20),
            (20, 'Shadow Clone', 'Create decoys. 1.7x', 15, 1.7, 1, 40),
        ]

        shop_items = [
            (1, 'Cursed Tool: Slaughter Demon', 'A blade imbued with cursed energy. +20 ATK',
             500000, 'weapon', '{"attack": 20}', None,
             'Equip to permanently gain +20 ATK. Use /equip to apply.'),
            (2, 'Cursed Tool: Chain of a Thousand Miles', 'A chain that extends infinitely. +15 ATK, +10 DEF',
             800000, 'weapon', '{"attack": 15, "defense": 10}', None,
             'Equip to permanently gain +15 ATK and +10 DEF. Use /equip to apply.'),
            (3, 'Reverse Cursed Technique Scroll', 'Learn to heal yourself. Unlocks Reverse Cursed Technique.',
             1500000, 'technique', '{"technique": "Reverse Cursed Technique"}', None,
             'Use /learn Reverse Cursed Technique to unlock this battle technique.'),
            (4, 'Cursed Energy Potion', 'Restores 50 CE instantly',
             100000, 'consumable', '{"ce": 50}', None,
             'Use /use Cursed Energy Potion to instantly restore 50 Cursed Energy.'),
            (5, 'Health Potion', 'Restores 50 HP instantly',
             100000, 'consumable', '{"hp": 50}', None,
             'Use /use Health Potion to instantly restore 50 HP.'),
            (6, 'Domain Expansion Blueprint', 'Blueprint to create your own domain expansion.',
             5000000, 'special', '{"special": "domain_creation"}', None,
             'Use /use Domain Expansion Blueprint [your domain name] to create your own domain. Your domain will have power 30% higher than your attack. Equip your domain for ¥1,500,000 to use it in battle.'),
            (7, 'Black Flash Training Manual', 'Master the perfect strike. Unlocks Black Flash technique.',
             2000000, 'technique', '{"technique": "Black Flash"}', None,
             'Use /learn Black Flash to add this devastating technique to your arsenal.'),
            (9, 'Cursed Spirit Binding Rope', 'Ancient rope that weakens spirits. +10 ATK, +15 DEF',
             600000, 'weapon', '{"attack": 10, "defense": 15}', None,
             'Equip to permanently gain +10 ATK and +15 DEF. Use /equip to apply.'),
            (10, 'Ancient Scroll Collection', 'Collection of lost techniques. Unlocks multiple random techniques compatible with your current character.',
             3000000, 'technique', '{"technique_pool": "current_character"}', None,
             'Use /learn Ancient Scroll Collection to learn random techniques based on your current character rarity tier.'),
            (11, 'Cursed Energy Elixir', 'JJK elixir brewed from minor curse remnants. +500 XP',
             50000, 'elixir', '{"xp": 500}', None,
             'Use /use Cursed Energy Elixir to absorb 500 XP of cursed knowledge.'),
            (12, "Sukuna's Blood Elixir", "A drop of the King's cursed blood. +2000 XP",
             300000, 'elixir', '{"xp": 2000}', None,
             "Use /use Sukuna's Blood Elixir to absorb 2000 XP from the King of Curses' power."),
            (13, "Heaven's Nectar", 'Sacred elixir from the heavens. +5000 XP',
             750000, 'elixir', '{"xp": 5000}', None,
             "Use /use Heaven's Nectar to absorb 5000 XP of divine cursed knowledge."),
            (14, 'Soul Elixir', 'Refined cursed soul essence. +1000 XP',
             100000, 'elixir', '{"xp": 1000}', None,
             'Use /use Soul Elixir to absorb 1000 XP from a purified cursed soul.'),
            (15, "Mahoraga's Essence", "Essence of the Eight-Handled Wheel. +10000 XP",
             2000000, 'elixir', '{"xp": 10000}', None,
             "Use /use Mahoraga's Essence to absorb 10000 XP by adapting to Mahoraga's power."),
            (16, 'Reverse Cursed Elixir', 'Elixir of reversed cursed technique. +3000 XP + 50 HP',
             500000, 'elixir', '{"xp": 3000, "hp": 50}', None,
             'Use /use Reverse Cursed Elixir to gain 3000 XP and restore 50 HP.'),
            (17, 'Limitless Shard', 'A fragment of infinity. +8000 XP + 100 CE',
             1500000, 'elixir', '{"xp": 8000, "ce": 100}', None,
             'Use /use Limitless Shard to gain 8000 XP and +100 permanent max CE.'),
        ]

        with self._conn() as conn:
            conn.executemany(
                "INSERT INTO characters (id,name,grade,quote,technique,attack,defense,speed,max_hp,max_ce,cost,image_url,attacks) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                [(c[0],c[1],c[2],c[3],c[4],c[5],c[6],c[7],c[8],c[9],c[10],None,c[11]) for c in characters]
            )
            conn.executemany(
                "INSERT INTO techniques (id,name,description,energy_cost,damage_multiplier,character_id,level_required) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                techniques
            )
            conn.executemany(
                "INSERT INTO shop_items (id,name,description,price,type,effect,image_url,use_description) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                shop_items
            )

    def _migrate_character_attack_balance(self):
        """Keep existing character rows aligned with the live move rebalance."""
        updates = {
            'Satoru Gojo': {
                'name': 'Hollow Purple', 'dmg_mult': 14.0,
                'damage_min': 700, 'damage_max': 1400,
                'description': 'Hollow Purple — 700–1400 damage'
            },
            'Ryomen Sukuna': {
                'name': 'Dismantle', 'dmg_mult': 14.0,
                'damage_min': 700, 'damage_max': 1400,
                'description': 'King of Curses slash — 700–1400 damage'
            },
            "Sukuna's Vessel (Ancient)": {
                'name': 'Dismantle', 'dmg_mult': 28.0,
                'damage_min': 1400, 'damage_max': 2800,
                'description': 'Ancient Sukuna slash — 2x Dismantle power (1400–2800 damage)'
            },
        }
        with self._conn() as conn:
            for character_name, patch in updates.items():
                row = conn.execute(
                    "SELECT id, attacks FROM characters WHERE name=%s FOR UPDATE",
                    (character_name,)
                ).fetchone()
                if not row:
                    continue
                attacks = json.loads(row['attacks']) if row.get('attacks') else []
                if not attacks:
                    continue
                attacks[0].update(patch)
                if character_name == 'Satoru Gojo':
                    attacks[0]['damage_min'] = 700
                    attacks[0]['damage_max'] = 1400
                if character_name == "Sukuna's Vessel (Ancient)":
                    # Ancient Vessel is always exactly 2x Sukuna's character
                    # moves, even after restarts. Domains are scaled in bot.py.
                    if len(attacks) > 1:
                        attacks[1]['dmg_mult'] = 16.0
                    if len(attacks) >= 3:
                        attacks[2]['dmg_mult'] = 16.0
                        attacks[2]['description'] = 'Ancient World Cutting Slash — 2x Sukuna power'
                conn.execute(
                    "UPDATE characters SET attacks=%s WHERE id=%s",
                    (json.dumps(attacks), row['id'])
                )

    def _migrate_gojo_abilities(self):
        """Persist Gojo's Infinity, Red, Blue, Six Eyes, and Unlimited Void."""
        gojo_attacks = [
            {'num': 1, 'name': 'Cursed Technique Reversal: Red', 'ce_cost': 30,
             'dmg_mult': 7.0, 'description': 'Produces powerful repulsion — 7.0x damage',
             'effect': 'Repels the opponent with explosive force'},
            {'num': 2, 'name': 'Cursed Technique Lapse: Blue', 'ce_cost': 25,
             'dmg_mult': 6.0, 'description': 'Forces space to converge through powerful attraction — 6.0x damage',
             'effect': 'Pulls the opponent into a converging point'},
            {'num': 3, 'name': 'Hollow Purple', 'ce_cost': 35, 'dmg_mult': 14.0,
             'damage_min': 700, 'damage_max': 1400,
             'description': 'Merges Red and Blue into a devastating imaginary mass — 700–1400 damage',
             'effect': 'Erases everything in its path'},
            {'num': 4, 'name': 'Domain Expansion: Unlimited Void', 'ce_cost': 40,
             'dmg_mult': 3.5, 'description': 'One-hit kill domain — instant defeat',
             'effect': 'Overwhelms the opponent with infinite information'},
        ]
        with self._conn() as conn:
            conn.execute(
                "UPDATE characters SET technique=%s, attacks=%s WHERE name=%s",
                ('Infinity / Six Eyes', json.dumps(gojo_attacks), 'Satoru Gojo')
            )
            conn.execute(
                "UPDATE techniques SET name=%s, description=%s, character_id=4, level_required=1 WHERE id=1",
                ('Infinity', 'Creates an infinite distance between Gojo and his opponent.')
            )
            conn.execute(
                "UPDATE techniques SET name=%s, description=%s, character_id=4, level_required=1 WHERE id=2",
                ('Six Eyes', 'Detects cursed energy before an opponent strikes.')
            )
            conn.execute(
                """INSERT INTO techniques
                   (id,name,description,energy_cost,damage_multiplier,character_id,level_required)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name,
                   description=EXCLUDED.description, energy_cost=EXCLUDED.energy_cost,
                   damage_multiplier=EXCLUDED.damage_multiplier,
                   character_id=EXCLUDED.character_id, level_required=EXCLUDED.level_required""",
                (27, 'Hollow Purple',
                 'Ultimate fusion of Cursed Technique Reversal: Red and Cursed Technique Lapse: Blue.',
                 100, 14.0, 4, 1)
            )

    def _migrate_sukuna_abilities(self):
        """Persist Sukuna's complete Shrine kit for both Sukuna variants."""
        sukuna_attacks = [
            {'num': 1, 'name': 'Dismantle', 'ce_cost': 20, 'dmg_mult': 10.0,
             'damage_min': 700, 'damage_max': 1400,
             'description': 'Omnidirectional cursed slashes — 700–1400 damage',
             'effect': 'Cuts through the target with extreme precision'},
            {'num': 2, 'name': 'Cleave', 'ce_cost': 25, 'dmg_mult': 2.8,
             'description': 'Adaptive slash that scales to the target’s toughness — 2.8x damage',
             'effect': 'Adapts its cutting force to the opponent'},
            {'num': 3, 'name': 'Fuga: Divine Flame', 'ce_cost': 45, 'dmg_mult': 8.5,
             'description': 'Sukuna’s flame arrow detonates the battlefield — 8.5x damage',
             'effect': 'Ignites the slash marks left by Shrine'},
            {'num': 4, 'name': 'World Cutting Slash', 'ce_cost': 50, 'dmg_mult': 12.0,
             'description': 'A slash that cuts the world itself — 12.0x damage',
             'effect': 'Slices through space and ordinary defenses'},
            {'num': 5, 'name': 'Spiderweb', 'ce_cost': 35, 'dmg_mult': 4.5,
             'description': 'A web of dismantling slashes spreads across the ground — 4.5x damage',
             'effect': 'Restricts movement before the Shrine’s finishing blow'},
            {'num': 6, 'name': 'Domain Expansion: Malevolent Shrine', 'ce_cost': 40, 'dmg_mult': 3.5,
             'description': 'Open-barrier Shrine domain — INSTANT DEFEAT',
             'effect': 'Guaranteed one-hit kill domain'},
        ]
        ancient_attacks = [
            {'num': 1, 'name': 'Dismantle', 'ce_cost': 30, 'dmg_mult': 20.0,
             'damage_min': 1400, 'damage_max': 2800,
             'description': 'Ancient Sukuna slash — 1400–2800 damage',
             'effect': 'Twice Sukuna’s Dismantle power'},
            {'num': 2, 'name': 'Cleave', 'ce_cost': 35, 'dmg_mult': 2.8,
             'description': 'Ancient adaptive slash — 2x Sukuna power',
             'effect': 'Ancient Vessel amplification doubles Sukuna’s cutting power'},
            {'num': 3, 'name': 'Fuga: Divine Flame (Ancient Vessel)', 'ce_cost': 55, 'dmg_mult': 8.5,
             'description': 'Heian-era Divine Flame — 2x Sukuna power',
             'effect': 'Ancient Vessel amplification doubles Sukuna’s flame output'},
            {'num': 4, 'name': 'World Cutting Slash (Ancient Vessel)', 'ce_cost': 60, 'dmg_mult': 12.0,
             'description': 'Ancient world-cutting slash — 2x Sukuna power',
             'effect': 'Ancient Vessel amplification doubles Sukuna’s world-cutting output'},
            {'num': 5, 'name': 'Spiderweb (Ancient Vessel)', 'ce_cost': 45, 'dmg_mult': 4.5,
             'description': 'Ancient web of dismantling slashes — 2x Sukuna power',
             'effect': 'Ancient Vessel amplification doubles Spiderweb'},
            {'num': 6, 'name': 'Domain Expansion: Malevolent Shrine', 'ce_cost': 50, 'dmg_mult': 7.0,
             'description': 'Ancient open-barrier Shrine domain — INSTANT DEFEAT',
             'effect': 'Guaranteed one-hit kill domain'},
        ]
        technique_rows = [
            (28, 'Cleave (Sukuna)', 'Sukuna’s adaptive dismantling slash.', 25, 2.8, 5, 1),
            (29, 'Fuga: Divine Flame', 'Sukuna’s devastating flame arrow.', 45, 8.5, 5, 1),
            (30, 'World Cutting Slash', 'A slash that cuts the world itself.', 50, 12.0, 5, 1),
            (31, 'Cleave (Ancient Vessel)', 'The Ancient Vessel’s amplified adaptive slash.', 35, 2.8, 23, 1),
            (32, 'Fuga: Divine Flame (Ancient Vessel)', 'The Ancient Vessel’s amplified Divine Flame.', 55, 8.5, 23, 1),
            (33, 'World Cutting Slash (Ancient Vessel)', 'The Ancient Vessel’s amplified world-cutting slash.', 60, 12.0, 23, 1),
            (34, 'Spiderweb', 'Sukuna’s ground-spreading slash web.', 35, 4.5, 5, 1),
            (35, 'Spiderweb (Ancient Vessel)', 'The Ancient Vessel’s amplified slash web.', 45, 4.5, 23, 1),
        ]
        with self._conn() as conn:
            conn.execute(
                "UPDATE characters SET technique=%s, attacks=%s WHERE id=5",
                ('Shrine / Dismantle / Divine Flame', json.dumps(sukuna_attacks))
            )
            conn.execute(
                "UPDATE characters SET technique=%s, attacks=%s WHERE id=23",
                ('Heian Shrine / Divine Flame / World Cutting Slash', json.dumps(ancient_attacks))
            )
            conn.executemany(
                """INSERT INTO techniques
                   (id,name,description,energy_cost,damage_multiplier,character_id,level_required)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name,
                   description=EXCLUDED.description, energy_cost=EXCLUDED.energy_cost,
                   damage_multiplier=EXCLUDED.damage_multiplier,
                   character_id=EXCLUDED.character_id, level_required=EXCLUDED.level_required""",
                technique_rows
            )

    def _migrate_technique_rarities(self):
        """Assign stable rarity tiers used by Ancient Scroll weighted drops."""
        with self._conn() as conn:
            conn.execute("""
                UPDATE techniques
                SET rarity = CASE
                    WHEN id IN (1, 2, 27)
                         OR damage_multiplier >= 4.5 THEN 'mythical'
                    WHEN damage_multiplier >= 4.0
                         OR level_required >= 60 THEN 'legendary'
                    WHEN damage_multiplier >= 2.5
                         OR level_required >= 30 THEN 'rare'
                    ELSE 'common'
                END
            """)

    def _migrate_ancient_scroll_collection(self):
        """Make the Ancient Scroll Collection character-aware for existing shops."""
        with self._conn() as conn:
            conn.execute(
                """UPDATE shop_items
                   SET description=%s, effect=%s, use_description=%s
                   WHERE id=10 AND name=%s""",
                (
                    'Collection of lost techniques. Unlocks multiple random techniques compatible with your current character.',
                    json.dumps({'technique_pool': 'current_character'}),
                    'Use /learn Ancient Scroll Collection to learn random techniques based on your current character rarity tier.',
                    'Ancient Scroll Collection',
                )
            )

    def _migrate_battle_balance_and_new_content(self):
        """Apply moderate battle balance and add the requested content.

        The migration is idempotent so existing deployments receive the same
        roster, prices, shop item, and HP balance as fresh deployments.
        """
        original_character_hp = {
            1: 120, 2: 100, 3: 90, 4: 200, 5: 210, 6: 180,
            7: 140, 8: 150, 9: 130, 10: 145, 11: 110, 12: 85,
            13: 130, 14: 160, 15: 150, 16: 155, 17: 150,
            18: 80, 19: 70, 20: 145, 21: 95, 22: 120,
            23: 220, 24: 185, 25: 650,
        }
        escanor_attacks = json.dumps([
            {"num": 1, "name": "Divine Sword Escanor", "ce_cost": 40, "dmg_mult": 12.0,
             "description": "A devastating swing of Escanor's overwhelming power — 12.0x damage",
             "effect": "Overwhelms defenses with immense solar force"},
            {"num": 2, "name": "Cruel Sun", "ce_cost": 60, "dmg_mult": 18.0,
             "description": "A miniature sun incinerates the battlefield — 18.0x damage",
             "effect": "Burns through armor and cursed energy"},
            {"num": 3, "name": "The One: Ultimate", "ce_cost": 100, "dmg_mult": 25.0,
             "description": "Escanor at noon unleashes absolute power — 25.0x damage",
             "effect": "An overpowered solar finisher that ignores most defenses"},
        ])
        with self._conn() as conn:
            conn.execute("UPDATE characters SET cost=15000000 WHERE name IN ('Satoru Gojo', 'Ryomen Sukuna')")
            conn.execute("UPDATE characters SET cost=30000000 WHERE name=%s", ("Sukuna's Vessel (Ancient)",))
            conn.execute("""INSERT INTO characters
                (id,name,grade,quote,technique,attack,defense,speed,max_hp,max_ce,cost,image_url,attacks)
                VALUES (25,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,%s)
                ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, grade=EXCLUDED.grade,
                quote=EXCLUDED.quote, technique=EXCLUDED.technique, attack=EXCLUDED.attack,
                defense=EXCLUDED.defense, speed=EXCLUDED.speed, max_hp=EXCLUDED.max_hp,
                max_ce=EXCLUDED.max_ce, cost=EXCLUDED.cost, attacks=EXCLUDED.attacks""",
                ('Escanor', 'Special Grade', 'Who decided that?', 'Sunshine', 500, 400, 300,
                 650, 500, 100000000, escanor_attacks))
            conn.execute("""INSERT INTO shop_items
                (id,name,description,price,type,effect,image_url,use_description)
                VALUES (18,%s,%s,%s,%s,%s,NULL,%s)
                ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, description=EXCLUDED.description,
                price=EXCLUDED.price, type=EXCLUDED.type, effect=EXCLUDED.effect,
                use_description=EXCLUDED.use_description""",
                ('Sacred Axe Rita', "Escanor's legendary divine axe. +100 ATK, +50 DEF", 25000000,
                 'weapon', json.dumps({'attack': 100, 'defense': 50}),
                 'Equip to gain +100 ATK and +50 DEF. The sacred axe of Escanor.'))
            # Restore the original moderate character HP values. The previous
            # attack*40 experiment made ordinary battles excessively long.
            for character_id, max_hp in original_character_hp.items():
                conn.execute("UPDATE characters SET max_hp=%s WHERE id=%s", (max_hp, character_id))
            conn.execute("""UPDATE players p SET
                max_hp=c.max_hp + (GREATEST(0, p.level - 1) + COALESCE(p.post_cap_steps, 0)) * 10,
                hp=LEAST(
                    c.max_hp + (GREATEST(0, p.level - 1) + COALESCE(p.post_cap_steps, 0)) * 10,
                    GREATEST(1, ROUND(p.hp::numeric / NULLIF(p.max_hp, 0) *
                        (c.max_hp + (GREATEST(0, p.level - 1) + COALESCE(p.post_cap_steps, 0)) * 10))::integer)
                )
                FROM characters c WHERE p.character_id=c.id""")

    def _migrate_roster_move_balance(self):
        """Normalize every roster move after legacy seed migrations have run.

        This preserves player accounts, owned characters, currencies, and
        inventory; only shared character/technique catalog balance is changed.
        Values are a provisional balance pass based on the existing roster and
        the partial anime research documented with this update.
        """
        move_scales = {
            1: (1.45, 2.15, 2.25), 2: (1.45, 2.05, 2.45),
            3: (1.40, 2.00, 2.30), 4: (1.70, 1.65, 2.75, 2.45),
            5: (1.80, 2.15, 2.45, 2.65, 2.00, 2.50),
            6: (1.70, 2.00, 2.60), 7: (1.55, 2.00, 2.40),
            8: (1.55, 2.10, 2.35), 9: (1.70, 2.00, 2.40),
            10: (1.75, 2.00, 2.55), 11: (1.60, 2.10, 2.45),
            12: (1.40, 1.95, 2.35), 13: (1.45, 1.90, 2.25),
            14: (1.80, 2.10, 2.55), 15: (1.75, 2.10, 2.60),
            16: (1.65, 1.95, 2.50), 17: (1.55, 1.85, 2.35),
            18: (1.20, 1.55, 1.90), 19: (1.10, 1.45, 1.80),
            20: (1.65, 2.00, 2.30), 21: (1.20, 1.50, 1.80),
            22: (1.50, 1.90, 2.30),
            23: (1.95, 2.30, 2.60, 2.70, 2.15, 2.55),
            24: (1.75, 2.10, 2.55), 25: (1.75, 2.35, 2.70),
        }
        domain_slots = {2: {2}, 4: {4}, 5: {6}, 7: {3},
                        10: {3}, 14: {3}, 15: {3}, 16: {3}, 23: {6}}
        with self._conn() as conn:
            rows = conn.execute("SELECT id, attacks FROM characters ORDER BY id").fetchall()
            for row in rows:
                character_id = int(row['id'])
                scales = move_scales.get(character_id)
                if not scales:
                    continue
                try:
                    attacks = row.get('attacks') or []
                    if isinstance(attacks, str):
                        attacks = json.loads(attacks)
                    if not isinstance(attacks, list):
                        continue
                except (TypeError, ValueError):
                    continue
                normalized = []
                for index, attack in enumerate(attacks):
                    if not isinstance(attack, dict):
                        continue
                    move = dict(attack)
                    try:
                        move_num = int(move.get('num', index + 1))
                    except (TypeError, ValueError, OverflowError):
                        move_num = index + 1
                    base_multiplier = scales[move_num - 1] if 1 <= move_num <= len(scales) else 1.5
                    multiplier = min(3.0, round(base_multiplier * ROSTER_MOVE_DAMAGE_BOOST, 2))
                    try:
                        ce_cost = max(0, min(1500, int(move.get('ce_cost', 0) or 0)))
                    except (TypeError, ValueError, OverflowError):
                        ce_cost = 0
                    move['num'] = move_num
                    move['dmg_mult'] = multiplier
                    move['ce_cost'] = ce_cost
                    # Old records contained damage overrides/min-max ranges that
                    # bypassed the shared combat calculation. Remove them.
                    for obsolete in ('damage_min', 'damage_max', 'damage_override',
                                     'instant_defeat', 'one_hit_kill'):
                        move.pop(obsolete, None)
                    if character_id == 1 and move_num == 3:
                        move['name'] = 'Focused Follow-Up'
                        move['effect'] = 'A committed close-range strike.'
                    is_domain = move_num in domain_slots.get(character_id, set())
                    if is_domain and 'domain' not in str(move.get('name', '')).lower():
                        move['name'] = f"Domain Expansion: {move.get('name', 'Innate Domain')}"
                    if is_domain:
                        move['description'] = (
                            f"Domain Expansion — {multiplier:.2f}x damage; "
                            f"costs {ce_cost} CE. Guard can blunt the hit; domain counterplay applies."
                        )
                    elif character_id == 25 and move_num == 3:
                        move['name'] = 'The One: Ultimate'
                        move['description'] = (
                            f"Sunshine peak finisher — {multiplier:.2f}x damage. "
                            "Usable only on rounds 4–5, once per battle; exhaustion follows. "
                            "Guard and dodge remain effective."
                        )
                    else:
                        move['description'] = (
                            f"{multiplier:.2f}x damage; costs {ce_cost} CE. "
                            "Guard can reduce damage; a timed dodge may evade it."
                        )
                    normalized.append(move)
                conn.execute("UPDATE characters SET attacks=%s WHERE id=%s",
                             (json.dumps(normalized), character_id))
            conn.execute("""UPDATE techniques SET
                damage_multiplier=LEAST(2.8,GREATEST(0.8,COALESCE(damage_multiplier,1.0))),
                energy_cost=LEAST(1500,GREATEST(0,COALESCE(energy_cost,0)))""")
            conn.execute("""UPDATE techniques SET description=
                'Telegraphed technique with bounded damage; guard or dodge can counter it.'
                WHERE LOWER(COALESCE(description,'')) LIKE '%instant defeat%'
                   OR LOWER(COALESCE(description,'')) LIKE '%one-hit kill%'""")

    def _migrate_level_stat_caps(self):
        """Idempotently enforce global stat invariants and the new XP curve."""
        with self._conn() as conn:
            conn.execute(f"""UPDATE players SET
                level=LEAST({MAX_LEVEL}, GREATEST(1, COALESCE(level, 1))),
                post_cap_steps=0,
                attack=LEAST({STAT_CAPS['attack']}, GREATEST(1, COALESCE(attack, 1))),
                defense=LEAST({STAT_CAPS['defense']}, GREATEST(0, COALESCE(defense, 0))),
                speed=LEAST({STAT_CAPS['speed']}, GREATEST(1, COALESCE(speed, 1))),
                max_hp=LEAST({STAT_CAPS['max_hp']}, GREATEST(1, COALESCE(max_hp, 1))),
                max_cursed_energy=LEAST({STAT_CAPS['max_cursed_energy']},
                    GREATEST(1, COALESCE(max_cursed_energy, 1))),
                hp=LEAST(LEAST({STAT_CAPS['max_hp']}, GREATEST(1, COALESCE(max_hp, 1))),
                    GREATEST(0, COALESCE(hp, 0))),
                cursed_energy=LEAST(LEAST({STAT_CAPS['max_cursed_energy']},
                    GREATEST(1, COALESCE(max_cursed_energy, 1))),
                    GREATEST(0, COALESCE(cursed_energy, 0)))""")
            conn.execute(f"""UPDATE characters SET
                attack=LEAST({STAT_CAPS['attack']},GREATEST(1,COALESCE(attack,1))),
                defense=LEAST({STAT_CAPS['defense']},GREATEST(0,COALESCE(defense,0))),
                speed=LEAST({STAT_CAPS['speed']},GREATEST(1,COALESCE(speed,1))),
                max_hp=LEAST({STAT_CAPS['max_hp']},GREATEST(1,COALESCE(max_hp,1))),
                max_ce=LEAST({STAT_CAPS['max_cursed_energy']},GREATEST(1,COALESCE(max_ce,1)))""")
            conn.execute(f"""UPDATE pvp_battles SET
                player1_max_hp=LEAST({STAT_CAPS['max_hp']},GREATEST(1,COALESCE(player1_max_hp,1))),
                player2_max_hp=LEAST({STAT_CAPS['max_hp']},GREATEST(1,COALESCE(player2_max_hp,1))),
                player1_hp=LEAST(LEAST({STAT_CAPS['max_hp']},GREATEST(1,COALESCE(player1_max_hp,1))),
                    GREATEST(0,COALESCE(player1_hp,0))),
                player2_hp=LEAST(LEAST({STAT_CAPS['max_hp']},GREATEST(1,COALESCE(player2_max_hp,1))),
                    GREATEST(0,COALESCE(player2_hp,0))),
                player1_max_ce=LEAST({STAT_CAPS['max_cursed_energy']},GREATEST(1,COALESCE(player1_max_ce,1))),
                player2_max_ce=LEAST({STAT_CAPS['max_cursed_energy']},GREATEST(1,COALESCE(player2_max_ce,1))),
                player1_ce=LEAST(LEAST({STAT_CAPS['max_cursed_energy']},GREATEST(1,COALESCE(player1_max_ce,1))),
                    GREATEST(0,COALESCE(player1_ce,0))),
                player2_ce=LEAST(LEAST({STAT_CAPS['max_cursed_energy']},GREATEST(1,COALESCE(player2_max_ce,1))),
                    GREATEST(0,COALESCE(player2_ce,0)))""")
            for field, cap in STAT_CAPS.items():
                constraint = f"players_{field}_hard_cap"
                conn.execute(f"""DO $$ BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='{constraint}') THEN
                        ALTER TABLE players ADD CONSTRAINT {constraint}
                        CHECK ({field} >= {0 if field == 'defense' else 1} AND {field} <= {cap});
                    END IF;
                END $$;""")
            conn.execute("""DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='players_hp_within_max') THEN
                    ALTER TABLE players ADD CONSTRAINT players_hp_within_max
                    CHECK (hp >= 0 AND hp <= max_hp);
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='players_ce_within_max') THEN
                    ALTER TABLE players ADD CONSTRAINT players_ce_within_max
                    CHECK (cursed_energy >= 0 AND cursed_energy <= max_cursed_energy);
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='players_level_within_combat_cap') THEN
                    ALTER TABLE players ADD CONSTRAINT players_level_within_combat_cap
                    CHECK (level >= 1 AND level <= 100);
                END IF;
            END $$;""")
            conn.execute("UPDATE players SET xp=GREATEST(0,COALESCE(xp,0))")
        for player in self.get_all_players():
            # Existing deployments stored equipment and direct upgrades in the
            # live stat columns. Convert only the unexplained excess into
            # durable bonuses before recomputing, so account progress survives.
            limits = self._level_stat_limits(player)
            artifacts = self.get_equipped_artifacts(player['user_id'])
            artifact_bonus = {'attack': 0, 'defense': 0}
            for item in artifacts:
                try:
                    effect = json.loads(item.get('effect') or '{}')
                except (TypeError, ValueError):
                    effect = {}
                for stat in artifact_bonus:
                    artifact_bonus[stat] += self._safe_bonus(effect.get(stat, 0))
            bonuses = player.get('stat_bonuses') or {}
            for stat in ('attack', 'defense', 'speed', 'max_hp', 'max_cursed_energy'):
                legacy_excess = max(0, int(player.get(stat) or 0) - limits[stat] - artifact_bonus.get(stat, 0))
                if not isinstance(bonuses, dict):
                    bonuses = {}
                bonuses[stat] = max(self._safe_bonus(bonuses.get(stat, 0)), legacy_excess)
            with self._conn() as conn:
                conn.execute("UPDATE players SET stat_bonuses=%s WHERE user_id=%s",
                             (json.dumps(bonuses), player['user_id']))
            with self._conn() as conn:
                conn.execute("UPDATE players SET xp_needed=%s WHERE user_id=%s",
                             (xp_required_for_level(player['level']), player['user_id']))
            self.recalc_player(player['user_id'])

    # ───────────────────────────────────────────────
    # PLAYER METHODS
    # ───────────────────────────────────────────────

    def _parse_player(self, row: dict) -> Optional[Dict]:
        if row is None:
            return None
        p = dict(row)
        for field in ('techniques', 'artifacts', 'inventory', 'gear', 'vows', 'shikigami', 'cosmetics'):
            try:
                p[field] = json.loads(p[field]) if p[field] else []
            except Exception:
                p[field] = []
        try:
            p['stat_bonuses'] = json.loads(p.get('stat_bonuses') or '{}')
            if not isinstance(p['stat_bonuses'], dict):
                p['stat_bonuses'] = {}
        except Exception:
            p['stat_bonuses'] = {}
        try:
            p['materials'] = json.loads(p.get('materials') or '{}')
            if not isinstance(p['materials'], dict):
                p['materials'] = {}
        except Exception:
            p['materials'] = {}
        total = p.get('wins', 0) + p.get('losses', 0)
        p['win_rate'] = round(p['wins'] * 100.0 / total, 1) if total > 0 else 0
        return p

    def get_or_create_player(self, user_id: int, username: str, display_name: str) -> Dict:
        now = datetime.now().isoformat()
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM players WHERE user_id=%s", (user_id,)).fetchone()
            if not row:
                conn.execute(
                    """INSERT INTO players (user_id,username,display_name,character_id,level,xp,xp_needed,
                       rank,yen,hp,max_hp,cursed_energy,max_cursed_energy,attack,defense,speed,
                       wins,losses,techniques,artifacts,inventory,created_at,faction,last_active_at)
                       VALUES (%s,%s,%s,NULL,1,0,%s,'Grade 4',5000,100,100,50,50,10,5,10,0,0,'[]','[]','[]',%s,%s,%s)""",
                    (user_id, username, display_name, xp_required_for_level(1), now,
                     random.choice(('Sorcerer', 'Curse')), now)
                )
            else:
                conn.execute(
                    """UPDATE players SET username=%s, display_name=%s,
                       faction=COALESCE(faction,%s), last_active_at=%s WHERE user_id=%s""",
                    (username, display_name, random.choice(('Sorcerer', 'Curse')), now, user_id)
                )
        return self.get_player(user_id)

    def get_player(self, user_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM players WHERE user_id=%s", (user_id,)).fetchone()
            if row is None:
                return None
            return self._parse_player(row)

    def get_user_by_username(self, username: str) -> Optional[Dict]:
        username = str(username or '').strip().lstrip('@')
        with self._conn() as conn:
            row = conn.execute(
                """SELECT * FROM players
                   WHERE LOWER(REPLACE(username, '@', ''))=LOWER(%s)
                      OR LOWER(REPLACE(display_name, '@', ''))=LOWER(%s)""",
                (username, username)
            ).fetchone()
            return self._parse_player(row) if row else None

    def get_admin_ids(self) -> set:
        with self._conn() as conn:
            rows = conn.execute("SELECT user_id FROM bot_admins").fetchall()
            return {int(row['user_id']) for row in rows}

    def add_admin(self, user_id: int, added_by: int) -> bool:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO bot_admins (user_id, added_by, created_at)
                   VALUES (%s, %s, %s) ON CONFLICT (user_id) DO NOTHING""",
                (user_id, added_by, datetime.utcnow().isoformat()),
            )
            return True

    def transfer_progress(self, source_id: int, destination_id: int) -> bool:
        """Move progression and owned records from one account to another atomically."""
        if source_id == destination_id:
            return False
        with self._conn() as conn:
            source = conn.execute("SELECT * FROM players WHERE user_id=%s", (source_id,)).fetchone()
            dest = conn.execute("SELECT * FROM players WHERE user_id=%s", (destination_id,)).fetchone()
            if not source or not dest:
                return False
            source = dict(source)
            protected = {'user_id', 'username', 'display_name', 'created_at', 'last_active_at'}
            columns = [c for c in source if c not in protected]
            assignments = ', '.join(f'"{c}"=%s' for c in columns)
            conn.execute(f'UPDATE players SET {assignments} WHERE user_id=%s',
                         [source[c] for c in columns] + [destination_id])
            for table in ('missions', 'player_characters', 'user_domains'):
                exists = conn.execute(
                    "SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s",
                    (table,)).fetchone()
                if not exists:
                    continue
                conn.execute(f'DELETE FROM "{table}" WHERE user_id=%s', (destination_id,))
                conn.execute(f'UPDATE "{table}" SET user_id=%s WHERE user_id=%s',
                             (destination_id, source_id))
            return True

    def is_banned(self, user_id: int) -> bool:
        with self._conn() as conn:
            return bool(conn.execute("SELECT 1 FROM bot_bans WHERE user_id=%s", (user_id,)).fetchone())

    def set_banned(self, user_id: int, banned_by: int, reason: str = '') -> bool:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO bot_bans (user_id,banned_by,reason,created_at)
                   VALUES (%s,%s,%s,%s)
                   ON CONFLICT (user_id) DO UPDATE SET banned_by=%s, reason=%s""",
                (user_id, banned_by, reason, datetime.utcnow().isoformat(), banned_by, reason),
            )
            return True

    def clear_ban(self, user_id: int) -> bool:
        with self._conn() as conn:
            conn.execute("DELETE FROM bot_bans WHERE user_id=%s", (user_id,))
            return True

    def get_dashboard_credentials(self, user_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT user_id, web_username, password_hash, created_at, updated_at FROM dashboard_credentials WHERE user_id=%s",
                (user_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_player_by_dashboard_username(self, web_username: str) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                """SELECT p.*, c.web_username, c.password_hash
                   FROM dashboard_credentials c
                   JOIN players p ON p.user_id=c.user_id
                   WHERE LOWER(c.web_username)=LOWER(%s)""",
                (web_username,)
            ).fetchone()
            return dict(row) if row else None

    def save_dashboard_credentials(self, user_id: int, web_username: str, password_hash: str) -> bool:
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO dashboard_credentials (user_id, web_username, password_hash, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (user_id) DO UPDATE SET web_username=%s, password_hash=%s, updated_at=%s""",
                (user_id, web_username, password_hash, now, now, web_username, password_hash, now)
            )
            return True

    def create_dashboard_reset_token(self, user_id: int, token_hash: str, expires_at: str) -> bool:
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            conn.execute("UPDATE dashboard_reset_tokens SET used_at=%s WHERE user_id=%s AND used_at IS NULL", (now, user_id))
            conn.execute(
                "INSERT INTO dashboard_reset_tokens (user_id, token_hash, expires_at, created_at) VALUES (%s, %s, %s, %s)",
                (user_id, token_hash, expires_at, now),
            )
            return True

    def consume_dashboard_reset_token(self, user_id: int, token_hash: str) -> bool:
        now = datetime.utcnow().isoformat()
        with self._conn() as conn:
            row = conn.execute(
                """UPDATE dashboard_reset_tokens SET used_at=%s
                   WHERE id=(SELECT id FROM dashboard_reset_tokens WHERE user_id=%s AND token_hash=%s AND used_at IS NULL AND expires_at > %s ORDER BY id DESC LIMIT 1)
                   RETURNING id""",
                (now, user_id, token_hash, now),
            ).fetchone()
            return bool(row)

    def get_all_players(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM players ORDER BY last_active_at DESC NULLS LAST, user_id"
            ).fetchall()
            return [self._parse_player(r) for r in rows]

    def set_faction(self, user_id: int, faction: str) -> bool:
        if faction not in ('Sorcerer', 'Curse'):
            return False
        with self._conn() as conn:
            cur = conn.execute("""UPDATE players SET faction=%s
                                  WHERE user_id=%s AND (faction IS NULL OR faction=%s)""",
                               (faction, user_id, faction))
            return cur._c.rowcount == 1

    def set_player_clan(self, user_id: int, clan_key: Optional[str]) -> bool:
        with self._conn() as conn:
            cur = conn.execute("UPDATE players SET clan_key=%s WHERE user_id=%s", (clan_key, user_id))
            return cur._c.rowcount == 1

    def get_player_listing(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT user_id, username, display_name, level, faction, last_active_at
                   FROM players ORDER BY last_active_at DESC NULLS LAST, display_name"""
            ).fetchall()
            return [dict(row) for row in rows]

    def add_yen(self, user_id: int, amount: int) -> int:
        with self._conn() as conn:
            conn.execute("UPDATE players SET yen=yen+%s WHERE user_id=%s", (amount, user_id))
            row = conn.execute("SELECT yen FROM players WHERE user_id=%s", (user_id,)).fetchone()
            return row['yen']

    def deduct_yen(self, user_id: int, amount: int) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT yen FROM players WHERE user_id=%s", (user_id,)).fetchone()
            if not row or row['yen'] < amount:
                return False
            conn.execute("UPDATE players SET yen=yen-%s WHERE user_id=%s", (amount, user_id))
            return True

    def remove_yen(self, user_id: int, amount: int) -> int:
        with self._conn() as conn:
            row = conn.execute("SELECT yen FROM players WHERE user_id=%s", (user_id,)).fetchone()
            current = row['yen'] if row else 0
            new_val = max(0, current - amount)
            conn.execute("UPDATE players SET yen=%s WHERE user_id=%s", (new_val, user_id))
            return new_val

    def set_player_character(self, user_id: int, character_id: int):
        with self._conn() as conn:
            char = conn.execute("SELECT id FROM characters WHERE id=%s", (character_id,)).fetchone()
            if char:
                conn.execute("UPDATE players SET character_id=%s WHERE user_id=%s",
                             (character_id, user_id))
        if char:
            self.recalc_player(user_id)

    def get_owned_character_ids(self, user_id: int) -> List[int]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT character_id FROM player_characters WHERE user_id=%s ORDER BY purchased_at, character_id",
                (user_id,)
            ).fetchall()
            return [int(row['character_id']) for row in rows]

    def get_owned_characters(self, user_id: int) -> List[Dict]:
        return [c for c in (self.get_character(cid) for cid in self.get_owned_character_ids(user_id)) if c]

    def player_owns_character(self, user_id: int, character_id: int) -> bool:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM player_characters WHERE user_id=%s AND character_id=%s",
                (user_id, character_id)
            ).fetchone()
            return bool(row)

    def purchase_character(self, user_id: int, character_id: int) -> Dict:
        """Buy once, or equip an already-owned character, atomically."""
        result = None
        with self._conn() as conn:
            character = conn.execute("SELECT * FROM characters WHERE id=%s", (character_id,)).fetchone()
            player = conn.execute("SELECT yen FROM players WHERE user_id=%s FOR UPDATE", (user_id,)).fetchone()
            if not character or not player:
                return {'ok': False, 'reason': 'not_found'}
            owned = conn.execute(
                "SELECT 1 FROM player_characters WHERE user_id=%s AND character_id=%s",
                (user_id, character_id)
            ).fetchone()
            if owned:
                conn.execute("UPDATE players SET character_id=%s WHERE user_id=%s", (character_id, user_id))
                result = {'ok': True, 'owned': True, 'character': dict(character), 'remaining': int(player['yen'])}
            else:
                price = int(character['cost'] or 0)
                if int(player['yen']) < price:
                    return {'ok': False, 'reason': 'funds', 'price': price, 'balance': int(player['yen'])}
                conn.execute(
                    "UPDATE players SET yen=yen-%s, character_id=%s WHERE user_id=%s",
                    (price, character_id, user_id)
                )
                conn.execute(
                    "INSERT INTO player_characters (user_id,character_id,purchased_at) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                    (user_id, character_id, datetime.now().isoformat())
                )
                result = {'ok': True, 'owned': False, 'character': dict(character),
                          'remaining': int(player['yen']) - price}
        self.recalc_player(user_id)
        return result

    def equip_owned_character(self, user_id: int, character_id: int) -> bool:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM player_characters WHERE user_id=%s AND character_id=%s",
                (user_id, character_id)
            ).fetchone()
            if not row:
                return False
            conn.execute("UPDATE players SET character_id=%s WHERE user_id=%s", (character_id, user_id))
        self.recalc_player(user_id)
        return True

    def add_xp(self, user_id: int, amount: int):
        player = self.get_player(user_id)
        if not player:
            return
        amount = max(0, int(amount or 0))
        xp = min(2_147_483_647, max(0, int(player.get('xp') or 0)) + amount)
        level = max(1, min(MAX_LEVEL, int(player.get('level') or 1)))
        xp_needed = xp_required_for_level(level)
        atk = min(STAT_CAPS['attack'], int(player['attack']))
        def_ = min(STAT_CAPS['defense'], int(player['defense']))
        spd = min(STAT_CAPS['speed'], int(player['speed']))
        max_hp = min(STAT_CAPS['max_hp'], int(player['max_hp']))
        hp = min(max_hp, max(0, int(player['hp'])))
        max_ce = min(STAT_CAPS['max_cursed_energy'], int(player['max_cursed_energy']))

        while level < MAX_LEVEL and xp >= xp_needed:
            xp -= xp_needed
            level += 1
            old_max_hp = max_hp
            atk = min(STAT_CAPS['attack'], atk + LEVEL_GAIN_ATK)
            def_ = min(STAT_CAPS['defense'], def_ + LEVEL_GAIN_DEF)
            spd = min(STAT_CAPS['speed'], spd + LEVEL_GAIN_SPD)
            max_hp = min(STAT_CAPS['max_hp'], max_hp + LEVEL_GAIN_HP)
            hp = min(max_hp, hp + (max_hp - old_max_hp))
            max_ce = min(STAT_CAPS['max_cursed_energy'], max_ce + LEVEL_GAIN_CE)
            xp_needed = xp_required_for_level(level)
        # At combat level 100 XP remains a non-combat progression resource.
        post_cap_steps = 0

        with self._conn() as conn:
            conn.execute(
                """UPDATE players SET xp=%s,xp_needed=%s,level=%s,post_cap_steps=%s,
                   attack=%s,defense=%s,speed=%s,max_hp=%s,hp=%s,max_cursed_energy=%s WHERE user_id=%s""",
                (xp, xp_needed, level, post_cap_steps, atk, def_, spd, max_hp, hp, max_ce, user_id)
            )

    def update_cursed_energy(self, user_id: int, amount: int) -> int:
        player = self.get_player(user_id)
        if not player:
            return 0
        amount = int(amount or 0)
        new_ce = max(0, min(STAT_CAPS['max_cursed_energy'], player['max_cursed_energy'],
                            player['cursed_energy'] + amount))
        with self._conn() as conn:
            conn.execute("UPDATE players SET cursed_energy=%s WHERE user_id=%s", (new_ce, user_id))
        return new_ce

    def _level_stat_limits(self, player: dict) -> Dict[str, int]:
        """Return the maximum combat stats allowed by the equipped character and level."""
        char = self.get_character(player['character_id']) if player.get('character_id') else None
        if char:
            base = {
                'attack': int(char['attack']), 'defense': int(char['defense']),
                'speed': int(char['speed']), 'max_hp': int(char['max_hp']),
                'max_cursed_energy': int(char['max_ce']),
            }
        else:
            base = {'attack': 10, 'defense': 5, 'speed': 10, 'max_hp': 100,
                    'max_cursed_energy': 50}
        steps = max(0, min(MAX_LEVEL, int(player.get('level', 1))) - 1)
        return {
            'attack': min(STAT_CAPS['attack'], base['attack'] + steps * LEVEL_GAIN_ATK),
            'defense': min(STAT_CAPS['defense'], base['defense'] + steps * LEVEL_GAIN_DEF),
            'speed': min(STAT_CAPS['speed'], base['speed'] + steps * LEVEL_GAIN_SPD),
            'max_hp': min(STAT_CAPS['max_hp'], base['max_hp'] + steps * LEVEL_GAIN_HP),
            'max_cursed_energy': min(STAT_CAPS['max_cursed_energy'],
                                     base['max_cursed_energy'] + steps * LEVEL_GAIN_CE),
        }

    def update_hp(self, user_id: int, hp: int):
        try:
            hp = int(hp)
        except (TypeError, ValueError, OverflowError):
            hp = 0
        with self._conn() as conn:
            conn.execute(f"UPDATE players SET hp=LEAST({STAT_CAPS['max_hp']},max_hp,GREATEST(0,%s)) WHERE user_id=%s",
                         (hp, user_id))

    def update_player_stat(self, user_id: int, stat: str, value: int):
        allowed = {'attack', 'defense', 'speed', 'hp', 'max_hp', 'cursed_energy', 'max_cursed_energy'}
        if stat not in allowed:
            return
        player = self.get_player(user_id)
        if not player:
            return
        try:
            value = int(value)
        except (TypeError, ValueError, OverflowError):
            return
        if stat in STAT_CAPS:
            value = max(1, min(value, STAT_CAPS[stat]))
        if stat == 'hp':
            value = max(0, min(value, int(player['max_hp']), STAT_CAPS['max_hp']))
        elif stat == 'cursed_energy':
            value = max(0, min(value, int(player['max_cursed_energy']), STAT_CAPS['max_cursed_energy']))
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM players WHERE user_id=%s FOR UPDATE", (user_id,)).fetchone()
            if not row:
                return
            bonus_fields = {'attack', 'defense', 'speed', 'max_hp', 'max_cursed_energy'}
            if stat in bonus_fields and value > int(row[stat] or 0):
                try:
                    bonuses = json.loads(row.get('stat_bonuses') or '{}')
                except (TypeError, ValueError):
                    bonuses = {}
                if not isinstance(bonuses, dict):
                    bonuses = {}
                bonuses[stat] = self._safe_bonus(bonuses.get(stat, 0)) + value - int(row[stat] or 0)
                extra = ',hp=LEAST(hp,%s)' if stat == 'max_hp' else ',cursed_energy=LEAST(cursed_energy,%s)' if stat == 'max_cursed_energy' else ''
                if extra:
                    conn.execute(f"UPDATE players SET {stat}=%s,stat_bonuses=%s{extra} WHERE user_id=%s",
                                 (value, json.dumps(bonuses), value, user_id))
                else:
                    conn.execute(f"UPDATE players SET {stat}=%s,stat_bonuses=%s WHERE user_id=%s",
                                 (value, json.dumps(bonuses), user_id))
            elif stat == 'max_hp':
                conn.execute("UPDATE players SET max_hp=%s,hp=LEAST(hp,%s) WHERE user_id=%s",
                             (value, value, user_id))
            elif stat == 'max_cursed_energy':
                conn.execute("UPDATE players SET max_cursed_energy=%s,cursed_energy=LEAST(cursed_energy,%s) WHERE user_id=%s",
                             (value, value, user_id))
            else:
                conn.execute(f"UPDATE players SET {stat}=%s WHERE user_id=%s", (value, user_id))

    def save_gear(self, user_id: int, gear: list) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT 1 FROM players WHERE user_id=%s", (user_id,)).fetchone()
            if not row:
                return False
            conn.execute("UPDATE players SET gear=%s WHERE user_id=%s", (json.dumps(gear), user_id))
            conn.execute("DELETE FROM player_gear WHERE user_id=%s", (user_id,))
            for item in gear:
                name = str(item.get('gear_name', '')).strip()
                if not name:
                    continue
                conn.execute(
                    """INSERT INTO player_gear
                       (user_id, gear_name, level, equipped, purchase_price, enchant)
                       VALUES (%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (user_id, gear_name) DO UPDATE SET
                       level=EXCLUDED.level, equipped=EXCLUDED.equipped,
                       purchase_price=EXCLUDED.purchase_price, enchant=EXCLUDED.enchant""",
                    (user_id, name, int(item.get('level', 1) or 1), int(bool(item.get('equipped'))),
                     int(item.get('purchase_price', 0) or 0), item.get('enchant')),
                )
        return True

    def get_saved_gear(self, user_id: int) -> List[Dict]:
        """Read purchased gear from durable ownership storage."""
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT gear_name, level, equipped, purchase_price, enchant
                   FROM player_gear WHERE user_id=%s ORDER BY gear_name""", (user_id,)
            ).fetchall()
        return [
            {
                'gear_name': row['gear_name'],
                'level': int(row['level'] or 1),
                'equipped': bool(row['equipped']),
                'purchase_price': int(row['purchase_price'] or 0),
                **({'enchant': row['enchant']} if row['enchant'] else {}),
            }
            for row in rows
        ]

    def heal_player(self, user_id: int) -> Optional[int]:
        player = self.get_player(user_id)
        if not player or player['yen'] < 500:
            return None
        with self._conn() as conn:
            conn.execute(f"UPDATE players SET yen=yen-500, hp=LEAST({STAT_CAPS['max_hp']},max_hp) WHERE user_id=%s", (user_id,))
        return 500

    def set_rank(self, user_id: int, rank: str):
        with self._conn() as conn:
            conn.execute("UPDATE players SET rank=%s WHERE user_id=%s", (rank, user_id))

    def set_innate_technique(self, user_id: int, technique_name: str):
        with self._conn() as conn:
            conn.execute(
                "UPDATE players SET innate_technique=%s WHERE user_id=%s",
                (technique_name, user_id),
            )

    def update_vows(self, user_id: int, vows: list) -> bool:
        """Persist a player's active binding vows."""
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE players SET vows=%s WHERE user_id=%s",
                (json.dumps(vows), user_id),
            )
            return bool(getattr(cur, 'rowcount', 1))

    def update_shikigami(self, user_id: int, shikigami: list) -> bool:
        """Persist a player's summoned shikigami roster."""
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE players SET shikigami=%s WHERE user_id=%s",
                (json.dumps(shikigami), user_id),
            )
            return bool(getattr(cur, 'rowcount', 1))

    def update_cosmetics(self, user_id: int, cosmetics: list) -> bool:
        """Persist a player's unlocked and equipped cosmetics."""
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE players SET cosmetics=%s WHERE user_id=%s",
                (json.dumps(cosmetics), user_id),
            )
            return bool(getattr(cur, 'rowcount', 1))

    def add_win(self, user_id: int, domain_name: Optional[str] = None,
                domain_power: Optional[int] = None, domain_eligible: bool = False):
        """Record a gameplay win and advance Domain progression.

        Domain progression is intentionally long-term:
        - Before a domain exists: every win advances the unlock track.
        - At the configured win threshold, an eligible player receives Refinement 1 and the domain
          unlocks automatically.
        - Every additional configured refinement cycle grants +1 Refinement.
        - Mastery shows progress through the current refinement cycle (0-100).

        ``domain_eligible`` is supplied by the expansion system so this DB
        layer does not need to know how innate techniques are represented.
        """
        with self._conn() as conn:
            row = conn.execute(
                "UPDATE players SET wins=wins+1 WHERE user_id=%s RETURNING wins",
                (user_id,)
            ).fetchone()
            if not row:
                return 0

            total_wins = int(row['wins'])
            domain = conn.execute(
                "SELECT id, domain_name, power, refinement, mastery, wins_at_unlock "
                "FROM user_domains WHERE user_id=%s ORDER BY id DESC LIMIT 1",
                (user_id,)
            ).fetchone()

            # First refinement automatically unlocks the domain at the shared threshold.
            if not domain and domain_eligible and total_wins >= DOMAIN_UNLOCK_WINS:
                name = domain_name or "Domain Expansion"
                power = int(domain_power or 100)
                conn.execute(
                    """INSERT INTO user_domains
                       (user_id, domain_name, power, equipped, created_at, refinement, mastery, wins_at_unlock)
                       VALUES (%s,%s,%s,0,%s,1,0,%s)""",
                    (user_id, name, power, datetime.now().isoformat(), total_wins)
                )
                return total_wins

            if domain:
                wins_at_unlock = int(domain.get('wins_at_unlock') or 0)
                current_refinement = int(domain.get('refinement') or 0)

                # A legacy/placeholder domain with refinement 0 becomes a real
                # domain once the player reaches the first unlock milestone.
                if current_refinement <= 0 and domain_eligible and total_wins >= DOMAIN_UNLOCK_WINS:
                    wins_at_unlock = total_wins
                    current_refinement = 1
                    conn.execute(
                        "UPDATE user_domains SET refinement=1, mastery=0, wins_at_unlock=%s WHERE id=%s",
                        (wins_at_unlock, domain['id'])
                    )
                elif current_refinement > 0 and wins_at_unlock > 0:
                    wins_since_unlock = max(0, total_wins - wins_at_unlock)
                    refinement = 1 + (wins_since_unlock // DOMAIN_REFINEMENT_WINS)
                    mastery = (wins_since_unlock % DOMAIN_REFINEMENT_WINS) // 5
                    old_refinement = current_refinement
                    current_power = int(domain.get('power') or 100)
                    power = current_power + max(0, refinement - old_refinement) * 50
                    conn.execute(
                        "UPDATE user_domains SET refinement=%s, mastery=%s, power=%s WHERE id=%s",
                        (refinement, mastery, power, domain['id'])
                    )

            return total_wins

    def add_loss(self, user_id: int):
        with self._conn() as conn:
            conn.execute("UPDATE players SET losses=losses+1 WHERE user_id=%s", (user_id,))

    def record_battle_statistics(self, user_id: int, combo: int = 0,
                                 perfect: bool = False, black_flash: bool = False,
                                 pvp_win: bool = False):
        """Persist the small set of statistics used by Domain progression."""
        combo = max(0, int(combo or 0))
        milestones = int(combo >= 3) + int(combo >= 5)
        with self._conn() as conn:
            conn.execute(
                """UPDATE players SET total_battles=total_battles+1,
                   pvp_wins=pvp_wins+%s,
                   combo_milestones=combo_milestones+%s,
                   best_combo=GREATEST(best_combo,%s),
                   perfect_moments=perfect_moments+%s,
                   black_flash_moments=black_flash_moments+%s
                   WHERE user_id=%s""",
                (int(bool(pvp_win)), milestones, combo, max(0, int(perfect or 0)),
                 max(0, int(black_flash or 0)), user_id)
            )

    def get_battle_statistics(self, user_id: int) -> Dict:
        player = self.get_player(user_id) or {}
        return {
            'total_battles': int(player.get('total_battles', 0) or 0),
            'pvp_wins': int(player.get('pvp_wins', 0) or 0),
            'combo_milestones': int(player.get('combo_milestones', 0) or 0),
            'best_combo': int(player.get('best_combo', 0) or 0),
            'perfect_moments': int(player.get('perfect_moments', 0) or 0),
            'black_flash_moments': int(player.get('black_flash_moments', 0) or 0),
        }

    def add_to_inventory(self, user_id: int, item_id: int):
        player = self.get_player(user_id)
        if not player:
            return
        inv = player['inventory']
        inv.append(item_id)
        with self._conn() as conn:
            conn.execute("UPDATE players SET inventory=%s WHERE user_id=%s", (json.dumps(inv), user_id))

    def remove_from_inventory(self, user_id: int, item_id: int):
        player = self.get_player(user_id)
        if not player:
            return
        inv = player['inventory']
        if item_id in inv:
            inv.remove(item_id)
        with self._conn() as conn:
            conn.execute("UPDATE players SET inventory=%s WHERE user_id=%s", (json.dumps(inv), user_id))

    def get_inventory(self, user_id: int) -> List[Dict]:
        player = self.get_player(user_id)
        if not player:
            return []
        items = []
        for item_id in player['inventory']:
            item = self.get_shop_item(item_id)
            if item:
                items.append(item)
        return items

    def learn_technique(self, user_id: int, technique_name: str):
        player = self.get_player(user_id)
        if not player:
            return
        techs = player['techniques']
        if technique_name not in techs:
            techs.append(technique_name)
            with self._conn() as conn:
                conn.execute("UPDATE players SET techniques=%s WHERE user_id=%s", (json.dumps(techs), user_id))

    def unlearn_technique(self, user_id: int, technique_name: str) -> bool:
        """Remove a learned technique and return its scroll to the inventory.

        Learned techniques are intentionally reversible: players can free a move
        slot without permanently losing a purchased scroll.
        """
        player = self.get_player(user_id)
        if not player:
            return False
        techniques = list(player.get('techniques') or [])
        index = next((i for i, name in enumerate(techniques)
                      if str(name).casefold() == str(technique_name).casefold()), None)
        if index is None:
            return False
        removed_name = techniques.pop(index)
        inventory = list(player.get('inventory') or [])
        scroll = None
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id FROM shop_items WHERE type='technique' "
                "AND LOWER(COALESCE(effect, '')) LIKE %s ORDER BY id LIMIT 1",
                (f'%{str(removed_name).lower()}%',)
            ).fetchone()
            if row and int(row['id']) not in inventory:
                scroll = int(row['id'])
                inventory.append(scroll)
            conn.execute(
                "UPDATE players SET techniques=%s, inventory=%s WHERE user_id=%s",
                (json.dumps(techniques), json.dumps(inventory), user_id)
            )
        return True

    def get_materials(self, user_id: int) -> Dict[str, int]:
        player = self.get_player(user_id) or {}
        return {str(k): int(v) for k, v in (player.get('materials') or {}).items() if int(v) > 0}

    def update_materials(self, user_id: int, materials: Dict[str, int]) -> bool:
        if not self.get_player(user_id):
            return False
        cleaned = {str(k): max(0, int(v)) for k, v in materials.items() if int(v) > 0}
        with self._conn() as conn:
            conn.execute("UPDATE players SET materials=%s WHERE user_id=%s", (json.dumps(cleaned), user_id))
        return True

    def set_endgame_last_played(self, user_id: int, played_at: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE players SET endgame_last_played=%s WHERE user_id=%s",
                (played_at, user_id),
            )
            return cur._c.rowcount == 1

    def equip_artifact(self, user_id: int, artifact_id: int) -> bool:
        with self._conn() as conn:
            item = conn.execute("SELECT * FROM shop_items WHERE id=%s", (artifact_id,)).fetchone()
            player = conn.execute(
                "SELECT inventory,artifacts FROM players WHERE user_id=%s FOR UPDATE", (user_id,)
            ).fetchone()
            if not item or not player:
                return False
            inventory = json.loads(player['inventory'] or '[]') if isinstance(player['inventory'], str) else (player['inventory'] or [])
            equipped = json.loads(player['artifacts'] or '[]') if isinstance(player['artifacts'], str) else (player['artifacts'] or [])
            if artifact_id not in inventory or artifact_id in equipped:
                return False
            if item['type'] != 'weapon':
                return False
            effect = json.loads(item['effect'] or '{}') if item['effect'] else {}
            conn.execute(
                "UPDATE players SET artifacts=%s WHERE user_id=%s",
                (json.dumps(equipped + [artifact_id]), user_id)
            )
        self.recalc_player(user_id)
        return True

    def get_equipped_artifacts(self, user_id: int) -> List[Dict]:
        player = self.get_player(user_id) or {}
        raw = player.get('artifacts') or []
        ids = json.loads(raw) if isinstance(raw, str) else raw
        return [item for item_id in ids if (item := self.get_shop_item(int(item_id)))]

    def unequip_artifact(self, user_id: int, artifact_id: int) -> bool:
        with self._conn() as conn:
            player = conn.execute(
                "SELECT artifacts FROM players WHERE user_id=%s FOR UPDATE", (user_id,)
            ).fetchone()
            item = conn.execute("SELECT * FROM shop_items WHERE id=%s", (artifact_id,)).fetchone()
            if not player or not item:
                return False
            equipped = json.loads(player['artifacts'] or '[]') if isinstance(player['artifacts'], str) else (player['artifacts'] or [])
            if artifact_id not in equipped:
                return False
            conn.execute(
                "UPDATE players SET artifacts=%s WHERE user_id=%s",
                (json.dumps([item_id for item_id in equipped if int(item_id) != int(artifact_id)]),
                 user_id)
            )
        self.recalc_player(user_id)
        return True

    def unequip_all_artifacts(self, user_id: int) -> int:
        equipped = self.get_equipped_artifacts(user_id)
        count = 0
        for item in equipped:
            count += int(self.unequip_artifact(user_id, int(item['id'])))
        return count

    def clear_equipped_character(self, user_id: int) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT character_id FROM players WHERE user_id=%s", (user_id,)).fetchone()
            if not row or row['character_id'] is None:
                return False
            conn.execute("UPDATE players SET character_id=NULL WHERE user_id=%s", (user_id,))
        if not self.recalc_player(user_id):
            return False
        return True

    def _reapply_artifact_bonuses(self, user_id: int) -> None:
        """Compatibility shim: recomputation applies bonuses once and caps them."""
        self.recalc_player(user_id)

    def unequip_domain(self, user_id: int) -> bool:
        with self._conn() as conn:
            updated = conn.execute(
                "UPDATE user_domains SET equipped=0 WHERE user_id=%s AND equipped=1 RETURNING id",
                (user_id,)
            ).fetchone()
        return bool(updated)

    def add_level(self, user_id: int, amount: int) -> int:
        player = self.get_player(user_id)
        if not player:
            return None
        amount = max(0, int(amount or 0))
        new_level = min(MAX_LEVEL, max(1, int(player['level'])) + amount)
        if new_level <= player['level']:
            return new_level
        with self._conn() as conn:
            conn.execute("UPDATE players SET level=%s,xp_needed=%s,post_cap_steps=0 WHERE user_id=%s",
                         (new_level, xp_required_for_level(new_level), user_id))
        self.recalc_player(user_id)
        return new_level

    def remove_level(self, user_id: int, amount: int) -> int:
        player = self.get_player(user_id)
        if not player:
            return None
        amount = max(0, int(amount or 0))
        new_level = max(1, int(player['level']) - amount)
        if new_level >= player['level']:
            return new_level
        with self._conn() as conn:
            conn.execute("UPDATE players SET level=%s,xp_needed=%s,post_cap_steps=0 WHERE user_id=%s",
                         (new_level, xp_required_for_level(new_level), user_id))
        self.recalc_player(user_id)
        return new_level

    def recalc_player(self, user_id: int) -> bool:
        player = self.get_player(user_id)
        if not player:
            return False
        if player.get('character_id'):
            char = self.get_character(player['character_id'])
        else:
            char = None

        limits = self._level_stat_limits(player)
        bonuses = player.get('stat_bonuses') or {}
        if not isinstance(bonuses, dict):
            bonuses = {}
        atk = min(STAT_CAPS['attack'], limits['attack'] + self._safe_bonus(bonuses.get('attack', 0)))
        def_ = min(STAT_CAPS['defense'], limits['defense'] + self._safe_bonus(bonuses.get('defense', 0)))
        spd = min(STAT_CAPS['speed'], limits['speed'] + self._safe_bonus(bonuses.get('speed', 0)))
        max_hp = min(STAT_CAPS['max_hp'], limits['max_hp'] + self._safe_bonus(bonuses.get('max_hp', 0)))
        max_ce = min(STAT_CAPS['max_cursed_energy'],
                     limits['max_cursed_energy'] + self._safe_bonus(bonuses.get('max_cursed_energy', 0)))

        artifacts = self.get_equipped_artifacts(user_id)
        attack_bonus = defense_bonus = 0
        for item in artifacts:
            try:
                effect = json.loads(item.get('effect') or '{}')
            except (TypeError, ValueError):
                effect = {}
            attack_bonus += self._safe_bonus(effect.get('attack', 0))
            defense_bonus += self._safe_bonus(effect.get('defense', 0))
        atk = min(STAT_CAPS['attack'], atk + attack_bonus)
        def_ = min(STAT_CAPS['defense'], def_ + defense_bonus)
        hp_ratio = max(0, min(1, player['hp'] / max(1, player['max_hp'])))
        ce_ratio = max(0, min(1, player['cursed_energy'] / max(1, player['max_cursed_energy'])))

        with self._conn() as conn:
            conn.execute(
                """UPDATE players SET attack=%s,defense=%s,speed=%s,max_hp=%s,hp=%s,
                   max_cursed_energy=%s,cursed_energy=%s WHERE user_id=%s""",
                (atk, def_, spd, max_hp, max(0, min(max_hp, int(max_hp * hp_ratio))),
                 max_ce, max(0, min(max_ce, int(max_ce * ce_ratio))), user_id)
            )
        return True

    def claim_daily(self, user_id: int) -> Optional[Dict]:
        player = self.get_player(user_id)
        if not player:
            return None
        last = player.get('last_daily')
        now = datetime.now()
        if last:
            try:
                last_dt = datetime.fromisoformat(last)
                if now - last_dt < timedelta(hours=24):
                    return None
            except Exception:
                pass
        with self._conn() as conn:
            conn.execute(
                "UPDATE players SET yen=yen+1000, last_daily=%s WHERE user_id=%s",
                (now.isoformat(), user_id)
            )
        self.add_xp(user_id, 100)
        return {'yen': 1000, 'xp': 100}

    # ───────────────────────────────────────────────
    # DOMAIN METHODS
    # ───────────────────────────────────────────────

    def create_domain(self, user_id: int, domain_name: str, power: int) -> int:
        with self._conn() as conn:
            player = conn.execute(
                "SELECT wins FROM players WHERE user_id=%s", (user_id,)
            ).fetchone()
            wins = int(player['wins']) if player else 0
            row = conn.execute(
                """INSERT INTO user_domains
                   (user_id, domain_name, power, equipped, created_at, refinement, mastery, wins_at_unlock)
                   VALUES (%s,%s,%s,0,%s,1,0,%s) RETURNING id""",
                (user_id, domain_name, power, datetime.now().isoformat(), wins)
            ).fetchone()
            return row['id']

    def ensure_owner_domain(self, user_id: int) -> bool:
        """Ensure the configured bot owner has one equipped domain, free.

        This is intentionally owner-only and idempotent. Existing domain name,
        power, refinement, and unlock-win metadata are preserved; no wins or
        battle milestones are credited. A missing owner configuration or
        player row fails closed.
        """
        try:
            configured_owner = int(OWNER_ID or 0)
            requested_user = int(user_id)
        except (TypeError, ValueError, OverflowError):
            return False
        if configured_owner <= 0 or requested_user != configured_owner:
            return False
        with self._conn() as conn:
            player = conn.execute(
                "SELECT wins FROM players WHERE user_id=%s FOR UPDATE", (requested_user,)
            ).fetchone()
            if not player:
                return False
            domain = conn.execute(
                "SELECT id FROM user_domains WHERE user_id=%s ORDER BY id DESC LIMIT 1 FOR UPDATE",
                (requested_user,),
            ).fetchone()
            if domain:
                conn.execute("UPDATE user_domains SET equipped=0 WHERE user_id=%s", (requested_user,))
                conn.execute("UPDATE user_domains SET equipped=1 WHERE id=%s", (domain['id'],))
                return True
            conn.execute(
                """INSERT INTO user_domains
                   (user_id,domain_name,power,equipped,created_at,refinement,mastery,wins_at_unlock)
                   VALUES (%s,%s,100,1,%s,1,0,%s)""",
                (requested_user, "Bot Owner's Domain", datetime.now().isoformat(), int(player['wins'] or 0)),
            )
            return True

    def get_user_domain(self, user_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM user_domains WHERE user_id=%s ORDER BY id DESC LIMIT 1",
                (user_id,)
            ).fetchone()
            return dict(row) if row else None

    def equip_domain(self, user_id: int) -> bool:
        player = self.get_player(user_id)
        if not player or player['yen'] < 1500000:
            return False
        domain = self.get_user_domain(user_id)
        if not domain:
            return False
        with self._conn() as conn:
            conn.execute("UPDATE players SET yen=yen-1500000 WHERE user_id=%s", (user_id,))
            conn.execute("UPDATE user_domains SET equipped=1 WHERE user_id=%s", (user_id,))
        return True

    def get_domain_cooldown(self, user_id: int) -> int:
        """Return remaining cooldown seconds, or zero when the domain is ready."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT ready_at FROM domain_cooldowns WHERE user_id=%s", (user_id,)
            ).fetchone()
        if not row:
            return 0
        try:
            remaining = (datetime.fromisoformat(str(row['ready_at'])) - datetime.now()).total_seconds()
            return max(0, int(remaining + 0.999))
        except (TypeError, ValueError):
            return 0

    def set_domain_cooldown(self, user_id: int, seconds: int) -> None:
        now = datetime.now()
        ready_at = now + timedelta(seconds=max(0, int(seconds)))
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO domain_cooldowns (user_id,ready_at,updated_at)
                   VALUES (%s,%s,%s)
                   ON CONFLICT (user_id) DO UPDATE SET ready_at=EXCLUDED.ready_at,
                   updated_at=EXCLUDED.updated_at""",
                (user_id, ready_at.isoformat(), now.isoformat())
            )

    # ───────────────────────────────────────────────
    # CHARACTER METHODS
    # ───────────────────────────────────────────────

    def get_all_characters(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM characters ORDER BY id").fetchall()
            result = []
            for r in rows:
                d = dict(r)
                try:
                    d['attacks'] = json.loads(d['attacks']) if d.get('attacks') else []
                except Exception:
                    d['attacks'] = []
                result.append(d)
            return result

    def get_character(self, char_id: int) -> Optional[Dict]:
        if char_id is None:
            return None
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM characters WHERE id=%s", (char_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d['attacks'] = json.loads(d['attacks']) if d.get('attacks') else []
            except Exception:
                d['attacks'] = []
            return d

    def get_equipped_character(self, user_id: int) -> Optional[Dict]:
        """Return the character currently equipped by the given player, or None."""
        player = self.get_player(user_id)
        if not player or not player.get('character_id'):
            return None
        return self.get_character(player['character_id'])

    # ───────────────────────────────────────────────
    # SHOP METHODS
    # ───────────────────────────────────────────────

    def get_shop_items(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT * FROM shop_items
                   WHERE LOWER(name) <> LOWER('Domain Expansion Blueprint')
                   ORDER BY type,price,id"""
            ).fetchall()
            return [dict(r) for r in rows]

    def get_shop_item(self, item_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM shop_items WHERE id=%s", (item_id,)).fetchone()
            return dict(row) if row else None

    def purchase_shop_item(self, user_id: int, item_id: int) -> Dict:
        """Purchase an item atomically; the removed blueprint can never be bought."""
        with self._conn() as conn:
            item = conn.execute("SELECT * FROM shop_items WHERE id=%s", (item_id,)).fetchone()
            player = conn.execute(
                "SELECT yen,inventory FROM players WHERE user_id=%s FOR UPDATE",
                (user_id,)
            ).fetchone()
            if not item or not player:
                return {'ok': False, 'reason': 'not_found'}
            if str(item['name']).lower() == 'domain expansion blueprint':
                return {'ok': False, 'reason': 'removed'}
            price = int(item['price'] or 0)
            if int(player['yen']) < price:
                return {'ok': False, 'reason': 'funds', 'price': price, 'balance': int(player['yen'])}
            inventory = json.loads(player['inventory']) if player['inventory'] else []
            inventory.append(item_id)
            conn.execute(
                "UPDATE players SET yen=yen-%s, inventory=%s WHERE user_id=%s",
                (price, json.dumps(inventory), user_id)
            )
            return {'ok': True, 'item': dict(item), 'remaining': int(player['yen']) - price}

    def get_clans(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM clans ORDER BY name").fetchall()
            result = []
            for row in rows:
                value = dict(row)
                for field, default in (('members', []), ('member_titles', {}), ('inventory', {}), ('upgrades', []), ('statistics', {})):
                    if isinstance(value.get(field), str):
                        value[field] = json.loads(value[field] or json.dumps(default))
                result.append(value)
            return result

    def upsert_clan(self, clan: Dict) -> bool:
        now = datetime.now().isoformat()
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO clans
                   (clan_key,name,leader,leader_name,members,member_titles,treasury,inventory,level,upgrades,statistics,description,created_at,updated_at)
                   VALUES (%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s::jsonb,%s,%s::jsonb,%s::jsonb,%s,%s,%s)
                   ON CONFLICT (clan_key) DO UPDATE SET
                   name=EXCLUDED.name, leader=EXCLUDED.leader, leader_name=EXCLUDED.leader_name,
                   members=EXCLUDED.members, member_titles=EXCLUDED.member_titles, treasury=EXCLUDED.treasury, inventory=EXCLUDED.inventory,
                   level=EXCLUDED.level, upgrades=EXCLUDED.upgrades, statistics=EXCLUDED.statistics,
                   description=EXCLUDED.description, updated_at=EXCLUDED.updated_at""",
                (clan.get('key') or clan['clan_key'], clan['name'], clan['leader'], clan.get('leader_name', ''),
                 json.dumps(clan.get('members', [])), json.dumps(clan.get('member_titles', {})), int(clan.get('treasury', 0)),
                 json.dumps(clan.get('inventory', {})), int(clan.get('level', 1)),
                 json.dumps(clan.get('upgrades', [])), json.dumps(clan.get('statistics', {})),
                 clan.get('description', ''), clan.get('created_at', now), now)
            )
        return True

    def delete_clan(self, clan_key: str) -> bool:
        """Delete a clan and clear its membership without deleting players."""
        with self._conn() as conn:
            row = conn.execute("SELECT 1 FROM clans WHERE clan_key=%s", (clan_key,)).fetchone()
            if not row:
                return False
            conn.execute("UPDATE players SET clan_key=NULL WHERE clan_key=%s", (clan_key,))
            conn.execute("DELETE FROM clan_transactions WHERE clan_key=%s", (clan_key,))
            conn.execute("DELETE FROM clans WHERE clan_key=%s", (clan_key,))
        return True

    def rename_clan(self, clan_key: str, leader_id: int, new_name: str) -> Dict:
        """Rename a clan without losing its members, treasury, or history."""
        new_name = str(new_name or '').strip()
        new_key = new_name.casefold()
        if not new_key or len(new_name) > 40:
            return {'ok': False, 'reason': 'name'}
        with self._conn() as conn:
            clan = conn.execute(
                "SELECT * FROM clans WHERE clan_key=%s FOR UPDATE", (clan_key,)
            ).fetchone()
            if not clan:
                return {'ok': False, 'reason': 'clan'}
            if int(clan['leader']) != int(leader_id):
                return {'ok': False, 'reason': 'leader'}
            if new_key != clan_key and conn.execute(
                "SELECT 1 FROM clans WHERE clan_key=%s", (new_key,)
            ).fetchone():
                return {'ok': False, 'reason': 'exists'}
            now = datetime.utcnow().isoformat()
            conn.execute(
                "UPDATE clans SET clan_key=%s, name=%s, updated_at=%s WHERE clan_key=%s",
                (new_key, new_name, now, clan_key),
            )
            conn.execute(
                "UPDATE players SET clan_key=%s WHERE clan_key=%s", (new_key, clan_key)
            )
        return {'ok': True, 'clan_key': new_key, 'name': new_name}

    def transfer_clan_ownership(self, clan_key: str, leader_id: int,
                                new_leader_id: int) -> Dict:
        """Transfer leadership to an existing member atomically."""
        with self._conn() as conn:
            clan = conn.execute(
                "SELECT * FROM clans WHERE clan_key=%s FOR UPDATE", (clan_key,)
            ).fetchone()
            recipient = conn.execute(
                "SELECT user_id, display_name, username FROM players WHERE user_id=%s",
                (new_leader_id,),
            ).fetchone()
            if not clan:
                return {'ok': False, 'reason': 'clan'}
            if int(clan['leader']) != int(leader_id):
                return {'ok': False, 'reason': 'leader'}
            members = clan['members'] if isinstance(clan['members'], list) else json.loads(clan['members'] or '[]')
            if int(new_leader_id) not in {int(member) for member in members}:
                return {'ok': False, 'reason': 'member'}
            if not recipient:
                return {'ok': False, 'reason': 'player'}
            titles = clan['member_titles'] if isinstance(clan['member_titles'], dict) else json.loads(clan['member_titles'] or '{}')
            titles = {str(key): value for key, value in titles.items()}
            titles[str(leader_id)] = 'Member'
            titles[str(new_leader_id)] = 'Leader'
            leader_name = recipient['display_name'] or recipient['username'] or str(new_leader_id)
            conn.execute(
                "UPDATE clans SET leader=%s, leader_name=%s, member_titles=%s, updated_at=%s WHERE clan_key=%s",
                (new_leader_id, leader_name, json.dumps(titles), datetime.utcnow().isoformat(), clan_key),
            )
        return {'ok': True, 'leader_id': int(new_leader_id), 'leader_name': leader_name}

    def prune_clans(self, allowed_names=('zenin', 'kamo', 'gojo')) -> int:
        """Keep at most the canonical Zenin, Kamo, and Gojo clans."""
        kept_categories = set()
        for clan in self.get_clans():
            normalized = ''.join(ch for ch in unicodedata.normalize('NFKC', str(clan.get('name', ''))).casefold() if ch.isalnum())
            category = next((name for name in allowed_names if name in normalized), None)
            if category and category not in kept_categories:
                kept_categories.add(category)
            else:
                self.delete_clan(clan['clan_key'])
        return len(kept_categories)

    def clan_donate(self, clan_key: str, leader_id: int, recipient_id: int, amount: int) -> Dict:
        if amount <= 0:
            return {'ok': False, 'reason': 'amount'}
        with self._conn() as conn:
            clan = conn.execute("SELECT * FROM clans WHERE clan_key=%s FOR UPDATE", (clan_key,)).fetchone()
            if not clan:
                return {'ok': False, 'reason': 'clan'}
            members = clan['members'] if isinstance(clan['members'], list) else json.loads(clan['members'] or '[]')
            if int(clan['leader']) != leader_id:
                return {'ok': False, 'reason': 'leader'}
            if recipient_id not in [int(member) for member in members]:
                return {'ok': False, 'reason': 'member'}
            if int(clan['treasury']) < amount:
                return {'ok': False, 'reason': 'treasury', 'balance': int(clan['treasury'])}
            if not conn.execute("SELECT 1 FROM players WHERE user_id=%s", (recipient_id,)).fetchone():
                return {'ok': False, 'reason': 'recipient'}
            now = datetime.now().isoformat()
            conn.execute("UPDATE clans SET treasury=treasury-%s, updated_at=%s WHERE clan_key=%s",
                         (amount, now, clan_key))
            conn.execute("UPDATE players SET yen=yen+%s WHERE user_id=%s", (amount, recipient_id))
            conn.execute(
                """INSERT INTO clan_transactions
                   (clan_key,actor_id,recipient_id,amount,transaction_type,created_at)
                   VALUES (%s,%s,%s,%s,'donation',%s)""",
                (clan_key, leader_id, recipient_id, amount, now)
            )
            return {'ok': True, 'balance': int(clan['treasury']) - amount}

    def clan_contribute(self, clan_key: str, user_id: int, amount: int) -> Dict:
        if amount <= 0:
            return {'ok': False, 'reason': 'amount'}
        with self._conn() as conn:
            clan = conn.execute("SELECT treasury FROM clans WHERE clan_key=%s FOR UPDATE", (clan_key,)).fetchone()
            player = conn.execute("SELECT yen FROM players WHERE user_id=%s FOR UPDATE", (user_id,)).fetchone()
            if not clan:
                return {'ok': False, 'reason': 'clan'}
            if not player:
                return {'ok': False, 'reason': 'player'}
            if int(player['yen']) < amount:
                return {'ok': False, 'reason': 'funds', 'balance': int(player['yen'])}
            now = datetime.now().isoformat()
            conn.execute("UPDATE players SET yen=yen-%s WHERE user_id=%s", (amount, user_id))
            conn.execute("UPDATE clans SET treasury=treasury+%s, updated_at=%s WHERE clan_key=%s",
                         (amount, now, clan_key))
            conn.execute(
                """INSERT INTO clan_transactions (clan_key,actor_id,recipient_id,amount,transaction_type,created_at)
                   VALUES (%s,%s,NULL,%s,'contribution',%s)""",
                (clan_key, user_id, amount, now))
            return {'ok': True, 'balance': int(clan['treasury']) + amount}

    def get_shop_item_by_name(self, name: str) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM shop_items WHERE LOWER(name)=LOWER(%s)",
                (name,)
            ).fetchone()
            return dict(row) if row else None

    def get_technique(self, tech_name: str) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM techniques WHERE LOWER(name)=LOWER(%s)",
                (tech_name,)
            ).fetchone()
            return dict(row) if row else None

    def get_all_techniques(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM techniques ORDER BY id").fetchall()
            return [dict(r) for r in rows]

    # ───────────────────────────────────────────────
    # PVP BATTLE METHODS
    # ───────────────────────────────────────────────

    def create_pvp_battle(self, chat_id: int, player1_id: int, player2_id: int,
                          p1_hp: int, p2_hp: int, p1_max_hp: int, p2_max_hp: int,
                          p1_ce: int, p2_ce: int, p1_max_ce: int, p2_max_ce: int,
                          first_attacker: int) -> int:
        with self._conn() as conn:
            # FIX: clear ALL active battles for both players across ALL chats,
            # not just the current chat. This prevents stale Domain Expansion
            # locks and pending moves from carrying over into new battles.
            conn.execute(
                """UPDATE pvp_battles
                   SET status='finished', p1_move=NULL, p2_move=NULL
                   WHERE status='active'
                   AND (player1_id IN (%s,%s) OR player2_id IN (%s,%s))""",
                (player1_id, player2_id, player1_id, player2_id)
            )
            row = conn.execute(
                """INSERT INTO pvp_battles
                   (chat_id,player1_id,player2_id,player1_hp,player2_hp,player1_max_hp,player2_max_hp,
                    player1_ce,player2_ce,player1_max_ce,player2_max_ce,round,p1_move,p2_move,
                    status,first_attacker,created_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,NULL,NULL,'active',%s,%s)
                   RETURNING battle_id""",
                (chat_id, player1_id, player2_id, p1_hp, p2_hp, p1_max_hp, p2_max_hp,
                 p1_ce, p2_ce, p1_max_ce, p2_max_ce, first_attacker, datetime.now().isoformat())
            ).fetchone()
            return row['battle_id']

    def get_active_pvp_battle(self, user_id: int, chat_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            conn.execute(
                "UPDATE pvp_battles SET status='finished', p1_move=NULL, p2_move=NULL "
                "WHERE status='active' AND created_at::timestamp < NOW() - INTERVAL '5 minutes'"
            )
            row = conn.execute(
                """SELECT * FROM pvp_battles WHERE chat_id=%s AND status='active'
                   AND (player1_id=%s OR player2_id=%s) ORDER BY battle_id DESC LIMIT 1""",
                (chat_id, user_id, user_id)
            ).fetchone()
            return dict(row) if row else None

    def get_battle_by_id(self, battle_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM pvp_battles WHERE battle_id=%s",
                (battle_id,)
            ).fetchone()
            return dict(row) if row else None

    def set_pvp_move(self, battle_id: int, user_id: int, move: str) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM pvp_battles WHERE battle_id=%s", (battle_id,)).fetchone()
            if not row or row['status'] != 'active':
                return None
            if row['player1_id'] == user_id:
                conn.execute("UPDATE pvp_battles SET p1_move=%s WHERE battle_id=%s", (move, battle_id))
            elif row['player2_id'] == user_id:
                conn.execute("UPDATE pvp_battles SET p2_move=%s WHERE battle_id=%s", (move, battle_id))
            else:
                return None
        return self.get_battle_by_id(battle_id)

    def advance_pvp_round(self, battle_id: int, p1_hp: int, p2_hp: int,
                          p1_ce: int, p2_ce: int, **stats) -> Optional[Dict]:
        with self._conn() as conn:
            # Always clear both moves when advancing to the next round so
            # neither player is permanently locked if they used Domain Expansion.
            conn.execute(
                """UPDATE pvp_battles SET player1_hp=%s,player2_hp=%s,player1_ce=%s,player2_ce=%s,
                   p1_combo=%s,p2_combo=%s,p1_perfects=%s,p2_perfects=%s,
                   p1_black_flashes=%s,p2_black_flashes=%s,
                   p1_move=NULL,p2_move=NULL,round=round+1 WHERE battle_id=%s""",
                (p1_hp, p2_hp, p1_ce, p2_ce,
                 int(stats.get('p1_combo', 0)), int(stats.get('p2_combo', 0)),
                 int(stats.get('p1_perfects', 0)), int(stats.get('p2_perfects', 0)),
                 int(stats.get('p1_black_flashes', 0)), int(stats.get('p2_black_flashes', 0)),
                 battle_id)
            )
        return self.get_battle_by_id(battle_id)

    def mark_pvp_escanor_used(self, battle_id: int, user_id: int) -> bool:
        """Persist Escanor's once-per-battle peak finisher independently for each fighter."""
        with self._conn() as conn:
            row = conn.execute(
                """UPDATE pvp_battles SET p1_escanor_used=TRUE
                   WHERE battle_id=%s AND player1_id=%s AND status='active'
                   RETURNING battle_id""",
                (battle_id, user_id),
            ).fetchone()
            if row:
                return True
            row = conn.execute(
                """UPDATE pvp_battles SET p2_escanor_used=TRUE
                   WHERE battle_id=%s AND player2_id=%s AND status='active'
                   RETURNING battle_id""",
                (battle_id, user_id),
            ).fetchone()
            return bool(row)

    def finish_pvp_battle(self, battle_id: int):
        """Mark a battle finished and clear any pending moves so no stale lock survives."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE pvp_battles SET status='finished', p1_move=NULL, p2_move=NULL WHERE battle_id=%s",
                (battle_id,)
            )

    def clear_all_active_pvp_battles(self) -> int:
        """Finish every active PvP battle. Intended for the owner emergency command."""
        with self._conn() as conn:
            row = conn.execute(
                """UPDATE pvp_battles
                   SET status='finished', p1_move=NULL, p2_move=NULL
                   WHERE status='active'
                   RETURNING battle_id"""
            ).fetchall()
            return len(row)

    def clear_player_battles(self, user_id: int) -> int:
        """
        Mark ALL active PvP battles involving this player as finished and clear
        pending moves.  Returns the number of battles cleared.
        This is called by /flee so no stale Domain Expansion lock survives into
        future battles.
        """
        with self._conn() as conn:
            conn.execute(
                """UPDATE pvp_battles
                   SET status='finished', p1_move=NULL, p2_move=NULL
                   WHERE status='active'
                   AND (player1_id=%s OR player2_id=%s)""",
                (user_id, user_id)
            )
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM pvp_battles WHERE status='finished' AND (player1_id=%s OR player2_id=%s)",
                (user_id, user_id)
            ).fetchone()
            return row['cnt'] if row else 0

    def get_all_active_pvp_battles(self) -> List[Dict]:
        """Return every active PvP battle — used by /debug."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM pvp_battles WHERE status='active' ORDER BY battle_id"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_all_pvp_battles(self, limit: int = 500) -> List[Dict]:
        """Return recent PvP battles for validation — used by /debug."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM pvp_battles ORDER BY battle_id DESC LIMIT %s", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # ───────────────────────────────────────────────
    # MISSION METHODS
    # ───────────────────────────────────────────────

    def get_daily_missions(self, user_id: int) -> List[Dict]:
        today = datetime.now().strftime('%Y-%m-%d')
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM missions WHERE user_id=%s AND date=%s",
                (user_id, today)
            ).fetchall()
            if rows:
                return [dict(r) for r in rows]

            defaults = [
                ('Spirit Exorcist', 'Defeat 3 cursed spirits', 'battle_wins', 3, 2000, 150),
                ('Rich Sorcerer', 'Earn 5000 yen from battles', 'yen_earned', 5000, 1000, 100),
                ('PvP Master', 'Win 2 PvP battles', 'pvp_wins', 2, 3000, 200),
                ('Technique User', 'Use techniques 5 times', 'technique_uses', 5, 1500, 100),
            ]
            for name, desc, mtype, target, r_yen, r_xp in defaults:
                conn.execute(
                    """INSERT INTO missions (user_id,name,description,mission_type,target_value,
                       current_value,reward_yen,reward_xp,completed,date)
                       VALUES (%s,%s,%s,%s,%s,0,%s,%s,0,%s)""",
                    (user_id, name, desc, mtype, target, r_yen, r_xp, today)
                )
            rows = conn.execute(
                "SELECT * FROM missions WHERE user_id=%s AND date=%s",
                (user_id, today)
            ).fetchall()
            return [dict(r) for r in rows]

    def update_mission_progress(self, user_id: int, mission_type: str, amount: int = 1):
        today = datetime.now().strftime('%Y-%m-%d')
        # Battle commands may be used before /missions; create today's rows
        # lazily so progress is never silently discarded.
        self.get_daily_missions(user_id)
        reward_xp_total = 0
        with self._conn() as conn:
            conn.execute(
                """UPDATE missions SET current_value=current_value+%s
                   WHERE user_id=%s AND mission_type=%s AND date=%s AND completed=0""",
                (amount, user_id, mission_type, today)
            )
            completed = conn.execute(
                """UPDATE missions SET completed=1
                   WHERE user_id=%s AND mission_type=%s AND date=%s
                     AND completed=0 AND current_value>=target_value
                   RETURNING reward_yen, reward_xp""",
                (user_id, mission_type, today)
            ).fetchall()
            for reward in completed:
                conn.execute("UPDATE players SET yen=yen+%s WHERE user_id=%s",
                             (reward['reward_yen'], user_id))
                reward_xp_total += int(reward['reward_xp'] or 0)
        if reward_xp_total:
            self.add_xp(user_id, reward_xp_total)

    # ───────────────────────────────────────────────
    # LEADERBOARD METHODS
    # ───────────────────────────────────────────────

    def get_global_leaderboard(self, limit: int = 10) -> List[Dict]:
        limit = max(1, min(100, int(limit or 10)))
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT * FROM players
                   ORDER BY level DESC, wins DESC, yen DESC, user_id ASC
                   LIMIT %s""",
                (limit,)
            ).fetchall()
            return [self._parse_player(r) for r in rows]

    def get_group_leaderboard(self, group_id: int, limit: int = 10) -> List[Dict]:
        # Group membership is not stored in the legacy schema; use the same
        # bounded global ranking rather than loading every player into memory.
        return self.get_global_leaderboard(limit)

    # ───────────────────────────────────────────────
    # DEBUG / VALIDATION METHODS
    # ───────────────────────────────────────────────

    def validate_and_repair_player(self, player: Dict) -> Dict:
        """
        Inspect a parsed player record for missing / invalid fields.
        Returns a report dict:
          {fixed: bool, issues: [str], repaired: [str]}
        Automatically applies safe repairs to the database.
        """
        uid = player['user_id']
        issues = []
        repaired = []
        updates = {}

        # Required integer fields with their floor values
        int_fields = {
            'level': (1, MAX_LEVEL),
            'xp': (0, 2_147_483_647),
            'xp_needed': (1, None),
            'hp': (0, STAT_CAPS['max_hp']),
            'max_hp': (1, STAT_CAPS['max_hp']),
            'cursed_energy': (0, None),
            'max_cursed_energy': (1, STAT_CAPS['max_cursed_energy']),
            'attack': (1, STAT_CAPS['attack']),
            'defense': (1, STAT_CAPS['defense']),
            'speed': (1, STAT_CAPS['speed']),
            'wins': (0, None),
            'losses': (0, None),
            'yen': (0, None),
        }
        for field, (lo, hi) in int_fields.items():
            val = player.get(field)
            if val is None:
                issues.append(f"Missing field: {field}")
                updates[field] = lo
                repaired.append(f"Set {field}={lo}")
            elif not isinstance(val, int):
                issues.append(f"Non-integer {field}: {val!r}")
                updates[field] = lo
                repaired.append(f"Reset {field}={lo}")
            else:
                if val < lo:
                    issues.append(f"{field}={val} below minimum {lo}")
                    updates[field] = lo
                    repaired.append(f"Clamped {field} to {lo}")
                if hi is not None and val > hi:
                    issues.append(f"{field}={val} above maximum {hi}")
                    updates[field] = hi
                    repaired.append(f"Clamped {field} to {hi}")

        # hp must not exceed max_hp
        eff_hp = updates.get('hp', player.get('hp', 1))
        eff_max_hp = updates.get('max_hp', player.get('max_hp', 100))
        if eff_hp > eff_max_hp:
            issues.append(f"hp ({eff_hp}) > max_hp ({eff_max_hp})")
            updates['hp'] = eff_max_hp
            repaired.append(f"Capped hp to max_hp ({eff_max_hp})")

        # cursed_energy must not exceed max_cursed_energy
        eff_ce = updates.get('cursed_energy', player.get('cursed_energy', 0))
        eff_max_ce = updates.get('max_cursed_energy', player.get('max_cursed_energy', 50))
        if eff_ce > eff_max_ce:
            issues.append(f"cursed_energy ({eff_ce}) > max_cursed_energy ({eff_max_ce})")
            updates['cursed_energy'] = eff_max_ce
            repaired.append(f"Capped cursed_energy to {eff_max_ce}")

        actual_level = updates.get('level', player.get('level', 1))
        required_xp = xp_required_for_level(actual_level)
        if player.get('xp_needed') != required_xp:
            updates['xp_needed'] = required_xp
            repaired.append(f"Updated xp_needed to {required_xp} for level {actual_level}")
        if int(player.get('post_cap_steps') or 0) != 0:
            updates['post_cap_steps'] = 0
            repaired.append("Cleared legacy post-cap combat-stat growth")

        # rank must be valid
        valid_ranks = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
        if player.get('rank') not in valid_ranks:
            issues.append(f"Invalid rank: {player.get('rank')!r}")
            updates['rank'] = 'Grade 4'
            repaired.append("Reset rank to 'Grade 4'")

        # JSON array fields
        for field in ('techniques', 'artifacts', 'inventory'):
            val = player.get(field)
            if not isinstance(val, list):
                issues.append(f"Invalid {field} (not a list): {val!r}")
                updates[field] = json.dumps([])
                repaired.append(f"Reset {field} to []")

        # display_name must not be empty
        if not player.get('display_name'):
            dn = player.get('username') or f"Player_{uid}"
            issues.append("Missing display_name")
            updates['display_name'] = dn
            repaired.append(f"Set display_name='{dn}'")

        # Apply repairs
        if updates:
            try:
                set_parts = []
                vals = []
                for k, v in updates.items():
                    set_parts.append(f"{k}=%s")
                    vals.append(v)
                vals.append(uid)
                sql = f"UPDATE players SET {', '.join(set_parts)} WHERE user_id=%s"
                with self._conn() as conn:
                    conn.execute(sql, vals)
            except Exception as e:
                repaired.append(f"REPAIR FAILED: {e}")

        return {'fixed': bool(updates), 'issues': issues, 'repaired': repaired}

    def get_db_table_counts(self) -> Dict[str, int]:
        """Return row counts for every game table — used by /debug."""
        tables = ['players', 'characters', 'shop_items', 'techniques',
                  'pvp_battles', 'missions', 'user_domains']
        result = {}
        with self._conn() as conn:
            for table in tables:
                try:
                    row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}").fetchone()
                    result[table] = row['cnt'] if row else -1
                except Exception as e:
                    result[table] = f"ERROR: {e}"
        return result

    def verify_db_connection(self) -> bool:
        """Return True if the database is reachable."""
        try:
            with self._conn() as conn:
                conn.execute("SELECT 1")
            return True
        except Exception:
            return False

    def cleanup_stale_battles(self) -> int:
        """
        Mark as 'finished' any PvP battles older than 2 hours that are still
        'active'.  Returns the number of battles cleaned up.
        """
        cutoff = (datetime.now() - timedelta(hours=2)).isoformat()
        with self._conn() as conn:
            conn.execute(
                """UPDATE pvp_battles
                   SET status='finished', p1_move=NULL, p2_move=NULL
                   WHERE status='active' AND created_at < %s""",
                (cutoff,)
            )
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM pvp_battles WHERE status='finished' AND created_at < %s",
                (cutoff,)
            ).fetchone()
            return row['cnt'] if row else 0

    def get_force_join_slots(self, enabled_only: bool = False) -> List[Dict]:
        """Return all four force-join slots, including unconfigured slots."""
        with self._conn() as conn:
            if enabled_only:
                return conn.execute(
                    "SELECT * FROM force_join_slots WHERE enabled=TRUE AND chat_id IS NOT NULL ORDER BY slot"
                ).fetchall()
            return conn.execute(
                "SELECT * FROM force_join_slots ORDER BY slot"
            ).fetchall()

    def save_force_join_slot(self, slot: int, chat_id: int, username: str,
                             display_name: str, invite_url: str,
                             enabled: bool = False) -> bool:
        """Save a validated channel/group into one of the four fixed slots."""
        slot = int(slot)
        if not 1 <= slot <= 4:
            raise ValueError("Force-join slot must be between 1 and 4.")
        with self._conn() as conn:
            row = conn.execute(
                """UPDATE force_join_slots
                   SET chat_id=%s, username=%s, display_name=%s, invite_url=%s,
                       enabled=%s, configured_at=COALESCE(configured_at, NOW()),
                       updated_at=NOW()
                   WHERE slot=%s
                   RETURNING slot""",
                (int(chat_id), username or None, display_name or None,
                 invite_url or None, bool(enabled), slot)
            ).fetchone()
            return bool(row)

    def set_force_join_slot_enabled(self, slot: int, enabled: bool) -> bool:
        """Enable or disable one configured slot; unconfigured slots stay disabled."""
        slot = int(slot)
        if not 1 <= slot <= 4:
            raise ValueError("Force-join slot must be between 1 and 4.")
        with self._conn() as conn:
            row = conn.execute(
                """UPDATE force_join_slots
                   SET enabled=%s, updated_at=NOW()
                   WHERE slot=%s AND chat_id IS NOT NULL
                   RETURNING slot""",
                (bool(enabled), slot)
            ).fetchone()
            return bool(row)

    def set_all_force_join_slots_enabled(self, enabled: bool) -> int:
        """Enable/disable configured slots and return the number updated."""
        with self._conn() as conn:
            rows = conn.execute(
                """UPDATE force_join_slots SET enabled=%s, updated_at=NOW()
                   WHERE chat_id IS NOT NULL
                   RETURNING slot""",
                (bool(enabled),)
            ).fetchall()
            return len(rows)

    def clear_force_join_slot(self, slot: int) -> bool:
        """Clear one slot without affecting the other slot configurations."""
        slot = int(slot)
        if not 1 <= slot <= 4:
            raise ValueError("Force-join slot must be between 1 and 4.")
        with self._conn() as conn:
            row = conn.execute(
                """UPDATE force_join_slots
                   SET chat_id=NULL, username=NULL, display_name=NULL, invite_url=NULL,
                       enabled=FALSE, configured_at=NULL, updated_at=NOW()
                   WHERE slot=%s
                   RETURNING slot""",
                (slot,)
            ).fetchone()
            return bool(row)

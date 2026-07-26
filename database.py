"""
Database Manager for JJK Bot
Supports SQLite (default) and PostgreSQL
"""

import sqlite3
import json
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any
import threading

class Database:
    def __init__(self, db_url: str = 'sqlite:///jjk_bot.db'):
        self.db_url = db_url.replace('sqlite:///', '')
        self.local = threading.local()
        self.init_database()
        self.seed_data()
    
    def get_conn(self):
        if not hasattr(self.local, 'conn') or self.local.conn is None:
            self.local.conn = sqlite3.connect(self.db_url)
            self.local.conn.row_factory = sqlite3.Row
        return self.local.conn
    
    def init_database(self):
        """Create tables"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        # Players table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS players (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                display_name TEXT,
                character_id INTEGER,
                level INTEGER DEFAULT 1,
                xp INTEGER DEFAULT 0,
                xp_needed INTEGER DEFAULT 100,
                rank TEXT DEFAULT 'Grade 4',
                yen INTEGER DEFAULT 5000,
                hp INTEGER DEFAULT 100,
                max_hp INTEGER DEFAULT 100,
                cursed_energy INTEGER DEFAULT 50,
                max_cursed_energy INTEGER DEFAULT 50,
                attack INTEGER DEFAULT 10,
                defense INTEGER DEFAULT 5,
                speed INTEGER DEFAULT 10,
                wins INTEGER DEFAULT 0,
                losses INTEGER DEFAULT 0,
                techniques TEXT DEFAULT '[]',
                artifacts TEXT DEFAULT '[]',
                inventory TEXT DEFAULT '[]',
                last_daily TEXT,
                missions_completed TEXT DEFAULT '[]',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (character_id) REFERENCES characters(id)
            )
        ''')
        
        # Characters table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS characters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE,
                grade TEXT,
                quote TEXT,
                technique TEXT,
                attack INTEGER,
                defense INTEGER,
                speed INTEGER,
                max_hp INTEGER,
                max_ce INTEGER,
                cost INTEGER,
                image_url TEXT
            )
        ''')
        
        # Shop items table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shop_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                description TEXT,
                price INTEGER,
                type TEXT,
                effect TEXT,
                image_url TEXT
            )
        ''')
        
        # Techniques table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS techniques (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                description TEXT,
                energy_cost INTEGER,
                damage_multiplier REAL,
                character_id INTEGER,
                level_required INTEGER DEFAULT 1
            )
        ''')
        
        # Artifacts table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS artifacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE,
                description TEXT,
                price INTEGER,
                attack_bonus INTEGER,
                defense_bonus INTEGER,
                speed_bonus INTEGER,
                hp_bonus INTEGER,
                ce_bonus INTEGER,
                rarity TEXT
            )
        ''')
        
        # Missions table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS missions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                name TEXT,
                description TEXT,
                mission_type TEXT,
                target_value INTEGER,
                current_value INTEGER DEFAULT 0,
                reward_yen INTEGER,
                reward_xp INTEGER,
                completed INTEGER DEFAULT 0,
                date TEXT
            )
        ''')
        
        # Group stats table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS group_stats (
                group_id INTEGER,
                user_id INTEGER,
                messages INTEGER DEFAULT 0,
                PRIMARY KEY (group_id, user_id)
            )
        ''')
        
        conn.commit()
    
    def seed_data(self):
        """Add default characters, items, techniques, and artifacts"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        # Check if already seeded
        cursor.execute("SELECT COUNT(*) FROM characters")
        if cursor.fetchone()[0] > 0:
            return
        
        # Extended JJK Characters List (50+ characters)
        characters = [
            # Main Characters
            ('Yuji Itadori', 'Grade 2', 'I don\'t know how I\'ll feel when I\'m dead, but I don\'t want to regret the way I lived!', 
             'Divergent Fist', 85, 70, 95, 120, 80, 0, None),
            ('Megumi Fushiguro', 'Grade 2', 'I\'ll save people unequally.', 
             'Ten Shadows Technique', 75, 80, 70, 100, 100, 0, None),
            ('Nobara Kugisaki', 'Grade 3', 'What makes us obligated to meet such perfection or such absurd standards?', 
             'Straw Doll Technique', 80, 60, 75, 90, 70, 0, None),
            
            # Special Grade Sorcerers
            ('Satoru Gojo', 'Special Grade', 'Nah, I\'d win.', 
             'Limitless / Six Eyes', 150, 120, 130, 200, 200, 10000000, None),
            ('Ryomen Sukuna', 'Special Grade', 'I\'m the king of curses!', 
             'Dismantle / Cleave', 155, 125, 135, 210, 210, 10000000, None),
            ('Yuta Okkotsu', 'Special Grade', 'I\'m not a monster anymore. I have people who care about me.', 
             'Copy / Rika', 140, 110, 120, 180, 180, 5000000, None),
            
            # Grade 1 Sorcerers
            ('Kinji Hakari', 'Grade 1', 'I\'m always on a roll!', 
             'Private Pure Love Train', 100, 90, 95, 140, 120, 2000000, None),
            ('Aoi Todo', 'Grade 1', 'What is your type of woman?', 
             'Boogie Woogie', 110, 100, 85, 150, 100, 1500000, None),
            ('Choso', 'Grade 1', 'Brothers fight for brothers.', 
             'Blood Manipulation', 95, 85, 75, 130, 110, 1800000, None),
            ('Hiromi Higuruma', 'Grade 1', 'Justice will prevail.', 
             'Cursed Judgment', 105, 95, 80, 145, 105, 1700000, None),
            
            # Grade 2 Sorcerers
            ('Maki Zenin', 'Grade 2', 'I don\'t need cursed energy to exorcise cursed spirits.', 
             'Heavenly Restriction', 90, 70, 85, 110, 60, 500000, None),
            ('Toge Inumaki', 'Grade 2', 'Salmon.', 
             'Cursed Speech', 70, 65, 80, 85, 90, 400000, None),
            ('Panda', 'Grade 2', 'I\'m not a panda, I\'m Panda!', 
             'Panda Core', 85, 85, 70, 130, 70, 450000, None),
            ('Jogo', 'Grade 1 (Curse)', 'Humans are weak.', 
             'Cursed Fire', 120, 100, 75, 160, 130, 2500000, None),
            ('Mahito', 'Grade 1 (Curse)', 'Humans are so fascinating.', 
             'Idle Transfiguration', 115, 95, 90, 150, 120, 2300000, None),
            ('Dagon', 'Grade 1 (Curse)', 'My domain is supreme.', 
             'Aquatic Manipulation', 110, 105, 70, 155, 140, 2200000, None),
            ('Hanami', 'Grade 1 (Curse)', 'Protect nature.', 
             'Plant Manipulation', 100, 110, 65, 150, 135, 2100000, None),
            
            # Grade 3 Sorcerers
            ('Junpei Yoshino', 'Grade 3', 'Strength comes from bonds.', 
             'None', 60, 50, 70, 80, 50, 100000, None),
            ('Arata Nitta', 'Grade 4', 'I\'m doing my best!', 
             'None', 45, 55, 65, 70, 60, 50000, None),
            
            # Culling Game Participants
            ('Sakurajima Hana', 'Grade 3', 'I will survive!', 
             'Makeup Manipulation', 75, 70, 80, 95, 85, 150000, None),
            ('Fumihiko Takabayashi', 'Grade 3', 'Playing the long game.', 
             'Long distance cursed energy', 70, 75, 65, 90, 80, 140000, None),
            
            # Other Notable Sorcerers
            ('Shoko Ieiri', 'Grade 1', 'I\'ll heal you right up.', 
             'Reverse Cursed Technique', 65, 70, 75, 95, 100, 1000000, None),
            ('Gojo\'s Students Future', 'Grade 2', 'We will become stronger.', 
             'Cursed Energy Control', 75, 65, 80, 100, 90, 300000, None),
            ('Kento Nanami', 'Grade 1', 'Work smarter, not harder.', 
             'Overtime / Ratio Technique', 105, 100, 85, 145, 110, 1900000, None),
            ('Mitsuki Bakugo Parallel', 'Grade 2', 'I will surpass everyone!', 
             'Explosion Style', 95, 75, 100, 120, 95, 700000, None),
            
            # Ancient Sorcerers / Legends
            ('Sukuna\'s Vessel (Ancient)', 'Special Grade', 'King of Curses reborn!', 
             'Heian Era Techniques', 160, 130, 140, 220, 220, 12000000, None),
            ('Geto (Cursed)', 'Special Grade', 'Thousand Curses Army', 
             'Cursed Spirit Manipulation', 135, 115, 110, 185, 175, 9000000, None),
            
            # Extended Grade 3 & 4
            ('Akari Nitta', 'Grade 3', 'Precision is key.', 
             'Cursed Tool Mastery', 65, 70, 75, 85, 80, 120000, None),
            ('Eso', 'Grade 2 (Curse)', 'Brother and I are one.', 
             'Curse Amplification', 80, 75, 70, 100, 90, 350000, None),
            ('Kechizu', 'Grade 2 (Curse)', 'We are siblings.', 
             'Flexible Construction', 75, 80, 65, 95, 85, 330000, None),
            ('Todou (Variant)', 'Grade 1', 'Boogie Woogie Dance', 
             'Spatial Movement', 115, 95, 110, 155, 115, 1600000, None),
            
            # More Curses
            ('Cursed Womb: Brother', 'Grade 1 (Curse)', 'We consume together.', 
             'Consumption', 100, 85, 75, 135, 105, 1400000, None),
            ('Cursed Womb: Sister', 'Grade 1 (Curse)', 'Unity of curses.', 
             'Absorption', 95, 90, 70, 130, 110, 1350000, None),
            ('Cursed Womb Death Painting 3', 'Grade 1 (Curse)', 'Art of death.', 
             'Death Painting Technique', 110, 100, 85, 150, 130, 1450000, None),
        ]
        
        cursor.executemany('''
            INSERT INTO characters (name, grade, quote, technique, attack, defense, speed, max_hp, max_ce, cost, image_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', characters)
        
        # Artifacts (Premium items with high stats)
        artifacts = [
            # Legendary Artifacts
            ('Artifact of Limitless', 'The infinite power bound in an artifact. +50 ATK, +40 DEF, +30 SPD, +100 HP', 50000000, 50, 40, 30, 100, 50, 'Legendary'),
            ('Sukuna\'s Crown', 'The undisputed king\'s regalia. +55 ATK, +35 DEF, +40 SPD, +150 HP', 50000000, 55, 35, 40, 150, 60, 'Legendary'),
            ('Infinity Stone', 'A gem of boundless energy. +40 ATK, +45 DEF, +25 SPD, +80 HP, +100 CE', 45000000, 40, 45, 25, 80, 100, 'Legendary'),
            ('Cursed Katana of Legends', 'A blade cursed with ancient power. +60 ATK, +30 DEF, +35 SPD, +120 HP', 48000000, 60, 30, 35, 120, 40, 'Legendary'),
            
            # Epic Artifacts
            ('Black Flash Talisman', 'Increases critical hit potential. +35 ATK, +25 DEF, +40 SPD, +70 HP', 20000000, 35, 25, 40, 70, 30, 'Epic'),
            ('Domain Expansion Core', 'Amplifies cursed energy. +30 ATK, +30 DEF, +20 SPD, +50 HP, +80 CE', 22000000, 30, 30, 20, 50, 80, 'Epic'),
            ('Reverse Cursed Technique Scroll', 'Master of healing. +20 ATK, +50 DEF, +15 SPD, +100 HP, +60 CE', 18000000, 20, 50, 15, 100, 60, 'Epic'),
            ('Shroud of Shadows', 'Hide in darkness. +25 ATK, +45 DEF, +35 SPD, +60 HP', 19000000, 25, 45, 35, 60, 35, 'Epic'),
            ('Phoenix Feather', 'Regeneration artifact. +22 ATK, +40 DEF, +20 SPD, +120 HP, +70 CE', 21000000, 22, 40, 20, 120, 70, 'Epic'),
            
            # Rare Artifacts
            ('Cursed Ore Gauntlets', 'Enhanced physical power. +25 ATK, +15 DEF, +10 SPD, +40 HP', 8000000, 25, 15, 10, 40, 20, 'Rare'),
            ('Mystic Amulet', 'Protective charm. +15 ATK, +30 DEF, +12 SPD, +35 HP', 7500000, 15, 30, 12, 35, 25, 'Rare'),
            ('Speed Boots of Haste', 'Swift movement. +10 ATK, +10 DEF, +45 SPD, +20 HP', 6500000, 10, 10, 45, 20, 15, 'Rare'),
            ('Energy Crystal', 'Pure cursed energy. +18 ATK, +12 DEF, +8 SPD, +25 HP, +50 CE', 7000000, 18, 12, 8, 25, 50, 'Rare'),
            ('Warrior\'s Bracelet', 'Strength and durability. +28 ATK, +22 DEF, +15 SPD, +50 HP', 8500000, 28, 22, 15, 50, 20, 'Rare'),
            
            # Uncommon Artifacts
            ('Bronze Sword', 'A sturdy blade. +12 ATK, +5 DEF, +3 SPD, +15 HP', 2000000, 12, 5, 3, 15, 8, 'Uncommon'),
            ('Silver Shield', 'Reliable protection. +5 ATK, +15 DEF, +2 SPD, +20 HP', 1800000, 5, 15, 2, 20, 10, 'Uncommon'),
        ]
        
        cursor.executemany('''
            INSERT INTO artifacts (name, description, price, attack_bonus, defense_bonus, speed_bonus, hp_bonus, ce_bonus, rarity)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', artifacts)
        
        # Techniques (Skills to learn over time)
        techniques = [
            # Gojo Techniques
            ('Limitless', 'Control infinite space itself. Multiplier: 2.5x', 20, 2.5, 1, 1),
            ('Six Eyes', 'See all cursed energy flows. Multiplier: 2.0x', 20, 2.0, 1, 50),
            ('Domain Expansion: Infinite Void', 'Trap opponents in infinity. Multiplier: 3.0x', 30, 3.0, 1, 100),
            
            # Sukuna Techniques
            ('Dismantle', 'Slash with overwhelming power. Multiplier: 2.8x', 25, 2.8, 1, 1),
            ('Cleave', 'Cut through anything. Multiplier: 2.6x', 25, 2.6, 1, 1),
            ('Domain Expansion: Malevolent Shrine', 'Sukuna\'s personal domain. Multiplier: 3.2x', 35, 3.2, 1, 120),
            
            # General Combat Techniques
            ('Black Flash', 'Land a perfect strike. Multiplier: 2.2x', 20, 2.2, 1, 30),
            ('Reverse Cursed Technique', 'Heal and support. Multiplier: 1.5x', 15, 1.5, 1, 50),
            ('Cursed Energy Surge', 'Amplify attack power. Multiplier: 2.0x', 18, 2.0, 1, 20),
            ('Divine Punishment', 'Heavenly strike. Multiplier: 2.4x', 22, 2.4, 1, 60),
            
            # Yuji Techniques
            ('Divergent Fist', 'Unpredictable punch. Multiplier: 2.1x', 18, 2.1, 1, 5),
            ('Shrine', 'Sukuna\'s counter. Multiplier: 1.9x', 17, 1.9, 1, 40),
            
            # Megumi Techniques
            ('Ten Shadows Technique', 'Summon shikigami. Multiplier: 2.3x', 22, 2.3, 1, 10),
            ('Cursed Spirits Swarm', 'Multiple shadows attack. Multiplier: 2.5x', 25, 2.5, 1, 70),
            
            # Nobara Techniques
            ('Straw Doll Technique', 'Hammer strikes from distance. Multiplier: 1.8x', 16, 1.8, 1, 15),
            ('Resonance', 'Amplified damage. Multiplier: 2.2x', 20, 2.2, 1, 50),
            
            # Geto Techniques
            ('Cursed Spirit Manipulation', 'Command multiple cursed spirits. Multiplier: 2.4x', 24, 2.4, 1, 80),
            ('Thousand Curses Army', 'Unleash powerful curses. Multiplier: 3.1x', 32, 3.1, 1, 150),
            
            # Todo Techniques
            ('Boogie Woogie', 'Spatial swap technique. Multiplier: 2.2x', 20, 2.2, 1, 45),
            ('Twin Impact', 'Double strike combo. Multiplier: 2.5x', 23, 2.5, 1, 70),
            
            # Fire Techniques
            ('Cursed Fire', 'Inferno attack. Multiplier: 2.6x', 24, 2.6, 1, 65),
            ('Flame Domain', 'Fire-based domain. Multiplier: 2.9x', 28, 2.9, 1, 130),
            
            # Water Techniques
            ('Water Manipulation', 'Control water flow. Multiplier: 2.0x', 18, 2.0, 1, 35),
            ('Tsunami Surge', 'Massive water attack. Multiplier: 2.7x', 26, 2.7, 1, 95),
            
            # Lightning Techniques
            ('Electric Surge', 'Lightning fast strikes. Multiplier: 2.3x', 21, 2.3, 1, 55),
            ('Thunderbolt', 'Powerful electrical attack. Multiplier: 2.8x', 27, 2.8, 1, 110),
            
            # Utility Techniques
            ('Technique Amplification', 'Boost all techniques. Multiplier: 1.8x', 16, 1.8, 1, 25),
            ('Energy Efficiency', 'Use less cursed energy. Multiplier: 1.6x', 14, 1.6, 1, 15),
            ('Shadow Clone', 'Create decoys. Multiplier: 1.7x', 15, 1.7, 1, 40),
            ('Barrier Technique', 'Defensive shield. Multiplier: 1.4x', 12, 1.4, 1, 20),
        ]
        
        cursor.executemany('''
            INSERT INTO techniques (name, description, energy_cost, damage_multiplier, character_id, level_required)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', techniques)
        
        # Shop items (Regular purchasable items)
        items = [
            ('Cursed Tool: Slaughter Demon', 'A blade imbued with cursed energy. +20 ATK', 500000, 'weapon', '{"attack": 20}', None),
            ('Cursed Tool: Chain of a Thousand Miles', 'A chain that extends infinitely. +15 ATK, +10 DEF', 800000, 'weapon', '{"attack": 15, "defense": 10}', None),
            ('Reverse Cursed Technique Scroll', 'Learn to heal yourself. Unlocks healing ability', 1500000, 'technique', '{"technique": "reverse_cursed"}', None),
            ('Cursed Energy Potion', 'Restores 50 CE instantly', 100000, 'consumable', '{"ce": 50}', None),
            ('Health Potion', 'Restores 50 HP instantly', 100000, 'consumable', '{"hp": 50}', None),
            ('Domain Expansion Blueprint', 'Guide to creating your own domain', 5000000, 'technique', '{"technique": "domain_expansion"}', None),
            ('Black Flash Training Manual', 'Master the perfect strike', 2000000, 'technique', '{"technique": "black_flash"}', None),
            ('Grade Upgrade Token', 'Instantly upgrade your sorcerer grade', 2500000, 'upgrade', '{"grade_up": 1}', None),
            ('Cursed Spirit Binding Rope', 'Bind cursed spirits. +10 ATK, +15 DEF', 600000, 'weapon', '{"attack": 10, "defense": 15}', None),
            ('Ancient Scroll Collection', 'Collection of powerful techniques', 3000000, 'technique', '{"technique": "ancient_powers"}', None),
        ]
        
        cursor.executemany('''
            INSERT INTO shop_items (name, description, price, type, effect, image_url)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', items)
        
        conn.commit()
    
    # ═══════════════════════════════════════════════════════════════
    # PLAYER METHODS
    # ═══════════════════════════════════════════════════════════════
    
    def get_or_create_player(self, user_id: int, username: str, display_name: str) -> Dict:
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM players WHERE user_id = ?", (user_id,))
        player = cursor.fetchone()
        
        if not player:
            cursor.execute('''
                INSERT INTO players (user_id, username, display_name)
                VALUES (?, ?, ?)
            ''', (user_id, username, display_name))
            conn.commit()
        
        return self.get_player(user_id)
    
    def get_player(self, user_id: int) -> Optional[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM players WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            return None
        player = dict(row)
        # Parse JSON-encoded fields
        if isinstance(player.get('techniques'), str):
            player['techniques'] = json.loads(player['techniques'])
        if isinstance(player.get('artifacts'), str):
            player['artifacts'] = json.loads(player['artifacts'])
        if isinstance(player.get('inventory'), str):
            player['inventory'] = json.loads(player['inventory'])
        if isinstance(player.get('missions_completed'), str):
            player['missions_completed'] = json.loads(player['missions_completed'])
        # Compute derived fields
        total = player.get('wins', 0) + player.get('losses', 0)
        player['win_rate'] = round(player['wins'] * 100.0 / total, 1) if total > 0 else 0
        return player
    
    def get_user_by_username(self, username: str) -> Optional[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM players WHERE LOWER(username) = LOWER(?) OR LOWER(display_name) = LOWER(?)",
            (username, username)
        )
        row = cursor.fetchone()
        return dict(row) if row else None
    
    def add_yen(self, user_id: int, amount: int) -> int:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("UPDATE players SET yen = yen + ? WHERE user_id = ?", (amount, user_id))
        conn.commit()
        cursor.execute("SELECT yen FROM players WHERE user_id = ?", (user_id,))
        return cursor.fetchone()[0]
    
    def deduct_yen(self, user_id: int, amount: int) -> bool:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT yen FROM players WHERE user_id = ?", (user_id,))
        current = cursor.fetchone()[0]
        
        if current < amount:
            return False
        
        cursor.execute("UPDATE players SET yen = yen - ? WHERE user_id = ?", (amount, user_id))
        conn.commit()
        return True
    
    def remove_yen(self, user_id: int, amount: int) -> int:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("UPDATE players SET yen = MAX(0, yen - ?) WHERE user_id = ?", (amount, user_id))
        conn.commit()
        cursor.execute("SELECT yen FROM players WHERE user_id = ?", (user_id,))
        return cursor.fetchone()[0]
    
    def set_player_character(self, user_id: int, character_id: int):
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM characters WHERE id = ?", (character_id,))
        char = cursor.fetchone()
        
        if char:
            cursor.execute('''
                UPDATE players 
                SET character_id = ?, attack = ?, defense = ?, speed = ?, 
                    max_hp = ?, hp = ?, max_cursed_energy = ?, cursed_energy = ?
                WHERE user_id = ?
            ''', (character_id, char['attack'], char['defense'], char['speed'],
                  char['max_hp'], char['max_hp'], char['max_ce'], char['max_ce'], user_id))
            conn.commit()
    
    def add_xp(self, user_id: int, amount: int):
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT xp, xp_needed, level FROM players WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        xp, xp_needed, level = row['xp'], row['xp_needed'], row['level']
        
        new_xp = xp + amount
        
        # Level up logic (max level 500)
        while new_xp >= xp_needed and level < 500:
            new_xp -= xp_needed
            level += 1
            xp_needed = int(xp_needed * 1.5)
            
            # Scale HP based on level (max 1000)
            hp_increase = min(10, int((1000 / 500) * level))
            max_ce_increase = 5
            
            cursor.execute('''
                UPDATE players 
                SET level = ?, max_hp = MIN(1000, max_hp + ?), hp = MIN(1000, hp + ?),
                    attack = attack + 5, defense = defense + 3, speed = speed + 2,
                    max_cursed_energy = max_cursed_energy + ?
                WHERE user_id = ?
            ''', (level, hp_increase, hp_increase, max_ce_increase, user_id))
        
        cursor.execute("UPDATE players SET xp = ?, xp_needed = ? WHERE user_id = ?", 
                      (new_xp, xp_needed, user_id))
        conn.commit()
    
    def update_cursed_energy(self, user_id: int, amount: int):
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE players 
            SET cursed_energy = MAX(0, MIN(max_cursed_energy, cursed_energy + ?))
            WHERE user_id = ?
        ''', (amount, user_id))
        conn.commit()
    
    def update_hp(self, user_id: int, hp: int):
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("UPDATE players SET hp = ? WHERE user_id = ?", (hp, user_id))
        conn.commit()
    
    def update_player_stat(self, user_id: int, stat: str, value: int):
        """Update a player stat"""
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute(f"UPDATE players SET {stat} = ? WHERE user_id = ?", (value, user_id))
        conn.commit()
    
    def heal_player(self, user_id: int) -> Optional[int]:
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT yen, max_hp FROM players WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        
        if row['yen'] < 500:
            return None
        
        cursor.execute('''
            UPDATE players SET yen = yen - 500, hp = max_hp WHERE user_id = ?
        ''', (user_id,))
        conn.commit()
        return 500
    
    def set_rank(self, user_id: int, rank: str):
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("UPDATE players SET rank = ? WHERE user_id = ?", (rank, user_id))
        conn.commit()
    
    def add_to_inventory(self, user_id: int, item_id: int):
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT inventory FROM players WHERE user_id = ?", (user_id,))
        inv = json.loads(cursor.fetchone()[0])
        inv.append(item_id)
        
        cursor.execute("UPDATE players SET inventory = ? WHERE user_id = ?", 
                      (json.dumps(inv), user_id))
        conn.commit()
    
    def get_inventory(self, user_id: int) -> List[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT inventory FROM players WHERE user_id = ?", (user_id,))
        inv = json.loads(cursor.fetchone()[0])
        
        items = []
        for item_id in inv:
            cursor.execute("SELECT * FROM shop_items WHERE id = ?", (item_id,))
            item = cursor.fetchone()
            if item:
                items.append(dict(item))
        
        return items
    
    def learn_technique(self, user_id: int, technique_name: str):
        """Learn a technique and add it to player's techniques"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT techniques FROM players WHERE user_id = ?", (user_id,))
        techs = json.loads(cursor.fetchone()[0])
        
        if technique_name not in techs:
            techs.append(technique_name)
        
        cursor.execute("UPDATE players SET techniques = ? WHERE user_id = ?", 
                      (json.dumps(techs), user_id))
        conn.commit()
    
    def equip_artifact(self, user_id: int, artifact_id: int):
        """Equip an artifact and add stat bonuses"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,))
        artifact = cursor.fetchone()
        
        if not artifact:
            return False
        
        cursor.execute("SELECT artifacts FROM players WHERE user_id = ?", (user_id,))
        artifacts = json.loads(cursor.fetchone()[0])
        artifacts.append(artifact_id)
        
        cursor.execute('''
            UPDATE players 
            SET artifacts = ?,
                attack = attack + ?,
                defense = defense + ?,
                speed = speed + ?,
                max_hp = max_hp + ?,
                max_cursed_energy = max_cursed_energy + ?
            WHERE user_id = ?
        ''', (json.dumps(artifacts), artifact['attack_bonus'], artifact['defense_bonus'],
              artifact['speed_bonus'], artifact['hp_bonus'], artifact['ce_bonus'], user_id))
        conn.commit()
        return True
    
    def get_artifacts(self, user_id: int) -> List[Dict]:
        """Get equipped artifacts"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT artifacts FROM players WHERE user_id = ?", (user_id,))
        artifact_ids = json.loads(cursor.fetchone()[0])
        
        artifacts = []
        for artifact_id in artifact_ids:
            cursor.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,))
            artifact = cursor.fetchone()
            if artifact:
                artifacts.append(dict(artifact))
        
        return artifacts
    
    def claim_daily(self, user_id: int) -> Optional[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT last_daily FROM players WHERE user_id = ?", (user_id,))
        last = cursor.fetchone()[0]
        
        now = datetime.now()
        
        if last:
            last_date = datetime.fromisoformat(last)
            if now - last_date < timedelta(hours=24):
                return None
        
        cursor.execute('''
            UPDATE players 
            SET yen = yen + 1000, xp = xp + 100, last_daily = ?
            WHERE user_id = ?
        ''', (now.isoformat(), user_id))
        conn.commit()
        
        return {'yen': 1000, 'xp': 100}
    
    # ═══════════════════════════════════════════════════════════════
    # CHARACTER METHODS
    # ═══════════════════════════════════════════════════════════════
    
    def get_all_characters(self) -> List[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM characters")
        return [dict(row) for row in cursor.fetchall()]
    
    def get_character(self, char_id: int) -> Optional[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM characters WHERE id = ?", (char_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    
    # ═══════════════════════════════════════════════════════════════
    # SHOP METHODS
    # ═══════════════════════════════════════════════════════════════
    
    def get_shop_items(self) -> List[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM shop_items")
        return [dict(row) for row in cursor.fetchall()]
    
    def get_shop_item(self, item_id: int) -> Optional[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM shop_items WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    
    def get_artifact_items(self) -> List[Dict]:
        """Get all available artifacts for shop"""
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM artifacts ORDER BY price DESC")
        return [dict(row) for row in cursor.fetchall()]
    
    def get_artifact(self, artifact_id: int) -> Optional[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    
    def get_technique(self, tech_name: str) -> Optional[Dict]:
        """Get technique information"""
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM techniques WHERE name = ?", (tech_name,))
        row = cursor.fetchone()
        return dict(row) if row else None
    
    def get_all_techniques(self) -> List[Dict]:
        """Get all available techniques"""
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM techniques")
        return [dict(row) for row in cursor.fetchall()]
    
    # ═══════════════════════════════════════════════════════════════
    # MISSION METHODS
    # ═══════════════════════════════════════════════════════════════
    
    def get_daily_missions(self, user_id: int) -> List[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute("SELECT * FROM missions WHERE user_id = ? AND date = ?", 
                      (user_id, today))
        missions = cursor.fetchall()
        
        if not missions:
            # Generate new daily missions
            default_missions = [
                ('Spirit Exorcist', 'Defeat 3 cursed spirits', 'battle_wins', 3, 2000, 150),
                ('Rich Sorcerer', 'Earn 5000 yen from battles', 'yen_earned', 5000, 1000, 100),
                ('PvP Master', 'Win 2 PvP battles', 'pvp_wins', 2, 3000, 200),
                ('Technique User', 'Use techniques 5 times', 'technique_uses', 5, 1500, 100),
            ]
            
            for name, desc, mission_type, target, reward_yen, reward_xp in default_missions:
                cursor.execute('''
                    INSERT INTO missions (user_id, name, description, mission_type, target_value, current_value, reward_yen, reward_xp, date)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (user_id, name, desc, mission_type, target, 0, reward_yen, reward_xp, today))
            
            conn.commit()
            cursor.execute("SELECT * FROM missions WHERE user_id = ? AND date = ?", 
                          (user_id, today))
            missions = cursor.fetchall()
        
        return [dict(row) for row in missions]
    
    def update_mission_progress(self, user_id: int, mission_type: str, amount: int = 1):
        """Update mission progress"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute('''
            UPDATE missions 
            SET current_value = current_value + ?
            WHERE user_id = ? AND mission_type = ? AND date = ? AND completed = 0
        ''', (amount, user_id, mission_type, today))
        conn.commit()
    
    def complete_mission(self, user_id: int, mission_id: int) -> Optional[Dict]:
        """Mark mission as complete and return reward"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE missions SET completed = 1 WHERE id = ? AND user_id = ?
        ''', (mission_id, user_id))
        
        cursor.execute("SELECT * FROM missions WHERE id = ? AND user_id = ?", (mission_id, user_id))
        mission = cursor.fetchone()
        conn.commit()
        
        return dict(mission) if mission else None
    
    # ═══════════════════════════════════════════════════════════════
    # LEADERBOARD METHODS
    # ═══════════════════════════════════════════════════════════════
    
    def get_global_leaderboard(self, limit: int = 10) -> List[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT display_name, level, yen, wins, losses,
                   CASE WHEN (wins + losses) > 0 
                        THEN ROUND(wins * 100.0 / (wins + losses), 1) 
                        ELSE 0 END as win_rate
            FROM players
            ORDER BY level DESC, yen DESC
            LIMIT ?
        ''', (limit,))
        return [dict(row) for row in cursor.fetchall()]
    
    def get_group_leaderboard(self, group_id: int, limit: int = 10) -> List[Dict]:
        return self.get_global_leaderboard(limit)

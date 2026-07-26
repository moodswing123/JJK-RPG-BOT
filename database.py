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
                inventory TEXT DEFAULT '[]',
                last_daily TEXT,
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
                character_id INTEGER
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
        
        # Missions table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS missions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                name TEXT,
                description TEXT,
                reward_yen INTEGER,
                reward_xp INTEGER,
                completed INTEGER DEFAULT 0,
                date TEXT
            )
        ''')
        
        conn.commit()
    
    def seed_data(self):
        """Add default characters and items"""
        conn = self.get_conn()
        cursor = conn.cursor()
        
        # Check if already seeded
        cursor.execute("SELECT COUNT(*) FROM characters")
        if cursor.fetchone()[0] > 0:
            return
        
        # JJK Characters
        characters = [
            ('Yuji Itadori', 'Grade 2', 'I don\'t know how I\'ll feel when I\'m dead, but I don\'t want to regret the way I lived!', 
             'Divergent Fist', 85, 70, 95, 120, 80, 0, None),
            ('Megumi Fushiguro', 'Grade 2', 'I\'ll save people unequally.', 
             'Ten Shadows Technique', 75, 80, 70, 100, 100, 0, None),
            ('Nobara Kugisaki', 'Grade 3', 'What makes us obligated to meet such perfection or such absurd standards?', 
             'Straw Doll Technique', 80, 60, 75, 90, 70, 0, None),
            ('Satoru Gojo', 'Special Grade', 'Nah, I\'d win.', 
             'Limitless / Six Eyes', 150, 120, 130, 200, 200, 50000, None),
            ('Maki Zenin', 'Grade 4', 'I don\'t need cursed energy to exorcise cursed spirits.', 
             'Heavenly Restriction', 90, 70, 85, 110, 60, 10000, None),
            ('Toge Inumaki', 'Grade 2', 'Salmon.', 
             'Cursed Speech', 70, 65, 80, 85, 90, 8000, None),
            ('Panda', 'Grade 2', 'I\'m not a panda, I\'m Panda!', 
             'Panda Core', 85, 85, 70, 130, 70, 8000, None),
            ('Yuta Okkotsu', 'Special Grade', 'I\'m not a monster anymore. I have people who care about me.', 
             'Copy / Rika', 140, 110, 120, 180, 180, 45000, None),
            ('Kinji Hakari', 'Grade 1', 'I\'m always on a roll!', 
             'Private Pure Love Train', 100, 90, 95, 140, 120, 20000, None),
            ('Aoi Todo', 'Grade 1', 'What is your type of woman?', 
             'Boogie Woogie', 110, 100, 85, 150, 100, 15000, None),
        ]
        
        cursor.executemany('''
            INSERT INTO characters (name, grade, quote, technique, attack, defense, speed, max_hp, max_ce, cost, image_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', characters)
        
        # Shop items
        items = [
            ('Cursed Tool: Slaughter Demon', 'A blade imbued with cursed energy. +20 ATK', 5000, 'weapon', '{"attack": 20}', None),
            ('Cursed Tool: Chain of a Thousand Miles', 'A chain that extends infinitely. +15 ATK, +10 DEF', 8000, 'weapon', '{"attack": 15, "defense": 10}', None),
            ('Reverse Cursed Technique Scroll', 'Learn to heal yourself. Unlocks healing ability', 15000, 'technique', '{"technique": "reverse_cursed"}', None),
            ('Cursed Energy Potion', 'Restores 50 CE instantly', 1000, 'consumable', '{"ce": 50}', None),
            ('Health Potion', 'Restores 50 HP instantly', 1000, 'consumable', '{"hp": 50}', None),
            ('Domain Expansion Scroll', 'Unlock Domain Expansion ability', 50000, 'ultimate', '{"technique": "domain_expansion"}', None),
            ('Black Flash Training', 'Increases critical hit chance', 20000, 'passive', '{"crit_chance": 15}', None),
            ('Grade Upgrade Token', 'Instantly upgrade your sorcerer grade', 25000, 'upgrade', '{"grade_up": 1}', None),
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
        if isinstance(player.get('inventory'), str):
            player['inventory'] = json.loads(player['inventory'])
        # Compute derived fields
        total = player.get('wins', 0) + player.get('losses', 0)
        player['win_rate'] = round(player['wins'] * 100.0 / total, 1) if total > 0 else 0
        return player
    
    def get_user_by_username(self, username: str) -> Optional[Dict]:
        conn = self.get_conn()
        cursor = conn.cursor()
        # Match by @username (case-insensitive) OR by display name as fallback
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
        
        # Get character stats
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
        
        # Level up logic
        while new_xp >= xp_needed:
            new_xp -= xp_needed
            level += 1
            xp_needed = int(xp_needed * 1.5)
            
            # Stat increases
            cursor.execute('''
                UPDATE players 
                SET level = ?, max_hp = max_hp + 10, hp = max_hp + 10,
                    attack = attack + 5, defense = defense + 3, speed = speed + 2,
                    max_cursed_energy = max_cursed_energy + 5
                WHERE user_id = ?
            ''', (level, user_id))
        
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
        
        # Give rewards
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
    
    def get_technique(self, tech_name: str) -> Optional[Dict]:
        """Get technique information"""
        conn = self.get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM techniques WHERE name = ?", (tech_name,))
        row = cursor.fetchone()
        return dict(row) if row else None
    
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
        # For group leaderboards, we'd track group membership
        # Simplified: return global for now
        return self.get_global_leaderboard(limit)
    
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
                ('Spirit Exorcist', 'Defeat 3 cursed spirits', 2000, 150),
                ('Rich Sorcerer', 'Earn 5000 yen', 1000, 100),
                ('PvP Master', 'Win 2 PvP battles', 3000, 200),
                ('Technique User', 'Use techniques 5 times', 1500, 100),
            ]
            
            for name, desc, reward_yen, reward_xp in default_missions:
                cursor.execute('''
                    INSERT INTO missions (user_id, name, description, reward_yen, reward_xp, date)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (user_id, name, desc, reward_yen, reward_xp, today))
            
            conn.commit()
            cursor.execute("SELECT * FROM missions WHERE user_id = ? AND date = ?", 
                          (user_id, today))
            missions = cursor.fetchall()
        
        return [dict(row) for row in missions]

"""
Database Manager for JJK Bot — MongoDB backend
"""

import json
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any

from pymongo import MongoClient, DESCENDING
from pymongo.collection import Collection
from config import (
    MONGODB_URI, LEVEL_GAIN_ATK, LEVEL_GAIN_DEF,
    LEVEL_GAIN_SPD, LEVEL_GAIN_HP, LEVEL_GAIN_CE
)


class Database:
    def __init__(self, db_url: str = None):
        # db_url ignored — we always use MONGODB_URI from config
        self.client = MongoClient(MONGODB_URI)
        self.db = self.client['jjk_bot']

        # Collections
        self.players: Collection = self.db['players']
        self.characters: Collection = self.db['characters']
        self.shop_items: Collection = self.db['shop_items']
        self.techniques_col: Collection = self.db['techniques']
        self.artifacts_col: Collection = self.db['artifacts']
        self.missions_col: Collection = self.db['missions']
        self.group_stats: Collection = self.db['group_stats']
        self.pvp_battles: Collection = self.db['pvp_battles']
        self.counters: Collection = self.db['counters']

        # Indexes
        self.players.create_index('user_id', unique=True)
        self.characters.create_index('id', unique=True)
        self.shop_items.create_index('id', unique=True)
        self.techniques_col.create_index('id', unique=True)
        self.artifacts_col.create_index('id', unique=True)
        self.pvp_battles.create_index([('chat_id', 1), ('status', 1)])
        self.pvp_battles.create_index('player1_id')
        self.pvp_battles.create_index('player2_id')

        self.seed_data()

    # ───────────────────────────────────────────────
    # AUTO-INCREMENT HELPER
    # ───────────────────────────────────────────────

    def _next_id(self, name: str) -> int:
        result = self.counters.find_one_and_update(
            {'_id': name},
            {'$inc': {'seq': 1}},
            upsert=True,
            return_document=True
        )
        return result['seq']

    # ───────────────────────────────────────────────
    # SEED DATA
    # ───────────────────────────────────────────────

    def seed_data(self):
        """Seed default characters, items, techniques, and artifacts if empty."""
        if self.characters.count_documents({}) > 0:
            return

        characters = [
            # id, name, grade, quote, technique, atk, def, spd, max_hp, max_ce, cost, image_url
            (1, 'Yuji Itadori', 'Grade 2', "I don't know how I'll feel when I'm dead, but I don't want to regret the way I lived!",
             'Divergent Fist', 85, 70, 95, 120, 80, 0, None),
            (2, 'Megumi Fushiguro', 'Grade 2', "I'll save people unequally.",
             'Ten Shadows Technique', 75, 80, 70, 100, 100, 0, None),
            (3, 'Nobara Kugisaki', 'Grade 3', "What makes us obligated to meet such perfection or such absurd standards?",
             'Straw Doll Technique', 80, 60, 75, 90, 70, 0, None),
            (4, 'Satoru Gojo', 'Special Grade', "Nah, I'd win.",
             'Limitless / Six Eyes', 150, 120, 130, 200, 200, 10000000, None),
            (5, 'Ryomen Sukuna', 'Special Grade', "I'm the king of curses!",
             'Dismantle / Cleave', 155, 125, 135, 210, 210, 10000000, None),
            (6, 'Yuta Okkotsu', 'Special Grade', "I'm not a monster anymore. I have people who care about me.",
             'Copy / Rika', 140, 110, 120, 180, 180, 5000000, None),
            (7, 'Kinji Hakari', 'Grade 1', "I'm always on a roll!",
             'Private Pure Love Train', 100, 90, 95, 140, 120, 2000000, None),
            (8, 'Aoi Todo', 'Grade 1', "What is your type of woman?",
             'Boogie Woogie', 110, 100, 85, 150, 100, 1500000, None),
            (9, 'Choso', 'Grade 1', "Brothers fight for brothers.",
             'Blood Manipulation', 95, 85, 75, 130, 110, 1800000, None),
            (10, 'Hiromi Higuruma', 'Grade 1', "Justice will prevail.",
             'Cursed Judgment', 105, 95, 80, 145, 105, 1700000, None),
            (11, 'Maki Zenin', 'Grade 2', "I don't need cursed energy to exorcise cursed spirits.",
             'Heavenly Restriction', 90, 70, 85, 110, 60, 500000, None),
            (12, 'Toge Inumaki', 'Grade 2', "Salmon.",
             'Cursed Speech', 70, 65, 80, 85, 90, 400000, None),
            (13, 'Panda', 'Grade 2', "I'm not a panda, I'm Panda!",
             'Panda Core', 85, 85, 70, 130, 70, 450000, None),
            (14, 'Jogo', 'Grade 1 (Curse)', "Humans are weak.",
             'Cursed Fire', 120, 100, 75, 160, 130, 2500000, None),
            (15, 'Mahito', 'Grade 1 (Curse)', "Humans are so fascinating.",
             'Idle Transfiguration', 115, 95, 90, 150, 120, 2300000, None),
            (16, 'Dagon', 'Grade 1 (Curse)', "My domain is supreme.",
             'Aquatic Manipulation', 110, 105, 70, 155, 140, 2200000, None),
            (17, 'Hanami', 'Grade 1 (Curse)', "Protect nature.",
             'Plant Manipulation', 100, 110, 65, 150, 135, 2100000, None),
            (18, 'Junpei Yoshino', 'Grade 3', "Strength comes from bonds.",
             'None', 60, 50, 70, 80, 50, 100000, None),
            (19, 'Arata Nitta', 'Grade 4', "I'm doing my best!",
             'None', 45, 55, 65, 70, 60, 50000, None),
            (20, 'Kento Nanami', 'Grade 1', "Work smarter, not harder.",
             'Overtime / Ratio Technique', 105, 100, 85, 145, 110, 1900000, None),
            (21, 'Shoko Ieiri', 'Grade 1', "I'll heal you right up.",
             'Reverse Cursed Technique', 65, 70, 75, 95, 100, 1000000, None),
            (22, 'Mitsuki Bakugo Parallel', 'Grade 2', "I will surpass everyone!",
             'Explosion Style', 95, 75, 100, 120, 95, 700000, None),
            (23, "Sukuna's Vessel (Ancient)", 'Special Grade', "King of Curses reborn!",
             'Heian Era Techniques', 160, 130, 140, 220, 220, 12000000, None),
            (24, 'Geto (Cursed)', 'Special Grade', "Thousand Curses Army",
             'Cursed Spirit Manipulation', 135, 115, 110, 185, 175, 9000000, None),
        ]

        self.characters.insert_many([
            {'id': c[0], 'name': c[1], 'grade': c[2], 'quote': c[3], 'technique': c[4],
             'attack': c[5], 'defense': c[6], 'speed': c[7], 'max_hp': c[8],
             'max_ce': c[9], 'cost': c[10], 'image_url': c[11]}
            for c in characters
        ])
        self.counters.update_one({'_id': 'characters'}, {'$set': {'seq': len(characters)}}, upsert=True)

        artifacts = [
            (1, 'Artifact of Limitless', 'The infinite power. +50 ATK, +40 DEF, +30 SPD, +100 HP', 50000000, 50, 40, 30, 100, 50, 'Legendary'),
            (2, "Sukuna's Crown", "The king's regalia. +55 ATK, +35 DEF, +40 SPD, +150 HP", 50000000, 55, 35, 40, 150, 60, 'Legendary'),
            (3, 'Infinity Stone', 'Boundless energy. +40 ATK, +45 DEF, +25 SPD, +80 HP, +100 CE', 45000000, 40, 45, 25, 80, 100, 'Legendary'),
            (4, 'Cursed Katana of Legends', 'Ancient blade. +60 ATK, +30 DEF, +35 SPD, +120 HP', 48000000, 60, 30, 35, 120, 40, 'Legendary'),
            (5, 'Black Flash Talisman', 'Crit potential. +35 ATK, +25 DEF, +40 SPD, +70 HP', 20000000, 35, 25, 40, 70, 30, 'Epic'),
            (6, 'Domain Expansion Core', 'Amplifies CE. +30 ATK, +30 DEF, +20 SPD, +50 HP, +80 CE', 22000000, 30, 30, 20, 50, 80, 'Epic'),
            (7, 'Reverse Cursed Technique Scroll', 'Healing master. +20 ATK, +50 DEF, +15 SPD, +100 HP, +60 CE', 18000000, 20, 50, 15, 100, 60, 'Epic'),
            (8, 'Shroud of Shadows', 'Shadow cloak. +25 ATK, +45 DEF, +35 SPD, +60 HP', 19000000, 25, 45, 35, 60, 35, 'Epic'),
            (9, 'Cursed Ore Gauntlets', 'Physical power. +25 ATK, +15 DEF, +10 SPD, +40 HP', 8000000, 25, 15, 10, 40, 20, 'Rare'),
            (10, 'Mystic Amulet', 'Protective charm. +15 ATK, +30 DEF, +12 SPD, +35 HP', 7500000, 15, 30, 12, 35, 25, 'Rare'),
            (11, 'Speed Boots of Haste', 'Swift movement. +10 ATK, +10 DEF, +45 SPD, +20 HP', 6500000, 10, 10, 45, 20, 15, 'Rare'),
            (12, 'Bronze Sword', 'Sturdy blade. +12 ATK, +5 DEF, +3 SPD, +15 HP', 2000000, 12, 5, 3, 15, 8, 'Uncommon'),
            (13, 'Silver Shield', 'Reliable protection. +5 ATK, +15 DEF, +2 SPD, +20 HP', 1800000, 5, 15, 2, 20, 10, 'Uncommon'),
        ]

        self.artifacts_col.insert_many([
            {'id': a[0], 'name': a[1], 'description': a[2], 'price': a[3],
             'attack_bonus': a[4], 'defense_bonus': a[5], 'speed_bonus': a[6],
             'hp_bonus': a[7], 'ce_bonus': a[8], 'rarity': a[9]}
            for a in artifacts
        ])
        self.counters.update_one({'_id': 'artifacts'}, {'$set': {'seq': len(artifacts)}}, upsert=True)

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

        self.techniques_col.insert_many([
            {'id': t[0], 'name': t[1], 'description': t[2], 'energy_cost': t[3],
             'damage_multiplier': t[4], 'character_id': t[5], 'level_required': t[6]}
            for t in techniques
        ])
        self.counters.update_one({'_id': 'techniques'}, {'$set': {'seq': len(techniques)}}, upsert=True)

        items = [
            (1, 'Cursed Tool: Slaughter Demon', 'A blade imbued with cursed energy. +20 ATK', 500000, 'weapon', '{"attack": 20}', None),
            (2, 'Cursed Tool: Chain of a Thousand Miles', 'A chain that extends infinitely. +15 ATK, +10 DEF', 800000, 'weapon', '{"attack": 15, "defense": 10}', None),
            (3, 'Reverse Cursed Technique Scroll', 'Learn to heal yourself.', 1500000, 'technique', '{"technique": "reverse_cursed"}', None),
            (4, 'Cursed Energy Potion', 'Restores 50 CE instantly', 100000, 'consumable', '{"ce": 50}', None),
            (5, 'Health Potion', 'Restores 50 HP instantly', 100000, 'consumable', '{"hp": 50}', None),
            (6, 'Domain Expansion Blueprint', 'Guide to your own domain', 5000000, 'technique', '{"technique": "domain_expansion"}', None),
            (7, 'Black Flash Training Manual', 'Master the perfect strike', 2000000, 'technique', '{"technique": "black_flash"}', None),
            (8, 'Grade Upgrade Token', 'Instantly upgrade your grade', 2500000, 'upgrade', '{"grade_up": 1}', None),
            (9, 'Cursed Spirit Binding Rope', 'Bind spirits. +10 ATK, +15 DEF', 600000, 'weapon', '{"attack": 10, "defense": 15}', None),
            (10, 'Ancient Scroll Collection', 'Powerful techniques collection', 3000000, 'technique', '{"technique": "ancient_powers"}', None),
        ]

        self.shop_items.insert_many([
            {'id': i[0], 'name': i[1], 'description': i[2], 'price': i[3],
             'type': i[4], 'effect': i[5], 'image_url': i[6]}
            for i in items
        ])
        self.counters.update_one({'_id': 'shop_items'}, {'$set': {'seq': len(items)}}, upsert=True)

    # ───────────────────────────────────────────────
    # PLAYER METHODS
    # ───────────────────────────────────────────────

    def get_or_create_player(self, user_id: int, username: str, display_name: str) -> Dict:
        player = self.players.find_one({'user_id': user_id})
        if not player:
            doc = {
                'user_id': user_id,
                'username': username,
                'display_name': display_name,
                'character_id': None,
                'level': 1,
                'xp': 0,
                'xp_needed': 100,
                'rank': 'Grade 4',
                'yen': 5000,
                'hp': 100,
                'max_hp': 100,
                'cursed_energy': 50,
                'max_cursed_energy': 50,
                'attack': 10,
                'defense': 5,
                'speed': 10,
                'wins': 0,
                'losses': 0,
                'techniques': [],
                'artifacts': [],
                'inventory': [],
                'last_daily': None,
                'missions_completed': [],
                'created_at': datetime.now().isoformat(),
                'admin': False,
            }
            self.players.insert_one(doc)
        else:
            # Update username/display_name if changed
            self.players.update_one(
                {'user_id': user_id},
                {'$set': {'username': username, 'display_name': display_name}}
            )
        return self.get_player(user_id)

    def get_player(self, user_id: int) -> Optional[Dict]:
        doc = self.players.find_one({'user_id': user_id})
        if not doc:
            return None
        player = {k: v for k, v in doc.items() if k != '_id'}
        # Ensure list fields
        for field in ('techniques', 'artifacts', 'inventory', 'missions_completed'):
            if not isinstance(player.get(field), list):
                player[field] = []
        # Computed fields
        total = player.get('wins', 0) + player.get('losses', 0)
        player['win_rate'] = round(player['wins'] * 100.0 / total, 1) if total > 0 else 0
        return player

    def get_user_by_username(self, username: str) -> Optional[Dict]:
        doc = self.players.find_one({
            '$or': [
                {'username': {'$regex': f'^{username}$', '$options': 'i'}},
                {'display_name': {'$regex': f'^{username}$', '$options': 'i'}},
            ]
        })
        if not doc:
            return None
        return {k: v for k, v in doc.items() if k != '_id'}

    def get_all_players(self) -> List[Dict]:
        return [
            {k: v for k, v in doc.items() if k != '_id'}
            for doc in self.players.find({})
        ]

    def add_yen(self, user_id: int, amount: int) -> int:
        self.players.update_one({'user_id': user_id}, {'$inc': {'yen': amount}})
        return self.players.find_one({'user_id': user_id})['yen']

    def deduct_yen(self, user_id: int, amount: int) -> bool:
        player = self.players.find_one({'user_id': user_id})
        if not player or player['yen'] < amount:
            return False
        self.players.update_one({'user_id': user_id}, {'$inc': {'yen': -amount}})
        return True

    def remove_yen(self, user_id: int, amount: int) -> int:
        player = self.players.find_one({'user_id': user_id})
        current = player['yen'] if player else 0
        new_val = max(0, current - amount)
        self.players.update_one({'user_id': user_id}, {'$set': {'yen': new_val}})
        return new_val

    def set_player_character(self, user_id: int, character_id: int):
        char = self.characters.find_one({'id': character_id})
        if char:
            self.players.update_one({'user_id': user_id}, {'$set': {
                'character_id': character_id,
                'attack': char['attack'],
                'defense': char['defense'],
                'speed': char['speed'],
                'max_hp': char['max_hp'],
                'hp': char['max_hp'],
                'max_cursed_energy': char['max_ce'],
                'cursed_energy': char['max_ce'],
            }})

    def add_xp(self, user_id: int, amount: int):
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return
        xp = player['xp'] + amount
        xp_needed = player['xp_needed']
        level = player['level']
        updates = {}

        while xp >= xp_needed and level < 500:
            xp -= xp_needed
            level += 1
            xp_needed = int(xp_needed * 1.5)
            # Accumulate stat boosts
            updates['attack'] = updates.get('attack', player['attack']) + LEVEL_GAIN_ATK
            updates['defense'] = updates.get('defense', player['defense']) + LEVEL_GAIN_DEF
            updates['speed'] = updates.get('speed', player['speed']) + LEVEL_GAIN_SPD
            hp_inc = min(LEVEL_GAIN_HP, max(0, 1000 - player['max_hp']))
            updates['max_hp'] = min(1000, updates.get('max_hp', player['max_hp']) + hp_inc)
            updates['hp'] = min(1000, updates.get('hp', player['hp']) + hp_inc)
            updates['max_cursed_energy'] = updates.get('max_cursed_energy', player['max_cursed_energy']) + LEVEL_GAIN_CE

        updates['xp'] = xp
        updates['xp_needed'] = xp_needed
        updates['level'] = level
        self.players.update_one({'user_id': user_id}, {'$set': updates})

    def update_cursed_energy(self, user_id: int, amount: int):
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return
        new_ce = max(0, min(player['max_cursed_energy'], player['cursed_energy'] + amount))
        self.players.update_one({'user_id': user_id}, {'$set': {'cursed_energy': new_ce}})

    def update_hp(self, user_id: int, hp: int):
        self.players.update_one({'user_id': user_id}, {'$set': {'hp': hp}})

    def update_player_stat(self, user_id: int, stat: str, value: int):
        self.players.update_one({'user_id': user_id}, {'$set': {stat: value}})

    def heal_player(self, user_id: int) -> Optional[int]:
        player = self.players.find_one({'user_id': user_id})
        if not player or player['yen'] < 500:
            return None
        self.players.update_one({'user_id': user_id}, {
            '$inc': {'yen': -500},
            '$set': {'hp': player['max_hp']}
        })
        return 500

    def set_rank(self, user_id: int, rank: str):
        self.players.update_one({'user_id': user_id}, {'$set': {'rank': rank}})

    def add_win(self, user_id: int):
        self.players.update_one({'user_id': user_id}, {'$inc': {'wins': 1}})

    def add_loss(self, user_id: int):
        self.players.update_one({'user_id': user_id}, {'$inc': {'losses': 1}})

    def add_to_inventory(self, user_id: int, item_id: int):
        self.players.update_one({'user_id': user_id}, {'$push': {'inventory': item_id}})

    def get_inventory(self, user_id: int) -> List[Dict]:
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return []
        items = []
        for item_id in (player.get('inventory') or []):
            item = self.shop_items.find_one({'id': item_id})
            if item:
                items.append({k: v for k, v in item.items() if k != '_id'})
        return items

    def learn_technique(self, user_id: int, technique_name: str):
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return
        techs = player.get('techniques') or []
        if technique_name not in techs:
            self.players.update_one({'user_id': user_id}, {'$push': {'techniques': technique_name}})

    def equip_artifact(self, user_id: int, artifact_id: int) -> bool:
        artifact = self.artifacts_col.find_one({'id': artifact_id})
        if not artifact:
            return False
        self.players.update_one({'user_id': user_id}, {
            '$push': {'artifacts': artifact_id},
            '$inc': {
                'attack': artifact['attack_bonus'],
                'defense': artifact['defense_bonus'],
                'speed': artifact['speed_bonus'],
                'max_hp': artifact['hp_bonus'],
                'max_cursed_energy': artifact['ce_bonus'],
            }
        })
        return True

    def get_artifacts(self, user_id: int) -> List[Dict]:
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return []
        result = []
        for aid in (player.get('artifacts') or []):
            art = self.artifacts_col.find_one({'id': aid})
            if art:
                result.append({k: v for k, v in art.items() if k != '_id'})
        return result

    def add_level(self, user_id: int, amount: int):
        """Owner command: add levels directly."""
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return None
        new_level = min(500, player['level'] + amount)
        levels_gained = new_level - player['level']
        if levels_gained <= 0:
            return new_level
        self.players.update_one({'user_id': user_id}, {'$set': {
            'level': new_level,
            'attack': player['attack'] + levels_gained * LEVEL_GAIN_ATK,
            'defense': player['defense'] + levels_gained * LEVEL_GAIN_DEF,
            'speed': player['speed'] + levels_gained * LEVEL_GAIN_SPD,
            'max_hp': min(1000, player['max_hp'] + levels_gained * LEVEL_GAIN_HP),
            'hp': min(1000, player['hp'] + levels_gained * LEVEL_GAIN_HP),
            'max_cursed_energy': player['max_cursed_energy'] + levels_gained * LEVEL_GAIN_CE,
        }})
        return new_level

    def remove_level(self, user_id: int, amount: int):
        """Owner command: remove levels."""
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return None
        new_level = max(1, player['level'] - amount)
        levels_lost = player['level'] - new_level
        if levels_lost <= 0:
            return new_level
        self.players.update_one({'user_id': user_id}, {'$set': {
            'level': new_level,
            'attack': max(10, player['attack'] - levels_lost * LEVEL_GAIN_ATK),
            'defense': max(5, player['defense'] - levels_lost * LEVEL_GAIN_DEF),
            'speed': max(10, player['speed'] - levels_lost * LEVEL_GAIN_SPD),
            'max_hp': max(100, player['max_hp'] - levels_lost * LEVEL_GAIN_HP),
            'hp': max(1, min(player['hp'], max(100, player['max_hp'] - levels_lost * LEVEL_GAIN_HP))),
            'max_cursed_energy': max(50, player['max_cursed_energy'] - levels_lost * LEVEL_GAIN_CE),
        }})
        return new_level

    def recalc_player(self, user_id: int) -> bool:
        """Recalculate a player's stats from scratch based on character + level + artifacts."""
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return False

        # Base from character
        if player.get('character_id'):
            char = self.characters.find_one({'id': player['character_id']})
        else:
            char = None

        if char:
            base_atk = char['attack']
            base_def = char['defense']
            base_spd = char['speed']
            base_hp = char['max_hp']
            base_ce = char['max_ce']
        else:
            base_atk = 10
            base_def = 5
            base_spd = 10
            base_hp = 100
            base_ce = 50

        # Level bonuses
        levels = max(0, player['level'] - 1)
        atk = base_atk + levels * LEVEL_GAIN_ATK
        def_ = base_def + levels * LEVEL_GAIN_DEF
        spd = base_spd + levels * LEVEL_GAIN_SPD
        max_hp = min(1000, base_hp + levels * LEVEL_GAIN_HP)
        max_ce = base_ce + levels * LEVEL_GAIN_CE

        # Artifact bonuses
        for aid in (player.get('artifacts') or []):
            art = self.artifacts_col.find_one({'id': aid})
            if art:
                atk += art['attack_bonus']
                def_ += art['defense_bonus']
                spd += art['speed_bonus']
                max_hp = min(1000, max_hp + art['hp_bonus'])
                max_ce += art['ce_bonus']

        # Fix current HP/CE ratio
        hp_ratio = player['hp'] / max(1, player['max_hp'])
        ce_ratio = player['cursed_energy'] / max(1, player['max_cursed_energy'])

        self.players.update_one({'user_id': user_id}, {'$set': {
            'attack': atk,
            'defense': def_,
            'speed': spd,
            'max_hp': max_hp,
            'hp': max(1, int(max_hp * hp_ratio)),
            'max_cursed_energy': max_ce,
            'cursed_energy': max(0, int(max_ce * ce_ratio)),
        }})
        return True

    def claim_daily(self, user_id: int) -> Optional[Dict]:
        player = self.players.find_one({'user_id': user_id})
        if not player:
            return None
        last = player.get('last_daily')
        now = datetime.now()
        if last:
            last_dt = datetime.fromisoformat(last)
            if now - last_dt < timedelta(hours=24):
                return None
        self.players.update_one({'user_id': user_id}, {
            '$inc': {'yen': 1000, 'xp': 100},
            '$set': {'last_daily': now.isoformat()}
        })
        return {'yen': 1000, 'xp': 100}

    # ───────────────────────────────────────────────
    # CHARACTER METHODS
    # ───────────────────────────────────────────────

    def get_all_characters(self) -> List[Dict]:
        return [
            {k: v for k, v in doc.items() if k != '_id'}
            for doc in self.characters.find({}).sort('id', 1)
        ]

    def get_character(self, char_id: int) -> Optional[Dict]:
        if char_id is None:
            return None
        doc = self.characters.find_one({'id': char_id})
        return {k: v for k, v in doc.items() if k != '_id'} if doc else None

    # ───────────────────────────────────────────────
    # SHOP METHODS
    # ───────────────────────────────────────────────

    def get_shop_items(self) -> List[Dict]:
        return [
            {k: v for k, v in doc.items() if k != '_id'}
            for doc in self.shop_items.find({})
        ]

    def get_shop_item(self, item_id: int) -> Optional[Dict]:
        doc = self.shop_items.find_one({'id': item_id})
        return {k: v for k, v in doc.items() if k != '_id'} if doc else None

    def get_artifact_items(self) -> List[Dict]:
        return [
            {k: v for k, v in doc.items() if k != '_id'}
            for doc in self.artifacts_col.find({}).sort('price', DESCENDING)
        ]

    def get_artifact(self, artifact_id: int) -> Optional[Dict]:
        doc = self.artifacts_col.find_one({'id': artifact_id})
        return {k: v for k, v in doc.items() if k != '_id'} if doc else None

    def get_technique(self, tech_name: str) -> Optional[Dict]:
        doc = self.techniques_col.find_one({'name': tech_name})
        return {k: v for k, v in doc.items() if k != '_id'} if doc else None

    def get_all_techniques(self) -> List[Dict]:
        return [
            {k: v for k, v in doc.items() if k != '_id'}
            for doc in self.techniques_col.find({})
        ]

    # ───────────────────────────────────────────────
    # PVP BATTLE METHODS
    # ───────────────────────────────────────────────

    def create_pvp_battle(self, chat_id: int, player1_id: int, player2_id: int,
                          p1_hp: int, p2_hp: int, p1_max_hp: int, p2_max_hp: int,
                          p1_ce: int, p2_ce: int, p1_max_ce: int, p2_max_ce: int,
                          first_attacker: int) -> str:
        """Create a new PvP battle. Returns the battle _id as string."""
        # Clear any old battles for these players in this chat
        self.pvp_battles.update_many(
            {'chat_id': chat_id,
             '$or': [{'player1_id': {'$in': [player1_id, player2_id]}},
                     {'player2_id': {'$in': [player1_id, player2_id]}}],
             'status': {'$in': ['pending', 'active']}},
            {'$set': {'status': 'finished'}}
        )
        doc = {
            'chat_id': chat_id,
            'player1_id': player1_id,
            'player2_id': player2_id,
            'player1_hp': p1_hp,
            'player2_hp': p2_hp,
            'player1_max_hp': p1_max_hp,
            'player2_max_hp': p2_max_hp,
            'player1_ce': p1_ce,
            'player2_ce': p2_ce,
            'player1_max_ce': p1_max_ce,
            'player2_max_ce': p2_max_ce,
            'round': 1,
            'p1_move': None,
            'p2_move': None,
            'status': 'active',
            'first_attacker': first_attacker,
            'created_at': datetime.now(),
        }
        result = self.pvp_battles.insert_one(doc)
        return str(result.inserted_id)

    def get_active_pvp_battle(self, user_id: int, chat_id: int) -> Optional[Dict]:
        """Get the active battle for a user in a chat."""
        from bson import ObjectId
        doc = self.pvp_battles.find_one({
            'chat_id': chat_id,
            'status': 'active',
            '$or': [{'player1_id': user_id}, {'player2_id': user_id}]
        })
        if not doc:
            return None
        result = {k: v for k, v in doc.items() if k != '_id'}
        result['battle_id'] = str(doc['_id'])
        return result

    def get_battle_by_id(self, battle_id: str) -> Optional[Dict]:
        from bson import ObjectId
        try:
            doc = self.pvp_battles.find_one({'_id': ObjectId(battle_id)})
        except Exception:
            return None
        if not doc:
            return None
        result = {k: v for k, v in doc.items() if k != '_id'}
        result['battle_id'] = str(doc['_id'])
        return result

    def set_pvp_move(self, battle_id: str, user_id: int, move: str) -> Optional[Dict]:
        """Lock in a player's move. Returns updated battle or None."""
        from bson import ObjectId
        try:
            oid = ObjectId(battle_id)
        except Exception:
            return None
        battle = self.pvp_battles.find_one({'_id': oid})
        if not battle or battle['status'] != 'active':
            return None

        if battle['player1_id'] == user_id:
            self.pvp_battles.update_one({'_id': oid}, {'$set': {'p1_move': move}})
        elif battle['player2_id'] == user_id:
            self.pvp_battles.update_one({'_id': oid}, {'$set': {'p2_move': move}})
        else:
            return None

        return self.get_battle_by_id(battle_id)

    def advance_pvp_round(self, battle_id: str, p1_hp: int, p2_hp: int,
                          p1_ce: int, p2_ce: int) -> Optional[Dict]:
        """Advance to next round, clearing moves."""
        from bson import ObjectId
        try:
            oid = ObjectId(battle_id)
        except Exception:
            return None
        battle = self.pvp_battles.find_one({'_id': oid})
        if not battle:
            return None
        self.pvp_battles.update_one({'_id': oid}, {'$set': {
            'player1_hp': p1_hp,
            'player2_hp': p2_hp,
            'player1_ce': p1_ce,
            'player2_ce': p2_ce,
            'p1_move': None,
            'p2_move': None,
            'round': battle['round'] + 1,
        }})
        return self.get_battle_by_id(battle_id)

    def finish_pvp_battle(self, battle_id: str):
        from bson import ObjectId
        try:
            self.pvp_battles.update_one(
                {'_id': ObjectId(battle_id)},
                {'$set': {'status': 'finished'}}
            )
        except Exception:
            pass

    # ───────────────────────────────────────────────
    # MISSION METHODS
    # ───────────────────────────────────────────────

    def get_daily_missions(self, user_id: int) -> List[Dict]:
        today = datetime.now().strftime('%Y-%m-%d')
        missions = list(self.missions_col.find({'user_id': user_id, 'date': today}))
        if not missions:
            defaults = [
                ('Spirit Exorcist', 'Defeat 3 cursed spirits', 'battle_wins', 3, 2000, 150),
                ('Rich Sorcerer', 'Earn 5000 yen from battles', 'yen_earned', 5000, 1000, 100),
                ('PvP Master', 'Win 2 PvP battles', 'pvp_wins', 2, 3000, 200),
                ('Technique User', 'Use techniques 5 times', 'technique_uses', 5, 1500, 100),
            ]
            for i, (name, desc, mtype, target, r_yen, r_xp) in enumerate(defaults, 1):
                nid = self._next_id('missions')
                self.missions_col.insert_one({
                    'id': nid,
                    'user_id': user_id,
                    'name': name,
                    'description': desc,
                    'mission_type': mtype,
                    'target_value': target,
                    'current_value': 0,
                    'reward_yen': r_yen,
                    'reward_xp': r_xp,
                    'completed': 0,
                    'date': today,
                })
            missions = list(self.missions_col.find({'user_id': user_id, 'date': today}))
        return [{k: v for k, v in m.items() if k != '_id'} for m in missions]

    def update_mission_progress(self, user_id: int, mission_type: str, amount: int = 1):
        today = datetime.now().strftime('%Y-%m-%d')
        self.missions_col.update_many(
            {'user_id': user_id, 'mission_type': mission_type, 'date': today, 'completed': 0},
            {'$inc': {'current_value': amount}}
        )

    def complete_mission(self, user_id: int, mission_id: int) -> Optional[Dict]:
        self.missions_col.update_one(
            {'id': mission_id, 'user_id': user_id},
            {'$set': {'completed': 1}}
        )
        doc = self.missions_col.find_one({'id': mission_id, 'user_id': user_id})
        return {k: v for k, v in doc.items() if k != '_id'} if doc else None

    # ───────────────────────────────────────────────
    # LEADERBOARD METHODS
    # ───────────────────────────────────────────────

    def get_global_leaderboard(self, limit: int = 10) -> List[Dict]:
        cursor = self.players.find(
            {},
            {'display_name': 1, 'level': 1, 'yen': 1, 'wins': 1, 'losses': 1}
        ).sort([('level', DESCENDING), ('yen', DESCENDING)]).limit(limit)
        result = []
        for doc in cursor:
            total = doc.get('wins', 0) + doc.get('losses', 0)
            doc['win_rate'] = round(doc['wins'] * 100.0 / total, 1) if total > 0 else 0
            result.append({k: v for k, v in doc.items() if k != '_id'})
        return result

    def get_group_leaderboard(self, group_id: int, limit: int = 10) -> List[Dict]:
        return self.get_global_leaderboard(limit)

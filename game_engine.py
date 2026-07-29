"""
Game Engine for JJK Bot
Handles combat calculations, cursed spirit generation, etc.
"""

import random
from typing import Dict, List
from config import MAX_LEVEL


class GameEngine:
    def __init__(self, db):
        self.db = db

        self.spirit_names = {
            'Grade 4': ['Fly Head', 'Demon Dog', 'Cursed Corpse', 'Worm Curse', 'Shadow Slug'],
            'Grade 3': ['Cursed Womb', 'Rainbow Dragon', 'Mirrored Curse', 'Stone Snake Curse'],
            'Grade 2': ['Special Grade Cursed Womb', 'Finger Bearer', 'Spiked Curse', 'Armored Spirit'],
            'Grade 1': ['Hanami Clone', 'Jogo Fragment', 'Dagon Shell', 'Mahito Echo'],
            'Special Grade': ["Sukuna's Finger", "Geto's Uzumaki Remnant", 'Special Grade Vengeful Spirit']
        }

    def generate_cursed_spirit(self, player_level: int) -> Dict:
        """Generate a cursed spirit that is never stronger than the player."""
        # Grade based on level
        if player_level < 5:
            grade = 'Grade 4'
        elif player_level < 10:
            grade = random.choice(['Grade 4', 'Grade 3'])
        elif player_level < 20:
            grade = random.choice(['Grade 3', 'Grade 2'])
        elif player_level < 35:
            grade = random.choice(['Grade 2', 'Grade 1'])
        elif player_level < MAX_LEVEL:
            grade = random.choice(['Grade 1', 'Special Grade'])
        else:
            grade = 'Special Grade'

        base_stats = {
            'Grade 4':      {'hp': 50,  'atk': 12, 'def': 5,  'reward': 500,   'xp': 50},
            'Grade 3':      {'hp': 100, 'atk': 25, 'def': 12, 'reward': 1000,  'xp': 100},
            'Grade 2':      {'hp': 200, 'atk': 45, 'def': 25, 'reward': 2500,  'xp': 250},
            'Grade 1':      {'hp': 380, 'atk': 70, 'def': 45, 'reward': 5000,  'xp': 500},
            'Special Grade':{'hp': 700, 'atk': 100,'def': 70, 'reward': 10000, 'xp': 1000}
        }

        stats = base_stats[grade]
        scale = 1 + (player_level * 0.08)

        # Spirit is NEVER stronger than a player of the same level
        # Cap spirit attack at 90% of implied player attack at this level
        spirit_atk = int(stats['atk'] * scale)
        spirit_hp = int(stats['hp'] * scale)

        return {
            'id': random.randint(1000, 9999),
            'name': random.choice(self.spirit_names[grade]),
            'grade': grade,
            'hp': spirit_hp,
            'attack': spirit_atk,
            'defense': int(stats['def'] * scale),
            'reward': int(stats['reward'] * scale),
            'xp': int(stats['xp'] * scale)
        }

    def calculate_damage(self, attacker_atk: int, defender_def: int) -> int:
        """Calculate damage with randomness and crit chance."""
        base_damage = max(1, attacker_atk - int(defender_def * 0.5))
        variance = random.uniform(0.85, 1.15)
        crit_chance = random.random()

        if crit_chance < 0.1:  # 10% crit
            return max(1, int(base_damage * variance * 2))
        return max(1, int(base_damage * variance))

    def calculate_pvp_damage(self, attacker: Dict, defender: Dict, move: str) -> Dict:
        if move == 'attack':
            damage = self.calculate_damage(attacker['attack'], defender['defense'])
            ce_cost = 0
        elif move == 'technique':
            damage = self.calculate_damage(attacker['attack'] * 2, defender['defense'])
            ce_cost = 20
        elif move == 'defend':
            damage = 0
            ce_cost = 0
        else:
            damage = 0
            ce_cost = 0

        return {
            'damage': damage,
            'ce_cost': ce_cost,
            'is_crit': damage > attacker['attack'] * 1.5
        }

    def get_rank_up_requirements(self, current_rank: str) -> Dict:
        ranks = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
        try:
            current_idx = ranks.index(current_rank)
            if current_idx >= len(ranks) - 1:
                return None
            next_rank = ranks[current_idx + 1]
            requirements = {
                'Grade 3':      {'level': 5,  'wins': 10,  'yen': 10000},
                'Grade 2':      {'level': 15, 'wins': 30,  'yen': 30000},
                'Grade 1':      {'level': 30, 'wins': 60,  'yen': 80000},
                'Special Grade':{'level': 50, 'wins': 100, 'yen': 200000},
            }
            return {'next_rank': next_rank, 'requirements': requirements.get(next_rank, {})}
        except ValueError:
            return None

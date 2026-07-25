"""
Game Engine for JJK Bot
Handles combat calculations, cursed spirit generation, etc.
"""

import random
from typing import Dict, List
from database import Database

class GameEngine:
    def __init__(self, db: Database):
        self.db = db
        
        # Cursed spirit names by grade
        self.spirit_names = {
            'Grade 4': ['Fly Head', 'Demon Dog', 'Cursed Corpse'],
            'Grade 3': ['Cursed Womb', 'Rainbow Dragon', 'Cursed Spirit'],
            'Grade 2': ['Special Grade Cursed Womb', 'Finger Bearer', 'Cursed Spirit'],
            'Grade 1': ['Hanami', 'Jogo', 'Dagon', 'Mahito'],
            'Special Grade': ['Sukuna (Finger)', 'Geto\'s Uzumaki', 'Special Grade Vengeful Spirit']
        }
    
    def generate_cursed_spirit(self, player_level: int) -> Dict:
        """Generate a cursed spirit based on player level"""
        
        # Determine grade based on player level
        if player_level < 5:
            grade = 'Grade 4'
        elif player_level < 10:
            grade = random.choice(['Grade 4', 'Grade 3'])
        elif player_level < 20:
            grade = random.choice(['Grade 3', 'Grade 2'])
        elif player_level < 30:
            grade = random.choice(['Grade 2', 'Grade 1'])
        else:
            grade = random.choice(['Grade 1', 'Special Grade'])
        
        # Base stats by grade
        base_stats = {
            'Grade 4': {'hp': 50, 'atk': 15, 'def': 5, 'reward': 500, 'xp': 50},
            'Grade 3': {'hp': 100, 'atk': 30, 'def': 15, 'reward': 1000, 'xp': 100},
            'Grade 2': {'hp': 200, 'atk': 50, 'def': 30, 'reward': 2500, 'xp': 250},
            'Grade 1': {'hp': 400, 'atk': 80, 'def': 50, 'reward': 5000, 'xp': 500},
            'Special Grade': {'hp': 800, 'atk': 120, 'def': 80, 'reward': 10000, 'xp': 1000}
        }
        
        stats = base_stats[grade]
        
        # Scale with player level
        scale = 1 + (player_level * 0.1)
        
        return {
            'id': random.randint(1000, 9999),
            'name': random.choice(self.spirit_names[grade]),
            'grade': grade,
            'hp': int(stats['hp'] * scale),
            'attack': int(stats['atk'] * scale),
            'defense': int(stats['def'] * scale),
            'reward': int(stats['reward'] * scale),
            'xp': int(stats['xp'] * scale)
        }
    
    def calculate_damage(self, attacker_atk: int, defender_def: int) -> int:
        """Calculate damage with some randomness"""
        base_damage = max(1, attacker_atk - (defender_def * 0.5))
        variance = random.uniform(0.8, 1.2)
        crit_chance = random.random()
        
        if crit_chance < 0.1:  # 10% crit chance
            return int(base_damage * variance * 2)
        
        return int(base_damage * variance)
    
    def calculate_pvp_damage(self, attacker: Dict, defender: Dict, move: str) -> Dict:
        """Calculate PvP damage"""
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
    
    def check_level_up(self, player: Dict) -> bool:
        """Check if player should level up"""
        return player['xp'] >= player['xp_needed']
    
    def get_rank_up_requirements(self, current_rank: str) -> Dict:
        """Get requirements for next rank"""
        ranks = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
        
        try:
            current_idx = ranks.index(current_rank)
            if current_idx >= len(ranks) - 1:
                return None
            
            next_rank = ranks[current_idx + 1]
            requirements = {
                'Grade 3': {'level': 5, 'wins': 10, 'yen': 10000},
                'Grade 2': {'level': 15, 'wins': 30, 'yen': 30000},
                'Grade 1': {'level': 30, 'wins': 60, 'yen': 80000},
                'Special Grade': {'level': 50, 'wins': 100, 'yen': 200000}
            }
            
            return {
                'next_rank': next_rank,
                'requirements': requirements.get(next_rank, {})
            }
        except ValueError:
            return None
      

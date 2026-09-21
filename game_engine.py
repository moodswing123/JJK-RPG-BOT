"""Shared combat calculations for PvE, PvP, and practice battles."""

import random
from enum import Enum
from typing import Dict

from config import (
    MAX_LEVEL, DAMAGE_VARIANCE_MIN, DAMAGE_VARIANCE_MAX,
    CRIT_CHANCE, CRIT_MULTIPLIER, SUKUNA_DAMAGE_MULTIPLIER,
    SUKUNA_DEFENSE_PENETRATION, GOJO_DAMAGE_REDUCTION,
    GOJO_DODGE_CHANCE, JOJO_CRIT_BONUS,
)


class BattleResult(str, Enum):
    """Terminal outcomes shared by PvE and practice battle cleanup."""
    VICTORY = "victory"
    DEFEAT = "defeat"
    DRAW = "draw"
    INSTANT_DEFEAT = "instant_defeat"


class GameEngine:
    def __init__(self, db):
        self.db = db
        self.spirit_names = {
            'Grade 4': ['Fly Head', 'Demon Dog', 'Cursed Corpse', 'Worm Curse', 'Shadow Slug'],
            'Grade 3': ['Cursed Womb', 'Rainbow Dragon', 'Mirrored Curse', 'Stone Snake Curse'],
            'Grade 2': ['Special Grade Cursed Womb', 'Finger Bearer', 'Spiked Curse', 'Armored Spirit'],
            'Grade 1': ['Hanami Clone', 'Jogo Fragment', 'Dagon Shell', 'Mahito Echo'],
            'Special Grade': ["Sukuna's Finger", "Geto's Uzumaki Remnant", 'Special Grade Vengeful Spirit'],
        }

    @staticmethod
    def character_modifiers(player: Dict) -> Dict:
        """Return bounded passives while preserving distinct character identity."""
        cid = player.get('character_id')
        if cid in (5, 23):
            return {'damage_multiplier': SUKUNA_DAMAGE_MULTIPLIER,
                    'defense_penetration': SUKUNA_DEFENSE_PENETRATION,
                    'damage_reduction': 0.0, 'crit_bonus': 0.0,
                    'dodge_chance': 0.0, 'passive': 'King of Curses'}
        if cid == 4:
            return {'damage_multiplier': 1.0, 'defense_penetration': 0.0,
                    'damage_reduction': GOJO_DAMAGE_REDUCTION,
                    'crit_bonus': 0.0, 'dodge_chance': GOJO_DODGE_CHANCE,
                    'passive': 'Limitless'}
        if cid == 25:
            return {'damage_multiplier': 1.0, 'defense_penetration': 0.0,
                    'damage_reduction': 0.0, 'crit_bonus': JOJO_CRIT_BONUS,
                    'dodge_chance': 0.0, 'passive': 'Star Platinum Precision'}
        return {'damage_multiplier': 1.0, 'defense_penetration': 0.0,
                'damage_reduction': 0.0, 'crit_bonus': 0.0,
                'dodge_chance': 0.0, 'passive': None}

    @staticmethod
    def _player_power(player: Dict) -> float:
        return (player['attack'] * 2.0 + player['defense'] * 1.5 +
                player['speed'] + player['max_hp'] * 0.20 +
                player['max_cursed_energy'] * 0.25)

    def generate_cursed_spirit(self, player_or_level) -> Dict:
        """Generate an encounter from current combat stats, not a stale level multiplier."""
        if isinstance(player_or_level, dict):
            player = player_or_level
            level = int(player.get('level', 1))
            player_power = self._player_power(player)
            player_max_hp = max(100, int(player.get('max_hp', 100)))
        else:
            level = max(1, int(player_or_level))
            player = {
                'attack': 10 + (level - 1) * 5, 'defense': 5 + (level - 1) * 3,
                'speed': 10 + (level - 1) * 2, 'max_hp': 100 + (level - 1) * 10,
                'max_cursed_energy': 50 + (level - 1) * 5,
            }
            player_power = self._player_power(player)
            player_max_hp = player['max_hp']

        if level < 5:
            grade = 'Grade 4'
        elif level < 10:
            grade = random.choice(['Grade 4', 'Grade 3'])
        elif level < 20:
            grade = random.choice(['Grade 3', 'Grade 2'])
        elif level < 35:
            grade = random.choice(['Grade 2', 'Grade 1'])
        elif level < MAX_LEVEL:
            grade = random.choice(['Grade 1', 'Special Grade'])
        else:
            grade = 'Special Grade'

        # Grade is a difficulty band; actual strength follows the player's build.
        power_ratio = {'Grade 4': .78, 'Grade 3': .82, 'Grade 2': .88,
                       'Grade 1': .96, 'Special Grade': 1.04}[grade]
        target_power = player_power * power_ratio * random.uniform(.94, 1.06)
        attack = max(1, int(target_power / 5.8))
        defense = max(0, int(target_power / 8.0))
        speed = max(1, int(player['speed'] * random.uniform(.82, .98)))
        max_hp_cap = player_max_hp if grade in ('Grade 1', 'Special Grade') else int(player_max_hp * .90)
        hp_ratio = {'Grade 4': .30, 'Grade 3': .34, 'Grade 2': .44,
                    'Grade 1': .52, 'Special Grade': .75}[grade]
        cap_ratio = {'Grade 4': .35, 'Grade 3': .35, 'Grade 2': .27,
                     'Grade 1': .23, 'Special Grade': .18}[grade]
        spirit_hp = max(1, min(max_hp_cap, int(target_power * hp_ratio)))
        # Keep the established Special Grade reward value ('reward': 20000)
        # while scaling combat stats from the player's actual build.
        base_rewards = {'Grade 4': (1000, 50), 'Grade 3': (2000, 100),
                        'Grade 2': (5000, 250), 'Grade 1': (10000, 500),
                        'Special Grade': (20000, 1000)}
        reward, xp = base_rewards[grade]
        return {
            'id': random.randint(1000, 999999), 'name': random.choice(self.spirit_names[grade]),
            'grade': grade, 'hp': spirit_hp, 'max_hp': spirit_hp,
            'attack': attack, 'defense': defense, 'speed': speed,
            'damage_cap_ratio': cap_ratio,
            'reward': reward, 'xp': xp,
        }

    def calculate_damage(self, attacker_atk: int, defender_def: int,
                         target_max_hp: int = None, technique_multiplier: float = 1.0,
                         attacker_level: int = 1, defender_level: int = 1,
                         attacker_modifiers: Dict = None,
                         defender_modifiers: Dict = None,
                         damage_cap_ratio: float = 0.35) -> int:
        """Diminishing-returns mitigation with controlled variance and critical hits."""
        effective_attack = max(1.0, float(attacker_atk) * max(.1, float(technique_multiplier)))
        attacker_modifiers = attacker_modifiers or {}
        defender_modifiers = defender_modifiers or {}
        dodge_chance = max(0.0, min(0.20, float(defender_modifiers.get('dodge_chance', 0))))
        if dodge_chance and random.random() < dodge_chance:
            return 0
        penetration = max(0.0, min(0.35, float(attacker_modifiers.get('defense_penetration', 0))))
        defense = max(0.0, float(defender_def) * (1.0 - penetration))
        defense_ratio = defense / (defense + effective_attack * 1.35)
        damage = effective_attack * (1.0 - defense_ratio)
        damage *= random.uniform(DAMAGE_VARIANCE_MIN, DAMAGE_VARIANCE_MAX)
        crit_bonus = max(0.0, float(attacker_modifiers.get('crit_bonus', 0)))
        if random.random() < min(.15, CRIT_CHANCE + crit_bonus + max(0, attacker_level - defender_level) * .001):
            damage *= CRIT_MULTIPLIER
        damage *= max(0.5, float(attacker_modifiers.get('damage_multiplier', 1.0)))
        damage *= max(0.0, 1.0 - min(0.5, float(defender_modifiers.get('damage_reduction', 0))))
        result = max(1, int(damage))
        if target_max_hp and target_max_hp > 0:
            result = min(result, max(1, int(target_max_hp * max(.10, min(.60, damage_cap_ratio)))))
        return result

    def calculate_pvp_damage(self, attacker: Dict, defender: Dict, move: str) -> Dict:
        multiplier = 1.8 if move == 'technique' else 1.0
        cost = 20 if move == 'technique' else 0
        damage = 0 if move == 'defend' else self.calculate_damage(
            attacker['attack'], defender['defense'], defender.get('max_hp'), multiplier,
            attacker.get('level', 1), defender.get('level', 1))
        return {'damage': damage, 'ce_cost': cost, 'is_crit': damage > attacker['attack'] * 1.5}

    def get_rank_up_requirements(self, current_rank: str) -> Dict:
        ranks = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
        try:
            idx = ranks.index(current_rank)
        except ValueError:
            return None
        if idx >= len(ranks) - 1:
            return None
        next_rank = ranks[idx + 1]
        requirements = {'Grade 3': {'level': 5, 'wins': 10, 'yen': 10000},
                        'Grade 2': {'level': 15, 'wins': 30, 'yen': 30000},
                        'Grade 1': {'level': 30, 'wins': 60, 'yen': 80000},
                        'Special Grade': {'level': 50, 'wins': 100, 'yen': 200000}}
        return {'next_rank': next_rank, 'requirements': requirements[next_rank]}

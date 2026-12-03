"""Shared combat calculations for PvE, PvP, and practice battles."""

import random
import math
from enum import Enum
from typing import Dict

from config import (
    MAX_LEVEL, DAMAGE_VARIANCE_MIN, DAMAGE_VARIANCE_MAX,
    CRIT_CHANCE, CRIT_MULTIPLIER, SUKUNA_DAMAGE_MULTIPLIER,
    SUKUNA_DEFENSE_PENETRATION, GOJO_DAMAGE_REDUCTION,
    GOJO_DODGE_CHANCE, DEFAULT_DAMAGE_CAP_RATIO, STAT_CAPS,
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
    def cap_damage(damage: int, target_max_hp: int = None,
                   damage_cap_ratio: float = DEFAULT_DAMAGE_CAP_RATIO) -> int:
        """Apply the same absolute per-hit cap after strategy/effect bonuses."""
        import math
        try:
            raw = float(damage)
            ratio = float(damage_cap_ratio)
            hp = float(target_max_hp) if target_max_hp is not None else None
        except (TypeError, ValueError, OverflowError):
            raw, ratio, hp = 1.0, DEFAULT_DAMAGE_CAP_RATIO, None
        if not math.isfinite(raw):
            raw = 1.0
        if not math.isfinite(ratio):
            ratio = DEFAULT_DAMAGE_CAP_RATIO
        ratio = max(.05, min(.60, ratio))
        result = max(0, int(raw))
        if hp is not None and math.isfinite(hp):
            result = min(result, max(1, int(max(1, hp) * ratio)))
        return result

    @staticmethod
    def character_modifiers(player: Dict) -> Dict:
        """Return bounded passives while preserving distinct character identity."""
        cid = player.get('character_id')
        passives = {
            1: {'crit_bonus': .04, 'passive': 'Divergent Fist'},
            2: {'dodge_chance': .06, 'passive': 'Ten Shadows'},
            3: {'defense_penetration': .06, 'passive': 'Straw Doll Technique'},
            4: {'damage_reduction': GOJO_DAMAGE_REDUCTION,
                'dodge_chance': GOJO_DODGE_CHANCE, 'passive': 'Infinity / Six Eyes'},
            5: {'damage_multiplier': SUKUNA_DAMAGE_MULTIPLIER,
                'defense_penetration': SUKUNA_DEFENSE_PENETRATION, 'passive': 'King of Curses'},
            6: {'damage_multiplier': 1.08, 'passive': 'Rika / Copy'},
            7: {'damage_reduction': .08, 'passive': 'Fever State'},
            8: {'dodge_chance': .08, 'passive': 'Boogie Woogie'},
            9: {'defense_penetration': .08, 'passive': 'Blood Manipulation'},
            10: {'crit_bonus': .04, 'passive': 'Judicial Insight'},
            11: {'damage_reduction': .08, 'passive': 'Heavenly Restriction'},
            12: {'crit_bonus': .04, 'passive': 'Cursed Speech'},
            13: {'damage_reduction': .10, 'passive': 'Cursed Corpse Core'},
            14: {'damage_multiplier': 1.10, 'passive': 'Disaster Flames'},
            15: {'damage_reduction': .08, 'passive': 'Idle Transfiguration'},
            16: {'damage_reduction': .10, 'passive': 'Disaster Tides'},
            17: {'damage_reduction': .12, 'passive': 'Disaster Plants'},
            18: {'dodge_chance': .04, 'passive': 'Moon Dregs'},
            19: {'damage_reduction': .08, 'passive': 'Wound Stabilization'},
            20: {'crit_bonus': .06, 'passive': 'Ratio Technique'},
            21: {'damage_reduction': .10, 'passive': 'Reverse Cursed Technique'},
            22: {'damage_multiplier': 1.08, 'passive': 'Explosion Style'},
            23: {'damage_multiplier': 1.28, 'defense_penetration': .16,
                 'passive': 'Heian-era Shrine'},
            24: {'damage_multiplier': 1.12, 'passive': 'Cursed Spirit Manipulation'},
            25: {'damage_multiplier': 1.08, 'damage_reduction': .05,
                 'passive': 'Sunshine'},
        }
        base = {'damage_multiplier': 1.0, 'defense_penetration': 0.0,
                'damage_reduction': 0.0, 'crit_bonus': 0.0,
                'dodge_chance': 0.0, 'passive': None}
        base.update(passives.get(cid, {}))
        return base

    @staticmethod
    def _player_power(player: Dict) -> float:
        def bounded(stat, limit, default):
            try:
                value = float(player.get(stat, default))
                return max(0.0, min(float(limit), value)) if math.isfinite(value) else float(default)
            except (TypeError, ValueError, OverflowError):
                return float(default)
        return (bounded('attack', STAT_CAPS['attack'], 1) * 2.0 +
                bounded('defense', STAT_CAPS['defense'], 0) * 1.5 +
                bounded('speed', STAT_CAPS['speed'], 1) +
                bounded('max_hp', STAT_CAPS['max_hp'], 100) * 0.20 +
                bounded('max_cursed_energy', STAT_CAPS['max_cursed_energy'], 50) * 0.25)

    def generate_cursed_spirit(self, player_or_level) -> Dict:
        """Generate an encounter from current combat stats, not a stale level multiplier."""
        if isinstance(player_or_level, dict):
            player = dict(player_or_level)
            try:
                level = max(1, min(MAX_LEVEL, int(player.get('level', 1) or 1)))
            except (TypeError, ValueError, OverflowError):
                level = 1
            defaults = {'attack': 1, 'defense': 0, 'speed': 1, 'max_hp': 100,
                        'max_cursed_energy': 50}
            for stat, cap in STAT_CAPS.items():
                default = defaults[stat]
                try:
                    value = float(player.get(stat, default))
                    player[stat] = max(0, min(cap, int(value))) if math.isfinite(value) else default
                except (TypeError, ValueError, OverflowError):
                    player[stat] = default
            player_power = self._player_power(player)
            player_max_hp = max(100, min(STAT_CAPS['max_hp'], int(player.get('max_hp', 100))))
        else:
            try:
                level = max(1, min(MAX_LEVEL, int(player_or_level)))
            except (TypeError, ValueError, OverflowError):
                level = 1
            player = {
                'attack': 10 + (level - 1) * 3, 'defense': 5 + (level - 1) * 2,
                'speed': 10 + (level - 1), 'max_hp': 100 + (level - 1) * 8,
                'max_cursed_energy': 50 + (level - 1) * 4,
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
        attack = max(1, min(STAT_CAPS['attack'], int(target_power / 5.8)))
        defense = max(0, min(STAT_CAPS['defense'], int(target_power / 8.0)))
        speed = max(1, min(STAT_CAPS['speed'], int(player['speed'] * random.uniform(.82, .98))))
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
                         damage_cap_ratio: float = DEFAULT_DAMAGE_CAP_RATIO) -> int:
        """Bounded shared damage pipeline for PvP, PvE and practice modes."""
        import math

        def finite(value, default):
            try:
                result = float(value)
                return result if math.isfinite(result) else default
            except (TypeError, ValueError, OverflowError):
                return default

        move_scale = max(.1, min(3.0, finite(technique_multiplier, 1.0)))
        effective_attack = max(1.0, min(600.0, finite(attacker_atk, 1.0))) * .20 * move_scale
        attacker_modifiers = attacker_modifiers or {}
        defender_modifiers = defender_modifiers or {}
        dodge_chance = max(0.0, min(0.35, finite(defender_modifiers.get('dodge_chance', 0), 0)))
        if dodge_chance and random.random() < dodge_chance:
            return 0
        penetration = max(0.0, min(0.50, finite(attacker_modifiers.get('defense_penetration', 0), 0)))
        defense = max(0.0, min(600.0, finite(defender_def, 0)) * (1.0 - penetration))
        defense_ratio = defense / (defense + effective_attack * 1.35)
        damage = effective_attack * (1.0 - defense_ratio)
        damage *= random.uniform(DAMAGE_VARIANCE_MIN, DAMAGE_VARIANCE_MAX)
        crit_bonus = max(0.0, min(.15, finite(attacker_modifiers.get('crit_bonus', 0), 0)))
        a_level = int(max(1, min(MAX_LEVEL, finite(attacker_level, 1))))
        d_level = int(max(1, min(MAX_LEVEL, finite(defender_level, 1))))
        level_edge = max(-.03, min(.03, (a_level - d_level) * .0005))
        if random.random() < max(.01, min(.20, CRIT_CHANCE + crit_bonus + level_edge)):
            damage *= CRIT_MULTIPLIER
        damage *= max(.75, min(1.50, finite(attacker_modifiers.get('damage_multiplier', 1.0), 1.0)))
        reduction = max(0.0, min(.65, finite(defender_modifiers.get('damage_reduction', 0), 0)))
        damage *= 1.0 - reduction
        taken = max(.50, min(1.50, finite(defender_modifiers.get('damage_taken_multiplier', 1.0), 1.0)))
        damage *= taken
        cap_ratio = max(.05, min(.60, finite(damage_cap_ratio, DEFAULT_DAMAGE_CAP_RATIO)))
        if target_max_hp is not None:
            hp_cap = max(1, int(max(1, finite(target_max_hp, 1)) * cap_ratio))
            damage = min(damage, hp_cap)
        return max(1, int(damage))

    def calculate_pvp_damage(self, attacker: Dict, defender: Dict, move: str) -> Dict:
        multiplier = 1.5 if move == 'technique' else 1.0
        cost = 20 if move == 'technique' else 0
        attacker_modifiers = self.character_modifiers(attacker)
        defender_modifiers = self.character_modifiers(defender)
        damage = 0 if move == 'defend' else self.calculate_damage(
            attacker['attack'], defender['defense'], defender.get('max_hp'), multiplier,
            attacker.get('level', 1), defender.get('level', 1),
            attacker_modifiers=attacker_modifiers, defender_modifiers=defender_modifiers)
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

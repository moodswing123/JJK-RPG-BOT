"""Regression tests for the anime-grounded combat rebalance; run with python3."""
import ast
import importlib.util
import json
import math
import os
import random
import unittest
from contextlib import contextmanager
from datetime import datetime
from typing import Optional
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("POSTGRES_URL", "postgresql://unused:unused@127.0.0.1/unused")

from config import (  # noqa: E402
    MAX_LEVEL, STAT_CAPS, xp_required_for_level, sunshine_state,
    SUNSHINE_PEAK_MULTIPLIER, SUNSHINE_EXHAUSTION_MULTIPLIER,
    TACTICAL_GUARD_DAMAGE_RATIO, TACTICAL_DOMAIN_GUARD_RATIO,
    TACTICAL_DODGE_BASE_CHANCE, TACTICAL_DODGE_MAX_CHANCE,
    DOMAIN_MIN_LEVEL, DOMAIN_UNLOCK_WINS, DOMAIN_REFINEMENT_WINS,
    DOMAIN_MIN_PVP_WINS, DOMAIN_MIN_COMBO_MILESTONES,
    DOMAIN_MIN_PERFECT_MOMENTS, ROSTER_MOVE_DAMAGE_BOOST,
    BOT_FIGHT_PLAYER_DAMAGE_MULTIPLIER,
)
ROOT = Path(__file__).parent

_engine_spec = importlib.util.spec_from_file_location(
    'jjk_rebalance_engine', ROOT / 'game_engine.py')
_engine_module = importlib.util.module_from_spec(_engine_spec)
_engine_spec.loader.exec_module(_engine_module)
GameEngine = _engine_module.GameEngine


class _Cursor:
    def __init__(self, rows=None, row=None):
        self.rows = rows or []
        self.row = row
        self._c = self
        self.rowcount = 1

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, rows):
        self.rows = rows
        self.moves = {}
        self.statements = []
        self.player_row = None

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        if sql.lstrip().startswith("SELECT id, attacks"):
            return _Cursor(self.rows)
        if sql.lstrip().startswith("SELECT * FROM players"):
            return _Cursor(row=self.player_row)
        if sql.lstrip().startswith("UPDATE characters SET attacks"):
            self.moves[int(params[1])] = json.loads(params[0])
        return _Cursor()


class _MigrationHarness:
    def __init__(self, rows):
        self.connection = _Connection(rows)

    @contextmanager
    def _conn(self):
        yield self.connection


def _extract_database_method(method_name, namespace):
    tree = ast.parse((ROOT / 'database.py').read_text())
    database_class = next(node for node in tree.body
                          if isinstance(node, ast.ClassDef) and node.name == 'Database')
    method = next(node for node in database_class.body
                   if isinstance(node, ast.FunctionDef) and node.name == method_name)
    module = ast.Module(body=[method], type_ignores=[])
    exec(compile(module, str(ROOT / 'database.py'), 'exec'), namespace)
    return namespace[method_name]


_safe_bonus = _extract_database_method('_safe_bonus', {})
_roster_migration = _extract_database_method('_migrate_roster_move_balance', {
    'json': json, 'ROSTER_MOVE_DAMAGE_BOOST': ROSTER_MOVE_DAMAGE_BOOST})
_update_player_stat = _extract_database_method(
    'update_player_stat', {'json': json, 'STAT_CAPS': STAT_CAPS})
_add_xp = _extract_database_method('add_xp', {
    'MAX_LEVEL': MAX_LEVEL, 'STAT_CAPS': STAT_CAPS,
    'LEVEL_GAIN_ATK': 3, 'LEVEL_GAIN_DEF': 2, 'LEVEL_GAIN_SPD': 1,
    'LEVEL_GAIN_HP': 8, 'LEVEL_GAIN_CE': 4,
    'xp_required_for_level': xp_required_for_level,
})
_add_win = _extract_database_method('add_win', {
    'datetime': datetime, 'Optional': Optional,
    'DOMAIN_UNLOCK_WINS': DOMAIN_UNLOCK_WINS,
    'DOMAIN_REFINEMENT_WINS': DOMAIN_REFINEMENT_WINS,
})


class _MutationHarness(_MigrationHarness):
    _safe_bonus = staticmethod(_safe_bonus)

    def __init__(self, player):
        super().__init__([])
        self.player = dict(player)
        self.connection.player_row = dict(player)

    def get_player(self, user_id):
        return dict(self.player)


class _ProgressionHarness(_MutationHarness):
    def __init__(self, player):
        super().__init__(player)
        self.saved = None

    def _conn(self):
        @contextmanager
        def transaction():
            class Cursor:
                def execute(inner, sql, params):
                    self.saved = (sql, params)
                    return inner
            yield Cursor()
        return transaction()


class _OwnerDomainHarness:
    def __init__(self, wins=0, domain=None, player_exists=True):
        self.wins = wins
        self.domain = domain
        self.player_exists = player_exists
        self.insert_params = []
        self.statements = []

    @contextmanager
    def _conn(self):
        harness = self

        class Cursor:
            def execute(inner, sql, params=None):
                harness.statements.append((sql, params))
                if sql.startswith('SELECT wins FROM players'):
                    return _Cursor(row={'wins': harness.wins} if harness.player_exists else None)
                if sql.startswith('SELECT id FROM user_domains'):
                    return _Cursor(row={'id': harness.domain['id']} if harness.domain else None)
                if sql.startswith('INSERT INTO user_domains'):
                    harness.insert_params.append(params)
                    harness.domain = {'id': 9, 'domain_name': params[1], 'power': 100}
                return inner

        yield Cursor()


class _DomainWinHarness:
    def __init__(self, wins=0, domain=None):
        self.wins = wins
        self.domain = domain

    @contextmanager
    def _conn(self):
        harness = self

        class Cursor:
            def execute(inner, sql, params=None):
                if sql.startswith('UPDATE players SET wins=wins+1'):
                    harness.wins += 1
                    return _Cursor(row={'wins': harness.wins})
                if sql.startswith('SELECT id, domain_name, power, refinement'):
                    return _Cursor(row=dict(harness.domain) if harness.domain else None)
                if sql.startswith('INSERT INTO user_domains'):
                    user_id, name, power, created_at, wins = params
                    harness.domain = {
                        'id': 1, 'user_id': user_id, 'domain_name': name,
                        'power': power, 'refinement': 1, 'mastery': 0,
                        'wins_at_unlock': wins,
                    }
                elif sql.startswith('UPDATE user_domains SET refinement=1'):
                    harness.domain.update(refinement=1, mastery=0, wins_at_unlock=params[0])
                elif sql.startswith('UPDATE user_domains SET refinement='):
                    harness.domain.update(refinement=params[0], mastery=params[1], power=params[2])
                return inner

        yield Cursor()


def _extract_function(path, function_name, namespace):
    tree = ast.parse(Path(path).read_text())
    node = next(n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == function_name)
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, str(path), "exec"), namespace)
    return namespace[function_name]


class RebalanceInvariantTests(unittest.TestCase):
    def test_stat_caps_and_xp_curve(self):
        self.assertEqual(STAT_CAPS, {
            'attack': 600, 'defense': 600, 'speed': 500,
            'max_hp': 2000, 'max_cursed_energy': 1500,
        })
        self.assertEqual(MAX_LEVEL, 100)
        for level in (1, 50, 100):
            self.assertEqual(xp_required_for_level(level),
                             math.ceil(100 + 12 * level + 1.5 * level * level))
        self.assertEqual(xp_required_for_level(101), xp_required_for_level(100))

    def test_xp_progression_caps_combat_level_and_preserves_mastery_xp(self):
        harness = _ProgressionHarness({
            'user_id': 9, 'level': 100, 'xp': 0, 'attack': 600,
            'defense': 600, 'speed': 500, 'max_hp': 2000, 'hp': 1500,
            'max_cursed_energy': 1500,
        })
        _add_xp(harness, 9, 100_000)
        sql, values = harness.saved
        self.assertIn('level=%s', sql)
        self.assertEqual(values[2], 100)
        self.assertEqual(values[0], 100_000)
        self.assertEqual(values[3], 0)
        self.assertEqual(values[4:10], (600, 600, 500, 2000, 1500, 1500))

    def test_sunshine_has_short_peak_and_exhaustion(self):
        self.assertEqual(sunshine_state(1), ('dawn', .86))
        self.assertEqual(sunshine_state(2)[0], 'rising')
        self.assertEqual(sunshine_state(3)[0], 'rising')
        self.assertEqual(sunshine_state(4), ('peak', SUNSHINE_PEAK_MULTIPLIER))
        self.assertEqual(sunshine_state(5), ('peak', SUNSHINE_PEAK_MULTIPLIER))
        self.assertEqual(sunshine_state(6), ('exhausted', SUNSHINE_EXHAUSTION_MULTIPLIER))
        self.assertEqual(sunshine_state('not-a-round')[0], 'dawn')

    def test_shared_damage_is_bounded_and_bad_inputs_are_safe(self):
        engine = GameEngine(None)
        for _ in range(100):
            damage = engine.calculate_damage(
                10**9, -10**9, target_max_hp=1000, technique_multiplier=10**9,
                damage_cap_ratio=.35)
            self.assertGreaterEqual(damage, 1)
            self.assertLessEqual(damage, 350)
        self.assertLessEqual(engine.cap_damage(10**9, 1000, .45), 450)
        self.assertEqual(engine.cap_damage(float('inf'), 1000), 1)

    def test_character_passives_are_bounded_and_single_stage(self):
        modifiers = [GameEngine.character_modifiers({'character_id': cid})
                     for cid in range(1, 26)]
        for passive in modifiers:
            self.assertLessEqual(passive['damage_multiplier'], 1.28)
            self.assertLessEqual(passive['damage_reduction'], .22)
            self.assertLessEqual(passive['defense_penetration'], .16)
            self.assertLessEqual(passive['dodge_chance'], .10)
        self.assertEqual(GameEngine.character_modifiers({'character_id': 5})['damage_multiplier'], 1.18)

    def test_direct_stats_and_api_payload_are_clamped(self):
        harness = _MutationHarness({
            'user_id': 1, 'attack': 590, 'defense': 250, 'speed': 250,
            'hp': 450, 'max_hp': 700, 'cursed_energy': 500,
            'max_cursed_energy': 600, 'stat_bonuses': '{}',
        })
        _update_player_stat(harness, 1, 'attack', 10**9)
        update = next((sql, params) for sql, params in harness.connection.statements
                      if sql.startswith('UPDATE players SET attack='))
        self.assertEqual(update[1][0], STAT_CAPS['attack'])
        _update_player_stat(harness, 1, 'max_hp', 300)
        update = next((sql, params) for sql, params in harness.connection.statements
                      if sql.startswith('UPDATE players SET max_hp='))
        self.assertIn('LEAST(hp,%s)', update[0])
        api_payload = _extract_function(ROOT / 'web_api.py', '_player_payload',
                                        {'STAT_CAPS': STAT_CAPS, 'MAX_LEVEL': MAX_LEVEL})
        payload = api_payload({
            'user_id': 1, 'level': 1000, 'attack': 10000, 'defense': -5,
            'speed': 10000, 'max_hp': 10000, 'hp': 10000,
            'max_cursed_energy': 10000, 'cursed_energy': 10000,
        })
        self.assertLessEqual(payload['level'], 100)
        self.assertLessEqual(payload['attack'], 600)
        self.assertLessEqual(payload['defense'], 600)
        self.assertLessEqual(payload['speed'], 500)
        self.assertLessEqual(payload['max_hp'], 2000)
        self.assertLessEqual(payload['max_cursed_energy'], 1500)

    def test_counter_selection_rewards_a_weaker_player(self):
        class NoPerfect:
            @staticmethod
            def random():
                return .99
        strategy = _extract_function(
            ROOT / 'bot.py', '_strategy_multiplier',
            {'_attack_category': lambda move: (
                'defensive' if 'guard' in move.get('name', '').lower()
                else 'heavy' if 'maximum' in move.get('name', '').lower()
                else 'fast'),
             'COUNTERED_BY': {'fast': 'defensive', 'heavy': 'fast', 'defensive': 'heavy'},
             'random': NoPerfect})
        multiplier, _, _, label = strategy(
            {'name': 'Maximum Technique'}, {'name': 'Guard'}, combo=0)
        self.assertEqual(multiplier, 1.15)
        self.assertIn('counter', label.lower())

    def test_skilled_weaker_build_can_win_with_guard_and_fast_counters(self):
        namespace = {
            'random': random,
            'COUNTERED_BY': {'fast': 'defensive', 'heavy': 'fast', 'defensive': 'heavy'},
            'TACTICAL_GUARD_DAMAGE_RATIO': TACTICAL_GUARD_DAMAGE_RATIO,
            'TACTICAL_DOMAIN_GUARD_RATIO': TACTICAL_DOMAIN_GUARD_RATIO,
            'TACTICAL_DODGE_BASE_CHANCE': TACTICAL_DODGE_BASE_CHANCE,
            'TACTICAL_DODGE_MAX_CHANCE': TACTICAL_DODGE_MAX_CHANCE,
            '_effective_speed': lambda fighter, round_number: fighter['speed'],
        }
        category = _extract_function(ROOT / 'bot.py', '_attack_category', namespace)
        namespace['_attack_category'] = category
        strategy = _extract_function(ROOT / 'bot.py', '_strategy_multiplier', namespace)
        defend = _extract_function(ROOT / 'bot.py', '_apply_tactical_defense', namespace)
        weaker = {'attack': 80, 'defense': 180, 'speed': 100, 'hp': 200, 'max_hp': 200}
        stronger = {'attack': 100, 'defense': 80, 'speed': 100, 'hp': 200, 'max_hp': 200}
        engine = GameEngine(None)
        fast = {'name': 'Piercing Strike', 'damage_multiplier': 2.4}
        heavy = {'name': 'Maximum Technique', 'damage_multiplier': 2.2}
        random.seed(2)
        with patch.object(random, 'uniform', return_value=1.0), \
             patch.object(random, 'random', return_value=.99):
            for round_number in range(1, 25):
                # The weaker fighter guards every third turn after reading the
                # rival's repeated telegraphed heavy attack, then counters it.
                guarding = round_number % 3 == 1
                if not guarding:
                    raw = engine.calculate_damage(
                        weaker['attack'], stronger['defense'], stronger['max_hp'],
                        fast['damage_multiplier'])
                    multiplier, _, _, label = strategy(fast, heavy, 0)
                    self.assertIn('counter', label.lower())
                    stronger['hp'] -= min(70, int(raw * multiplier))
                incoming = engine.calculate_damage(
                    stronger['attack'], weaker['defense'], weaker['max_hp'],
                    heavy['damage_multiplier'])
                defensive_move = {'action': 'guard'} if guarding else fast
                incoming, _ = defend(defensive_move, incoming, weaker, stronger,
                                     round_number, incoming_move=heavy)
                weaker['hp'] -= incoming
                if weaker['hp'] <= 0 or stronger['hp'] <= 0:
                    break
        self.assertGreater(weaker['hp'], 0)
        self.assertLessEqual(stronger['hp'], 0)

    def test_roster_migration_normalizes_all_25_characters(self):
        rows = []
        for cid in range(1, 26):
            count = 6 if cid in (5, 23) else 4 if cid == 4 else 3
            moves = []
            for num in range(1, count + 1):
                name = f'Move {num}'
                if (cid, num) in {(2, 2), (4, 4), (5, 6), (7, 3),
                                   (10, 3), (14, 3), (15, 3), (16, 3), (23, 6)}:
                    name = 'Domain: Test Domain'
                move = {'num': num, 'name': name, 'ce_cost': 10,
                        'dmg_mult': 12.0, 'description': 'INSTANT DEFEAT',
                        'damage_min': 700, 'damage_max': 1400,
                        'damage_override': 999999, 'instant_defeat': True}
                moves.append(move)
            rows.append({'id': cid, 'attacks': json.dumps(moves)})
        harness = _MigrationHarness(rows)
        _roster_migration(harness)
        self.assertEqual(set(harness.connection.moves), set(range(1, 26)))
        for cid, moves in harness.connection.moves.items():
            self.assertTrue(moves)
            for move in moves:
                self.assertGreaterEqual(move['dmg_mult'], .8)
                self.assertLessEqual(move['dmg_mult'], 3.0)
                self.assertNotIn('instant_defeat', move)
                self.assertNotIn('damage_override', move)
                self.assertNotIn('damage_min', move)
                self.assertNotIn('damage_max', move)
                self.assertNotIn('INSTANT DEFEAT', move['description'])
        self.assertEqual(harness.connection.moves[1][2]['name'], 'Focused Follow-Up')
        self.assertIn('rounds 4–5', harness.connection.moves[25][2]['description'])
        self.assertEqual(harness.connection.moves[1][0]['dmg_mult'], 1.67)
        self.assertLessEqual(max(
            move['dmg_mult'] for moves in harness.connection.moves.values() for move in moves
        ), 3.0)

    def test_guard_and_domain_counterplay_are_not_invulnerable(self):
        namespace = {
            'TACTICAL_GUARD_DAMAGE_RATIO': TACTICAL_GUARD_DAMAGE_RATIO,
            'TACTICAL_DOMAIN_GUARD_RATIO': TACTICAL_DOMAIN_GUARD_RATIO,
            'TACTICAL_DODGE_BASE_CHANCE': TACTICAL_DODGE_BASE_CHANCE,
            'TACTICAL_DODGE_MAX_CHANCE': TACTICAL_DODGE_MAX_CHANCE,
            '_effective_speed': lambda player, round_number: float(player.get('speed', 1)),
            'random': random,
        }
        apply_defense = _extract_function(ROOT / 'bot.py', '_apply_tactical_defense', namespace)
        defender, attacker = {'speed': 100}, {'speed': 100}
        guard_damage, _ = apply_defense({'action': 'guard'}, 100, defender, attacker)
        domain_damage, _ = apply_defense(
            {'action': 'guard'}, 100, defender, attacker,
            incoming_move={'ultimate_domain': True})
        self.assertEqual(guard_damage, 35)
        self.assertEqual(domain_damage, 55)
        self.assertGreater(guard_damage, 0)
        self.assertGreater(domain_damage, 0)
        with patch.object(random, 'random', return_value=0.0):
            dodged, _ = apply_defense({'action': 'dodge'}, 100,
                                      {'speed': 500}, {'speed': 1})
        self.assertEqual(dodged, 0)

    def test_domain_gate_is_level_and_milestone_limited(self):
        namespace = {
            'DOMAIN_MIN_LEVEL': DOMAIN_MIN_LEVEL,
            'DOMAIN_UNLOCK_WINS': DOMAIN_UNLOCK_WINS,
            'DOMAIN_MIN_PVP_WINS': DOMAIN_MIN_PVP_WINS,
            'DOMAIN_MIN_COMBO_MILESTONES': DOMAIN_MIN_COMBO_MILESTONES,
            'DOMAIN_MIN_PERFECT_MOMENTS': DOMAIN_MIN_PERFECT_MOMENTS,
            'OWNER_ID': 987654321,
        }
        gate = _extract_function(ROOT / 'bot.py', '_domain_gate', namespace)
        player = {'user_id': 7, 'level': 79, 'wins': 1000, 'pvp_wins': 200,
                  'combo_milestones': 30, 'perfect_moments': 20}
        self.assertFalse(gate(player)[0])
        player.update(level=DOMAIN_MIN_LEVEL, wins=DOMAIN_UNLOCK_WINS,
                      pvp_wins=DOMAIN_MIN_PVP_WINS,
                      combo_milestones=DOMAIN_MIN_COMBO_MILESTONES,
                      perfect_moments=DOMAIN_MIN_PERFECT_MOMENTS)
        self.assertTrue(gate(player)[0])
        player['wins'] -= 1
        self.assertIn('1 more wins', gate(player)[1])
        for field, threshold in (
            ('level', DOMAIN_MIN_LEVEL), ('pvp_wins', DOMAIN_MIN_PVP_WINS),
            ('combo_milestones', DOMAIN_MIN_COMBO_MILESTONES),
            ('perfect_moments', DOMAIN_MIN_PERFECT_MOMENTS),
        ):
            below = dict(player)
            below.update(wins=DOMAIN_UNLOCK_WINS, **{field: threshold - 1})
            self.assertFalse(gate(below)[0], f'{field} should gate at threshold minus one')
        self.assertTrue(gate({'user_id': namespace['OWNER_ID'], 'level': 1})[0])

    def test_bot_practice_damage_bonus_is_modest_and_still_capped(self):
        helper = _extract_function(ROOT / 'bot.py', '_bot_fight_outgoing_damage', {
            'BOT_FIGHT_PLAYER_DAMAGE_MULTIPLIER': BOT_FIGHT_PLAYER_DAMAGE_MULTIPLIER})
        self.assertEqual(BOT_FIGHT_PLAYER_DAMAGE_MULTIPLIER, 1.10)
        self.assertEqual(helper(100), 110)
        # The caller passes this result through the same existing universal cap.
        self.assertEqual(GameEngine(None).cap_damage(helper(1000), 1000, .35), 350)

    def test_owner_domain_grant_is_free_idempotent_and_fail_closed(self):
        grant = _extract_database_method('ensure_owner_domain', {
            'OWNER_ID': 987654321, 'datetime': datetime})
        normal = _OwnerDomainHarness(wins=23)
        self.assertFalse(grant(normal, 7))
        self.assertEqual(normal.statements, [])

        owner = _OwnerDomainHarness(wins=23)
        self.assertTrue(grant(owner, 987654321))
        self.assertTrue(grant(owner, 987654321))
        self.assertEqual(len(owner.insert_params), 1)
        self.assertEqual(owner.insert_params[0][1], "Bot Owner's Domain")
        self.assertEqual(owner.insert_params[0][3], 23)
        self.assertTrue(any('UPDATE user_domains SET equipped=1' in sql
                            for sql, _ in owner.statements))
        self.assertFalse(any(sql.startswith('UPDATE players') for sql, _ in owner.statements))

        existing = _OwnerDomainHarness(
            wins=200, domain={'id': 44, 'domain_name': 'Existing Technique Domain', 'power': 321})
        self.assertTrue(grant(existing, 987654321))
        self.assertEqual(existing.insert_params, [])
        self.assertFalse(any('SET domain_name' in sql or 'SET power' in sql
                             for sql, _ in existing.statements))

        missing_account = _OwnerDomainHarness(player_exists=False)
        self.assertFalse(grant(missing_account, 987654321))
        self.assertEqual(missing_account.insert_params, [])

        unconfigured_grant = _extract_database_method('ensure_owner_domain', {
            'OWNER_ID': 0, 'datetime': datetime})
        unconfigured = _OwnerDomainHarness(wins=5)
        self.assertFalse(unconfigured_grant(unconfigured, 987654321))
        self.assertEqual(unconfigured.statements, [])

    def test_automatic_domain_unlock_and_500_win_refinement_cycle(self):
        harness = _DomainWinHarness(wins=DOMAIN_UNLOCK_WINS - 2)
        _add_win(harness, 17, 'Test Domain', 120, domain_eligible=True)
        self.assertIsNone(harness.domain)
        _add_win(harness, 17, 'Test Domain', 120, domain_eligible=True)
        self.assertEqual(harness.domain['refinement'], 1)
        self.assertEqual(harness.domain['wins_at_unlock'], DOMAIN_UNLOCK_WINS)

        harness.wins = DOMAIN_UNLOCK_WINS + DOMAIN_REFINEMENT_WINS - 2
        _add_win(harness, 17, 'Test Domain', 120, domain_eligible=True)
        self.assertEqual(harness.domain['refinement'], 1)
        harness.wins = DOMAIN_UNLOCK_WINS + DOMAIN_REFINEMENT_WINS - 1
        _add_win(harness, 17, 'Test Domain', 120, domain_eligible=True)
        self.assertEqual(harness.domain['refinement'], 2)

    def test_pve_opponents_scale_to_player_without_level_overflow(self):
        engine = GameEngine(None)
        opponent = engine.generate_cursed_spirit({
            'level': 999, 'attack': 10**9, 'defense': 10**9, 'speed': 10**9,
            'max_hp': 10**9, 'max_cursed_energy': 10**9,
        })
        self.assertGreater(opponent['hp'], 0)
        self.assertLessEqual(opponent['hp'], 2000)
        self.assertLessEqual(opponent['attack'], 600)
        self.assertLessEqual(opponent['defense'], 600)
        self.assertLessEqual(opponent['speed'], 500)
        self.assertLessEqual(opponent['damage_cap_ratio'], .35)

    def test_practice_bot_stats_stay_within_universal_caps(self):
        opponent_builder = _extract_function(ROOT / 'bot.py', '_build_bot_opponent', {
            'random': random, 'BOT_STRONG_MULTIPLIER': 1.5,
            'ELITE_CHARACTER_IDS': frozenset((4, 5, 23, 25)),
            'STAT_CAPS': STAT_CAPS, 'MAX_LEVEL': MAX_LEVEL,
            'BOT_ATTACK_MULTIPLIER': .80, 'BOT_DEFENSE_MULTIPLIER': .80,
            'BOT_SPEED_MULTIPLIER': .85, 'BOT_CE_MULTIPLIER': .80,
        })
        opponent = opponent_builder({
            'character_id': 1, 'rank': 'Special Grade', 'level': 1000,
            'attack': 600, 'defense': 600, 'speed': 500,
            'max_hp': 2000, 'max_cursed_energy': 1500,
        }, 30, strong=True)
        self.assertLessEqual(opponent['attack'], 600)
        self.assertLessEqual(opponent['defense'], 600)
        self.assertLessEqual(opponent['speed'], 500)
        self.assertLessEqual(opponent['max_hp'], 2000)
        self.assertLessEqual(opponent['max_cursed_energy'], 1500)
        self.assertLessEqual(opponent['level'], 100)


if __name__ == '__main__':
    unittest.main(verbosity=2)

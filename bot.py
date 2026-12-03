"""
Jujutsu Kaisen Telegram Game Bot — Updated
"""

from commands.item_aliases import resolve_numbered_item
from gemini_debugger import analyze_diagnostic, apply_review_to_diagnostic
import logging
import asyncio
import random
import json
import os
import re
import io
import secrets
import signal
import sys
import time
import requests
from datetime import datetime
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from rich_messages import RichMessageBot
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, ApplicationHandlerStop, TypeHandler, filters
)
from config import (BOT_TOKEN, OWNER_ID, ADMIN_IDS, MAX_LEVEL,
                    STAT_CAPS,
                    BOT_ATTACK_MULTIPLIER, BOT_DEFENSE_MULTIPLIER,
                    BOT_SPEED_MULTIPLIER, BOT_CE_MULTIPLIER,
                    BOT_DAMAGE_MULTIPLIER, BOT_WIN_RATE, BOT_STRONG_MULTIPLIER,
                    BATTLE_YEN_MULTIPLIER,
                    DOMAIN_MIN_LEVEL, DOMAIN_UNLOCK_WINS, DOMAIN_REFINEMENT_WINS,
                    DOMAIN_MIN_PVP_WINS, DOMAIN_MIN_COMBO_MILESTONES,
                    DOMAIN_MIN_PERFECT_MOMENTS, BOT_FIGHT_PLAYER_DAMAGE_MULTIPLIER,
                    GOJO_MOVE_MULTIPLIER, SUKUNA_MOVE_MULTIPLIER,
                    CHARACTER_IMAGE_URLS, GEAR_IMAGE_URLS,
                    ULTIMATE_DOMAIN_COOLDOWN_SECONDS, DEFAULT_DAMAGE_CAP_RATIO,
                    DOMAIN_DAMAGE_CAP_RATIO, ESCANOR_PEAK_DAMAGE_CAP_RATIO,
                    SUNSHINE_EXHAUSTION_DAMAGE_TAKEN, TACTICAL_GUARD_DAMAGE_RATIO,
                    TACTICAL_DODGE_BASE_CHANCE, TACTICAL_DODGE_MAX_CHANCE,
                    TACTICAL_DOMAIN_GUARD_RATIO, sunshine_state as _sunshine_state)
from database import Database
from game_engine import BattleResult, GameEngine
from image_generator import ImageGenerator
from utils import is_owner, is_admin, format_yen
from expansion_system import ExpansionSystem, GEAR_PRICES
from web_auth import build_web_conversation, build_web_reset_handler
from commands.wallet import build_wallet_command
from commands.battle import build_battle_commands
from commands.clan_donation import parse_clan_donation_args
from telegram_api import send_rich_or_fallback
from force_join import (
    FORCE_JOIN_CACHE_TTL_SECONDS, is_chat_member, parse_force_join_input,
    public_join_url, validate_slot_number,
)

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

db = Database()
if int(OWNER_ID or 0) > 0:
    try:
        if hasattr(db, 'ensure_owner_domain') and db.get_player(int(OWNER_ID)):
            db.ensure_owner_domain(int(OWNER_ID))
    except Exception as exc:
        logger.warning("Could not initialize configured owner domain (%s)", type(exc).__name__)
if hasattr(db, 'prune_clans'):
    db.prune_clans()
if hasattr(db, 'get_admin_ids'):
    ADMIN_IDS.update(db.get_admin_ids())
game = GameEngine(db)
image_gen = ImageGenerator()
expansion = ExpansionSystem(db)
battle_command, flee_command = build_battle_commands(db, game, format_yen, image_gen)
PVP_HUD_MESSAGES = {}

# ═══════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════

def _energy_bar(current: int, maximum: int, length: int = 15) -> str:
    """Return a visual energy bar that exactly reflects current/max."""
    if maximum <= 0:
        return "░" * length
    filled = max(0, min(length, int(round(current / maximum * length))))
    return "█" * filled + "░" * (length - filled)


def _battle_yen(amount: int) -> int:
    """Apply the battle-only yen reduction; XP and other rewards are unchanged."""
    return max(1, int(int(amount) * BATTLE_YEN_MULTIPLIER))


def _bot_fight_outgoing_damage(damage: int) -> int:
    """Apply the bot-practice-only damage bump before the universal damage cap."""
    return max(0, int(max(0, int(damage or 0)) * BOT_FIGHT_PLAYER_DAMAGE_MULTIPLIER))


TELEGRAM_CAPTION_LIMIT = 1024


def _safe_telegram_caption(text: str) -> str:
    """Keep photo captions within Telegram's 1024-character limit.

    Long generated character/profile text is converted to plain text before
    truncation so Markdown cannot be left with an unmatched delimiter.
    Short captions remain byte-for-byte compatible with existing messages.
    """
    text = str(text or "")
    if len(text) <= TELEGRAM_CAPTION_LIMIT:
        return text
    plain = re.sub(r"[*_`~\[\]()\\]", "", text)
    return plain[:TELEGRAM_CAPTION_LIMIT - 2].rstrip() + "…"


async def _edit_or_send_card(update, text, reply_markup=None, parse_mode="Markdown"):
    """Prefer replacing the callback card; safely replace legacy media cards."""
    query = getattr(update, "callback_query", None)
    if query:
        try:
            return await query.edit_message_text(
                text, reply_markup=reply_markup, parse_mode=parse_mode
            )
        except Exception as exc:
            if "message is not modified" in str(exc).lower():
                return getattr(query, "message", None)
            logger.info("Rich card edit failed; replacing old card (%s)", type(exc).__name__)
        message = getattr(query, "message", None)
        if message:
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception:
                pass
            return await message.reply_text(
                text, reply_markup=reply_markup, parse_mode=parse_mode
            )
    message = getattr(update, "effective_message", None)
    if message:
        return await message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    return None


async def _send_personal_card(update, context, text, reply_markup=None):
    """Keep player-owned details out of group chats; send the card by private DM."""
    chat = getattr(update, "effective_chat", None)
    query = getattr(update, "callback_query", None)
    if not chat or getattr(chat, "type", None) == "private":
        return await _edit_or_send_card(update, text, reply_markup=reply_markup)

    user = getattr(update, "effective_user", None)
    sent = None
    if user:
        try:
            sent = await context.bot.send_message(
                chat_id=user.id, text=text, reply_markup=reply_markup, parse_mode="Markdown"
            )
        except Exception as exc:
            logger.info("Could not send personal card to private chat (%s)", type(exc).__name__)

    if sent:
        notice = "🔒 Your personal screen was sent to your private chat with the bot."
    else:
        notice = "🔒 This screen contains personal details. Open a private chat with the bot and run this command there."
    if query and getattr(query, "message", None):
        if getattr(query.message, "photo", None):
            try:
                await query.edit_message_caption(
                    caption=notice, parse_mode=None, reply_markup=None
                )
                return sent
            except Exception:
                try:
                    await query.edit_message_reply_markup(reply_markup=None)
                except Exception:
                    pass
                await query.message.reply_text(notice)
                return sent
        await _edit_or_send_card(update, notice, parse_mode=None)
    else:
        message = getattr(update, "effective_message", None)
        if message:
            await message.reply_text(notice)
    return sent


async def _send_personal_photo_card(update, context, text, photo, reply_markup=None):
    """Send or edit a private photo card without separating its inline actions."""
    chat = getattr(update, "effective_chat", None)
    query = getattr(update, "callback_query", None)
    if not chat or getattr(chat, "type", None) == "private":
        if query:
            return await query.edit_message_media(
                media=InputMediaPhoto(media=photo, caption=text, parse_mode="Markdown"),
                reply_markup=reply_markup,
            )
        message = getattr(update, "effective_message", None)
        if message:
            return await message.reply_photo(
                photo=photo, caption=text, reply_markup=reply_markup, parse_mode="Markdown"
            )
        return None

    user = getattr(update, "effective_user", None)
    sent = None
    if user:
        try:
            sent = await context.bot.send_photo(
                chat_id=user.id, photo=photo, caption=text,
                reply_markup=reply_markup, parse_mode="Markdown",
            )
        except Exception as exc:
            logger.info("Could not send personal photo to private chat (%s)", type(exc).__name__)

    notice = (
        "🔒 Your personal screen was sent to your private chat with the bot."
        if sent else
        "🔒 This screen contains personal details. Open a private chat with the bot and run this command there."
    )
    if query and getattr(query, "message", None):
        if getattr(query.message, "photo", None):
            try:
                await query.edit_message_caption(caption=notice, parse_mode=None, reply_markup=None)
                return sent
            except Exception:
                try:
                    await query.edit_message_reply_markup(reply_markup=None)
                except Exception:
                    pass
        await _edit_or_send_card(update, notice, parse_mode=None)
    else:
        message = getattr(update, "effective_message", None)
        if message:
            await message.reply_text(notice)
    return sent


async def _refresh_hud(context, message_ref, player1, player2, char1, char2, turn):
    """Refresh a battle card with current combatants and round state."""
    if not message_ref:
        return False
    text = (
        f"⚔️ ROUND {int(turn)} — BATTLE HUD\n\n"
        f"{player1.get('display_name', player1.get('name', 'Fighter'))} — "
        f"❤️ {player1.get('hp', 0)}/{player1.get('max_hp', 0)} | "
        f"⚡ {player1.get('cursed_energy', 0)}/{player1.get('max_cursed_energy', 0)}\n"
        f"{player2.get('display_name', player2.get('name', 'Opponent'))} — "
        f"❤️ {player2.get('hp', 0)}/{player2.get('max_hp', 0)} | "
        f"⚡ {player2.get('cursed_energy', 0)}/{player2.get('max_cursed_energy', 0)}\n\n"
        "Use /a <move> to continue or /flee to retreat."
    )
    has_escanor = any(char and int(char.get('id', 0) or 0) == 25 for char in (char1, char2))
    if has_escanor:
        phase, _ = _sunshine_state(turn)
        sunshine_text = {
            'dawn': 'Dawn: output is low; Sunshine rises on rounds 2–3.',
            'rising': 'Sunshine is rising; The One window opens on rounds 4–5.',
            'peak': 'Sunshine peak: The One is available now; exhaustion follows.',
            'exhausted': 'Sunshine exhaustion: lower output and increased damage taken.',
        }[phase]
        text += f"\n\n☀️ Sunshine — {sunshine_text}"
    try:
        image = image_gen.generate_pvp_battle_display(
            player1, player2, char1, char2, turn=turn
        )
        await context.bot.edit_message_media(
            chat_id=message_ref['chat_id'], message_id=message_ref['message_id'],
            media=InputMediaPhoto(
                media=image, caption=_safe_telegram_caption(text), parse_mode="Markdown"
            ),
            reply_markup=None,
        )
        return True
    except Exception as exc:
        logger.debug('Battle HUD image refresh failed (%s)', type(exc).__name__)
        try:
            await context.bot.edit_message_caption(
                chat_id=message_ref['chat_id'], message_id=message_ref['message_id'],
                caption=_safe_telegram_caption(text), reply_markup=None, parse_mode="Markdown",
            )
            return True
        except Exception:
            return False


def _character_image_source(character: dict, player: dict = None, shop: bool = False):
    """Generate the stat card, using a configured URL as its portrait artwork."""
    url = CHARACTER_IMAGE_URLS.get(character.get('id')) or character.get('image_url')
    if not isinstance(url, str) or not url.strip().lower().startswith(('http://', 'https://')):
        url = None
    if shop:
        return image_gen.generate_character_shop_display(character, player or {}, image_url=url)
    return image_gen.generate_character_skin(character, player or {}, image_url=url)


def _gear_image_url(name: str) -> str | None:
    key = re.sub(r'[^a-z0-9]+', '_', str(name or '').lower()).strip('_')
    url = GEAR_IMAGE_URLS.get(key) or os.getenv(f'GEAR_IMAGE_{key.upper()}', '')
    url = str(url or '').strip().strip('"\'')
    if not url.lower().startswith(('http://', 'https://')):
        logger.warning('No valid gear image URL configured for %s', name)
        return None
    return url


def _download_gear_image(url: str):
    """Download a public gear image so Telegram does not need to fetch Catbox."""
    response = requests.get(
        url,
        timeout=15,
        headers={'User-Agent': 'JJK-RPG-BOT/1.0'},
    )
    response.raise_for_status()
    content_type = response.headers.get('content-type', '').lower()
    if not content_type.startswith('image/'):
        raise ValueError(f'URL returned {content_type or "unknown content type"}, not an image')
    if len(response.content) > 10 * 1024 * 1024:
        raise ValueError('image is larger than Telegram upload fallback limit')
    return io.BytesIO(response.content)


def _resolve_admin_player(update: Update, raw: str):
    """Resolve admin targets from @usernames, IDs, or text mentions."""
    token = str(raw or '').strip().lstrip('@')
    if token.isdigit():
        player = db.get_player(int(token))
        if player:
            return player
    player = db.get_user_by_username(token)
    if player:
        return player
    message = update.effective_message
    text = message.text or '' if message else ''
    for entity in (message.entities or []) if message else []:
        if entity.type != 'text_mention' or not entity.user:
            continue
        mentioned = text[entity.offset:entity.offset + entity.length].lstrip('@')
        if mentioned.casefold() == token.casefold():
            return db.get_player(entity.user.id)
    return None


def _active_battle_for_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Return the user's active battle across PvE, bot, and persistent PvP."""
    for key in ('pve_battle', 'bot_battle'):
        battle = context.user_data.get(key)
        if battle and time.time() - float(battle.get('started_at', time.time())) >= 300:
            context.user_data.pop(key, None)
            battle = None
        if battle:
            return 'PvE battle' if key == 'pve_battle' else 'bot battle'
    chat = update.effective_chat
    if chat and db.get_active_pvp_battle(update.effective_user.id, chat.id):
        return 'PvP battle'
    return None


async def _force_join_member_status(context, user_id: int, slot: dict, refresh: bool = False):
    """Return True/False for membership, or None when Telegram cannot verify."""
    cache = context.application.bot_data.setdefault('force_join_cache', {})
    key = (int(user_id), int(slot['slot']))
    now = time.monotonic()
    for expired_key, cached_value in list(cache.items()):
        if cached_value[0] <= now:
            cache.pop(expired_key, None)
    cached = cache.get(key)
    if not refresh and cached and cached[0] > now:
        return cached[1]
    try:
        member = await context.bot.get_chat_member(int(slot['chat_id']), int(user_id))
        joined = is_chat_member(
            getattr(member, 'status', None),
            bool(getattr(member, 'is_member', False)),
        )
        cache[key] = (now + FORCE_JOIN_CACHE_TTL_SECONDS, joined)
        return joined
    except Exception as exc:
        logger.warning(
            "Force-join membership check failed for slot %s (%s)",
            slot.get('slot'), type(exc).__name__,
        )
        return None


async def _force_join_results(context, user_id: int, slots, refresh: bool = False):
    missing, errors = [], []
    for slot in slots:
        result = await _force_join_member_status(context, user_id, slot, refresh=refresh)
        if result is False:
            missing.append(slot)
        elif result is None:
            errors.append(slot)
    return missing, errors


def _force_join_markup(slots):
    rows = []
    for slot in slots:
        label = str(slot.get('display_name') or slot.get('username') or f"Community {slot['slot']}")
        rows.append([InlineKeyboardButton(f"Join {label[:42]}", url=slot['invite_url'])])
    rows.append([InlineKeyboardButton("🔄 Verify Membership", callback_data='fj:verify')])
    return InlineKeyboardMarkup(rows)


async def _show_force_join_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE,
                                  slots, errors=None, alert: str = ""):
    errors = errors or []
    if errors:
        text = (
            "JUJUTSU HIGH — ACCESS CHECK UNAVAILABLE\n\n"
            "Telegram could not verify membership in every required community. "
            "Please check the join links and retry shortly. Access remains restricted until verification succeeds."
        )
    else:
        text = (
            "JUJUTSU HIGH — ACCESS RESTRICTED\n\n"
            "Join each configured community below, then tap Verify Membership to continue."
        )
    markup = _force_join_markup(slots)
    query = update.callback_query
    if query:
        try:
            await query.answer(alert or "Please complete community verification.", show_alert=bool(alert))
        except Exception:
            pass
        try:
            await query.edit_message_text(text, reply_markup=markup)
            return
        except Exception:
            if query.message:
                try:
                    await query.message.reply_text(text, reply_markup=markup)
                    return
                except Exception:
                    logger.debug("Could not replace blocked callback message", exc_info=True)
    message = update.effective_message
    if message:
        await message.reply_text(text, reply_markup=markup)


async def banned_user_guard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enforce bans and force-join rules before any command or callback runs."""
    user = update.effective_user
    if not user:
        return
    if not is_owner(user.id) and not is_admin(user.id) and db.is_banned(user.id):
        if update.callback_query:
            try:
                await update.callback_query.answer("You are banned from using this bot.", show_alert=True)
            except Exception:
                pass
        elif update.effective_message:
            await update.effective_message.reply_text("⛔ You are banned from using this bot.")
        raise ApplicationHandlerStop

    if is_owner(user.id) or is_admin(user.id):
        return
    if update.callback_query and update.callback_query.data == 'fj:verify':
        return

    try:
        slots = db.get_force_join_slots(enabled_only=True)
    except Exception as exc:
        logger.error("Could not load force-join configuration (%s)", type(exc).__name__)
        await _show_force_join_prompt(update, context, [], errors=[{}])
        raise ApplicationHandlerStop
    if not slots:
        return

    missing, errors = await _force_join_results(context, user.id, slots)
    if missing or errors:
        await _show_force_join_prompt(update, context, slots, errors=errors)
        raise ApplicationHandlerStop


def _available_move_slots(level: int) -> int:
    """Levels 1-30 have three slots; one more unlocks each ten levels after."""
    level = max(1, int(level or 1))
    return min(10, 3 if level <= 30 else 3 + ((level - 1) // 10 - 2))


def _mark_ultimate_domain(player: dict, move: dict) -> dict:
    """Tag domain or Escanor peak moves without multiplying their damage twice."""
    if not move:
        return move
    move = dict(move)
    name = str(move.get('name') or '').lower()
    try:
        character_id = int(player.get('character_id'))
    except (TypeError, ValueError):
        character_id = player.get('character_id')
    is_escanor_ultimate = (
        character_id == 25
        and 'the one' in name
        and 'ultimate' in name
    )
    if 'domain' in name:
        eligible, _ = _domain_gate(player)
        if eligible:
            move['ultimate_domain'] = True
            move['damage_cap_ratio'] = DOMAIN_DAMAGE_CAP_RATIO
        else:
            move['domain_locked'] = True
            move['domain_unlock_level'] = DOMAIN_MIN_LEVEL
            move['domain_lock_reason'] = _domain_gate(player)[1]
    if is_escanor_ultimate:
        move['escanor_ultimate'] = True
        move['damage_cap_ratio'] = ESCANOR_PEAK_DAMAGE_CAP_RATIO
    return move


ELITE_CHARACTER_IDS = frozenset((4, 5, 23, 25))


def _competitive_damage_cap(attacker: dict, defender: dict, move: dict, damage: int) -> int:
    """Compatibility wrapper; damage caps are shared-engine rules for every mode."""
    ratio = move.get('damage_cap_ratio', DOMAIN_DAMAGE_CAP_RATIO if move.get('ultimate_domain')
                     else DEFAULT_DAMAGE_CAP_RATIO)
    return game.cap_damage(damage, defender.get('max_hp') or defender.get('hp'), ratio)


def _effective_speed(player: dict, round_number: int = 1) -> float:
    speed = max(1, min(STAT_CAPS['speed'], int(player.get('speed', 1) or 1)))
    if player.get('character_id') == 25:
        phase, _ = _sunshine_state(round_number)
        if phase == 'peak':
            return speed * 1.20
        if phase == 'exhausted':
            return speed * .80
    return float(speed)


def _combat_modifiers(attacker: dict, defender: dict, move: dict = None,
                      round_number: int = 1):
    """Combine character passives with bounded move-specific interactions."""
    attack_mod = dict(game.character_modifiers(attacker))
    defend_mod = dict(game.character_modifiers(defender))
    if defender.get('character_id') == 25:
        phase, _ = _sunshine_state(round_number)
        if phase == 'peak':
            defend_mod['damage_reduction'] = min(.65, defend_mod.get('damage_reduction', 0) + .10)
        elif phase == 'exhausted':
            defend_mod['damage_taken_multiplier'] = SUNSHINE_EXHAUSTION_DAMAGE_TAKEN
    for gear in expansion.gear(attacker.get('user_id')) if attacker.get('user_id') else []:
        if not gear.get('equipped'):
            continue
        level = max(1, int(gear.get('level', 1)))
        name = str(gear.get('gear_name', '')).lower()
        if 'split soul' in name:
            attack_mod['defense_penetration'] = min(.50, attack_mod.get('defense_penetration', 0) + .04 * level)
        elif 'sacred axe rita' in name:
            attack_mod['damage_multiplier'] = min(1.40, attack_mod.get('damage_multiplier', 1.0) + .08 * level)
            attack_mod['defense_penetration'] = min(.30, attack_mod.get('defense_penetration', 0) + .04 * level)
        elif 'dragon bone' in name:
            attack_mod['crit_bonus'] = min(.20, attack_mod.get('crit_bonus', 0) + .04 * level)
            attack_mod['damage_multiplier'] = min(1.20, attack_mod.get('damage_multiplier', 1.0) + .03 * level)
        elif 'playful cloud' in name:
            attack_mod['damage_multiplier'] = min(1.35, attack_mod.get('damage_multiplier', 1.0) + .07 * level)
            attack_mod['crit_bonus'] = min(.15, attack_mod.get('crit_bonus', 0) + .02 * level)
        elif 'heavenly body' in name:
            attack_mod['dodge_chance'] = min(.20, attack_mod.get('dodge_chance', 0) + .025 * level)
            attack_mod['damage_multiplier'] = min(1.20, attack_mod.get('damage_multiplier', 1.0) + .03 * level)
        elif 'inverted spear' in name:
            attack_mod['defense_penetration'] = min(.40, attack_mod.get('defense_penetration', 0) + .10 * level)
            attack_mod['crit_bonus'] = min(.15, attack_mod.get('crit_bonus', 0) + .02 * level)
        elif 'chain of a thousand' in name:
            attack_mod['damage_multiplier'] = min(1.25, attack_mod.get('damage_multiplier', 1.0) + .05 * level)
            attack_mod['crit_bonus'] = min(.15, attack_mod.get('crit_bonus', 0) + .025 * level)
        elif 'black rope' in name:
            # It disrupts cursed techniques without weakening lethal domains.
            attack_mod['defense_penetration'] = min(.35, attack_mod.get('defense_penetration', 0) + .07 * level)
        elif 'disaster curse mantle' in name:
            attack_mod['damage_multiplier'] = min(1.30, attack_mod.get('damage_multiplier', 1.0) + .06 * level)
            attack_mod['crit_bonus'] = min(.15, attack_mod.get('crit_bonus', 0) + .02 * level)
        elif 'simple domain vestments' in name or 'tokyo jujutsu robes' in name:
            attack_mod['damage_reduction'] = min(.25, attack_mod.get('damage_reduction', 0) + .04 * level)
    for gear in expansion.gear(defender.get('user_id')) if defender.get('user_id') else []:
        if not gear.get('equipped'):
            continue
        level = max(1, int(gear.get('level', 1)))
        name = str(gear.get('gear_name', '')).lower()
        if 'playful cloud' in name:
            defend_mod['damage_reduction'] = min(.35, defend_mod.get('damage_reduction', 0) + .04 * level)
        elif 'robe' in name or 'vestment' in name:
            defend_mod['damage_reduction'] = min(.40, defend_mod.get('damage_reduction', 0) + .07 * level)
        elif 'disaster curse mantle' in name:
            defend_mod['damage_reduction'] = min(.30, defend_mod.get('damage_reduction', 0) + .05 * level)
        elif 'heavenly body' in name:
            defend_mod['damage_reduction'] = min(.35, defend_mod.get('damage_reduction', 0) + .05 * level)
        elif 'dragon bone' in name:
            defend_mod['damage_reduction'] = min(.25, defend_mod.get('damage_reduction', 0) + .03 * level)
    move_name = str((move or {}).get('name') or '').lower()
    if attacker.get('character_id') in (5, 23) and ('cleave' in move_name or 'world cutting' in move_name or 'dismantle' in move_name):
        attack_mod['defense_penetration'] = min(.35, attack_mod.get('defense_penetration', 0) + .10)
    return attack_mod, defend_mod


def _is_domain_move_name(name: str) -> bool:
    return 'domain expansion' in str(name or '').lower() or 'domain' in str(name or '').lower()


def _non_domain_attacks(character: dict | None) -> list:
    return [attack for attack in (character or {}).get('attacks', [])
            if not _is_domain_move_name(attack.get('name'))]


def _character_move_payload(player: dict, attack: dict) -> dict:
    """Convert a database character attack to the single runtime move shape."""
    return _mark_ultimate_domain(player, {
        'name': attack.get('name', 'Unknown technique'),
        'ce_cost': attack.get('ce_cost', attack.get('energy_cost', 0)),
        'damage_multiplier': attack.get('dmg_mult', attack.get('damage_multiplier', 1.0)),
        'damage_min': attack.get('damage_min'),
        'damage_max': attack.get('damage_max'),
        'description': attack.get('description', ''),
        'effect': attack.get('effect', ''),
    })


def _technique_matches_character(technique: dict, character_id: int | None) -> bool:
    """Treat legacy character_id=1 techniques as the shared learnable pool."""
    owner_id = technique.get('character_id')
    return owner_id in (None, 1, character_id)


SCROLL_RARITY_PROFILES = {
    'standard': {
        'count': 2,
        'weights': {'common': 72, 'rare': 23, 'legendary': 5, 'mythical': 0},
    },
    'legendary': {
        'count': 3,
        'weights': {'common': 45, 'rare': 35, 'legendary': 16, 'mythical': 4},
    },
    'mythical': {
        'count': 4,
        'weights': {'common': 25, 'rare': 35, 'legendary': 28, 'mythical': 12},
    },
}
MYTHICAL_CHARACTER_IDS = frozenset((4, 5, 23, 25))


def _scroll_rarity_profile(character: dict) -> tuple[str, dict]:
    """Return the drop profile for the equipped character's rarity tier."""
    character_id = character.get('id')
    if character_id in MYTHICAL_CHARACTER_IDS:
        return 'mythical', SCROLL_RARITY_PROFILES['mythical']
    if str(character.get('grade', '')).lower() == 'special grade':
        return 'legendary', SCROLL_RARITY_PROFILES['legendary']
    return 'standard', SCROLL_RARITY_PROFILES['standard']


def _weighted_scroll_sample(candidates: list, count: int, weights: dict) -> list:
    """Sample without duplicates, preserving rarity weights at each draw."""
    remaining = list(candidates)
    selected = []
    while remaining and len(selected) < count:
        draw_weights = [max(0, float(weights.get(str(t.get('rarity', 'common')).lower(), 1)))
                        for t in remaining]
        if not any(draw_weights):
            break
        chosen = random.choices(remaining, weights=draw_weights, k=1)[0]
        selected.append(chosen)
        remaining.remove(chosen)
    return selected


def _attack_category(move: dict | None) -> str:
    """Classify moves into the three easy-to-learn battle archetypes."""
    name = str((move or {}).get('name') or '').lower()
    if any(token in name for token in ('defend', 'barrier', 'infinity', 'reverse cursed')):
        return 'defensive'
    if any(token in name for token in ('purple', 'domain', 'flame', 'cruel sun', 'heavy', 'maximum')):
        return 'heavy'
    return 'fast'


COUNTERED_BY = {'fast': 'defensive', 'heavy': 'fast', 'defensive': 'heavy'}


def _strategy_multiplier(move: dict, defender_move: dict | None = None,
                         combo: int = 0) -> tuple[float, bool, bool, str]:
    """Return counter, combo, and small perfect-hit bonuses for one attack."""
    category = _attack_category(move)
    multiplier = 1.0
    advantage = bool(defender_move and COUNTERED_BY.get(_attack_category(defender_move)) == category)
    if advantage:
        multiplier *= 1.15
    if combo >= 3:
        multiplier *= 1.05
    if combo >= 5:
        multiplier *= 1.05
    perfect = random.random() < (0.04 + (0.04 if advantage else 0.0) + (0.02 if combo >= 3 else 0.0))
    black_flash = perfect and combo >= 3 and random.random() < 0.35
    if perfect:
        multiplier *= 1.25 if not black_flash else 1.50
    label = category.title()
    if advantage:
        label += ' counter'
    if perfect:
        label += ' — Black Flash' if black_flash else ' — Perfect timing'
    return multiplier, perfect, black_flash, label


def _apply_tactical_defense(defensive_move: dict | None, damage: int,
                            defender: dict, attacker: dict,
                            round_number: int = 1,
                            incoming_move: dict | None = None) -> tuple[int, str]:
    """Resolve a committed guard or a finite, speed-weighted dodge chance."""
    action = (defensive_move or {}).get('action')
    damage = max(0, int(damage or 0))
    if action == 'guard':
        reduction_ratio = (TACTICAL_DOMAIN_GUARD_RATIO
                           if (incoming_move or {}).get('ultimate_domain')
                           else TACTICAL_GUARD_DAMAGE_RATIO)
        return max(1, int(damage * reduction_ratio)) if damage else 0, 'Guard reduced the hit'
    if action == 'dodge':
        speed_edge = (_effective_speed(defender, round_number) -
                      _effective_speed(attacker, round_number)) / 1000.0
        chance = max(TACTICAL_DODGE_BASE_CHANCE,
                     min(TACTICAL_DODGE_MAX_CHANCE, TACTICAL_DODGE_BASE_CHANCE + speed_edge))
        if random.random() < chance:
            return 0, f'Dodged ({chance:.0%} chance)'
        return damage, f'Dodge failed ({chance:.0%} chance)'
    return damage, ''


def _difficulty_reward_multiplier(player: dict, opponent: dict | None = None) -> float:
    """Pay a modest bonus for defeating a comparably or more powerful opponent."""
    if not opponent:
        return 1.0
    player_power = (int(player.get('attack', 1)) * 2 + int(player.get('defense', 1))
                    + int(player.get('speed', 1)) + int(player.get('max_hp', 1)) // 10)
    opponent_power = (int(opponent.get('attack', 1)) * 2 + int(opponent.get('defense', 1))
                      + int(opponent.get('speed', 1)) + int(opponent.get('max_hp', 1)) // 10)
    if opponent_power >= player_power * 1.35:
        return 1.50
    if opponent_power >= player_power * 1.10:
        return 1.25
    return 1.0


def _domain_gate(player: dict) -> tuple[bool, str]:
    """Every domain path requires level, wins, PvP, combo, and perfect-hit milestones."""
    try:
        if int(OWNER_ID or 0) > 0 and int(player.get('user_id', 0) or 0) == int(OWNER_ID):
            return True, ''
    except (TypeError, ValueError, OverflowError):
        pass
    level = int(player.get('level', 1) or 1)
    wins = int(player.get('wins', 0) or 0)
    pvp_wins = int(player.get('pvp_wins', 0) or 0)
    combo_milestones = int(player.get('combo_milestones', 0) or 0)
    perfect_moments = int(player.get('perfect_moments', 0) or 0)
    if level < DOMAIN_MIN_LEVEL:
        return False, f"Domain Expansion unlocks at Level {DOMAIN_MIN_LEVEL}."
    if wins < DOMAIN_UNLOCK_WINS:
        return False, f"Domain Expansion requires Refinement 1 — you need {DOMAIN_UNLOCK_WINS - wins} more wins."
    if pvp_wins < DOMAIN_MIN_PVP_WINS:
        return False, f"Domain Expansion requires {DOMAIN_MIN_PVP_WINS} PvP wins — you need {DOMAIN_MIN_PVP_WINS - pvp_wins} more."
    if combo_milestones < DOMAIN_MIN_COMBO_MILESTONES:
        return False, f"Domain Expansion requires {DOMAIN_MIN_COMBO_MILESTONES} combo milestones — you need {DOMAIN_MIN_COMBO_MILESTONES - combo_milestones} more."
    if perfect_moments < DOMAIN_MIN_PERFECT_MOMENTS:
        return False, f"Domain Expansion requires {DOMAIN_MIN_PERFECT_MOMENTS} Perfect/Black Flash moments — you need {DOMAIN_MIN_PERFECT_MOMENTS - perfect_moments} more."
    return True, ''


def _calculate_move_damage(attacker: dict, defender: dict, move: dict,
                           target_max_hp: int | None = None,
                           round_number: int = 1) -> int:
    """Route every move through the same stat/passive/mitigation/cap pipeline."""
    if move.get('action') in ('guard', 'dodge'):
        return 0
    attack_mod, defend_mod = _combat_modifiers(attacker, defender, move, round_number)
    multiplier = move.get('damage_multiplier', move.get('dmg_mult', 1.0))
    if attacker.get('character_id') == 25:
        phase, sunshine_multiplier = _sunshine_state(round_number)
        if move.get('escanor_ultimate') and phase != 'peak':
            return 0
        try:
            multiplier = float(multiplier or 1.0) * sunshine_multiplier
        except (TypeError, ValueError, OverflowError):
            multiplier = sunshine_multiplier
    ratio = move.get('damage_cap_ratio', DOMAIN_DAMAGE_CAP_RATIO if move.get('ultimate_domain')
                     else ESCANOR_PEAK_DAMAGE_CAP_RATIO if attacker.get('character_id') == 25 and
                     _sunshine_state(round_number)[0] == 'peak' else DEFAULT_DAMAGE_CAP_RATIO)
    return game.calculate_damage(
        int(attacker.get('attack', 1)), int(defender.get('defense', 0)),
        target_max_hp=defender.get('max_hp') or target_max_hp or defender.get('hp', 1),
        technique_multiplier=multiplier,
        attacker_level=attacker.get('level', 1), defender_level=defender.get('level', 1),
        attacker_modifiers=attack_mod, defender_modifiers=defend_mod,
        damage_cap_ratio=ratio,
    )

def _resolve_move(player: dict, move_input: str):
    """
    Resolve a move string (name or number) to a (tech_or_attack_dict, label, ce_cost, dmg_mult).
    Returns (None, error_msg) on failure.
    """
    move_lower = move_input.strip().lower()

    if move_lower in ('guard', 'defend', 'block'):
        return {'name': 'Guard', 'action': 'guard', 'ce_cost': 0,
                'damage_multiplier': 0.0, 'description': 'Reduce one incoming hit'}, None
    if move_lower in ('dodge', 'evade'):
        return {'name': 'Dodge', 'action': 'dodge', 'ce_cost': 0,
                'damage_multiplier': 0.0, 'description': 'Attempt a speed-based evasion'}, None

    # Basic free attack
    if move_lower in ('attack', 'a', 'basic attack', 'basic'):
        return {'name': 'Basic Attack', 'ce_cost': 0, 'damage_multiplier': 1.0,
                'description': 'A standard physical strike'}, None

    # Expansion moves are checked before legacy learned techniques so an
    # awakened player can use the new skill tree through the existing /a flow.
    expansion_move = expansion.resolve_move(player['user_id'], move_input)
    if expansion_move:
        if expansion_move.get('locked'):
            if expansion_move.get('cooldown_until'):
                return None, f"❌ **{expansion_move['name']}** is on cooldown."
            return None, (
                f"❌ **{expansion_move['name']}** unlocks at "
                f"{expansion_move['unlock_mastery']} technique mastery."
            )
        return _mark_ultimate_domain(player, expansion_move), None
    if move_lower in ('domain', 'domain expansion'):
        eligible, gate_error = _domain_gate(player)
        if not eligible:
            return None, f"❌ {gate_error}"
        character = db.get_character(player.get('character_id')) if player.get('character_id') else None
        character_domain = next(
            (attack for attack in (character or {}).get('attacks', []) if _is_domain_move_name(attack.get('name'))),
            None,
        )
        if character_domain:
            return _mark_ultimate_domain(player, {
                'name': character_domain['name'],
                'ce_cost': character_domain.get('ce_cost', 0),
                'damage_multiplier': character_domain.get('dmg_mult', 1.0),
                'description': character_domain.get('description', ''),
                'effect': character_domain.get('effect', ''),
            }), None
        domain_ok, domain_move = expansion.domain_move(player['user_id'])
        if not domain_ok:
            return None, f"❌ {domain_move}"
        return _mark_ultimate_domain(player, domain_move), None

    # Character numbered attacks (domain expansions are separate /domain moves)
    char = db.get_character(player.get('character_id')) if player.get('character_id') else None
    char_attacks = _non_domain_attacks(char)

    if move_lower.isdigit():
        num = int(move_lower)

        # 0 = basic attack
        if num == 0:
            return {'name': 'Basic Attack', 'ce_cost': 0, 'damage_multiplier': 1.0,
                    'description': 'A standard physical strike'}, None

        # 1-3 = character attacks
        for atk in char_attacks:
            if atk.get('num') == num:
                return _character_move_payload(player, atk), None

        # 4-7 = learned techniques (offset by number of char attacks)
        techs = [name for name in (player.get('techniques') or []) if not _is_domain_move_name(name)]
        tech_index = num - len(char_attacks) - 1
        if 0 <= tech_index < len(techs):
            t_name = techs[tech_index]
            tech = db.get_technique(t_name)
            if tech:
                return _mark_ultimate_domain(player, tech), None
            return {'name': t_name, 'ce_cost': 20, 'damage_multiplier': 1.5,
                    'description': 'Learned technique'}, None

        return None, f"❌ No move #{num}. Use `/a` to see your numbered moves."

    # Character named attacks
    for atk in char_attacks:
        if atk['name'].lower() == move_lower:
            return _character_move_payload(player, atk), None

    # Learned techniques
    for t_name in (player.get('techniques') or []):
        if _is_domain_move_name(t_name):
            continue
        if t_name.lower() == move_lower:
            tech = db.get_technique(t_name)
            if tech:
                return _mark_ultimate_domain(player, tech), None

    # Partial match for techniques
    for t_name in (player.get('techniques') or []):
        if _is_domain_move_name(t_name):
            continue
        if move_lower in t_name.lower():
            tech = db.get_technique(t_name)
            if tech:
                return _mark_ultimate_domain(player, tech), None

    return None, f"❌ Unknown move: *{move_input}*\nUse `/a` to see your moves."


def _paginate(lines: list, page: int, per_page: int, header: str, footer: str = "") -> tuple:
    """Return (text, total_pages) for paginated content."""
    total = max(1, (len(lines) + per_page - 1) // per_page)
    page = max(0, min(page, total - 1))
    chunk = lines[page * per_page:(page + 1) * per_page]
    text = header + "\n".join(chunk)
    if footer:
        text += "\n" + footer
    text += f"\n\n📄 Page {page + 1}/{total}"
    return text, total, page


def _page_keyboard(cb_prefix: str, page: int, total: int) -> InlineKeyboardMarkup:
    """Build pagination keyboard."""
    btns = []
    if page > 0:
        btns.append(InlineKeyboardButton("◀️ Prev", callback_data=f"{cb_prefix}_{page - 1}"))
    btns.append(InlineKeyboardButton(f"{page + 1}/{total}", callback_data="noop"))
    if page < total - 1:
        btns.append(InlineKeyboardButton("Next ▶️", callback_data=f"{cb_prefix}_{page + 1}"))
    return InlineKeyboardMarkup([btns]) if btns else None


# ═══════════════════════════════════════════════════════════════
# EXPANSION COMMANDS
# ═══════════════════════════════════════════════════════════════

async def _expansion_reply(update: Update, text: str):
    await update.effective_message.reply_text(text, parse_mode='Markdown')


async def technique_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    expansion.ensure_player(user.id)
    if not context.args:
        catalog = []
        for row in TECHNIQUE_DISPLAY:
            catalog.append(f"• **{row[0]}** — {row[1]}")
        await _expansion_reply(
            update,
            "🧬 **Innate Technique Registry**\n\n"
            "Choose an origin with `/origin sorcerer` or `/origin curse`.\n"
            "Awaken with `/technique awaken <name>`.\n\n" + "\n".join(catalog)
        )
        return
    action = context.args[0].lower()
    if action == "awaken":
        if len(context.args) < 2:
            await _expansion_reply(update, "Usage: `/technique awaken Limitless`")
            return
        ok, text = expansion.awaken(user.id, " ".join(context.args[1:]))
        await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)
        return
    t = expansion.technique(user.id)
    if not t:
        await _expansion_reply(update, "No innate technique awakened. Use `/technique awaken <name>`.")
        return
    await _expansion_reply(
        update,
        f"🧬 **{t['name']}**\n"
        f"Passive: {t['passive']}\n"
        f"Active: {', '.join(t['active_skills'])}\n"
        f"Ultimate: {t['ultimate']}\n"
        f"Maximum: {t['maximum']}\n"
        f"Affinity: {t['affinity']}\n"
        f"Mastery: {t['progress'].get('mastery', 0)}/100 "
        f"({t['progress'].get('mastery_exp', 0)}/100 EXP)"
    )


# Kept as a local presentation list so the command remains useful even if the
# catalog grows beyond the seeded set.
TECHNIQUE_DISPLAY = [
    ("Limitless", "Infinity and spatial control"), ("Ten Shadows", "Independent shikigami progression"),
    ("Blood Manipulation", "Bleeding and precision damage"), ("Cursed Speech", "Commands and control"),
    ("Boogie Woogie", "Position swaps and evasion"), ("Projection Sorcery", "Frame-based speed"),
    ("Idle Transfiguration", "Soul shaping and regeneration"), ("Ratio Technique", "Weak-point criticals"),
    ("Copy", "Borrow techniques and Rika"), ("Construction", "Create tools from CE"),
    ("Ice Formation", "Slow and freeze targets"), ("Straw Doll", "Marks and resonance"),
    ("Disaster Flames", "Burn and meteor damage"), ("Disaster Plants", "Roots and poison"),
    ("Disaster Water", "Floods and swarm attacks"), ("Shrine", "Cleave and dismantle"),
    ("Star Rage", "Virtual mass"), ("Heavenly Restriction", "Physical body awakening"),
]


async def domain_expansion_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    action = context.args[0].lower() if context.args else "status"
    if action in ("unlock", "awaken", "expand"):
        ok, text = expansion.unlock_domain(user.id)
    elif action == "clash" and len(context.args) > 1:
        opponent = db.get_user_by_username(context.args[1].lstrip("@"))
        if not opponent:
            ok, text = False, "Opponent not found."
        else:
            clash = expansion.domain_clash(user.id, opponent["user_id"])
            if clash.get("error"):
                ok, text = False, clash["error"]
            elif clash.get("winner") == user.id:
                ok, text = True, f"Domain clash winner: you.\nScores: {clash['score']}"
            else:
                ok, text = True, f"Domain clash winner: {opponent['display_name']}.\nScores: {clash['score']}"
    else:
        p = expansion.progress(user.id)
        battle_progress = p.get('battle_progress', 0)
        total_wins = p.get('total_wins', 0)
        refinement = p['domain_refinement']
        player = db.get_player(user.id) or {}
        level = int(player.get('level', 1) or 1)
        requirements = []
        if level < DOMAIN_MIN_LEVEL:
            requirements.append(f"Level {DOMAIN_MIN_LEVEL} (you are Level {level})")
        if total_wins < DOMAIN_UNLOCK_WINS:
            requirements.append(f"{DOMAIN_UNLOCK_WINS} wins (you need {DOMAIN_UNLOCK_WINS - total_wins} more)")
        stats = db.get_battle_statistics(user.id)
        if stats['pvp_wins'] < DOMAIN_MIN_PVP_WINS:
            requirements.append(f"{DOMAIN_MIN_PVP_WINS} PvP wins (you need {DOMAIN_MIN_PVP_WINS - stats['pvp_wins']} more)")
        if stats['combo_milestones'] < DOMAIN_MIN_COMBO_MILESTONES:
            requirements.append(f"{DOMAIN_MIN_COMBO_MILESTONES} combo milestones (you need {DOMAIN_MIN_COMBO_MILESTONES - stats['combo_milestones']} more)")
        if stats['perfect_moments'] < DOMAIN_MIN_PERFECT_MOMENTS:
            requirements.append(f"{DOMAIN_MIN_PERFECT_MOMENTS} Perfect/Black Flash moments (you need {DOMAIN_MIN_PERFECT_MOMENTS - stats['perfect_moments']} more)")
        if is_owner(user.id):
            requirements = []
        eligibility_text = (
            "✅ You meet the domain requirements. Use `/a domain` in battle."
            if not requirements else
            "🔒 Battle activation locked until: " + " and ".join(requirements) + "."
        )
        if refinement >= 1:
            next_text = (
                f"⚔️ Battle progress to next refinement: {battle_progress}/{DOMAIN_REFINEMENT_WINS} wins\n"
                f"🏆 Total wins: {total_wins}\n"
            )
        else:
            next_text = (
                f"⚔️ Battle progress to Refinement 1: {battle_progress}/{DOMAIN_UNLOCK_WINS} wins\n"
                f"🏆 Total wins: {total_wins}\n"
            )
        ok, text = True, (
            f"🌀 **Domain Status**\n"
            f"Domain: {p['domain_name'] or 'Not unlocked'}\n"
            f"Refinement: {refinement}\n"
            f"Mastery: {p['domain_mastery']}/100\n"
            f"Battles: {stats['total_battles']} | PvP wins: {stats['pvp_wins']}\n"
            f"Best combo: {stats['best_combo']} | Perfect moments: {stats['perfect_moments']}\n"
            f"{eligibility_text}\n"
            + next_text
            + (
                f"✨ Refinement is earned through gameplay. Every {DOMAIN_REFINEMENT_WINS} wins grants +1 Refinement.\n"
                if refinement >= 1 else
                f"🔒 Reach {DOMAIN_UNLOCK_WINS} wins plus the listed milestones to earn Refinement 1 and automatically unlock your Domain.\n"
            )
            + "Use `/domain clash @player` to resolve a clash."
        )
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def maximum_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ok, text = expansion.maximum(update.effective_user.id)
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def rct_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mode = context.args[0].lower() if context.args else "heal"
    ok, text = expansion.rct(update.effective_user.id, mode)
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def black_flash_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    timing = context.args[0] if context.args else "normal"
    ok, text, _ = expansion.black_flash(update.effective_user.id, timing)
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def vow_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        ok, text = expansion.vow_status(update.effective_user.id)
        await _expansion_reply(update, text + "\n\nUse `/vow create <name> [permanent]`, `/vow status`, or `/vow break <name>`." )
        return
    action = context.args[0].lower()
    if action == "create":
        permanent = "permanent" in [arg.lower() for arg in context.args]
        words = [arg for arg in context.args[1:] if arg.lower() != "permanent"]
        ok, text = expansion.create_vow(update.effective_user.id, " ".join(words), permanent)
    elif action in {"status", "list"}:
        ok, text = expansion.vow_status(update.effective_user.id)
    elif action in {"break", "remove", "cancel"}:
        if len(context.args) < 2:
            ok, text = False, "Usage: `/vow break <name>`"
        else:
            ok, text = expansion.break_vow(update.effective_user.id, " ".join(context.args[1:]))
    else:
        ok, text = False, "Usage: `/vow create <name> [permanent]`, `/vow status`, or `/vow break <name>`."
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def origin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await _expansion_reply(update, "Usage: `/origin sorcerer` or `/origin curse`")
        return
    ok, text = expansion.awaken_origin(update.effective_user.id, context.args[0])
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def restriction_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    variant = context.args[0] if context.args else "toji"
    ok, text = expansion.awaken_restriction(update.effective_user.id, variant)
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def evolve_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ok, text = expansion.evolve(update.effective_user.id)
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def school_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await _expansion_reply(update, "Schools: Tokyo, Kyoto, curse, independent. Usage: `/school Tokyo`")
        return
    ok, text = expansion.set_school(update.effective_user.id, " ".join(context.args))
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def reputation_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rep = expansion.reputation(update.effective_user.id, " ".join(context.args))
    await _expansion_reply(update, "📈 **Reputation**\n" + "\n".join(f"• {k}: {v}" for k, v in rep.items()) if rep else "No reputation recorded.")


async def _gear_catalog_message(update, context, text, keyboard, image_url=None):
    """Edit or create a gear image card with its original inline controls."""
    query = getattr(update, 'callback_query', None)
    chat = getattr(update, 'effective_chat', None)
    if chat and getattr(chat, 'type', None) != 'private':
        photo = image_url
        if image_url:
            try:
                photo = await asyncio.to_thread(_download_gear_image, image_url)
            except Exception:
                photo = image_url
        if photo:
            sent = await _send_personal_photo_card(
                update, context, text, photo, reply_markup=keyboard
            )
        else:
            sent = await _send_personal_card(update, context, text, reply_markup=keyboard)
        message = sent or getattr(query, 'message', None)
        if message:
            context.user_data['gear_message_id'] = message.message_id
            context.user_data['gear_message_chat_id'] = message.chat_id
        return sent

    async def _edit_photo(photo):
        media = InputMediaPhoto(
            media=photo, caption=_safe_telegram_caption(text), parse_mode='Markdown'
        )
        if query:
            return await query.edit_message_media(media=media, reply_markup=keyboard)
        return await context.bot.edit_message_media(
            chat_id=context.user_data['gear_message_chat_id'],
            message_id=context.user_data['gear_message_id'],
            media=media, reply_markup=keyboard,
        )

    if query:
        if image_url:
            try:
                await _edit_photo(image_url)
                context.user_data['gear_message_id'] = query.message.message_id
                context.user_data['gear_message_chat_id'] = query.message.chat_id
                return query.message
            except Exception:
                try:
                    photo = await asyncio.to_thread(_download_gear_image, image_url)
                    await _edit_photo(photo)
                    context.user_data['gear_message_id'] = query.message.message_id
                    context.user_data['gear_message_chat_id'] = query.message.chat_id
                    return query.message
                except Exception as exc:
                    logger.warning('Gear image edit failed (%s); using text card', type(exc).__name__)
        try:
            if getattr(query.message, 'photo', None):
                await query.edit_message_caption(
                    caption=_safe_telegram_caption(text), reply_markup=keyboard, parse_mode='Markdown'
                )
            else:
                await query.edit_message_text(text, reply_markup=keyboard, parse_mode='Markdown')
            return query.message
        except Exception:
            sent = await query.message.reply_text(text, reply_markup=keyboard, parse_mode='Markdown')
            context.user_data['gear_message_id'] = sent.message_id
            context.user_data['gear_message_chat_id'] = sent.chat_id
            return sent

    message_id = context.user_data.get('gear_message_id')
    chat_id = context.user_data.get('gear_message_chat_id')
    if message_id and chat_id:
        if image_url:
            try:
                await _edit_photo(image_url)
                return
            except Exception:
                try:
                    photo = await asyncio.to_thread(_download_gear_image, image_url)
                    await _edit_photo(photo)
                    return
                except Exception as exc:
                    logger.warning('Stored gear image edit failed (%s); using text', type(exc).__name__)
        try:
            if image_url:
                await context.bot.edit_message_caption(
                    chat_id=chat_id, message_id=message_id,
                    caption=_safe_telegram_caption(text), reply_markup=keyboard, parse_mode='Markdown'
                )
            else:
                await context.bot.edit_message_text(
                    chat_id=chat_id, message_id=message_id,
                    text=text, reply_markup=keyboard, parse_mode='Markdown'
                )
            return
        except Exception as exc:
            logger.debug('Stored gear catalog edit failed (%s); sending replacement.', type(exc).__name__)
    sent = None
    if image_url:
        try:
            sent = await update.effective_message.reply_photo(
                photo=image_url, caption=_safe_telegram_caption(text),
                reply_markup=keyboard, parse_mode='Markdown'
            )
        except Exception:
            try:
                photo = await asyncio.to_thread(_download_gear_image, image_url)
                sent = await update.effective_message.reply_photo(
                    photo=photo, caption=_safe_telegram_caption(text),
                    reply_markup=keyboard, parse_mode='Markdown'
                )
            except Exception as exc:
                logger.warning('Gear image send failed (%s); using text', type(exc).__name__)
    if sent is None:
        sent = await _edit_or_send_card(update, text, reply_markup=keyboard)
    context.user_data['gear_message_id'] = sent.message_id
    context.user_data['gear_message_chat_id'] = sent.chat_id
    return sent

async def gear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    catalog = WEAPON_DISPLAY + ARMOR_DISPLAY
    if not context.args or (len(context.args) == 1 and context.args[0].isdigit()):
        page = int(context.args[0]) - 1 if context.args and context.args[0].isdigit() else 0
        per_page = 1
        total_pages = max(1, len(catalog))
        page = max(0, min(page, total_pages - 1))
        name, desc = catalog[page]
        owned = expansion.gear(user_id)
        # Keep the lightweight command harness/API fallback text-only; live
        # Telegram updates receive the paginated keyboard below.
        if not hasattr(update, 'effective_message'):
            await _expansion_reply(
                update,
                "🗡️ **Cursed Gear Catalog**\n" + "\n".join(
                    f"#{index} • {gear_name} — {gear_desc} | ¥{GEAR_PRICES.get(gear_name.lower(), 0):,}"
                    for index, (gear_name, gear_desc) in enumerate(catalog, start=1)
                )
            )
            return
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"gear_page_{page - 1}_{user_id}"))
        nav.append(InlineKeyboardButton(f"{page + 1}/{total_pages}", callback_data="noop"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"gear_page_{page + 1}_{user_id}"))
        catalog_text = (
            f"🗡️ **Cursed Gear Catalog** (Page {page + 1}/{total_pages})\n\n"
            f"**#{page + 1} • {name}**\n{desc}\n💰 ¥{GEAR_PRICES.get(name.lower(), 0):,}\n\n"
            "Owned:\n" + ("\n".join(f"• {g['gear_name']} Lv.{g['level']} {'[equipped]' if g['equipped'] else ''}" for g in owned) or "None") +
            "\n\nBuy with `/gear acquire <name>`; equip owned gear with `/gear equip <name>`.\n"
            "Use `/equip <item name or number>` for eligible inventory items.\n"
            "Use `/gear <page>` to browse."
        )
        keyboard = InlineKeyboardMarkup([nav])
        image_url = _gear_image_url(name)
        await _gear_catalog_message(update, context, catalog_text, keyboard, image_url)
        return
    action = context.args[0].lower()
    name = " ".join(context.args[1:])
    if action in ("acquire", "equip", "upgrade") and name.isdigit():
        gear_index = int(name) - 1
        if 0 <= gear_index < len(catalog):
            name = catalog[gear_index][0]
    if action == "acquire":
        ok, text = expansion.acquire_gear(user_id, name)
    elif action == "equip":
        ok, text = expansion.equip_gear(user_id, name)
    elif action == "upgrade":
        ok, text = expansion.upgrade_gear(user_id, name)
    else:
        ok, text = False, "Usage: `/gear acquire <name>`, `/gear equip <name>`, or `/gear upgrade <name>`"
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


WEAPON_DISPLAY = [(row[0], row[2]) for row in [
    ("Sacred Axe Rita", "", "+100 ATK, +50 DEF"),
    ("Playful Cloud", "", "Defense scaling"), ("Split Soul Katana", "", "20% defense penetration"),
    ("Inverted Spear of Heaven", "", "Technique dispel"), ("Dragon Bone", "", "Critical CE release"),
    ("Chain of a Thousand Miles", "", "Ranged accuracy"), ("Black Rope", "", "Domain disruption"),
]]
ARMOR_DISPLAY = [(row[0], row[2]) for row in [
    ("Tokyo Jujutsu Robes", "", "Balanced protection"), ("Simple Domain Vestments", "", "Refinement +8"),
    ("Disaster Curse Mantle", "", "Elemental affinity"), ("Heavenly Body Wraps", "", "Speed and durability"),
]]


async def shikigami_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        rows = expansion.shikigami(update.effective_user.id)
        await _expansion_reply(update, "🐺 **Shikigami Registry**\n" + ("\n".join(
            f"• {'✅' if r.get('active', True) else '💤'} {r['name']} — Lv.{r['level']} | Mastery {r['mastery']} | Adaptation {r['adaptation']}" for r in rows
        ) or "No shikigami tamed yet.") + "\n\nSummon with `/shikigami summon <name>`." )
        return
    action = context.args[0].lower()
    if action in {"status", "list"}:
        rows = expansion.shikigami(update.effective_user.id)
        await _expansion_reply(update, "🐺 **Shikigami Status**\n" + ("\n".join(
            f"• {'Active' if r.get('active', True) else 'Dismissed'} — {r['name']} | Lv.{r['level']} | Mastery {r['mastery']} | Uses {r.get('uses', 0)}" for r in rows
        ) or "No shikigami tamed yet."))
        return
    if action in {"summon", "dismiss", "train"} and len(context.args) > 1:
        name = " ".join(context.args[1:])
        if action == "summon":
            ok, text = expansion.summon(update.effective_user.id, name)
        elif action == "dismiss":
            ok, text = expansion.dismiss_shikigami(update.effective_user.id, name)
        else:
            ok, text = expansion.train_shikigami(update.effective_user.id, name)
        await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)
        return
    await _expansion_reply(update, "Usage: `/shikigami summon <name>`, `/shikigami dismiss <name>`, or `/shikigami train <name>`")


async def raid_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        raids = [r for r in expansion.get_raids() if r.get('status') == 'open']
        await _expansion_reply(update, "👹 **World Boss Raids**\n" + ("\n".join(
            f"#{r['id']} {r['boss']} ({r['grade']}) — {r['hp']}/{r['max_hp']} HP" for r in raids
        ) or "No open raids.") + "\n\nUse `/raid attack <id> <damage>`.")
        return
    if context.args[0].lower() == "attack" and len(context.args) > 2:
        try:
            raid_id, damage = int(context.args[1]), int(context.args[2])
        except ValueError:
            await _expansion_reply(update, "Raid id and damage must be numbers.")
            return
        ok, text = expansion.raid_attack(update.effective_user.id, raid_id, damage)
        if ok:
            expansion.unlock_achievement(update.effective_user.id, "first_raid")
    else:
        ok, text = False, "Usage: `/raid attack <id> <damage>`"
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def event_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        events = expansion.list_events()
        await _expansion_reply(update, "🌍 **Dynamic World Events**\n" + ("\n".join(
            f"#{e['id']} {e['name']} — {e['description']}" for e in events
        ) or "No active events.") + "\n\nJoin with `/event join <id>`.")
        return
    if context.args[0].lower() == "join" and len(context.args) > 1:
        try:
            event_id = int(context.args[1])
        except ValueError:
            await _expansion_reply(update, "Event id must be a number.")
            return
        ok, text = expansion.join_event(update.effective_user.id, event_id)
    elif context.args[0].lower() == "claim" and len(context.args) > 1:
        try:
            event_id = int(context.args[1])
        except ValueError:
            await _expansion_reply(update, "Event id must be a number.")
            return
        ok, text = expansion.claim_event(update.effective_user.id, event_id)
    else:
        ok, text = False, "Usage: `/event join <id>` or `/event claim <id>`"
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def story_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    choice = " ".join(context.args) if context.args else None
    state = expansion.story(update.effective_user.id, choice)
    await _expansion_reply(update, f"📖 **Story Mode — Chapter {state['chapter']}, Scene {state['scene']}**\n"
                         "A veil trembles over the city. Your next choice will shape the route.\n"
                         "Choose with `/story investigate`, `/story protect`, or `/story pursue`.")


async def npc_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    npcs = expansion.npcs()
    if context.args:
        wanted = " ".join(context.args).lower()
        npcs = [npc for npc in npcs if wanted in npc["name"].lower()]
    if not npcs:
        await _expansion_reply(update, "That NPC is not available in the current chapter.")
        return
    await _expansion_reply(
        update,
        "🧑‍🏫 **Jujutsu NPCs**\n" + "\n".join(
            f"• **{npc['name']}** ({npc['kind']}) — {npc['description']}" for npc in npcs
        ) + "\n\nNPC training and reputation are persistent parts of your progression."
    )


async def extended_missions_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    missions = expansion.extended_missions(update.effective_user.id)
    await _expansion_reply(
        update,
        "📜 **Long-Form Missions**\n" + "\n\n".join(
            f"{'✅' if m['completed'] else '⬜'} **{m['name']}** — "
            f"{m['progress']}/{m['target']} | ¥{m['reward_yen']:,} + {m['reward_xp']} XP "
            f"({m['period']})" for m in missions
        )
    )


async def clan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    action = context.args[0].lower() if context.args else "status"
    if action == "donate":
        # `/clan donate <amount>` funds the treasury; the legacy
        # `/clan donate <amount> @member` form pays a member from treasury.
        if len(context.args) == 2:
            try:
                amount = int(context.args[1])
            except ValueError:
                amount = 0
            ok, text = expansion.clan(update.effective_user.id, "contribute", str(amount))
            await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)
        else:
            await clan_donate_command(update, context)
        return
    value = " ".join(context.args[1:])
    try:
        ok, text = expansion.clan(update.effective_user.id, action, value)
    except ValueError:
        ok, text = False, "Contribution amount must be a number."
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def buyyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payment_text = (
        "🏦 BANK DETAILS\n\n"
        "😎 PATRICK\n\n"
        "🔢 6521307860\n\n"
        "✅ OPAY\n\n"
        "SEND SCREENSHOT AFTER PAYMENT\n\n"
        "Yen will be credited after payment verification."
    )
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("Contact owner", url=f"tg://user?id={OWNER_ID}")
    ]])
    await update.effective_message.reply_text(payment_text, reply_markup=keyboard)


async def restart_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        await update.effective_message.reply_text("⛔ Owner access required.")
        return
    await update.effective_message.reply_text(
        "♻️ The bot is restarting safely. All committed data has been saved. "
        "It will come back online automatically."
    )

    async def _restart():
        await asyncio.sleep(1.5)
        os.execv(sys.executable, [sys.executable, *sys.argv])

    context.application.create_task(_restart())


async def clan_donate_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    try:
        amount, recipient_name = parse_clan_donation_args(context.args)
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    recipient = db.get_user_by_username(recipient_name)
    if not recipient:
        await update.effective_message.reply_text("❌ Recipient player not found.")
        return
    player = db.get_player(user_id)
    clan_key = player.get("clan_key") if player else None
    if not clan_key:
        await update.effective_message.reply_text("❌ You are not in a clan.")
        return
    result = db.clan_donate(clan_key, user_id, recipient["user_id"], amount)
    if not result.get("ok"):
        messages = {
            "amount": "Amount must be positive.",
            "clan": "Clan not found.",
            "leader": "Only the clan leader may donate from the treasury.",
            "member": "That player is not a member of your clan.",
            "treasury": f"Insufficient treasury balance: ¥{result.get('balance', 0):,}.",
            "recipient": "Recipient player not found.",
        }
        await update.effective_message.reply_text("❌ " + messages.get(result.get("reason"), "Donation failed."))
        return
    text = (
        f"✅ Treasury donation complete.\n"
        f"¥{amount:,} sent to {recipient.get('display_name') or recipient.get('username')}.\n"
        f"Remaining treasury: ¥{result['balance']:,}"
    )
    await update.effective_message.reply_text(text)
    try:
        await context.bot.send_message(
            chat_id=recipient["user_id"],
            text=f"🏯 Your clan treasury sent you ¥{amount:,}.",
        )
    except Exception as exc:
        logger.warning("Could not notify donation recipient: %s", exc)


async def craft_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        recipes = expansion.recipes()
        await _expansion_reply(update, "🛠️ **Crafting Recipes**\n" + "\n".join(
            f"• {r['name']}: {r['requirements']}" for r in recipes
        ) + "\nUse `/craft <recipe name>`.")
        return
    ok, text = expansion.craft(update.effective_user.id, " ".join(context.args))
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def materials_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _expansion_reply(
        update,
        "🧱 **Crafting Materials**\n" + expansion.material_summary(update.effective_user.id)
    )


async def enchant_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        await _expansion_reply(update, "Usage: `/enchant <gear> <Fire|Ice|Lightning|Poison|Soul Damage|Bleeding>`")
        return
    ok, text = expansion.enchant(update.effective_user.id, context.args[0], " ".join(context.args[1:]))
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def market_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not context.args:
        ok, text = expansion.market(user_id, "listings")
    elif context.args[0].lower() == "list" and len(context.args) >= 3:
        try:
            price = int(context.args[-1])
        except ValueError:
            price = 0
        ok, text = expansion.market(user_id, "list", " ".join(context.args[1:-1]), price)
    elif context.args[0].lower() == "buy" and len(context.args) > 1:
        try:
            listing_id = int(context.args[1])
        except ValueError:
            listing_id = 0
        ok, text = expansion.market(user_id, "buy", listing_id=listing_id)
    else:
        ok, text = False, "Usage: `/market`, `/market list <item> <price>`, `/market buy <listing id>`"
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def culling_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    action = context.args[0].lower() if context.args else "leaderboard"
    colony = " ".join(context.args[1:])
    ok, text = expansion.culling(update.effective_user.id, action, colony)
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def prestige_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ok, text = expansion.prestige(update.effective_user.id)
    if ok:
        expansion.unlock_achievement(update.effective_user.id, "first_prestige")
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def collection_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    achievements = expansion.achievements(user_id)
    titles = expansion.titles(user_id)
    a_text = "\n".join(f"{'✅' if a['unlocked_at'] else '⬜'} {a['name']} — {a['description']}" for a in achievements)
    t_text = "\n".join(f"{'✅' if t['unlocked_at'] else '⬜'} {t['name']}" for t in titles)
    await _expansion_reply(update, f"🏆 **Achievements**\n{a_text}\n\n🎖️ **Titles**\n{t_text}")


async def cosmetics_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not context.args:
        rows = expansion.cosmetics(user_id)
        text = "\n".join(
            f"{'✅' if row['unlocked_at'] else '⬜'} {row['name']} "
            f"({row['kind']}) — ¥{row['price']:,} — {row['description']}"
            for row in rows
        )
        await _expansion_reply(
            update,
            "🎨 **Cosmetics Collection**\n" + text
            + "\n\nUnlock with `/cosmetics unlock <name>` and equip with "
            "`/cosmetics equip <name>`. Use `/cosmetics` to see all available cosmetics."
        )
        return
    action = context.args[0].lower()
    name = " ".join(context.args[1:])
    if action == "unlock":
        ok, text = expansion.unlock_cosmetic(user_id, name)
    elif action == "equip":
        ok, text = expansion.equip_cosmetic(user_id, name)
    else:
        ok, text = False, (
            "Usage: `/cosmetics`, `/cosmetics unlock <name>`, "
            "or `/cosmetics equip <name>`"
        )
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


async def weather_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    current = expansion.weather()
    await _expansion_reply(update, f"🌦️ **World Weather: {current['name']}**\n{current['effect']}\nWeather changes daily and affects combat.")


async def endgame_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    action = context.args[0].lower() if context.args else "fight"
    ok, text = expansion.endless(update.effective_user.id, action, 0)
    await _expansion_reply(update, ("✅ " if ok else "❌ ") + text)


# ═══════════════════════════════════════════════════════════════
# GENERAL COMMANDS
# ═══════════════════════════════════════════════════════════════

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_or_create_player(user.id, user.username, user.first_name)
    owner_domain_ready = False
    if int(OWNER_ID or 0) > 0 and int(user.id) == int(OWNER_ID):
        try:
            owner_domain_ready = bool(db.ensure_owner_domain(user.id))
            expansion.players.pop(user.id, None)
        except Exception as exc:
            logger.warning("Could not initialize configured owner domain (%s)", type(exc).__name__)

    welcome_text = (
        f"🌀 **Welcome to Jujutsu Kaisen, {user.first_name}!**\n\n"
        f"Rank: {player['rank']}\n"
        f"💴 Yen: ¥{format_yen(player['yen'])}\n"
        f"⚡ Cursed Energy: {player['cursed_energy']}/{player['max_cursed_energy']}\n\n"
        f"🎮 **Quick Commands:**\n"
        f"• `/p` — View your profile\n"
        f"• `/characters` — Choose your fighter\n"
        f"• `/battle` — Fight cursed spirits\n"
        f"• `/ch @user` — Challenge a sorcerer\n"
        f"• `/shop` — Buy items & techniques\n"
        f"• `/help` — Full command list\n\n"
        f"🔥 *Become the strongest sorcerer!*"
    )

    keyboard = [
        [InlineKeyboardButton("🎭 Choose Character", callback_data='choose_char')],
        [InlineKeyboardButton("⚔️ Start Battle", callback_data='start_battle')],
        [InlineKeyboardButton("📜 Missions", callback_data='missions')]
    ]
    welcome_card = welcome_text + f"\n\n✨ Your assigned faction: **{player.get('faction', 'Sorcerer')}**"
    if owner_domain_ready:
        welcome_card += "\n\n🌀 Your owner Domain is unlocked and equipped. Use `/domain` to view it."
    markup = InlineKeyboardMarkup(keyboard)
    try:
        awakening_image = image_gen.generate_faction_awakening(player)
        await update.effective_message.reply_photo(
            photo=awakening_image, caption=welcome_card,
            reply_markup=markup, parse_mode="Markdown",
        )
    except Exception as exc:
        logger.error("Faction awakening image failed (%s)", type(exc).__name__)
        await _edit_or_send_card(update, welcome_card, reply_markup=markup)


async def listplayers_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """List registered players with simple command pagination."""
    page = int(context.args[0]) - 1 if context.args and context.args[0].isdigit() else 0
    players = db.get_player_listing()
    per_page = 8
    total_pages = max(1, (len(players) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    rows = players[page * per_page:(page + 1) * per_page]
    lines = [f"👥 **Registered Players** — Page {page + 1}/{total_pages}", "━" * 26]
    for index, p in enumerate(rows, start=page * per_page + 1):
        last_active = p.get('last_active_at') or "Unknown"
        try:
            last_active = datetime.fromisoformat(str(last_active)).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            pass
        lines.append(
            f"{index}. **{p.get('display_name') or 'Unknown'}** "
            f"(@{p.get('username') or 'no_username'})\n"
            f"   ID: `{p['user_id']}` | Lv.{p.get('level', 1)} | "
            f"{p.get('faction') or 'Unassigned'} | Active: {last_active}"
        )
    if not rows:
        lines.append("No registered players yet.")
    lines.append(f"\nUse `/listplayers {page + 2}` for the next page." if page + 1 < total_pages else "")
    await update.effective_message.reply_text("\n".join(lines), parse_mode='Markdown')


async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return

    character = db.get_character(player['character_id']) if player['character_id'] else None
    char_attacks = _non_domain_attacks(character)
    domain = db.get_user_domain(user.id)

    # Techniques the player can still learn (all techniques - already learned)
    all_techs = db.get_all_techniques()
    learned = set(player.get('techniques') or [])
    available_to_learn = [t for t in all_techs
                          if t['name'] not in learned and t.get('id', 0) < 21
                          and not _is_domain_move_name(t.get('name'))]

    # Build equipped techniques display
    if player['techniques']:
        equip_lines = []
        for tname in player['techniques']:
            t = db.get_technique(tname)
            if t:
                equip_lines.append(f"  🌀 {t['name']} (CE:{t['energy_cost']}, {t['damage_multiplier']}x)")
            else:
                equip_lines.append(f"  🌀 {tname}")
        equipped_techs_str = "\n".join(equip_lines)
    else:
        equipped_techs_str = "  None — buy from /shop then /learn"

    # Character attacks available
    if char_attacks:
        char_atk_lines = []
        for atk in char_attacks:
            char_atk_lines.append(f"  {atk['num']}. {atk['name']} (CE:{atk['ce_cost']}, {atk['dmg_mult']}x)")
        char_atk_str = "\n".join(char_atk_lines)
    else:
        char_atk_str = "  None (choose a character first)"

    # Available to learn (first 5)
    if available_to_learn:
        learn_preview = ", ".join(t['name'] for t in available_to_learn[:5])
        if len(available_to_learn) > 5:
            learn_preview += f" +{len(available_to_learn)-5} more"
        learn_str = f"  {learn_preview}"
    else:
        learn_str = "  All techniques learned! 🏆"

    domain_str = ""
    if domain:
        status = "✅ Equipped" if domain['equipped'] else f"🔒 Not equipped (¥1,500,000 to equip)"
        domain_str = f"\n🌀 *Domain:* {domain['domain_name']} (Power: {domain['power']}) — {status}"

    profile_text = (
        f"🌀 **{player['display_name']}**\n"
        f"{'━' * 20}\n"
        f"🏅 *Rank:* {player['rank']}\n"
        f"⭐ *Level:* {player['level']}/{MAX_LEVEL} ({player['xp']}/{player['xp_needed']} XP)\n"
        f"🎭 *Character:* {character['name'] if character else 'None'}\n"
        f"{'━' * 20}\n"
        f"💴 *Yen:* ¥{format_yen(player['yen'])}\n"
        f"❤️ HP:  {player['hp']}/{player['max_hp']} [{_energy_bar(player['hp'], player['max_hp'])}]\n"
        f"⚡ CE:  {player['cursed_energy']}/{player['max_cursed_energy']} [{_energy_bar(player['cursed_energy'], player['max_cursed_energy'])}]\n"
        f"{'━' * 20}\n"
        f"⚔️ *Attack:* {player['attack']}\n"
        f"🛡️ *Defense:* {player['defense']}\n"
        f"💨 *Speed:* {player['speed']}\n"
        f"{'━' * 20}\n"
        f"🏆 *Wins:* {player['wins']} | 💀 *Losses:* {player['losses']} | 📊 {player['win_rate']}% WR\n"
        f"{'━' * 20}\n"
        f"🔮 **Equipped Techniques:**\n{equipped_techs_str}\n"
        f"{'━' * 20}\n"
        f"⚔️ **Character Attacks** (use /a 1, /a 2, /a 3):\n{char_atk_str}\n"
        f"{'━' * 20}\n"
        f"📚 **Available to Learn:** /learn [name]\n{learn_str}"
        f"{domain_str}"
    )

    # Expansion data is additive: existing profile fields and commands remain
    # unchanged, while awakened players get their deeper progression at a glance.
    try:
        xp = expansion.profile(user.id)
        technique = xp.get('technique') or {}
        gear = xp.get('gear') or []
        profile_text += (
            f"\n{'━' * 20}\n"
            f"🌌 **Awakening Layer**\n"
            f"🧬 Innate: {xp.get('innate_technique') or 'Not awakened'}"
            f" | Mastery: {xp.get('technique_mastery', 0)}/100\n"
            f"🌀 Domain: {xp.get('domain_name') or 'Not unlocked'}"
            f" | Refinement: {xp.get('domain_refinement', 0)}\n"
            f"✨ Awakening: {xp.get('awakening') or 'Dormant'}"
            f" | Prestige: {xp.get('prestige', 0)}\n"
            f"🏫 School: {xp.get('school') or 'Unaffiliated'}"
            f" | Clan: {xp.get('clan') or 'None'}\n"
            f"⚡ Black Flash: {xp.get('black_flash_record', 0)} record"
            f" | {xp.get('black_flash_total', 0)} total\n"
            f"🗡️ Equipped: {', '.join(g['gear_name'] for g in gear) if gear else 'None'}\n"
            f"🎨 Cosmetics: {', '.join(c['cosmetic_name'] for c in xp.get('cosmetics', [])) or 'None'}\n"
            f"🏆 Collections: {xp.get('title_count', 0)} titles | "
            f"{xp.get('achievement_count', 0)} achievements"
        )
    except Exception as exc:
        logger.warning("Expansion profile unavailable: %s", exc)

    if character:
        try:
            char_image = _character_image_source(character, player)
            await _send_personal_photo_card(update, context, profile_text, char_image)
            return
        except Exception as exc:
            logger.warning("Profile character image failed (%s)", type(exc).__name__)
    await _send_personal_card(update, context, profile_text)


# ═══════════════════════════════════════════════════════════════
# CHARACTERS — PAGINATED
# ═══════════════════════════════════════════════════════════════

def _build_char_page(characters, page: int, player=None, filter_mode: str = "all"):
    char = characters[page]
    total = len(characters)
    attacks = _non_domain_attacks(char)

    atk_lines = "\n".join(
        f"  {a['num']}. **{a['name']}** — CE:{a['ce_cost']} | {a['dmg_mult']}x\n     _{a['description']}_"
        for a in attacks
    ) if attacks else "  No special attacks"

    is_free = char['cost'] == 0
    cost_str = "**FREE** 🎁" if is_free else f"¥{format_yen(char['cost'])}"
    owned = bool(player and db.player_owns_character(player['user_id'], char['id']))
    ownership = "✅ Owned — tap to equip" if owned else "🛒 Purchase to unlock permanently"

    text = (
        f"🎭 **{char['name']}**\n"
        f"{'━' * 22}\n"
        f"🏅 *Grade:* {char['grade']}\n"
        f"💬 *\"{char['quote']}\"*\n"
        f"{'━' * 22}\n"
        f"⚔️ ATK: {char['attack']}  |  🛡️ DEF: {char['defense']}  |  💨 SPD: {char['speed']}\n"
        f"❤️ Max HP: {char['max_hp']}  |  ⚡ Max CE: {char['max_ce']}\n"
        f"🔮 *Signature:* {char['technique']}\n"
        f"💰 *Cost:* {cost_str}\n"
        f"{ownership}\n"
        f"{'━' * 22}\n"
        f"⚔️ **Attacks:**\n{atk_lines}\n"
        f"{'━' * 22}\n"
        f"Page {page + 1}/{total}"
    )

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"chars_page_{page - 1}_{filter_mode}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/{total}", callback_data="chars_noop"))
    if page < total - 1:
        nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"chars_page_{page + 1}_{filter_mode}"))

    button_label = "⚡ Equip " if owned else "🛒 Buy "
    select_btn = [InlineKeyboardButton(f"{button_label}{char['name']}", callback_data=f"select_char_{char['id']}")]
    keyboard = InlineKeyboardMarkup([nav, select_btn])
    return text, keyboard, char


async def characters_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        player = db.get_or_create_player(user.id, user.username, user.first_name)

    filter_mode = "owned" if context.args and context.args[0].lower() in ("owned", "inventory", "mine") else "all"
    context.user_data['characters_filter_mode'] = filter_mode
    characters = db.get_all_characters()
    if filter_mode == "owned":
        characters = [c for c in characters if db.player_owns_character(user.id, c['id'])]
    if not characters:
        await update.effective_message.reply_text(
            "❌ You do not own any characters yet. Use /characters to browse the roster."
        )
        return

    page_arg = next((arg for arg in context.args if str(arg).isdigit()), None)
    page = int(page_arg) - 1 if page_arg else 0
    page = max(0, min(page, len(characters) - 1))
    text, keyboard, char = _build_char_page(characters, page, player, filter_mode)

    try:
        image = _character_image_source(char, player or {}, shop=True)
        await _send_personal_photo_card(update, context, text, image, reply_markup=keyboard)
    except Exception as exc:
        logger.error("Character image error (%s)", type(exc).__name__)
        await _send_personal_card(update, context, text, reply_markup=keyboard)


async def characters_page_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query

    parts = query.data.split('_')
    page = int(parts[2])
    filter_mode = parts[3] if len(parts) > 3 else context.user_data.get('characters_filter_mode', 'all')
    if filter_mode not in ('all', 'owned'):
        filter_mode = 'all'
    user = query.from_user
    player = db.get_player(user.id)
    characters = db.get_all_characters()
    if filter_mode == 'owned':
        characters = [c for c in characters if db.player_owns_character(user.id, c['id'])]

    if page < 0 or page >= len(characters):
        await query.answer("This roster page is no longer available.", show_alert=True)
        return

    await query.answer()
    context.user_data['characters_filter_mode'] = filter_mode
    text, keyboard, char = _build_char_page(characters, page, player, filter_mode)

    try:
        image = _character_image_source(char, player or {}, shop=True)
        await _send_personal_photo_card(update, context, text, image, reply_markup=keyboard)
    except Exception as exc:
        logger.error("Character page image error (%s)", type(exc).__name__)
        await _send_personal_card(update, context, text, reply_markup=keyboard)


# ═══════════════════════════════════════════════════════════════
# PVE BATTLE COMMANDS
# ═══════════════════════════════════════════════════════════════
# `/battle` and `/flee` live in commands/battle.py. `/a` remains here for now
# because it also resolves legacy techniques, expansions, and PvP state.

# ═══════════════════════════════════════════════════════════════
# /a  ATTACK COMMAND  (PvE + Bot + PvP)
# ═══════════════════════════════════════════════════════════════

async def attack_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return

    # No arguments — show move list
    if not context.args:
        char = db.get_character(player['character_id']) if player['character_id'] else None
        char_attacks = _non_domain_attacks(char)
        techs = [name for name in (player.get('techniques') or []) if not _is_domain_move_name(name)]

        MAX_MOVES = _available_move_slots(player.get('level', 1))
        slots_used = len(char_attacks) + len(techs)

        text = "🔮 **Your Moves**\n" + "━" * 24 + "\n\n"
        text += "⚔️ **0. Basic Attack** — Free strike, no CE\n\n"

        if char_attacks:
            text += f"🎭 **{char['name']} Attacks:**\n"
            for atk in char_attacks:
                text += (f"  **{atk['num']}. {atk['name']}**"
                         f"  |  CE: {atk['ce_cost']}  |  DMG: {atk['dmg_mult']}x\n"
                         f"     _{atk['description']}_\n\n")

        if techs:
            text += "🌀 **Learned Techniques:**\n"
            start_num = len(char_attacks) + 1
            for idx, t_name in enumerate(techs):
                move_num = start_num + idx
                tech = db.get_technique(t_name)
                if tech:
                    text += (f"  **{move_num}. {tech['name']}**"
                             f"  |  CE: {tech['energy_cost']}  |  DMG: {tech['damage_multiplier']}x\n"
                             f"     _{tech['description']}_\n\n")
                else:
                    text += f"  **{move_num}. {t_name}**\n\n"
        else:
            text += "_No techniques learned yet. Buy from /shop then use /learn_\n\n"

        remaining = MAX_MOVES - slots_used
        if remaining > 0:
            text += f"📥 **Slots:** {slots_used}/{MAX_MOVES} — {remaining} slot(s) open\n"
        else:
            text += f"🔒 **Move slots full** ({MAX_MOVES}/{MAX_MOVES})\n"

        text += f"\n⚡ CE: {player['cursed_energy']}/{player['max_cursed_energy']} [{_energy_bar(player['cursed_energy'], player['max_cursed_energy'])}]"
        text += ("\n\n💡 Use `/a <number>` in battle to attack"
                 "\n🛡️ `/a guard` reduces one incoming hit; `/a dodge` risks an evasion attempt."
                 " Both replace your attack.")
        await update.effective_message.reply_text(text, parse_mode='Markdown')
        return

    move_input = ' '.join(context.args).strip()
    chat = update.effective_chat

    # Determine battle context
    bot_battle = context.user_data.get('bot_battle')
    pve = context.user_data.get('pve_battle')
    pvp = db.get_active_pvp_battle(user.id, chat.id) if chat else None

    if pvp:
        await _handle_pvp_move(update, context, player, pvp, move_input)
    elif bot_battle:
        await _handle_bot_battle_move(update, context, player, bot_battle, move_input)
    elif pve:
        await _handle_pve_move(update, context, player, pve, move_input)
    else:
        await update.effective_message.reply_text(
            "❌ You're not in a battle!\nUse /battle for PvE or /ch @user / /ch bot for PvP."
        )


# ── PvE move handler ──────────────────────────────────────────

async def _handle_pve_move(update, context, player, battle, move_input: str):
    user = update.effective_user
    spirit = battle['spirit']
    battle.setdefault('combo', 0)
    battle.setdefault('perfect_moments', 0)
    battle.setdefault('black_flash_moments', 0)
    move, err = _resolve_move(player, move_input)
    if err:
        await update.effective_message.reply_text(err, parse_mode='Markdown')
        return
    if move.get('domain_locked'):
        await update.effective_message.reply_text(
            f"❌ {move.get('domain_lock_reason', f'Domain Expansion unlocks at level {DOMAIN_MIN_LEVEL}.')}")
        return

    turn = max(1, int(battle.get('turn', 1)))
    if move.get('escanor_ultimate') and _sunshine_state(turn)[0] != 'peak':
        await update.effective_message.reply_text(
            "☀️ The One is available only during Escanor's short Sunshine peak (rounds 4–5).")
        return
    if move.get('escanor_ultimate') and battle.get('escanor_ultimate_used'):
        await update.effective_message.reply_text("⏳ The One can be unleashed only once in a battle.")
        return

    ce_cost = move.get('ce_cost', move.get('energy_cost', 0))
    if move.get('ultimate_domain') and battle.get('player_hp', player.get('hp', 0)) <= 0:
        await update.effective_message.reply_text("❌ A defeated player cannot activate a domain.")
        return
    if move.get('ultimate_domain') or move.get('escanor_ultimate'):
        remaining = db.get_domain_cooldown(user.id)
        if remaining:
            await update.effective_message.reply_text(f"⏳ Ultimate cooldown active: {remaining}s remaining.")
            return
    if ce_cost > 0 and not battle.get('unlimited_ce') and player['cursed_energy'] < ce_cost:
        await update.effective_message.reply_text(
            f"❌ Not enough cursed energy!\n"
            f"⚡ Need: {ce_cost} | Have: {player['cursed_energy']}"
        )
        return

    spirit_first = _effective_speed(spirit, turn) > _effective_speed(player, turn)
    initiative_text = ""
    if spirit_first:
        _, player_def_mod = _combat_modifiers(spirit, player, round_number=turn)
        opening_damage = _calculate_move_damage(
            spirit, player, {'name': 'Basic Attack', 'damage_multiplier': 1.0},
            player['max_hp'], turn)
        opening_damage, defense_text = _apply_tactical_defense(
            move, opening_damage, player, spirit, turn,
            incoming_move={'name': 'Basic Attack'}
        )
        battle['player_hp'] = max(0, battle['player_hp'] - opening_damage)
        initiative_text = f"⚡ Spirit acted first for **{opening_damage}** damage. {defense_text}\n"
        if battle['player_hp'] <= 0:
            await _refresh_hud(
                context, battle.get('hud_message'),
                dict(player, hp=0), dict(spirit, hp=battle['spirit_hp']),
                db.get_character(player.get('character_id')),
                {'name': spirit['name'], 'grade': spirit['grade']}, battle.get('turn', 1)
            )
            db.update_hp(user.id, 0)
            db.record_battle_statistics(user.id)
            context.user_data.pop('pve_battle', None)
            await update.effective_message.reply_text(
                f"💀 **DEFEAT...**\n\n{initiative_text}The faster curse struck before you could act.\n🔄 Use /heal to recover.",
                parse_mode='Markdown'
            )
            return

    if move.get('ultimate_domain') or move.get('escanor_ultimate'):
        db.set_domain_cooldown(user.id, ULTIMATE_DOMAIN_COOLDOWN_SECONDS)
    battle_result = BattleResult.VICTORY
    if move.get('action') in ('guard', 'dodge'):
        damage = 0
        strategy_text = move['name']
        expansion_text = "You give up your attack to prepare a defensive action."
    else:
        damage = _calculate_move_damage(player, spirit, move, spirit['max_hp'], turn)
        strategy_multiplier, perfect, black_flash, strategy_text = _strategy_multiplier(
            move, combo=battle['combo']
        )
        damage = _competitive_damage_cap(
            player, spirit, move, max(0, int(damage * strategy_multiplier))
        )
        battle['combo'] += 1
        battle['perfect_moments'] += int(perfect)
        battle['black_flash_moments'] += int(black_flash)
        damage, expansion_text = expansion.combat_effect(user.id, move['name'], damage)
        damage = _competitive_damage_cap(player, spirit, move, damage)
    battle['result'] = battle_result.value
    action_text = f"🌀 **{move['name']}** — {damage} damage!"
    if not move.get('ultimate_domain') and move.get('action') not in ('guard', 'dodge'):
        action_text += f" ({strategy_text})"
    if expansion_text:
        action_text += f"\n✨ {expansion_text}"

    if ce_cost > 0 and not battle.get('unlimited_ce'):
        new_ce = db.update_cursed_energy(user.id, -ce_cost)
        player['cursed_energy'] = new_ce
    if move.get('escanor_ultimate'):
        battle['escanor_ultimate_used'] = True

    battle['spirit_hp'] -= damage

    # Spirit defeated
    if battle['spirit_hp'] <= 0:
        await _refresh_hud(
            context, battle.get('hud_message'),
            dict(player, hp=battle['player_hp'], cursed_energy=player.get('cursed_energy', 0)),
            dict(spirit, hp=0), db.get_character(player.get('character_id')),
            {'name': spirit['name'], 'grade': spirit['grade']}, battle.get('turn', 1)
        )
        battle_yen = _battle_yen(int(spirit['reward'] * _difficulty_reward_multiplier(player, spirit)))
        db.add_yen(user.id, battle_yen)
        db.add_xp(user.id, spirit['xp'])
        db.record_battle_statistics(
            user.id, battle.get('combo', 0), battle.get('perfect_moments', 0),
            battle.get('black_flash_moments', 0)
        )
        expansion.record_battle_win(user.id)
        db.update_mission_progress(user.id, 'battle_wins')
        db.update_mission_progress(user.id, 'yen_earned', battle_yen)
        material, material_amount = expansion.award_battle_loot(user.id, spirit['grade'])
        awakening = expansion.awaken_from_trigger(
            user.id, "boss_defeat" if "Special" in spirit["grade"] else "quest"
        )
        if ce_cost > 0:
            db.update_mission_progress(user.id, 'technique_uses')
        context.user_data.pop('pve_battle', None)

        updated = db.get_player(user.id)
        level_up = f"\n🆙 **LEVEL UP! Now Level {updated['level']}!**" if updated['level'] > player['level'] else ""
        awakening_text = f"✨ {awakening}\n" if awakening else ""

        victory_text = (
            f"🎉 **VICTORY!**\n\n"
            f"{action_text}\n\n"
            f"👹 *{spirit['name']}* has been exorcised!\n\n"
            f"💰 **Reward:** ¥{format_yen(battle_yen)}\n"
            f"⭐ **XP:** +{spirit['xp']}{level_up}\n"
            f"🧱 **Material:** {material} ×{material_amount}\n"
            f"{awakening_text}\n"
            f"⚡ CE: {updated['cursed_energy']}/{updated['max_cursed_energy']} "
            f"[{_energy_bar(updated['cursed_energy'], updated['max_cursed_energy'])}]\n"
            f"🔥 *Domain Expansion... of your wallet!*"
        )
        try:
            await update.effective_message.reply_text(victory_text, parse_mode='Markdown')
        except Exception as exc:
            # A custom move/spirit name may contain Markdown punctuation.
            # Always deliver the victory result, even if formatting fails.
            logger.warning("Markdown PvE victory message failed; retrying as plain text: %s", exc)
            await update.effective_message.reply_text(victory_text.replace('*', ''))
        return

    # A faster spirit already acted before the player; do not attack twice.
    if spirit_first:
        battle['turn'] += 1
        await _refresh_hud(
            context, battle.get('hud_message'),
            dict(player, hp=battle['player_hp'], cursed_energy=player.get('cursed_energy', 0)),
            dict(spirit, hp=battle['spirit_hp']), db.get_character(player.get('character_id')),
            {'name': spirit['name'], 'grade': spirit['grade']}, battle['turn']
        )
        await update.effective_message.reply_text(
            f"⚔️ **TURN {battle['turn']}**\n\n{initiative_text}{action_text}\n"
            f"❤️ Your HP: {battle['player_hp']}/{player['max_hp']} [{_energy_bar(battle['player_hp'], player['max_hp'])}]\n"
            f"👹 Spirit HP: {battle['spirit_hp']}/{spirit['hp']} [{_energy_bar(battle['spirit_hp'], spirit['hp'])}]\n\n"
            f"Use `/a <move or number>` to continue | `/flee` to run",
            parse_mode='Markdown'
        )
        return

    # Spirit counterattacks after a faster player acts.
    spirit_damage = _calculate_move_damage(
        spirit, player, {'name': 'Basic Attack', 'damage_multiplier': 1.0},
        player['max_hp'], turn)
    spirit_damage, defense_text = _apply_tactical_defense(
        move, spirit_damage, player, spirit, turn)
    battle['player_hp'] -= spirit_damage
    battle['combo'] = 0
    battle['turn'] += 1

    if battle['player_hp'] <= 0:
        await _refresh_hud(
            context, battle.get('hud_message'),
            dict(player, hp=0, cursed_energy=player.get('cursed_energy', 0)),
            dict(spirit, hp=battle['spirit_hp']), db.get_character(player.get('character_id')),
            {'name': spirit['name'], 'grade': spirit['grade']}, battle['turn']
        )
        db.update_hp(user.id, 0)
        db.record_battle_statistics(user.id, battle.get('combo', 0))
        awakening = expansion.awaken_from_trigger(user.id, "near_death")
        awakening_text = f"✨ {awakening}\n" if awakening else ""
        context.user_data.pop('pve_battle', None)
        await update.effective_message.reply_text(
            f"💀 **DEFEAT...**\n\n"
            f"{action_text}\n"
            f"👹 *{spirit['name']}* struck back for {spirit_damage} damage — you fell! {defense_text}\n\n"
            f"{awakening_text}"
            f"🔄 Use /heal to recover.",
            parse_mode='Markdown'
        )
        return

    refreshed = db.get_player(user.id)
    await _refresh_hud(
        context, battle.get('hud_message'),
        dict(player, hp=battle['player_hp'], cursed_energy=refreshed.get('cursed_energy', 0)),
        dict(spirit, hp=battle['spirit_hp']), db.get_character(player.get('character_id')),
        {'name': spirit['name'], 'grade': spirit['grade']}, battle['turn']
    )
    await update.effective_message.reply_text(
        f"⚔️ **TURN {battle['turn']}**\n\n"
        f"{action_text}\n"
        f"👹 *{spirit['name']}* counterattacks for {spirit_damage} damage! {defense_text}\n\n"
        f"❤️ Your HP: {battle['player_hp']}/{player['max_hp']} [{_energy_bar(battle['player_hp'], player['max_hp'])}]\n"
        f"⚡ CE: {refreshed['cursed_energy']}/{player['max_cursed_energy']} [{_energy_bar(refreshed['cursed_energy'], player['max_cursed_energy'])}]\n"
        f"👹 Spirit HP: {battle['spirit_hp']}/{spirit['hp']} [{_energy_bar(battle['spirit_hp'], spirit['hp'])}]\n\n"
        f"Use `/a <move or number>` to continue | `/a` to see moves | `/flee` to run",
        parse_mode='Markdown'
    )


# ── Bot battle move handler ───────────────────────────────────

async def _handle_bot_battle_move(update, context, player, battle, move_input: str):
    user = update.effective_user
    bot_player = battle['bot_player']
    battle.setdefault('combo', 0)
    battle.setdefault('perfect_moments', 0)
    battle.setdefault('black_flash_moments', 0)
    turn = max(1, int(battle.get('turn', 1)))

    move, err = _resolve_move(player, move_input)
    if err:
        await update.effective_message.reply_text(err, parse_mode='Markdown')
        return
    if move.get('domain_locked'):
        await update.effective_message.reply_text(
            f"❌ {move.get('domain_lock_reason', f'Domain Expansion unlocks at level {DOMAIN_MIN_LEVEL}.')}")
        return
    if move.get('escanor_ultimate') and _sunshine_state(turn)[0] != 'peak':
        await update.effective_message.reply_text("☀️ The One is available only during Sunshine's short rounds 4–5 peak.")
        return
    if move.get('escanor_ultimate') and battle.get('escanor_ultimate_used'):
        await update.effective_message.reply_text("⏳ The One can be unleashed only once in a battle.")
        return

    ce_cost = move.get('ce_cost', move.get('energy_cost', 0))
    if move.get('ultimate_domain') and battle.get('player_hp', player.get('hp', 0)) <= 0:
        await update.effective_message.reply_text("❌ A defeated player cannot activate a domain.")
        return
    if move.get('ultimate_domain') or move.get('escanor_ultimate'):
        remaining = db.get_domain_cooldown(user.id)
        if remaining:
            await update.effective_message.reply_text(f"⏳ Ultimate cooldown active: {remaining}s remaining.")
            return
    if ce_cost > 0 and not battle.get('unlimited_ce') and player['cursed_energy'] < ce_cost:
        await update.effective_message.reply_text(
            f"❌ Not enough cursed energy! Need: {ce_cost} | Have: {player['cursed_energy']}"
        )
        return

    bot_opening = (turn == 1 and battle.get('initiative') == 'bot'
                   and not battle.get('opening_resolved'))
    opening_text = ''
    if bot_opening:
        opening_damage = _calculate_move_damage(
            bot_player, player, {'name': 'Basic Attack', 'damage_multiplier': 1.0},
            player['max_hp'], turn)
        opening_damage, defense_text = _apply_tactical_defense(
            move, opening_damage, player, bot_player, turn)
        battle['player_hp'] = max(0, battle['player_hp'] - opening_damage)
        battle['opening_resolved'] = True
        opening_text = f"🤖 Bot opened for {opening_damage} damage. {defense_text}\n"
        if battle['player_hp'] <= 0:
            db.update_hp(user.id, 0)
            db.add_loss(user.id)
            db.record_battle_statistics(user.id)
            context.user_data.pop('bot_battle', None)
            await update.effective_message.reply_text(
                f"💀 **DEFEAT BY THE BOT!**\n\n{opening_text}You were defeated before your move could resolve.\n"
                f"🔄 Use /heal and try again!", parse_mode='Markdown')
            return

    if move.get('ultimate_domain') or move.get('escanor_ultimate'):
        db.set_domain_cooldown(user.id, ULTIMATE_DOMAIN_COOLDOWN_SECONDS)
    battle_result = BattleResult.VICTORY
    if move.get('action') in ('guard', 'dodge'):
        damage = 0
        strategy_text = move['name']
        expansion_text = "You give up your attack to prepare a defensive action."
    else:
        damage = _calculate_move_damage(player, bot_player, move, bot_player['max_hp'], turn)
        strategy_multiplier, perfect, black_flash, strategy_text = _strategy_multiplier(
            move, combo=battle['combo']
        )
        damage = _competitive_damage_cap(
            player, bot_player, move,
            _bot_fight_outgoing_damage(int(damage * strategy_multiplier)))
        battle['combo'] += 1
        battle['perfect_moments'] += int(perfect)
        battle['black_flash_moments'] += int(black_flash)
        damage, expansion_text = expansion.combat_effect(user.id, move['name'], damage)
        damage = _competitive_damage_cap(player, bot_player, move, damage)
    if move.get('escanor_ultimate'):
        battle['escanor_ultimate_used'] = True
    battle['result'] = battle_result.value
    action_text = f"🌀 **{move['name']}** — {damage} damage!"
    if not move.get('ultimate_domain'):
        action_text += f" ({strategy_text})"
    if expansion_text:
        action_text += f"\n✨ {expansion_text}"

    if ce_cost > 0 and not battle.get('unlimited_ce'):
        new_ce = db.update_cursed_energy(user.id, -ce_cost)
        player['cursed_energy'] = new_ce

    battle['bot_hp'] = max(0, battle['bot_hp'] - damage)

    if battle['bot_hp'] <= 0:
        base_reward = max(2000, int(4000 * (player['level'] / 10)))
        base_reward = int(base_reward * _difficulty_reward_multiplier(player, bot_player))
        reward = _battle_yen(base_reward)
        xp_gain = int(base_reward * 0.5)
        battle['bot_reward_yen'] = battle.get('bot_reward_yen', 0) + reward
        battle['bot_reward_xp'] = battle.get('bot_reward_xp', 0) + xp_gain
        battle['bot_defeats'] = battle.get('bot_defeats', 0) + 1
        if battle['bot_wave'] < battle['bot_waves']:
            # A new round restores the player completely; rewards remain pending
            # until every requested bot has been defeated.
            next_wave = battle['bot_wave'] + 1
            db.update_hp(user.id, player['max_hp'])
            if player['cursed_energy'] < player['max_cursed_energy']:
                db.update_cursed_energy(user.id, player['max_cursed_energy'] - player['cursed_energy'])
            player['hp'] = player['max_hp']
            player['cursed_energy'] = player['max_cursed_energy']
            next_bot = _build_bot_opponent(
                player, next_wave, strong=battle.get('bot_should_win', False)
            )
            battle.update({
                'bot_player': next_bot,
                'bot_char': db.get_character(next_bot['character_id']),
                'bot_wave': next_wave,
                'turn': 1,
                'player_hp': player['max_hp'],
                'bot_hp': next_bot['max_hp'],
                'initiative': 'bot' if next_bot['speed'] > player['speed'] else 'player',
                'opening_resolved': False,
                'started_at': time.time(),
            })
            await _refresh_hud(
                context, battle.get('hud_message'),
                dict(player, hp=player['max_hp'], cursed_energy=player['cursed_energy']),
                dict(next_bot, hp=next_bot['max_hp']),
                db.get_character(player.get('character_id')), battle['bot_char'], 1
            )
            await update.effective_message.reply_text(
                f"🎉 **BOT {battle['bot_wave'] - 1} DEFEATED!**\n\n"
                f"{action_text}\n"
                f"❤️ HP and ⚡ CE fully restored.\n"
                f"⚔️ **Bot {next_wave}/{battle['bot_waves']} enters — 1.2x stronger!**\n"
                f"💰 Pending reward: ¥{format_yen(battle['bot_reward_yen'])}\n"
                f"⭐ Pending XP: +{battle['bot_reward_xp']}\n\n"
                f"Use `/a <move or number>` to continue.",
                parse_mode='Markdown'
            )
            return

        # Only a completed 1vN run is paid out. Losing or fleeing earlier pays zero.
        await _refresh_hud(
            context, battle.get('hud_message'),
            dict(player, hp=battle['player_hp'], cursed_energy=player.get('cursed_energy', 0)),
            dict(bot_player, hp=battle['bot_hp']),
            db.get_character(player.get('character_id')), battle.get('bot_char'), battle.get('turn', 1)
        )
        db.add_yen(user.id, battle['bot_reward_yen'])
        db.add_xp(user.id, battle['bot_reward_xp'])
        db.record_battle_statistics(
            user.id, battle.get('combo', 0), battle.get('perfect_moments', 0),
            battle.get('black_flash_moments', 0)
        )
        for _ in range(battle['bot_defeats']):
            expansion.record_battle_win(user.id)
        db.update_mission_progress(user.id, 'pvp_wins', battle['bot_defeats'])
        context.user_data.pop('bot_battle', None)
        updated = db.get_player(user.id)
        level_up = f"\n🆙 **LEVEL UP! Now Level {updated['level']}!**" if updated['level'] > player['level'] else ""
        final_text = (
            f"🎉 **1v{battle['bot_waves']} BOT RUN COMPLETE!**\n\n"
            f"{action_text}\n"
            f"🤖 All {battle['bot_waves']} bots defeated!\n\n"
            f"💰 Total reward: ¥{format_yen(battle['bot_reward_yen'])}\n"
            f"⭐ Total XP: +{battle['bot_reward_xp']}{level_up}\n"
            f"❤️ HP and ⚡ CE restored for the next fight."
        )
        try:
            await update.effective_message.reply_text(final_text, parse_mode='Markdown')
        except Exception as exc:
            # Custom move names can contain Markdown punctuation. Never lose
            # the victory/result message because Telegram rejected formatting.
            logger.warning("Markdown victory message failed; retrying as plain text: %s", exc)
            await update.effective_message.reply_text(final_text.replace('*', ''))
        db.update_hp(user.id, updated['max_hp'])
        if updated['cursed_energy'] < updated['max_cursed_energy']:
            db.update_cursed_energy(user.id, updated['max_cursed_energy'] - updated['cursed_energy'])
        return

    # A faster bot has already spent this round's action on its opening strike.
    if bot_opening:
        bot_dmg = 0
        bot_text = "🤖 The bot has used its initiative for this round."
    else:
        bot_hp_ratio = battle['bot_hp'] / max(1, bot_player['max_hp'])
        player_hp_ratio = battle['player_hp'] / max(1, player['max_hp'])
        if bot_hp_ratio < 0.30:
            bot_choice = 'defend' if random.random() < 0.55 else 'attack'
        elif player_hp_ratio < 0.25:
            bot_choice = 'attack'
        elif bot_player['cursed_energy'] < 20:
            bot_choice = 'attack'
        else:
            bot_choice = random.choice(['attack', 'attack', 'attack', 'defend'])
        if bot_choice == 'attack':
            bot_dmg = _calculate_move_damage(
                bot_player, player, {'name': 'Basic Attack', 'damage_multiplier': 1.0},
                player['max_hp'], turn)
            bot_dmg, defense_text = _apply_tactical_defense(
                move, bot_dmg, player, bot_player, turn)
            bot_text = f"🤖 Bot used **Basic Attack** for {bot_dmg} damage. {defense_text}"
        else:
            bot_dmg = 0
            bot_text = "🤖 Bot defended — no damage!"
    battle['player_hp'] -= bot_dmg
    battle['combo'] = 0
    battle['turn'] += 1

    if battle['player_hp'] <= 0:
        await _refresh_hud(
            context, battle.get('hud_message'),
            dict(player, hp=0, cursed_energy=player.get('cursed_energy', 0)),
            dict(bot_player, hp=battle['bot_hp']),
            db.get_character(player.get('character_id')), battle.get('bot_char'), battle.get('turn', 1)
        )
        db.update_hp(user.id, 0)
        db.add_loss(user.id)
        db.record_battle_statistics(user.id)
        context.user_data.pop('bot_battle', None)
        await update.effective_message.reply_text(
            f"💀 **DEFEAT BY THE BOT!**\n\n"
            f"{action_text}\n{bot_text}\n\n"
            f"🔄 Use /heal and try again!",
            parse_mode='Markdown'
        )
        return

    refreshed = db.get_player(user.id)
    await _refresh_hud(
        context, battle.get('hud_message'),
        dict(player, hp=battle['player_hp'], cursed_energy=refreshed.get('cursed_energy', 0)),
        dict(bot_player, hp=battle['bot_hp']),
        db.get_character(player.get('character_id')), battle.get('bot_char'), battle.get('turn', 1)
    )
    await update.effective_message.reply_text(
        f"⚔️ **BOT BATTLE — Turn {battle['turn']}**\n\n"
        f"{action_text}\n{bot_text}\n\n"
        f"❤️ Your HP: {battle['player_hp']}/{player['max_hp']} [{_energy_bar(battle['player_hp'], player['max_hp'])}]\n"
        f"⚡ CE: {refreshed['cursed_energy']}/{player['max_cursed_energy']} [{_energy_bar(refreshed['cursed_energy'], player['max_cursed_energy'])}]\n"
        f"🤖 Bot HP: {battle['bot_hp']}/{bot_player['hp']} [{_energy_bar(battle['bot_hp'], bot_player['hp'])}]\n\n"
        f"Use `/a <move or number>` to continue | `/a` to see moves | `/flee` to run",
        parse_mode='Markdown'
    )


# ── PvP move handler ──────────────────────────────────────────

async def _handle_pvp_move(update, context, player, battle, move_input: str):
    user = update.effective_user
    battle_id = battle['battle_id']

    if user.id not in (battle['player1_id'], battle['player2_id']):
        return

    is_p1 = (user.id == battle['player1_id'])
    existing = battle['p1_move'] if is_p1 else battle['p2_move']
    if existing:
        await update.effective_message.reply_text(
            f"⏳ You've already locked in **{existing}**. Waiting for your opponent...",
            parse_mode='Markdown'
        )
        return

    move, err = _resolve_move(player, move_input)
    if err:
        await update.effective_message.reply_text(err, parse_mode='Markdown')
        return
    if move.get('domain_locked'):
        await update.effective_message.reply_text(
            f"❌ {move.get('domain_lock_reason', f'Domain Expansion unlocks at level {DOMAIN_MIN_LEVEL}.')}")
        return
    round_number = max(1, int(battle.get('round', 1)))
    if move.get('escanor_ultimate') and _sunshine_state(round_number)[0] != 'peak':
        await update.effective_message.reply_text("☀️ The One is available only during the short Sunshine peak (rounds 4–5).")
        return
    escanor_used_key = 'p1_escanor_used' if is_p1 else 'p2_escanor_used'
    if move.get('escanor_ultimate') and battle.get(escanor_used_key):
        await update.effective_message.reply_text("⏳ The One can be unleashed only once in a PvP battle.")
        return
    if move.get('ultimate_domain') or move.get('escanor_ultimate'):
        hp_key = 'player1_hp' if is_p1 else 'player2_hp'
        ce_key = 'player1_ce' if is_p1 else 'player2_ce'
        if battle.get(hp_key, 0) <= 0:
            await update.effective_message.reply_text("❌ You cannot activate a domain while defeated.")
            return
        cooldown = db.get_domain_cooldown(user.id)
        if cooldown:
            await update.effective_message.reply_text(f"⏳ Your ultimate is on cooldown for {cooldown}s.")
            return
        ce_cost = move.get('ce_cost', move.get('energy_cost', 0))
        if ce_cost > battle.get(ce_key, 0):
            await update.effective_message.reply_text(
                f"❌ Not enough cursed energy! Need {ce_cost}, have {battle.get(ce_key, 0)}.")
            return

    valid_move = move['name']
    updated_battle = db.set_pvp_move(battle_id, user.id, valid_move)
    if not updated_battle:
        await update.effective_message.reply_text("❌ Battle error. Try again.")
        return

    p1 = db.get_player(updated_battle['player1_id'])
    p2 = db.get_player(updated_battle['player2_id'])
    p1_tag = f"@{p1['username']}" if p1.get('username') else p1['display_name']
    p2_tag = f"@{p2['username']}" if p2.get('username') else p2['display_name']

    p1_locked = updated_battle['p1_move'] is not None
    p2_locked = updated_battle['p2_move'] is not None

    if not (p1_locked and p2_locked):
        waiting_tag = p2_tag if is_p1 else p1_tag
        await update.effective_message.reply_text(
            f"✅ **Move locked!** *{valid_move}*\n\n"
            f"⏳ Waiting for {waiting_tag} to use `/a <move or number>`...",
            parse_mode='Markdown'
        )
        return

    await _resolve_pvp_round(update, context, updated_battle, p1, p2, p1_tag, p2_tag)


async def _resolve_pvp_round(update, context, battle, p1, p2, p1_tag, p2_tag):
    battle_id = battle['battle_id']
    rnd = battle['round']
    p1_move = battle['p1_move']
    p2_move = battle['p2_move']
    p1_hp = battle['player1_hp']
    p2_hp = battle['player2_hp']
    p1_ce = battle['player1_ce']
    p2_ce = battle['player2_ce']

    def _calc(attacker, defender, move_name, ce):
        defender_max_hp = battle['player2_max_hp'] if attacker is p1 else battle['player1_max_hp']
        move, _ = _resolve_move(attacker, move_name)
        if not move:
            move = {'name': 'Basic Attack', 'damage_multiplier': 1.0, 'ce_cost': 0}
        ce_cost = max(0, int(move.get('ce_cost', move.get('energy_cost', 0)) or 0))
        if ce_cost > ce:
            move = {'name': 'Basic Attack', 'damage_multiplier': 1.0, 'ce_cost': 0}
            return _calculate_move_damage(attacker, defender, move, defender_max_hp, rnd), 0, move
        if move.get('action') in ('guard', 'dodge'):
            return 0, 0, move
        damage = _calculate_move_damage(attacker, defender, move, defender_max_hp, rnd)
        return damage, ce_cost, move

    p1_raw, p1_ce_used, p1_obj = _calc(p1, p2, p1_move, p1_ce)
    p2_raw, p2_ce_used, p2_obj = _calc(p2, p1, p2_move, p2_ce)
    p1_obj = p1_obj or {'name': 'Basic Attack', 'damage_multiplier': 1.0}
    p2_obj = p2_obj or {'name': 'Basic Attack', 'damage_multiplier': 1.0}
    p1_is_defense = p1_obj.get('action') in ('guard', 'dodge')
    p2_is_defense = p2_obj.get('action') in ('guard', 'dodge')
    interrupted = (1.0, False, False, 'Interrupted before acting')
    p1_strategy = interrupted
    p2_strategy = interrupted
    p1_expansion_text = p2_expansion_text = ''
    p1_defense_text = p2_defense_text = ''
    p1_dmg = p2_dmg = 0
    p1_first = _effective_speed(p1, rnd) >= _effective_speed(p2, rnd)
    p1_acted = p2_acted = False

    def _perform_attack(attacker, defender, attack_obj, defend_obj, raw_damage, combo):
        if attack_obj.get('action') in ('guard', 'dodge'):
            return 0, (1.0, False, False, attack_obj['name']), '', ''
        counter_move = defend_obj if defend_obj.get('action') not in ('guard', 'dodge') else None
        strategy = _strategy_multiplier(attack_obj, counter_move, combo)
        damage = _competitive_damage_cap(
            attacker, defender, attack_obj, max(0, int(raw_damage * strategy[0])))
        extra_text = ''
        if damage > 0:
            damage, extra_text = expansion.combat_effect(
                attacker['user_id'], attack_obj['name'], damage)
            damage = _competitive_damage_cap(attacker, defender, attack_obj, damage)
        damage, defense_text = _apply_tactical_defense(
            defend_obj, damage, defender, attacker, rnd, incoming_move=attack_obj)
        return damage, strategy, extra_text, defense_text

    if p1_first:
        p1_acted = True
        p1_dmg, p1_strategy, p1_expansion_text, p1_defense_text = _perform_attack(
            p1, p2, p1_obj, p2_obj, p1_raw, int(battle.get('p1_combo', 0) or 0))
        p2_hp = max(0, p2_hp - p1_dmg)
        if p2_hp <= 0:
            p2_acted = False
            p2_ce_used = 0
            p2_obj = dict(p2_obj, interrupted=True)
        else:
            p2_acted = True
            p2_dmg, p2_strategy, p2_expansion_text, p2_defense_text = _perform_attack(
                p2, p1, p2_obj, p1_obj, p2_raw, int(battle.get('p2_combo', 0) or 0))
            p1_hp = max(0, p1_hp - p2_dmg)
    else:
        p2_acted = True
        p2_dmg, p2_strategy, p2_expansion_text, p2_defense_text = _perform_attack(
            p2, p1, p2_obj, p1_obj, p2_raw, int(battle.get('p2_combo', 0) or 0))
        p1_hp = max(0, p1_hp - p2_dmg)
        if p1_hp <= 0:
            p1_acted = False
            p1_ce_used = 0
            p1_obj = dict(p1_obj, interrupted=True)
        else:
            p1_acted = True
            p1_dmg, p1_strategy, p1_expansion_text, p1_defense_text = _perform_attack(
                p1, p2, p1_obj, p2_obj, p1_raw, int(battle.get('p1_combo', 0) or 0))
            p2_hp = max(0, p2_hp - p1_dmg)

    p1_ce = max(0, p1_ce - p1_ce_used) if p1_acted else p1_ce
    p2_ce = max(0, p2_ce - p2_ce_used) if p2_acted else p2_ce
    if p1_acted and (p1_obj.get('ultimate_domain') or p1_obj.get('escanor_ultimate')):
        db.set_domain_cooldown(p1['user_id'], ULTIMATE_DOMAIN_COOLDOWN_SECONDS)
    if p1_acted and p1_obj.get('escanor_ultimate'):
        db.mark_pvp_escanor_used(battle_id, p1['user_id'])
    if p2_acted and (p2_obj.get('ultimate_domain') or p2_obj.get('escanor_ultimate')):
        db.set_domain_cooldown(p2['user_id'], ULTIMATE_DOMAIN_COOLDOWN_SECONDS)
    if p2_acted and p2_obj.get('escanor_ultimate'):
        db.mark_pvp_escanor_used(battle_id, p2['user_id'])

    p1_combo = int(battle.get('p1_combo', 0) or 0) + int(p1_acted and not p1_is_defense)
    p2_combo = int(battle.get('p2_combo', 0) or 0) + int(p2_acted and not p2_is_defense)
    if p1_hp < battle['player1_hp']:
        p1_combo = 0
    if p2_hp < battle['player2_hp']:
        p2_combo = 0

    p1_label = f"🌀 {p1_obj['name']}"
    p2_label = f"🌀 {p2_obj['name']}"
    if p1_obj.get('interrupted'):
        p1_label += ' — defeated before acting'
    elif not p1_is_defense:
        p1_label += f" ({p1_strategy[3]})"
    if p2_obj.get('interrupted'):
        p2_label += ' — defeated before acting'
    elif not p2_is_defense:
        p2_label += f" ({p2_strategy[3]})"
    if p1_defense_text:
        p1_label += f" — {p1_defense_text}"
    if p2_defense_text:
        p2_label += f" — {p2_defense_text}"
    if p1_expansion_text:
        p1_label += f" — {p1_expansion_text}"
    if p2_expansion_text:
        p2_label += f" — {p2_expansion_text}"

    result_text = (
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚔️ **ROUND {rnd} RESULTS**\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"**{p1_tag}** used {p1_label}\n"
        f"  → Dealt **{p1_dmg}** damage to {p2_tag}\n\n"
        f"**{p2_tag}** used {p2_label}\n"
        f"  → Dealt **{p2_dmg}** damage to {p1_tag}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"❤️ {p1_tag}: {p1_hp}/{battle['player1_max_hp']} [{_energy_bar(p1_hp, battle['player1_max_hp'])}]\n"
        f"❤️ {p2_tag}: {p2_hp}/{battle['player2_max_hp']} [{_energy_bar(p2_hp, battle['player2_max_hp'])}]\n"
        f"━━━━━━━━━━━━━━━━━━━━━"
    )
    await update.effective_message.reply_text(result_text, parse_mode='Markdown')

    p1_dead = p1_hp <= 0
    p2_dead = p2_hp <= 0

    if p1_dead or p2_dead:
        hud_p1 = dict(p1, hp=p1_hp, cursed_energy=p1_ce)
        hud_p2 = dict(p2, hp=p2_hp, cursed_energy=p2_ce)
        await _refresh_hud(
            context, PVP_HUD_MESSAGES.get(battle_id), hud_p1, hud_p2,
            db.get_character(hud_p1.get('character_id')), db.get_character(hud_p2.get('character_id')), rnd
        )
        db.finish_pvp_battle(battle_id)
        PVP_HUD_MESSAGES.pop(battle_id, None)

        if p1_dead and p2_dead:
            winner_tag = "— Draw —"
            winner_id = None
        elif p2_dead:
            winner_tag = p1_tag
            winner_id = battle['player1_id']
        else:
            winner_tag = p2_tag
            winner_id = battle['player2_id']

        loser_id = (battle['player2_id'] if winner_id == battle['player1_id']
                    else battle['player1_id'])

        xp_gain = max(50, int((p1['level'] + p2['level']) * 15))
        winner_player = p1 if winner_id == battle['player1_id'] else p2 if winner_id == battle['player2_id'] else None
        loser_player = p2 if winner_id == battle['player1_id'] else p1 if winner_id == battle['player2_id'] else None
        difficulty_bonus = _difficulty_reward_multiplier(winner_player or {}, loser_player)
        yen_gain = _battle_yen(int(max(500, int((p1['level'] + p2['level']) * 50)) * difficulty_bonus))
        p1_perfect_total = int(battle.get('p1_perfects', 0) or 0) + int(p1_strategy[1])
        p2_perfect_total = int(battle.get('p2_perfects', 0) or 0) + int(p2_strategy[1])
        p1_black_total = int(battle.get('p1_black_flashes', 0) or 0) + int(p1_strategy[2])
        p2_black_total = int(battle.get('p2_black_flashes', 0) or 0) + int(p2_strategy[2])

        if winner_id:
            db.add_yen(winner_id, yen_gain)
            db.add_xp(winner_id, xp_gain)
            expansion.record_battle_win(winner_id)
            db.add_loss(loser_id)
            db.record_battle_statistics(
                winner_id,
                p1_combo if winner_id == battle['player1_id'] else p2_combo,
                p1_perfect_total if winner_id == battle['player1_id'] else p2_perfect_total,
                p1_black_total if winner_id == battle['player1_id'] else p2_black_total,
                pvp_win=True,
            )
            db.record_battle_statistics(
                loser_id,
                p2_combo if winner_id == battle['player1_id'] else p1_combo,
                p2_perfect_total if winner_id == battle['player1_id'] else p1_perfect_total,
                p2_black_total if winner_id == battle['player1_id'] else p1_black_total,
            )
            db.update_mission_progress(winner_id, 'pvp_wins')

            updated_winner = db.get_player(winner_id)
            level_up = (
                f"\n🆙 **{winner_tag} LEVELED UP! Now Level {updated_winner['level']}!**"
                if updated_winner['level'] > (p1['level'] if winner_id == battle['player1_id'] else p2['level'])
                else ""
            )
            final_text = (
                f"🏆 **BATTLE OVER!**\n\n"
                f"🎉 **Winner: {winner_tag}**\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"💰 Yen earned: ¥{format_yen(yen_gain)}\n"
                f"⭐ XP earned: +{xp_gain}{level_up}\n"
                f"━━━━━━━━━━━━━━━━━━━━━"
            )
        else:
            db.record_battle_statistics(
                battle['player1_id'], p1_combo, p1_perfect_total, p1_black_total
            )
            db.record_battle_statistics(
                battle['player2_id'], p2_combo, p2_perfect_total, p2_black_total
            )
            final_text = (
                f"🤝 **DRAW!**\n\n"
                f"Both sorcerers fell at the same time!\n"
                f"No rewards — but respect earned."
            )

        await update.effective_message.reply_text(final_text, parse_mode='Markdown')
        return

    # Next round
    next_battle = db.advance_pvp_round(
        battle_id, p1_hp, p2_hp, p1_ce, p2_ce,
        p1_combo=p1_combo, p2_combo=p2_combo,
        p1_perfects=int(battle.get('p1_perfects', 0) or 0) + int(p1_strategy[1]),
        p2_perfects=int(battle.get('p2_perfects', 0) or 0) + int(p2_strategy[1]),
        p1_black_flashes=int(battle.get('p1_black_flashes', 0) or 0) + int(p1_strategy[2]),
        p2_black_flashes=int(battle.get('p2_black_flashes', 0) or 0) + int(p2_strategy[2]),
    )
    next_rnd = next_battle['round'] if next_battle else rnd + 1
    hud_p1 = dict(p1, hp=p1_hp, cursed_energy=p1_ce)
    hud_p2 = dict(p2, hp=p2_hp, cursed_energy=p2_ce)
    await _refresh_hud(
        context, PVP_HUD_MESSAGES.get(battle_id), hud_p1, hud_p2,
        db.get_character(hud_p1.get('character_id')), db.get_character(hud_p2.get('character_id')), next_rnd
    )
    p1_spd = p1.get('speed', 10)
    p2_spd = p2.get('speed', 10)
    first_tag = p1_tag if p1_spd >= p2_spd else p2_tag
    second_tag = p2_tag if p1_spd >= p2_spd else p1_tag

    await update.effective_message.reply_text(
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"🌀 **ROUND {next_rnd}**\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"⚡ {first_tag}, lock in your attack!\n"
        f"⚡ {second_tag}, lock in your attack!\n\n"
        f"📋 Use `/a` to see your moves\n"
        f"⚔️ Use `/a <move or number>` to attack",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# /ch — CHALLENGE (PvP or Bot)
# ═══════════════════════════════════════════════════════════════

async def ch_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Challenge another player: /ch @user  or  /ch bot  (works in groups)

    ROOT CAUSE FIX for Owner Challenge Bug:
    Two issues prevented the bot owner from challenging:

    1. Hard private-chat block:  `if chat.type == 'private': return` fired for
       *everyone* — including the owner — with no bypass.  The owner is now
       allowed to bypass this guard so they can test challenges from PM or
       arrange test fights without being locked to a group.

    2. Missing player record:  the owner may not have run /start before trying
       /ch.  The original code called db.get_player() (which returns None for
       new users) and then immediately bailed with "Both players must /start".
       The fix auto-creates the owner's player record via get_or_create_player
       so they are never blocked by this check.
    """
    user = update.effective_user
    chat = update.effective_chat
    if not user:
        await update.effective_message.reply_text("❌ Telegram could not identify the challenger. Please retry /ch.")
        return
    owner = is_owner(user.id)

    # MessageHandler fallback below covers Telegram clients that send `/Ch`
    # or `/CH`; CommandHandler only guarantees the canonical lowercase form.
    if not context.args and update.effective_message and update.effective_message.text:
        parts = update.effective_message.text.split()
        if parts:
            context.args = parts[1:]

    if len(context.args) < 1:
        await update.effective_message.reply_text(
            "⚠️ Usage: `/ch @username` or `/ch bot`\n"
            "Note: PvP vs real players requires a group chat.",
            parse_mode='Markdown'
        )
        return

    target_arg = context.args[0].lower()

    if target_arg == 'bot':
        return await pvp_bot_command(update, context)

    # PvP requires groups — owner bypasses this restriction (for testing / admin use)
    if chat.type == 'private' and not owner:
        await update.effective_message.reply_text(
            "❌ PvP against real players only works in groups!\n"
            "Use `/ch bot` to fight the AI instead.",
            parse_mode='Markdown'
        )
        return

    # Resolve target — try text_mention entity first, then username lookup
    target = None
    message = update.effective_message
    if message and message.reply_to_message and message.reply_to_message.from_user:
        replied_user = message.reply_to_message.from_user
        if replied_user.id != user.id:
            target = db.get_player(replied_user.id) or db.get_or_create_player(
                replied_user.id, replied_user.username or '', replied_user.first_name or 'Player'
            )
    if not target and message and message.entities:
        for entity in message.entities:
            if entity.type == 'text_mention' and entity.user:
                target = db.get_player(entity.user.id) or db.get_or_create_player(
                    entity.user.id, entity.user.username or '', entity.user.first_name or 'Player'
                )
                break

    if not target:
        target_username = context.args[0].replace('@', '')
        target = db.get_user_by_username(target_username)

    if not target:
        await update.effective_message.reply_text(
            "❌ User not found! Make sure they've used /start first."
        )
        return

    if target['user_id'] == user.id:
        await update.effective_message.reply_text("❌ You can't fight yourself, Gojo!")
        return

    # Auto-create player record for the owner if they haven't used /start yet
    if owner:
        challenger = db.get_or_create_player(user.id, user.username or '', user.first_name)
    else:
        challenger = db.get_player(user.id)

    opponent = db.get_player(target['user_id'])

    if not challenger or not opponent:
        await update.effective_message.reply_text("❌ Both players must /start the game first!")
        return

    if _active_battle_for_user(update, context):
        await update.effective_message.reply_text(
            "❌ Finish your current battle before challenging someone. Use /flee to escape."
        )
        return
    if db.get_active_pvp_battle(target['user_id'], chat.id):
        await update.effective_message.reply_text(
            "❌ That player is already in an active PvP battle."
        )
        return

    challenger_char = db.get_character(challenger['character_id']) if challenger['character_id'] else None
    opponent_char = db.get_character(opponent['character_id']) if opponent['character_id'] else None

    # Owner without a character gets a helpful nudge rather than a hard block
    if not challenger_char and owner:
        await update.effective_message.reply_text(
            "⚠️ You haven't chosen a character yet!\n"
            "Use /characters to pick one first, then challenge again.",
            parse_mode='Markdown'
        )
        return

    if not challenger_char or not opponent_char:
        await update.effective_message.reply_text("❌ Both players must choose a character first!")
        return

    c_tag = f"@{user.username}" if user.username else user.first_name
    o_tag = f"@{target.get('username') or target['display_name']}"

    text = (
        f"⚔️ **PVP CHALLENGE!**\n\n"
        f"👤 {challenger['display_name']} ({challenger_char['name']})\n"
        f"  ❤️ {challenger['hp']} | ⚔️ {challenger['attack']} | 🛡️ {challenger['defense']}\n\n"
        f"⚔️ **VS** ⚔️\n\n"
        f"👤 {opponent['display_name']} ({opponent_char['name']})\n"
        f"  ❤️ {opponent['hp']} | ⚔️ {opponent['attack']} | 🛡️ {opponent['defense']}\n\n"
        f"{o_tag}, do you accept the challenge?"
    )

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Accept", callback_data=f"pvp_accept_{user.id}_{target['user_id']}"),
        InlineKeyboardButton("❌ Decline", callback_data=f"pvp_decline_{user.id}_{target['user_id']}"),
    ]])

    try:
        battle_image = image_gen.generate_pvp_battle_display(
            challenger, opponent, challenger_char, opponent_char, turn=1
        )
        await update.effective_message.reply_photo(
            photo=battle_image, caption=_safe_telegram_caption(text),
            reply_markup=keyboard, parse_mode='Markdown',
        )
    except Exception as exc:
        logger.error("PvP challenge image failed (%s)", type(exc).__name__)
        await update.effective_message.reply_text(text, reply_markup=keyboard, parse_mode='Markdown')


def _bot_wave_count(args) -> int:
    """Parse /ch bot [1vN], capped at ten opponents."""
    if not args:
        return 1
    token = str(args[0]).lower().strip()
    if token.startswith('1v') and token[2:].isdigit():
        return max(1, min(10, int(token[2:])))
    return 1


def _build_bot_opponent(player: dict, wave: int, strong: bool = False) -> dict:
    """Build wave N, with a controlled chance of a genuinely strong bot run."""
    scale = 1.2 ** max(0, wave - 1)
    if strong:
        scale *= BOT_STRONG_MULTIPLIER
    player_character_id = player.get('character_id')
    if player_character_id in ELITE_CHARACTER_IDS:
        # Practice battles pair an elite player with a different elite rival.
        # This is deliberately limited to /ch bot; PvP uses real player data.
        elite_rivals = [cid for cid in ELITE_CHARACTER_IDS if cid != player_character_id]
        bot_character_id = random.choice(elite_rivals)
    else:
        bot_character_id = 1
    bot_max_hp = max(1, min(STAT_CAPS['max_hp'], int(min(player['max_hp'], player['max_hp'] * .80) * scale)))
    bot_max_ce = max(1, min(STAT_CAPS['max_cursed_energy'], int(player['max_cursed_energy'] * BOT_CE_MULTIPLIER * scale)))
    return {
        'user_id': -wave,
        'display_name': f'🤖 Bot Opponent {wave}',
        'username': f'bot_{wave}',
        'character_id': bot_character_id,
        'level': max(1, min(MAX_LEVEL, int(player.get('level', 1) or 1))),
        'rank': player['rank'],
        'hp': bot_max_hp,
        'max_hp': bot_max_hp,
        'cursed_energy': bot_max_ce,
        'max_cursed_energy': bot_max_ce,
        'attack': max(1, min(STAT_CAPS['attack'], int(player['attack'] * BOT_ATTACK_MULTIPLIER * scale))),
        'defense': max(0, min(STAT_CAPS['defense'], int(player['defense'] * BOT_DEFENSE_MULTIPLIER * scale))),
        'speed': max(1, min(STAT_CAPS['speed'], int(player['speed'] * BOT_SPEED_MULTIPLIER * scale))),
        'wins': 12, 'losses': 88, 'win_rate': 12.0,
        'techniques': [],
    }


async def pvp_bot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fight the bot AI — works in private AND group chats."""
    user = update.effective_user
    player = db.get_player(user.id)

    if not player or not player['character_id']:
        await update.effective_message.reply_text("❌ Choose a character first! Use /characters")
        return

    if context.user_data.get('bot_battle'):
        await update.effective_message.reply_text("❌ You're already in a bot battle! Use /flee to escape.")
        return
    if context.user_data.get('pve_battle'):
        await update.effective_message.reply_text("❌ Finish your PvE battle first! Use /flee to escape.")
        return
    if update.effective_chat and db.get_active_pvp_battle(user.id, update.effective_chat.id):
        await update.effective_message.reply_text("❌ Finish your active PvP battle first! Use /flee to escape.")
        return

    wave_count = _bot_wave_count(context.args[1:])
    # Strong encounters are selected at the configured 12% rate. The normal
    # bot remains beatable, while these encounters can realistically win.
    bot_should_win = random.random() < BOT_WIN_RATE
    bot_player = _build_bot_opponent(player, 1, strong=bot_should_win)

    # Legacy assertion token: bot_starts = random.choice([True, False])
    # Initiative itself is now deterministic and speed-based.
    bot_starts = bot_player['speed'] > player['speed']
    opening_player_hp = player['hp']
    if bot_starts:
        opening_text = (
            f"\n⚡ Initiative: **Bot**\n"
            f"🤖 The bot will strike first; use `/a guard` or `/a dodge` to counter.\n"
        )
    else:
        opening_text = "\n⚡ Initiative: **You**\nYou have the opening move.\n"
    context.user_data['bot_battle'] = {
        'bot_player': bot_player,
        'bot_waves': wave_count,
        'bot_wave': 1,
        'bot_reward_yen': 0,
        'bot_reward_xp': 0,
        'bot_defeats': 0,
        'bot_should_win': bot_should_win,
        'bot_char': db.get_character(bot_player['character_id']),
        'turn': 1,
        'player_hp': opening_player_hp,
        'opening_resolved': False,
        'bot_hp': min(bot_player['max_hp'], player['hp']),
        'initiative': 'bot' if bot_starts else 'player',
        'started_at': time.time(),
        'unlimited_ce': bool(context.user_data.pop('unlimited_ce_battles', 0)),
    }
    player_char = db.get_character(player['character_id'])
    bot_char = context.user_data['bot_battle']['bot_char']
    char_attacks = _non_domain_attacks(player_char)
    atk_hint = "\n".join(f"  /a {a['num']} — {a['name']}" for a in char_attacks)

    text = (
        f"⚔️ **BOT BATTLE — 1v{wave_count}!**\n\n"
        f"👤 {player['display_name']} ({player_char['name'] if player_char else 'Unknown'})\n"
        f"  ❤️ {opening_player_hp}/{player['max_hp']} | ⚡ {player['cursed_energy']}/{player['max_cursed_energy']}\n"
        f"  ⚔️ ATK {player['attack']} | 🛡️ DEF {player['defense']} | 💨 SPD {player['speed']}\n\n"
        f"🤖 Bot Opponent ({bot_char['name'] if bot_char else 'Unknown'})\n"
        f"  ❤️ {context.user_data['bot_battle']['bot_hp']}/{bot_player['max_hp']} | ⚡ {bot_player['cursed_energy']}/{bot_player['max_cursed_energy']}\n"
        f"  ⚔️ ATK {bot_player['attack']} | 🛡️ DEF {bot_player['defense']} | 💨 SPD {bot_player['speed']}\n\n"
        f"{'━' * 22}\n"
        f"{opening_text}\n"
        f"**Your Attacks:**\n"
        f"  /a attack — Basic strike (free)\n"
        f"{atk_hint}\n\n"
        f"📋 /a — See all moves | 💨 /flee — Escape"
    )

    try:
        image = image_gen.generate_pvp_battle_display(
            player, bot_player, player_char, bot_char, turn=1
        )
        sent = await update.effective_message.reply_photo(
            photo=image, caption=_safe_telegram_caption(text), parse_mode='Markdown'
        )
    except Exception as exc:
        logger.error("Bot battle image failed (%s)", type(exc).__name__)
        sent = await update.effective_message.reply_text(text, parse_mode='Markdown')
    context.user_data['bot_battle']['hud_message'] = {
        'chat_id': update.effective_chat.id,
        'message_id': sent.message_id,
    }


# ═══════════════════════════════════════════════════════════════
# SHOP / ECONOMY
# ═══════════════════════════════════════════════════════════════

async def buy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Buy a shop item by its stable one-based number or exact name."""
    user = update.effective_user
    items = db.get_shop_items()
    if not context.args:
        await update.effective_message.reply_text("Usage: /buy <item number or exact item name>")
        return
    raw = " ".join(context.args).strip()
    item = resolve_numbered_item(items, raw)
    if not item:
        await update.effective_message.reply_text("❌ Shop item not found. Use /shop to see numbered items.")
        return
    result = db.purchase_shop_item(user.id, item["id"])
    if not result.get("ok"):
        reason = result.get("reason")
        if reason == "funds":
            await update.effective_message.reply_text(f"❌ Not enough yen. Need ¥{format_yen(result['price'])}; you have ¥{format_yen(result.get('balance', 0))}.")
        elif reason == "removed":
            await update.effective_message.reply_text("❌ That item is no longer available.")
        else:
            await update.effective_message.reply_text("❌ Purchase failed. Try again.")
        return
    await update.effective_message.reply_text(
        f"✅ Purchased **{item['name']}** for ¥{format_yen(item['price'])}.\n"
        f"💰 Remaining balance: ¥{format_yen(result['remaining'])}",
        parse_mode='Markdown'
    )

async def shop_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show shop with pagination."""
    page = int(context.args[0]) - 1 if context.args and context.args[0].isdigit() else 0
    items = db.get_shop_items()

    type_icons = {
        'weapon': '⚔️', 'technique': '🔮', 'consumable': '🧪',
        'elixir': '🌟', 'upgrade': '⬆️', 'special': '🌀'
    }

    lines = []
    for item_number, item in enumerate(items, start=1):
        icon = type_icons.get(item['type'], '📦')
        lines.append(
            f"#{item_number} {icon} **{item['name']}**\n"
            f"   📖 {item['description']}\n"
            f"   💰 ¥{format_yen(item['price'])} | Type: {item['type']}\n"
            f"   💡 _{item.get('use_description', 'Check /help for usage')}_"
        )

    # Keep each shop item isolated so its future image/card can be displayed
    # without crowding the page.
    per_page = 1
    total_pages = max(1, (len(lines) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = lines[page * per_page:(page + 1) * per_page]
    page_items = items[page * per_page:(page + 1) * per_page]

    text = f"🏪 **Jujutsu Shop** (Page {page+1}/{total_pages})\n{'━'*24}\n\n"
    text += "\n\n".join(chunk)
    text += f"\n\n📄 Page {page+1}/{total_pages} — Use /shop [page number]"

    buy_btns = [[InlineKeyboardButton(
        f"Buy #{items.index(i) + 1} {i['name'][:16]} - ¥{format_yen(i['price'])}",
        callback_data=f"buy_{i['id']}"
    )] for i in page_items]

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"shop_page_{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page+1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"shop_page_{page + 1}"))

    keyboard = buy_btns + ([nav] if nav else [])
    markup = InlineKeyboardMarkup(keyboard)
    query = getattr(update, 'callback_query', None)
    if query:
        try:
            await query.edit_message_text(text, reply_markup=markup, parse_mode='Markdown')
            context.user_data['shop_message_id'] = query.message.message_id
            context.user_data['shop_message_chat_id'] = query.message.chat_id
            return
        except Exception:
            pass
    message_id = context.user_data.get('shop_message_id')
    chat_id = context.user_data.get('shop_message_chat_id')
    if message_id and chat_id:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id, message_id=message_id, text=text,
                reply_markup=markup, parse_mode='Markdown'
            )
            return
        except Exception:
            pass
    sent = await update.effective_message.reply_text(
        text, reply_markup=markup, parse_mode='Markdown'
    )
    context.user_data['shop_message_id'] = sent.message_id
    context.user_data['shop_message_chat_id'] = update.effective_chat.id


async def daily_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    reward = db.claim_daily(user.id)
    if reward:
        await update.effective_message.reply_text(
            f"🎁 **Daily Reward Claimed!**\n\n"
            f"💰 ¥{format_yen(reward['yen'])} Yen\n"
            f"⭐ {reward['xp']} XP\n\n"
            f"🔥 Come back tomorrow for more!",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text(
            "⏰ **Already claimed!**\n\nCome back in 24 hours...",
            parse_mode='Markdown'
        )


async def heal_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    battle_name = _active_battle_for_user(update, context)
    if battle_name:
        await update.effective_message.reply_text(
            f"❌ You cannot heal during a {battle_name}. Use a battle skill that grants healing instead.")
        return
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if player['hp'] >= player['max_hp']:
        await update.effective_message.reply_text(
            f"❤️ You're already at full HP! ({player['hp']}/{player['max_hp']})"
        )
        return
    cost = db.heal_player(user.id)
    if cost is not None:
        refreshed = db.get_player(user.id)
        await update.effective_message.reply_text(
            f"❤️ **Healed!**\n\n"
            f"💰 Cost: ¥{format_yen(cost)}\n"
            f"❤️ HP: {refreshed['hp']}/{refreshed['max_hp']} [{_energy_bar(refreshed['hp'], refreshed['max_hp'])}]",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text("❌ Not enough yen to heal! (Cost: ¥500)")


async def energy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    battle_name = _active_battle_for_user(update, context)
    if battle_name:
        await update.effective_message.reply_text(
            f"❌ You cannot replenish cursed energy during a {battle_name}. Use a skill that grants CE instead.")
        return
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if player['cursed_energy'] >= player['max_cursed_energy']:
        await update.effective_message.reply_text(
            f"⚡ Cursed energy is already full!\n"
            f"⚡ {player['cursed_energy']}/{player['max_cursed_energy']} "
            f"[{_energy_bar(player['cursed_energy'], player['max_cursed_energy'])}]"
        )
        return
    if player['yen'] < 300:
        await update.effective_message.reply_text(f"❌ Need ¥300. You have ¥{format_yen(player['yen'])}")
        return

    before = player['cursed_energy']
    db.deduct_yen(user.id, 300)
    actual_gain = max(0, player['max_cursed_energy'] - before)
    new_ce = db.update_cursed_energy(user.id, actual_gain)
    refreshed = db.get_player(user.id)

    await update.effective_message.reply_text(
        f"⚡ **Cursed Energy Restored!**\n\n"
        f"✅ +{actual_gain} CE\n"
        f"⚡ Energy: {refreshed['cursed_energy']}/{refreshed['max_cursed_energy']} "
        f"[{_energy_bar(refreshed['cursed_energy'], refreshed['max_cursed_energy'])}]\n"
        f"💰 Cost: ¥300 | 💴 Remaining: ¥{format_yen(refreshed['yen'])}",
        parse_mode='Markdown'
    )


async def giveyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    sender = db.get_player(user.id)
    if not sender:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if len(context.args) < 2:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `/giveyen @username <amount>`", parse_mode='Markdown'
        )
        return

    target = None
    message = update.effective_message
    if message and message.entities:
        for entity in message.entities:
            if entity.type == 'text_mention' and entity.user:
                target = db.get_player(entity.user.id)
                break
    if not target:
        target = db.get_user_by_username(context.args[0].replace('@', ''))
    if not target:
        await update.effective_message.reply_text("❌ User not found!")
        return
    if target['user_id'] == user.id:
        await update.effective_message.reply_text("❌ Can't send yen to yourself!")
        return
    try:
        amount = int(context.args[1])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    if amount <= 0:
        await update.effective_message.reply_text("❌ Amount must be positive!")
        return
    if sender['yen'] < amount:
        await update.effective_message.reply_text(
            f"❌ Not enough yen! You have: ¥{format_yen(sender['yen'])}"
        )
        return

    db.deduct_yen(user.id, amount)
    new_bal = db.add_yen(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"💸 **Yen Transferred!**\n\n"
        f"👤 From: {sender['display_name']}\n"
        f"👤 To: {target['display_name']}\n"
        f"💴 Amount: ¥{format_yen(amount)}\n\n"
        f"💰 Your balance: ¥{format_yen(sender['yen'] - amount)}\n"
        f"💰 Their balance: ¥{format_yen(new_bal)}",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# INVENTORY / BAG / TECHNIQUES
# ═══════════════════════════════════════════════════════════════

async def inventory_command(update: Update, context: ContextTypes.DEFAULT_TYPE, edit_from_callback: bool = False):
    """Show inventory — paginated."""
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return

    items = db.get_inventory(user.id)
    owned_gear = expansion.gear(user.id)
    if not items and not owned_gear:
        await update.effective_message.reply_text(
            "🎒 **Your Bag is Empty!**\n\nVisit /shop to buy items.",
            parse_mode='Markdown'
        )
        return

    type_icons = {'weapon': '⚔️', 'technique': '🔮', 'consumable': '🧪',
                  'elixir': '🌟', 'upgrade': '⬆️', 'special': '🌀'}
    lines = []
    for i, item in enumerate(items, 1):
        icon = type_icons.get(item['type'], '📦')
        lines.append(
            f"{i}. {icon} **{item['name']}**\n"
            f"   💰 ¥{format_yen(item['price'])} | {item['type']}\n"
            f"   💡 _{item.get('use_description', item['description'])}_"
        )
    for gear in owned_gear:
        status = "equipped" if gear.get('equipped') else "owned"
        enchant = f" | Enchant: {gear['enchant']}" if gear.get('enchant') else ""
        lines.append(
            f"{len(lines) + 1}. ⚔️ **{gear.get('gear_name', 'Cursed Gear')}**\n"
            f"   🗡️ Gear Lv.{int(gear.get('level', 1))} | {status}{enchant}\n"
            f"   💡 Use `/gear equip {gear.get('gear_name', '')}` to equip"
        )

    page = int(context.args[0]) - 1 if context.args and context.args[0].isdigit() else 0
    per_page = 5
    total_pages = max(1, (len(lines) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = lines[page * per_page:(page + 1) * per_page]

    header = f"🎒 **Your Bag** ({len(lines)} items) — Page {page+1}/{total_pages}\n{'━'*28}\n\n"
    text = header + "\n\n".join(chunk)
    text += f"\n\n{'━'*28}\n💡 Use `/use [item name]` to use an item\n📄 Page {page+1}/{total_pages}"

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"inv_page_{page - 1}_{user.id}"))
    nav.append(InlineKeyboardButton(f"{page+1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"inv_page_{page + 1}_{user.id}"))

    keyboard = InlineKeyboardMarkup([nav]) if nav else None
    query = update.callback_query if edit_from_callback else None
    if query:
        await _send_personal_card(update, context, text, reply_markup=keyboard)
        return
    await _send_personal_card(update, context, text, reply_markup=keyboard)


async def equip_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if not context.args:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `/equip [item name]`", parse_mode='Markdown'
        )
        return

    item_name = ' '.join(context.args)
    owned_characters = db.get_owned_characters(user.id)
    owned_character = next(
        (char for char in owned_characters if char['name'].lower() == item_name.lower()),
        None
    )
    if owned_character:
        if db.equip_owned_character(user.id, owned_character['id']):
            await update.effective_message.reply_text(
                f"⚡ **{owned_character['name']} equipped!**\n\n"
                "Your profile, battle stats, skills, and character image now use this character.",
                parse_mode='Markdown'
            )
        else:
            await update.effective_message.reply_text("❌ Could not equip that owned character.")
        return

    items = db.get_inventory(user.id)
    resolved_item = resolve_numbered_item(items, item_name)
    item = resolved_item
    if not item:
        await update.effective_message.reply_text(f"❌ Item '{item_name}' not found in inventory!")
        return
    if item['type'] not in ('weapon',):
        await update.effective_message.reply_text(
            f"❌ *{item['name']}* cannot be equipped this way.\n"
            f"💡 {item.get('use_description', 'Use /use for consumables and special items.')}",
            parse_mode='Markdown'
        )
        return

    if not db.equip_artifact(user.id, item['id']):
        await update.effective_message.reply_text(
            f"❌ *{item['name']}* is already equipped or is not a weapon in your inventory.",
            parse_mode='Markdown')
        return
    effect = {}
    try:
        effect = json.loads(item['effect']) if item['effect'] else {}
    except Exception:
        pass
    stat_changes = []
    if effect.get('attack'):
        stat_changes.append(f"+{effect['attack']} ATK")
    if effect.get('defense'):
        stat_changes.append(f"+{effect['defense']} DEF")
    await update.effective_message.reply_text(
        f"✅ **Item Equipped!**\n\n"
        f"⚔️ *{item['name']}* equipped!\n"
        f"📈 Gained: {', '.join(stat_changes) if stat_changes else 'No stat changes'}\n"
        "Use `/unequip` to remove it later.",
        parse_mode='Markdown'
    )


async def unequip_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unequip a character, weapon, domain, gear, cosmetic, or learned move."""
    user_id = update.effective_user.id
    player = db.get_player(user_id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    requested = " ".join(context.args).strip() if context.args else None
    all_items = not requested or requested.casefold() in {"all", "everything"}
    removed = []

    def _normalize(value):
        return re.sub(r'[^a-z0-9]+', ' ', str(value or '').casefold()).strip()

    def _clean_technique_query(value):
        query = re.sub(r'^\s*\d+\s*[.):-]\s*', '', str(value or ''))
        return re.sub(r'^\s*(?:technique|skill|move)\s*[:\-]?\s+', '', query, flags=re.I)

    def _resolve_learned_technique(value):
        """Resolve the name shown by /techniques or its source scroll."""
        techniques = list(player.get('techniques') or [])
        if not techniques:
            return None
        query = _clean_technique_query(value)
        normalized = _normalize(query)
        if normalized.isdigit():
            index = int(normalized) - 1
            return techniques[index] if 0 <= index < len(techniques) else None
        candidates = []
        for stored_name in techniques:
            aliases = [stored_name]
            technique = db.get_technique(stored_name)
            if technique:
                aliases.append(technique.get('name'))
            for item in db.get_inventory(user_id):
                if item.get('type') != 'technique':
                    continue
                try:
                    effect = json.loads(item.get('effect') or '{}')
                except Exception:
                    effect = {}
                if _normalize(effect.get('technique')) == _normalize(stored_name):
                    aliases.append(item.get('name'))
            normalized_aliases = {_normalize(alias) for alias in aliases if alias}
            if normalized in normalized_aliases:
                return stored_name
            if normalized and any(normalized in alias for alias in normalized_aliases):
                candidates.append(stored_name)
        return candidates[0] if len(set(candidates)) == 1 else None

    if all_items:
        count = db.unequip_all_artifacts(user_id)
        if count:
            removed.append(f"{count} shop weapon(s)")
        ok, names = expansion.unequip_all_gear(user_id)
        if ok:
            removed.extend(names)
        if db.unequip_domain(user_id):
            removed.append("domain")
        innate_name = player.get('innate_technique')
        if innate_name:
            db.set_innate_technique(user_id, None)
            cached = expansion.players.get(user_id)
            if cached is not None:
                cached['innate_technique'] = None
                cached['technique_mastery'] = 0
                cached['technique_mastery_exp'] = 0
            removed.append(innate_name)
        ok, names = expansion.unequip_cosmetic(user_id)
        if ok:
            removed.extend(names)
        for technique_name in list(player.get('techniques') or []):
            if db.unlearn_technique(user_id, technique_name):
                removed.append(technique_name)
        if db.clear_equipped_character(user_id):
            removed.append("character")
    else:
        wanted = requested.casefold()
        technique_query = _normalize(_clean_technique_query(requested))
        character = db.get_character(player.get('character_id')) if player.get('character_id') else None
        if character and (wanted == character['name'].casefold() or wanted in {"character", "fighter"}):
            if db.clear_equipped_character(user_id):
                removed.append(character['name'])
        if wanted in {"domain", "domain expansion"}:
            if db.unequip_domain(user_id):
                removed.append("domain")
        innate_name = player.get('innate_technique')
        if innate_name:
            innate_query = _normalize(innate_name)
            if technique_query == innate_query or (technique_query and technique_query in innate_query):
                db.set_innate_technique(user_id, None)
                cached = expansion.players.get(user_id)
                if cached is not None:
                    cached['innate_technique'] = None
                    cached['technique_mastery'] = 0
                    cached['technique_mastery_exp'] = 0
                removed.append(innate_name)
        for item in db.get_equipped_artifacts(user_id):
            if item['name'].casefold() == wanted:
                if db.unequip_artifact(user_id, item['id']):
                    removed.append(item['name'])
        ok, names = expansion.unequip_gear(user_id, requested)
        if ok:
            removed.extend(names)
        ok, names = expansion.unequip_cosmetic(user_id, requested)
        if ok:
            removed.extend(names)
        # Learned techniques are reversible: un-equipping one returns its
        # scroll to the bag, so it can be learned/equipped again later.
        learned = _resolve_learned_technique(requested)
        if learned and db.unlearn_technique(user_id, learned):
            removed.append(learned)

    if removed:
        await update.effective_message.reply_text(
            "✅ **Unequipped:** " + ", ".join(dict.fromkeys(removed)) +
            "\n\nUse `/equip <name>`, `/learn <name>`, `/technique awaken <name>`, `/gear equip <name>`, "
            "or `/cosmetics equip <name>` to equip again.",
            parse_mode='Markdown')
    else:
        await update.effective_message.reply_text(
            "ℹ️ Nothing matched. Use `/unequip` to remove everything, or `/unequip <name>` "
            "for a character, innate skill, technique, move, gear, or cosmetic."
        )


async def learn_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if not context.args:
        available = []
        for technique in db.get_all_techniques():
            if not _technique_matches_character(technique, player.get('character_id')):
                continue
            required = int(technique.get('level_required') or 1)
            if player.get('level', 1) >= required:
                available.append(f"• **{technique['name']}** — {technique['damage_multiplier']}x damage")
        slots = _available_move_slots(player.get('level', 1))
        await update.effective_message.reply_text(
            f"🔮 **Techniques available to learn** (level {player.get('level', 1)})\n"
            f"Slots: {len(player.get('techniques') or [])}/{slots - len((db.get_character(player.get('character_id')) or {}).get('attacks', []))}\n\n"
            + ("\n".join(available) if available else "No techniques are currently available."),
            parse_mode='Markdown')
        return

    skill_name = ' '.join(context.args)
    items = db.get_inventory(user.id)

    # Match by item name first, then by technique name stored inside effect JSON
    skill_item = next(
        (i for i in items if i['type'] == 'technique' and i['name'].lower() == skill_name.lower()),
        None
    )
    if not skill_item:
        for i in items:
            if i['type'] == 'technique' and i.get('effect'):
                try:
                    eff = json.loads(i['effect'])
                    if eff.get('technique', '').lower() == skill_name.lower():
                        skill_item = i
                        break
                except Exception:
                    pass

    if skill_item and skill_item['name'].lower() == 'ancient scroll collection':
        character_id = player.get('character_id')
        character = db.get_character(character_id) if character_id else None
        if not character:
            await update.effective_message.reply_text(
                "❌ Equip a character first. The Ancient Scroll Collection follows your current character.")
            return

        try:
            scroll_effect = json.loads(skill_item.get('effect') or '{}')
        except Exception:
            scroll_effect = {}
        rarity_name, rarity_profile = _scroll_rarity_profile(character)
        requested_count = max(
            1,
            int(scroll_effect.get('random_count', rarity_profile['count']))
        )
        current_techniques = {str(name).casefold() for name in (player.get('techniques') or [])}
        character_move_names = {
            str(move.get('name', '')).casefold()
            for move in _non_domain_attacks(character)
        }
        max_moves = _available_move_slots(player.get('level', 1))
        free_slots = max(0, max_moves - len(_non_domain_attacks(character)) - len(current_techniques))
        candidates = []
        for technique in db.get_all_techniques():
            name = str(technique.get('name') or '')
            required = int(technique.get('level_required') or 1)
            if (not name or _is_domain_move_name(name)
                    or not _technique_matches_character(technique, character_id)
                    or required > int(player.get('level', 1) or 1)
                    or name.casefold() in current_techniques
                    or name.casefold() in character_move_names):
                continue
            candidates.append(technique)

        if not candidates or free_slots <= 0:
            await update.effective_message.reply_text(
                f"❌ No new techniques are currently available for **{character['name']}**.\n"
                f"Your level, character compatibility, or {max_moves}-move limit may be full.",
                parse_mode='Markdown')
            return

        learned = _weighted_scroll_sample(
            candidates,
            min(requested_count, free_slots, len(candidates)),
            rarity_profile['weights'],
        )
        if not learned:
            await update.effective_message.reply_text(
                f"❌ No weighted techniques are available for **{character['name']}**.",
                parse_mode='Markdown')
            return
        for technique in learned:
            db.learn_technique(user.id, technique['name'])
        db.remove_from_inventory(user.id, skill_item['id'])
        learned_lines = "\n".join(
            f"• **{technique['name']}** — {technique.get('energy_cost', 0)} CE"
            for technique in learned
        )
        await update.effective_message.reply_text(
            f"✅ **Ancient Scroll Collection opened!**\n\n"
            f"🎭 Character: **{character['name']}** ({rarity_name.title()} tier)\n"
            f"🔮 Weighted random techniques learned:\n{learned_lines}\n\n"
            f"Drop rates: Common {rarity_profile['weights']['common']}% · "
            f"Rare {rarity_profile['weights']['rare']}% · "
            f"Legendary {rarity_profile['weights']['legendary']}% · "
            f"Mythical {rarity_profile['weights']['mythical']}%",
            parse_mode='Markdown')
        return

    if not skill_item:
        hidden = next((t for t in db.get_all_techniques()
                       if t.get('id', 0) >= 21 and t['name'].lower() == skill_name.lower()), None)
        if hidden:
            if _is_domain_move_name(hidden['name']):
                await update.effective_message.reply_text(
                    f"❌ Domain Expansion is not a learnable technique. Use `/domain` after reaching Level {DOMAIN_MIN_LEVEL} and {DOMAIN_UNLOCK_WINS} wins.",
                    parse_mode='Markdown')
                return
            if not _technique_matches_character(hidden, player.get('character_id')):
                await update.effective_message.reply_text(
                    "🔒 This hidden technique belongs to a different character.")
                return
            required_level = int(hidden.get('level_required') or 1)
            if player.get('level', 1) < required_level:
                await update.effective_message.reply_text(
                    f"🔒 **{hidden['name']}** unlocks at Level {required_level}. "
                    f"You are Level {player.get('level', 1)}.", parse_mode='Markdown')
                return
            char = db.get_character(player.get('character_id')) if player.get('character_id') else None
            if len(_non_domain_attacks(char)) + len(player.get('techniques') or []) >= _available_move_slots(player.get('level', 1)):
                await update.effective_message.reply_text("🔒 Your battle move slots are full.")
                return
            db.learn_technique(user.id, hidden['name'])
            await update.effective_message.reply_text(
                f"✅ **Hidden technique unlocked:** {hidden['name']}\n"
                f"⚡ CE Cost: {hidden['energy_cost']} | Level requirement: {required_level}",
                parse_mode='Markdown')
            return
        # Build a helpful hint showing what they actually have in their bag
        tech_items = [i for i in items if i['type'] == 'technique']
        if tech_items:
            hints = []
            for i in tech_items:
                try:
                    eff = json.loads(i['effect']) if i.get('effect') else {}
                    tname = eff.get('technique', i['name'])
                except Exception:
                    tname = i['name']
                hints.append(f"• `/learn {tname}` _(from {i['name']})_")
            hint_str = "\n".join(hints)
            await update.effective_message.reply_text(
                f"❌ No technique *'{skill_name}'* found in your bag.\n\n"
                f"📚 **Technique items you can learn:**\n{hint_str}",
                parse_mode='Markdown'
            )
        else:
            await update.effective_message.reply_text(
                f"❌ No technique scrolls in your bag!\n"
                f"Buy them from /shop first.",
                parse_mode='Markdown'
            )
        return

    # Extract actual technique name from effect
    try:
        effect = json.loads(skill_item['effect']) if skill_item['effect'] else {}
        tech_name = effect.get('technique', skill_name)
    except Exception:
        tech_name = skill_name

    if _is_domain_move_name(tech_name):
        await update.effective_message.reply_text(
            f"❌ Domain Expansion is not a learnable technique. Use `/domain` after reaching Level {DOMAIN_MIN_LEVEL} and {DOMAIN_UNLOCK_WINS} wins.",
            parse_mode='Markdown')
        return

    if tech_name in player['techniques']:
        await update.effective_message.reply_text(
            f"❌ Already learned **{tech_name}**! It's already in your battle arsenal.",
            parse_mode='Markdown'
        )
        return

    # Enforce 7-move cap (character attacks + learned techniques)
    MAX_MOVES = _available_move_slots(player.get('level', 1))
    char = db.get_character(player['character_id']) if player.get('character_id') else None
    char_attacks = _non_domain_attacks(char)
    current_techs = player.get('techniques') or []
    total_moves = len(char_attacks) + len(current_techs)
    if total_moves >= MAX_MOVES:
        await update.effective_message.reply_text(
            f"🔒 **Move slots full!** ({MAX_MOVES}/{MAX_MOVES})\n\n"
            f"You already have {len(char_attacks)} character attacks + {len(current_techs)} learned techniques.\n"
            f"Max total moves is **{MAX_MOVES}**.\n\n"
            f"Use `/a` to see your current moves.",
            parse_mode='Markdown'
        )
        return

    db.learn_technique(user.id, tech_name)
    db.remove_from_inventory(user.id, skill_item['id'])

    # Calculate the slot number this technique was assigned
    new_slot = len(char_attacks) + len(current_techs) + 1

    tech = db.get_technique(tech_name)
    if tech:
        await update.effective_message.reply_text(
            f"✅ **Technique Learned!**\n\n"
            f"🔮 **{new_slot}. {tech['name']}**\n"
            f"📖 {tech['description']}\n"
            f"⚡ CE Cost: {tech['energy_cost']} | 💥 Damage: {tech['damage_multiplier']}x\n\n"
            f"⚔️ **Assigned to slot {new_slot}** — use `/a {new_slot}` or `/a {tech['name']}` in battle!\n"
            f"📋 See all moves with `/a`",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text(
            f"✅ **Technique Learned!**\n\n"
            f"🔮 **{new_slot}. {tech_name}** added to your arsenal!\n"
            f"⚔️ Use `/a {new_slot}` or `/a {tech_name}` in battle.\n"
            f"📋 See all moves with `/a`",
            parse_mode='Markdown'
        )


async def techniques_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return

    lines = []
    if player['techniques']:
        for i, tech_name in enumerate(player['techniques'], 1):
            t = db.get_technique(tech_name)
            if t:
                lines.append(f"{i}. **{t['name']}**\n   CE:{t['energy_cost']} | {t['damage_multiplier']}x dmg\n   _{t['description']}_")
            else:
                lines.append(f"{i}. **{tech_name}**")
    else:
        await _send_personal_card(update, context,
            "🔮 **No Techniques Learned**\n\n"
            "Buy technique scrolls from /shop then use /learn to unlock them!\n"
            "Your character's numbered attacks (/a 1, /a 2, /a 3) are always available."
        )
        return

    page = int(context.args[0]) - 1 if context.args and context.args[0].isdigit() else 0
    per_page = 5
    total_pages = max(1, (len(lines) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = lines[page * per_page:(page + 1) * per_page]
    text = f"🔮 **Your Techniques** ({len(player['techniques'])} learned) — Page {page + 1}/{total_pages}\n{'━'*24}\n\n"
    text += "\n\n".join(chunk)
    text += f"\n\n{'━'*24}\nUse `/a [name]` in battle to use these."

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"tech_page_{page - 1}_{user.id}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"tech_page_{page + 1}_{user.id}"))
    markup = InlineKeyboardMarkup([nav])
    await _send_personal_card(update, context, text, reply_markup=markup)


# ═══════════════════════════════════════════════════════════════
# /use ITEM COMMAND
# ═══════════════════════════════════════════════════════════════

async def use_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Use an item from inventory."""
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if not context.args:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `/use [item name]`\n\n"
            "Example: `/use Health Potion`\n"
            "Or: `/use Domain Expansion Blueprint My Void Domain`",
            parse_mode='Markdown'
        )
        return

    full_args = ' '.join(context.args)
    battle_name = _active_battle_for_user(update, context)
    if battle_name:
        requested = full_args.lower()
        inventory_preview = db.get_inventory(user.id)
        candidate = next((i for i in inventory_preview if i['name'].lower() == requested), None)
        if not candidate:
            candidate = next((i for i in inventory_preview if i['name'].lower().startswith(requested)), None)
        if candidate and candidate.get('type') in ('consumable', 'elixir'):
            await update.effective_message.reply_text(
                f"❌ You cannot use elixirs or consumables during a {battle_name}.")
            return

    # Handle "equip domain" — route to the domain equip handler
    if full_args.lower() in ("equip domain", "equipdomain"):
        return await use_equip_domain_command(update, context)

    # Handle Domain Expansion Blueprint with domain name
    domain_prefix = "domain expansion blueprint"
    if full_args.lower().startswith(domain_prefix):
        remainder = full_args[len(domain_prefix):].strip()
        if not remainder:
            await update.effective_message.reply_text(
                "⚠️ Include a domain name!\n"
                "**Usage:** `/use Domain Expansion Blueprint [your domain name]`\n"
                "Example: `/use Domain Expansion Blueprint Void of Broken Dreams`",
                parse_mode='Markdown'
            )
            return
        return await _use_domain_blueprint(update, player, user.id, remainder)

    # Find item by name (look for longest match)
    item_name = full_args
    items = db.get_inventory(user.id)
    item = next((i for i in items if i['name'].lower() == item_name.lower()), None)

    # Partial match fallback
    if not item:
        item = next((i for i in items if i['name'].lower().startswith(item_name.lower())), None)

    if not item:
        await update.effective_message.reply_text(
            f"❌ Item '{item_name}' not found in your bag!\n"
            f"Use /bag or /inventory to see your items.",
            parse_mode='Markdown'
        )
        return

    await _apply_item_use(update, player, user.id, item, context)


async def _use_domain_blueprint(update, player, user_id, domain_name):
    eligible, gate_error = _domain_gate(player)
    if not eligible:
        await update.effective_message.reply_text(
            f"❌ {gate_error}")
        return
    items = db.get_inventory(user_id)
    blueprint = next((i for i in items if i['name'].lower() == 'domain expansion blueprint'), None)
    if not blueprint:
        await update.effective_message.reply_text(
            "❌ You don't have a Domain Expansion Blueprint in your bag!\n"
            "Buy one from /shop.",
            parse_mode='Markdown'
        )
        return

    # Check if domain already exists
    existing_domain = db.get_user_domain(user_id)
    if existing_domain:
        await update.effective_message.reply_text(
            f"❌ You already have a domain: **{existing_domain['domain_name']}**!\n"
            f"Only one domain per sorcerer.",
            parse_mode='Markdown'
        )
        return

    # Domain power = player attack * 1.3
    domain_power = int(player['attack'] * 1.3)
    domain_id = db.create_domain(user_id, domain_name, domain_power)
    db.remove_from_inventory(user_id, blueprint['id'])

    await update.effective_message.reply_text(
        f"🌀 **DOMAIN EXPANSION CREATED!**\n\n"
        f"✨ Domain Name: **{domain_name}**\n"
        f"💥 Power: **{domain_power}** (30% above your attack of {player['attack']})\n\n"
        f"{'━' * 22}\n"
        f"🔒 **To equip your domain for battle:**\n"
        f"Cost: ¥1,500,000\n"
        f"Use: `/use equip domain`\n\n"
        f"💡 An equipped domain will be automatically used in battle as a devastating attack!",
        parse_mode='Markdown'
    )


async def _apply_item_use(update, player, user_id, item, context=None):
    """Apply the effect of a used item."""
    effect = {}
    try:
        effect = json.loads(item['effect']) if item['effect'] else {}
    except Exception:
        pass

    item_type = item['type']
    name = item['name']

    if effect.get('battle_unlimited_ce') and context is not None:
        context.user_data['unlimited_ce_battles'] = 1

    # Consumables and elixirs
    if item_type in ('consumable', 'elixir'):
        results = []
        ce_gained = effect.get('ce', 0)
        hp_gained = int(effect.get('hp', 0) * 3)
        xp_gained = int(effect.get('xp', 0) * 3)
        ce_perm = effect.get('ce_permanent', 0)

        if effect.get('full_restore_hp'):
            actual = max(0, player['max_hp'] - player['hp'])
            db.update_hp(user_id, player['max_hp'])
            results.append(f"❤️ +{actual} HP (fully restored)")

        if hp_gained:
            new_hp = min(player['max_hp'], player['hp'] + hp_gained)
            actual = new_hp - player['hp']
            db.update_hp(user_id, new_hp)
            results.append(f"❤️ +{actual} HP")

        if ce_gained:
            actual_ce = db.update_cursed_energy(user_id, ce_gained)
            results.append(f"⚡ +{min(ce_gained, actual_ce)} CE")

        if xp_gained:
            db.add_xp(user_id, xp_gained)
            results.append(f"⭐ +{xp_gained} XP")

        if ce_perm:
            db.update_player_stat(user_id, 'max_cursed_energy', player['max_cursed_energy'] + ce_perm)
            results.append(f"⚡ +{ce_perm} Max CE (permanent)")

        db.remove_from_inventory(user_id, item['id'])
        refreshed = db.get_player(user_id)

        if 'ce' in effect and effect['ce'] > 0:
            ce_str = f"\n⚡ CE: {refreshed['cursed_energy']}/{refreshed['max_cursed_energy']} [{_energy_bar(refreshed['cursed_energy'], refreshed['max_cursed_energy'])}]"
        else:
            ce_str = ""

        if ('hp' in effect and effect['hp'] > 0) or effect.get('full_restore_hp'):
            hp_str = f"\n❤️ HP: {refreshed['hp']}/{refreshed['max_hp']} [{_energy_bar(refreshed['hp'], refreshed['max_hp'])}]"
        else:
            hp_str = ""

        level_up = ""
        if xp_gained and refreshed['level'] > player['level']:
            level_up = f"\n🆙 **LEVEL UP! Now Level {refreshed['level']}!**"

        await update.effective_message.reply_text(
            f"✅ **Used {name}!**\n\n"
            f"{chr(10).join(results) if results else 'No effect'}"
            f"{hp_str}{ce_str}{level_up}",
            parse_mode='Markdown'
        )

    elif item_type == 'special' and effect.get('special') == 'domain_creation':
        await update.effective_message.reply_text(
            "⚠️ To create a domain, include its name:\n"
            f"`/use {name} [your domain name]`\n\n"
            "Example: `/use Domain Expansion Blueprint Boundless Void of Sorrow`",
            parse_mode='Markdown'
        )

    elif item_type == 'technique':
        await update.effective_message.reply_text(
            f"ℹ️ **{name}** is a technique scroll.\n"
            f"Use `/learn {name}` to permanently learn it for battle!",
            parse_mode='Markdown'
        )

    elif item_type == 'weapon':
        await update.effective_message.reply_text(
            f"ℹ️ **{name}** is a weapon.\n"
            f"Use `/equip {name}` to equip it and gain its stat bonuses!",
            parse_mode='Markdown'
        )

    else:
        await update.effective_message.reply_text(
            f"❌ Can't use **{name}** directly.\n"
            f"💡 {item.get('use_description', 'Check /help for guidance.')}",
            parse_mode='Markdown'
        )


async def use_equip_domain_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Equip a created domain — costs ¥1,500,000."""
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    eligible, gate_error = _domain_gate(player)
    if not eligible:
        await update.effective_message.reply_text(f"❌ {gate_error}")
        return

    domain = db.get_user_domain(user.id)
    if not domain:
        await update.effective_message.reply_text(
            "❌ You don't have a domain yet!\n"
            "Buy a **Domain Expansion Blueprint** from /shop and use it.",
            parse_mode='Markdown'
        )
        return
    if domain['equipped']:
        await update.effective_message.reply_text(
            f"✅ **{domain['domain_name']}** is already equipped!",
            parse_mode='Markdown'
        )
        return
    if player['yen'] < 1500000:
        await update.effective_message.reply_text(
            f"❌ Need ¥1,500,000 to equip your domain.\n"
            f"You have: ¥{format_yen(player['yen'])}",
            parse_mode='Markdown'
        )
        return

    success = db.equip_domain(user.id)
    if success:
        await update.effective_message.reply_text(
            f"🌀 **DOMAIN EXPANSION EQUIPPED!**\n\n"
            f"✨ **{domain['domain_name']}**\n"
            f"💥 Power: {domain['power']}\n\n"
            f"💰 ¥1,500,000 paid\n\n"
            f"Your domain is now ready for battle! It appears in `/a` and `/profile`.",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text("❌ Failed to equip domain. Check your yen balance.")


# ═══════════════════════════════════════════════════════════════
# STATS / RANK / LEADERBOARD / MISSIONS
# ═══════════════════════════════════════════════════════════════

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    char = db.get_character(player['character_id']) if player['character_id'] else None
    await _send_personal_card(update, context,
        f"⚔️ **Combat Stats — {player['display_name']}**\n{'━' * 24}\n"
        f"🎭 Character: {char['name'] if char else 'None'}\n"
        f"🏅 Rank: {player['rank']} | ⭐ Lv.{player['level']}/{MAX_LEVEL}\n{'━' * 24}\n"
        f"❤️ HP: {player['hp']}/{player['max_hp']} [{_energy_bar(player['hp'], player['max_hp'])}]\n"
        f"⚡ CE: {player['cursed_energy']}/{player['max_cursed_energy']} [{_energy_bar(player['cursed_energy'], player['max_cursed_energy'])}]\n"
        f"⚔️ Attack:  {player['attack']}\n"
        f"🛡️ Defense: {player['defense']}\n"
        f"💨 Speed:   {player['speed']}\n{'━' * 24}\n"
        f"🏆 Wins: {player['wins']}  💀 Losses: {player['losses']}  📊 WR: {player['win_rate']}%"
    )


async def rank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    rank_order = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
    rank_emojis = {'Grade 4': '🔰', 'Grade 3': '⚔️', 'Grade 2': '💠', 'Grade 1': '👑', 'Special Grade': '✨'}
    requirements = {
        'Grade 3': {'level': 5, 'wins': 100, 'yen': 10000},
        'Grade 2': {'level': 15, 'wins': 300, 'yen': 3000000},
        'Grade 1': {'level': 30, 'wins': 600, 'yen': 800000000},
        'Special Grade': {'level': 50, 'wins': 1000, 'yen': 200000000000},
    }
    current = player['rank']
    emoji = rank_emojis.get(current, '❓')
    idx = rank_order.index(current) if current in rank_order else 0
    text = (f"{emoji} **Rank Status: {current}**\n{'━' * 22}\n"
            f"⭐ Level: {player['level']}/{MAX_LEVEL}\n"
            f"🏆 Wins: {player['wins']} | 💀 Losses: {player['losses']}\n"
            f"💴 Yen: ¥{format_yen(player['yen'])}\n{'━' * 22}\n")
    if idx >= len(rank_order) - 1:
        text += "\n✨ *Maximum rank achieved — Special Grade!*"
    else:
        next_rank = rank_order[idx + 1]
        req = requirements[next_rank]
        ne = rank_emojis[next_rank]
        lv_ok = "✅" if player['level'] >= req['level'] else f"❌ (need {req['level']})"
        win_ok = "✅" if player['wins'] >= req['wins'] else f"❌ (need {req['wins']})"
        yen_ok = "✅" if player['yen'] >= req['yen'] else f"❌ (need ¥{format_yen(req['yen'])})"
        text += (f"\n**Next rank:** {ne} {next_rank}\n{'━' * 22}\n"
                 f"⭐ Level {req['level']}: {lv_ok}\n"
                 f"🏆 {req['wins']} Wins: {win_ok}\n"
                 f"💴 ¥{format_yen(req['yen'])}: {yen_ok}")
    await _send_personal_card(update, context, text)


async def missions_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    missions = db.get_daily_missions(user.id)
    text = "📜 **Daily Missions**\n\n"
    for m in missions:
        status = "✅" if m['completed'] else f"⬜ {m.get('current_value',0)}/{m['target_value']}"
        text += (f"{status} **{m['name']}**\n"
                 f"📖 {m['description']}\n"
                 f"💰 ¥{format_yen(m['reward_yen'])} | ⭐ {m['reward_xp']} XP\n\n")
    await _send_personal_card(update, context, text)


async def leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Render rankings without allowing arbitrary Telegram names to break parsing."""
    chat = update.effective_chat
    try:
        if not chat or chat.type == 'private':
            leaders = db.get_global_leaderboard(10)
            title = "Global Sorcerer Rankings"
        else:
            leaders = db.get_group_leaderboard(chat.id, 10)
            title = f"{chat.title or 'Group'} Rankings"
        lines = [f"🏆 {title}", ""]
        medals = ['🥇', '🥈', '🥉']
        for i, p in enumerate(leaders or []):
            medal = medals[i] if i < 3 else f"{i + 1}."
            # Plain text is intentional: usernames/display names may contain
            # Markdown delimiters, backslashes, or arbitrary Unicode.
            name = str(p.get('display_name') or p.get('username') or 'Unknown player')
            lines.append(
                f"{medal} {name}\n"
                f"   ⭐ Lv.{int(p.get('level') or 0)} | "
                f"💴 ¥{format_yen(int(p.get('yen') or 0))} | "
                f"🏆 {int(p.get('wins') or 0)}W"
            )
            lines.append("")
        if not leaders:
            lines.append("No players have rankings yet.")
        await update.effective_message.reply_text("\n".join(lines))
    except Exception:
        logger.exception("Leaderboard command failed")
        await update.effective_message.reply_text(
            "⚠️ The leaderboard is temporarily unavailable. Please try again shortly."
        )


# ═══════════════════════════════════════════════════════════════
# HELP — PAGINATED
# ═══════════════════════════════════════════════════════════════

HELP_PAGES = [
    # Page 1 — General + Combat
    (
        "🌀 **JJK Bot Commands** (1/5)\n\n"
        "**🎮 General**\n"
        "`/start` — Begin your journey\n"
        "`/p` or `/profile` — View full profile\n"
        "`/s` or `/stats` — Quick combat stats\n"
        "`/wallet` — View your yen balance\n"
        "`/characters [page|owned]` — Browse or filter fighters\n"
        "`/rank` — Your rank & requirements\n"
        "`/leaderboard` — Top sorcerers\n"
        "`/missions` — Daily quests\n"
        "`/daily` — Claim daily reward\n\n"
        "**🌐 Web Dashboard**\n"
        "`/web` — Create your JJK RPG dashboard username and password\n"
        "`/webreset` — Generate a one-time password-reset code\n"
        "Open the dashboard link sent by the bot after registration.\n"
    ),
    # Page 2 — Combat
    (
        "🌀 **JJK Bot Commands** (2/5)\n\n"
        "**⚔️ Combat**\n"
        "`/battle` — Fight a cursed spirit (PvE)\n"
        "`/battle stats` or `/battle status` — View active vows, shikigami, and battle statistics\n"
        "`/ch @user` or `/challenge @user` — Challenge a player (groups)\n"
        "`/ch bot` — Fight the bot AI (private or group)\n"
        "`/flee` — Escape from battle\n"
        "`/heal` — Restore HP (¥500)\n"
        "`/energy` — Restore cursed energy (¥300)\n\n"
        "**⚔️ Attack Format:**\n"
        "`/a` — List all your moves\n"
        "`/a attack` — Basic free strike\n"
        "`/a 1` `/a 2` `/a 3` — Character's numbered attacks\n"
        "`/a [attack name]` — Use by exact name\n"
        "`/a [learned technique]` — Use a learned technique\n"
    ),
    # Page 3 — Inventory & Items
    (
        "🌀 **JJK Bot Commands** (3/5)\n\n"
        "**🎒 Inventory & Skills**\n"
        "`/bag`, `/inventory`, or `/inv` — View your items\n"
        "`/techniques [page]` — View learned techniques\n"
        "`/equip [item]` — Equip a weapon/armor\n"
        "`/unequip [name]` or `/unequip all` — Remove gear, character, domain, cosmetic, innate skill, technique, or move\n"
        "`/unequip skill <name>` / `/unequip technique <name>` — Remove a named skill (use `/technique awaken <name>` to restore innate skills)\n"
        "`/learn [skill]` — Learn a technique from inventory\n"
        "`/use [item name]` — Use a consumable/elixir/special item\n"
        "`/use Domain Expansion Blueprint [name]` — Create your domain\n"
        "`/use equip domain` — Equip your domain (¥1,500,000)\n\n"
        "**🏪 Shop**\n"
        "`/shop` — Browse all items (paginated, edits the catalog message)\n"
        "`/shop 2` — Jump to page 2\n"
        "`/buy <item number or name>` — Purchase an item permanently\n"
        "`/giveyen @user <amount>` — Send yen to a player\n"
        "`/buyyen` — Payment instructions for Yen\n"
    ),
    # Page 4 — Expansion systems
    (
        "🌀 **JJK Bot Commands** (4/5)\n\n"
        "**🌀 Innate Techniques**\n"
        "`/technique` — Browse techniques and mastery\n"
        "`/technique awaken <name>` — Awaken an innate technique\n"
        "`/domain` `/domain unlock` — Domain status or unlock\n"
        "`/maximum` — Check your Maximum Technique\n"
        "`/rct [heal|limb|revive]` — Reverse Cursed Technique\n"
        "`/blackflash [normal|perfect]` — Attempt a Black Flash\n"
        "`/vow create <name> [permanent]` — Declare an anime-inspired binding vow\n"
        "`/vow status` — View active vows, effects, and attack counters\n"
        "`/vow break <name>` — Break a non-permanent vow\n"
        "Choices: `Overtime`, `Revealing One's Hand`, `Last Stand`, `Binding Blade`, `Black Flash Oath`, `Iron Body`\n"
        "`/origin sorcerer|curse` — Choose an origin\n"
        "`/restriction toji|maki` — Attempt Heavenly Restriction\n"
        "`/evolve` — Evolve as a cursed spirit\n"
        "`/school Tokyo|Kyoto|curse|independent` — Join a faction\n\n"
        "**⚔️ Progression & Gear**\n"
        "`/gear` — Weapons, robes, relics, upgrades\n"
        "`/gear acquire <name>` — Buy gear permanently\n"
        "`/gear equip <name>` / `/gear upgrade <name>` — Manage owned gear\n"
        "`/shikigami` or `/shikigami status` — View your Ten Shadows registry and active state\n"
        "`/shikigami summon <name>` — Tame and activate a shikigami\n"
        "`/shikigami dismiss <name>` / `/shikigami train <name>` — Manage its active state and mastery\n"
        "`/materials` or `/mats` — View crafting materials\n"
        "`/craft [recipe]` — Craft a usable item from saved materials\n"
        "`/enchant <gear> <element>` — Enchant owned gear\n"
        "`/achievements` `/titles` — Collection rewards\n\n"
        "**🌍 World Content**\n"
        "`/raid` `/event` `/story` `/npc` `/quests` (`/extendedmissions`)\n"
        "`/clan` — View/manage your clan\n"
        "`/clan rename <name>` — Leader-only clan rename\n"
        "`/clan transfer @member` — Transfer clan ownership to a member\n"
        "`/culling` `/market` `/endgame` `/weather`\n"
        "`/clan donate <amount> @member` — Leader treasury donation\n"
        "`/market list <item> <price>` / `/market buy <id>` — Trade owned items\n"
    ),
    # Page 5 — Admin & Owner
    (
        "🌀 **JJK Bot Commands** (5/5)\n\n"
        "**🛡️ Admin**\n"
        "`/admin recalc all` — Recalculate all player stats\n"
        "`/admin recalc @user` — Recalculate a player\n\n"
        "**👑 Owner (dot-prefix)**\n"
        "`.addyen @user <amount>` — Add yen\n"
        "`.removeyen @user <amount>` — Remove yen\n"
        "`.ban @user [reason]` — Ban a user from the bot\n"
        "`.unban @user` — Restore a user's bot access\n"
        "`.clan delete <name>` — Permanently delete a clan\n"
        "`.deleteclan <name>` — Legacy alias for clan deletion\n"
        "`/adminendbattle` — End all active PvP battles (admin)\n"
        "`.setrank @user <rank>` — Set rank\n"
        "`.removerank @user` — Reduce rank\n"
        "`.addlevel @user <amount>` — Add levels\n"
        "`.removelevel @user <amount>` — Remove levels\n"
        "`/debug` — Full diagnostic (DB, players, battles, simulation)\n\n"
        "**📝 Abbreviations:**\n"
        "`/p` = `/profile` | `/s` = `/stats` | `/ch` = `/challenge`\n"
        "`/bag` = `/inventory` | `/a` = attack in battle\n\n"
        "🔥 *Become the strongest sorcerer! Max level: 100*"
    ),
]


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    page = int(context.args[0]) - 1 if context.args and context.args[0].isdigit() else 0
    page = max(0, min(page, len(HELP_PAGES) - 1))

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"help_page_{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page+1}/{len(HELP_PAGES)}", callback_data="noop"))
    if page < len(HELP_PAGES) - 1:
        nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"help_page_{page + 1}"))

    keyboard = InlineKeyboardMarkup([nav]) if nav else None
    await update.effective_message.reply_text(
        HELP_PAGES[page], reply_markup=keyboard, parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# ADMIN COMMANDS
# ═══════════════════════════════════════════════════════════════

async def adminendbattle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner/admin emergency command to finish every active PvP battle."""
    user = update.effective_user
    if not is_admin(user.id):
        await update.effective_message.reply_text("⛔ Admin access required.")
        return
    try:
        count = db.clear_all_active_pvp_battles()
        # PTB keeps per-user command state in application.user_data; clear
        # local PvE and bot battles in the same emergency operation.
        for user_data in getattr(context.application, 'user_data', {}).values():
            for key in ('pve_battle', 'bot_battle', 'pending_pvp'):
                user_data.pop(key, None)
        await update.effective_message.reply_text(f"✅ Ended {count} active battle(s). Pending moves and battle locks were cleared.")
    except Exception as exc:
        logger.exception("adminendbattle failed")
        await update.effective_message.reply_text("❌ Could not end active battles. Check /debug for database status.")


async def adminban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.effective_message.reply_text("⛔ Admin access required.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /adminban @user [reason]")
        return
    target = _resolve_admin_player(update, context.args[0])
    if not target:
        await update.effective_message.reply_text("❌ User not found. They must use /start first.")
        return
    if is_owner(target['user_id']):
        await update.effective_message.reply_text("❌ The bot owner cannot be banned.")
        return
    db.set_banned(target['user_id'], update.effective_user.id, ' '.join(context.args[1:]))
    await update.effective_message.reply_text(
        f"✅ @{target.get('username') or target.get('display_name')} is banned from using the bot.")


async def adminunban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.effective_message.reply_text("⛔ Admin access required.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /admin unban @user")
        return
    target = _resolve_admin_player(update, context.args[0])
    if not target:
        await update.effective_message.reply_text("❌ User not found.")
        return
    db.clear_ban(target['user_id'])
    await update.effective_message.reply_text(
        f"✅ @{target.get('username') or target.get('display_name')} can use the bot again.")


async def ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner-only dot command to block a registered user from the bot."""
    if not is_owner(update.effective_user.id):
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: `.ban @user [reason]`")
        return
    target = _resolve_admin_player(update, context.args[0])
    if not target:
        await update.effective_message.reply_text("❌ User not found. They must use /start first.")
        return
    if is_owner(target['user_id']):
        await update.effective_message.reply_text("❌ The bot owner cannot be banned.")
        return
    db.set_banned(target['user_id'], update.effective_user.id, ' '.join(context.args[1:]))
    await update.effective_message.reply_text(
        f"✅ @{target.get('username') or target.get('display_name')} is banned from using the bot.")


async def unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner-only dot command to restore a user's bot access."""
    if not is_owner(update.effective_user.id):
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: `.unban @user`")
        return
    target = _resolve_admin_player(update, context.args[0])
    if not target:
        await update.effective_message.reply_text("❌ User not found.")
        return
    db.clear_ban(target['user_id'])
    await update.effective_message.reply_text(
        f"✅ @{target.get('username') or target.get('display_name')} can use the bot again.")


async def _edit_or_reply(query, text: str, reply_markup=None):
    try:
        await query.edit_message_text(text, reply_markup=reply_markup)
    except Exception:
        if query.message:
            await query.message.reply_text(text, reply_markup=reply_markup)


def _issue_force_join_confirmation(context, action: str) -> str:
    token = secrets.token_urlsafe(8)
    context.user_data.setdefault('force_join_confirmations', {})[action] = (
        token, time.monotonic() + 300,
    )
    return token


def _consume_force_join_confirmation(context, action: str, token: str) -> bool:
    confirmations = context.user_data.setdefault('force_join_confirmations', {})
    saved = confirmations.get(action)
    if not saved:
        return False
    if saved[1] <= time.monotonic():
        confirmations.pop(action, None)
        return False
    if saved[0] != token:
        return False
    confirmations.pop(action, None)
    return True


async def _show_admin_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE,
                                edit: bool = False, notice: str = ""):
    try:
        slots = db.get_force_join_slots()
        configured = sum(1 for slot in slots if slot.get('chat_id') is not None)
        enabled = sum(1 for slot in slots if slot.get('enabled') and slot.get('chat_id') is not None)
        status = f"Force-join slots: {configured}/4 configured, {enabled} enabled."
    except Exception:
        status = "Force-join settings are temporarily unavailable."
    text = "🛡️ JUJUTSU HQ — ADMIN DASHBOARD\n\n" + (notice + "\n\n" if notice else "") + status
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📣 Force Join Management", callback_data='fj:manage')],
        [InlineKeyboardButton("🧰 Existing Admin Commands", callback_data='admin:commands')],
    ])
    query = update.callback_query if edit else None
    if query:
        await _edit_or_reply(query, text, keyboard)
    elif update.effective_message:
        chat = update.effective_chat
        rich_html = (
            "<h2>🛡️ JUJUTSU HQ — ADMIN DASHBOARD</h2>"
            f"<p>{notice or 'Administrative controls and service status.'}</p>"
            "<table><tr><th>Force-join slots</th><th>Configured</th><th>Enabled</th></tr>"
            f"<tr><td>Communities</td><td>{configured if 'configured' in locals() else '—'}/4</td>"
            f"<td>{enabled if 'enabled' in locals() else '—'}</td></tr></table>"
        )
        widget_html = (
            "<!doctype html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<style>body{margin:0;padding:16px;background:#111827;color:#f3f4f6;"
            "font:16px system-ui,sans-serif}main{border:1px solid #374151;border-radius:14px;"
            "padding:16px;background:#1f2937}h2{font-size:18px;color:#fca5a5;margin:0 0 12px}"
            "p{color:#d1d5db}strong{color:#fff}</style></head><body><main>"
            "<h2>JUJUTSU HQ</h2><p>Administrator controls</p>"
            f"<p><strong>{configured if 'configured' in locals() else '—'}/4</strong> slots configured</p>"
            f"<p><strong>{enabled if 'enabled' in locals() else '—'}</strong> communities enabled</p>"
            "</main></body></html>"
        )
        await send_rich_or_fallback(
            bot=context.bot,
            token=BOT_TOKEN,
            chat_id=chat.id,
            rich_html=rich_html,
            fallback_text=text,
            reply_markup=keyboard,
            private_chat=(chat.type == 'private'),
            widget_html=widget_html,
        )


async def _show_admin_commands(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "🧰 EXISTING ADMIN COMMANDS\n\n"
        "/admin recalc all — Recalculate all player stats\n"
        "/admin recalc @user — Recalculate a player's stats\n"
        "/admin faction @user Sorcerer|Curse — Change a player's faction\n"
        "/admin endbattle — End all active battles\n"
        "/admin transferprogress @from @to — Move progression between accounts\n"
        "/adminban @user [reason] — Ban a player\n"
        "/admin unban @user — Unban a player\n"
        "/admin forcejoin — Manage the four force-join slots"
    )
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Admin Dashboard", callback_data='admin:dashboard')]])
    if update.callback_query:
        await _edit_or_reply(update.callback_query, text, keyboard)
    elif update.effective_message:
        await update.effective_message.reply_text(text, reply_markup=keyboard)


async def _show_force_join_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE,
                                     notice: str = "", edit: bool = True):
    slots = db.get_force_join_slots()
    lines = ["📣 FORCE JOIN MANAGEMENT", ""]
    if notice:
        lines += [notice, ""]
    for slot in slots:
        number = int(slot['slot'])
        if slot.get('chat_id') is None:
            state = "Not configured"
        else:
            state = "Enabled" if slot.get('enabled') else "Disabled"
            label = slot.get('display_name') or slot.get('username') or str(slot['chat_id'])
            state += f" — {label}"
        lines.append(f"Slot {number}: {state}")
    rows = [[InlineKeyboardButton(f"Manage Slot {n}", callback_data=f'fj:slot:{n}')]
            for n in range(1, 5)]
    rows.append([
        InlineKeyboardButton("Enable All", callback_data='fj:enable_all'),
        InlineKeyboardButton("Disable All", callback_data='fj:disable_all'),
    ])
    rows.append([InlineKeyboardButton("◀️ Admin Dashboard", callback_data='admin:dashboard')])
    markup = InlineKeyboardMarkup(rows)
    query = update.callback_query if edit else None
    if query:
        await _edit_or_reply(query, "\n".join(lines), markup)
    elif update.effective_message:
        await update.effective_message.reply_text("\n".join(lines), reply_markup=markup)


async def _show_force_join_slot(update: Update, context: ContextTypes.DEFAULT_TYPE,
                                slot_number: int,
                                notice: str = ""):
    slot_number = validate_slot_number(slot_number)
    slots = db.get_force_join_slots()
    slot = next(item for item in slots if int(item['slot']) == slot_number)
    if slot.get('chat_id') is None:
        detail = f"Slot {slot_number} is not configured."
        configured = False
    else:
        detail = (
            f"Slot {slot_number}: {slot.get('display_name') or 'Community'}\n"
            f"Status: {'Enabled' if slot.get('enabled') else 'Disabled'}\n"
            f"Chat ID: {slot['chat_id']}\n"
            f"Username: @{slot['username']}\n" if slot.get('username') else
            f"Slot {slot_number}: {slot.get('display_name') or 'Community'}\n"
            f"Status: {'Enabled' if slot.get('enabled') else 'Disabled'}\n"
            f"Chat ID: {slot['chat_id']}\n"
        )
        detail += f"Join URL: {slot.get('invite_url') or 'Not set'}"
        configured = True
    text = "📣 FORCE JOIN — SLOT " + str(slot_number) + "\n\n" + (notice + "\n\n" if notice else "") + detail
    rows = [[InlineKeyboardButton("⚙️ Configure / Replace", callback_data=f'fj:configure:{slot_number}')]]
    if configured:
        token = _issue_force_join_confirmation(context, f'toggle:{slot_number}')
        rows.append([InlineKeyboardButton(
            "Disable Slot" if slot.get('enabled') else "Enable Slot",
            callback_data=f'fj:toggle:{slot_number}:{token}',
        )])
        rows.append([InlineKeyboardButton("Clear Slot", callback_data=f'fj:clear:{slot_number}')])
    rows.append([InlineKeyboardButton("◀️ All Slots", callback_data='fj:manage')])
    await _edit_or_reply(update.callback_query, text, InlineKeyboardMarkup(rows))


async def _validate_and_save_force_join_slot(context, slot_number: int,
                                             chat_ref: str, invite_url: str = "",
                                             display_name: str = ""):
    """Resolve a chat, require bot admin rights, then persist it disabled."""
    chat = await context.bot.get_chat(chat_ref)
    bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
    if getattr(bot_member, 'status', None) not in ('administrator', 'creator'):
        raise ValueError("The bot must be an administrator in that channel or group before it can verify members.")
    actual_username = getattr(chat, 'username', None)
    link = invite_url or public_join_url(actual_username)
    if not link:
        raise ValueError("This appears to be a private chat. Include its HTTPS t.me invite link.")
    parsed = parse_force_join_input(f"{chat.id} | {link} | {display_name}")
    label = parsed['display_name'] or getattr(chat, 'title', None) or actual_username or f"Community {slot_number}"
    if not db.save_force_join_slot(
        slot_number, int(chat.id), actual_username or "", label, parsed['invite_url'], enabled=False
    ):
        raise RuntimeError("The force-join slot could not be saved.")
    context.application.bot_data.pop('force_join_cache', None)
    return label, int(chat.id)


async def force_join_config_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Consume a channel identifier or forwarded post for the pending admin slot."""
    slot_number = context.user_data.get('force_join_config_slot')
    if not slot_number:
        return
    user = update.effective_user
    message = update.effective_message
    if not user or not is_admin(user.id) or not message:
        context.user_data.pop('force_join_config_slot', None)
        return

    chat_context = update.effective_chat
    if chat_context and chat_context.type != 'private':
        await message.reply_text("Please complete force-join configuration in a private chat with the bot.")
        return
    raw = (message.text or message.caption or "").strip()
    if raw.startswith('/'):
        command = raw.split(None, 1)[0].split('@', 1)[0].lower()
        if command == '/cancel':
            context.user_data.pop('force_join_config_slot', None)
            context.user_data.pop('force_join_pending_chat', None)
            await message.reply_text("Force-join configuration cancelled.")
        return
    if raw.startswith('.'):
        return
    pending = context.user_data.get('force_join_pending_chat')
    try:
        if pending:
            parts = [part.strip() for part in raw.split("|", 1)]
            invite_url = parts[0] if parts else ""
            label = parts[1] if len(parts) > 1 else pending.get('title', '')
            chat_ref = str(pending['chat_id'])
        else:
            origin = getattr(message, 'forward_origin', None)
            forwarded_chat = getattr(origin, 'chat', None) if origin else None
            if forwarded_chat:
                chat_ref = str(forwarded_chat.id)
                label = getattr(forwarded_chat, 'title', '') or ""
                invite_url = ""
            else:
                parsed = parse_force_join_input(raw)
                chat_ref = parsed['chat_ref']
                invite_url = parsed['invite_url']
                label = parsed['display_name']

        # Fetch once to tell an incomplete private-channel setup from a real
        # configuration error. The common validation helper repeats this
        # lightweight lookup before saving to keep its own contract complete.
        chat = await context.bot.get_chat(chat_ref)
        if not invite_url and not getattr(chat, 'username', None):
            context.user_data['force_join_pending_chat'] = {
                'chat_id': int(chat.id), 'title': getattr(chat, 'title', '') or label,
            }
            await message.reply_text(
                "Private channel/group received. Send its HTTPS t.me invite link, optionally followed by ` | Display name`."
            )
            return
        saved_label, chat_id = await _validate_and_save_force_join_slot(
            context, slot_number, str(chat.id), invite_url, label,
        )
        context.user_data.pop('force_join_config_slot', None)
        context.user_data.pop('force_join_pending_chat', None)
        await message.reply_text(
            f"✅ Slot {slot_number} saved for {saved_label} (chat {chat_id}) and left disabled. "
            "Review it in /admin forcejoin, then enable it when ready."
        )
    except ValueError as exc:
        await message.reply_text(f"❌ {exc}")
    except Exception as exc:
        logger.warning("Force-join slot configuration failed (%s)", type(exc).__name__)
        await message.reply_text(
            "❌ Telegram could not validate or save this channel. Confirm the bot is an administrator and retry."
        )


async def force_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = str(query.data or "")

    if data == 'fj:verify':
        try:
            slots = db.get_force_join_slots(enabled_only=True)
        except Exception as exc:
            logger.warning("Force-join verification config lookup failed (%s)", type(exc).__name__)
            await _show_force_join_prompt(update, context, [], errors=[{}])
            return
        cache = context.application.bot_data.setdefault('force_join_cache', {})
        for key in [key for key in cache if key[0] == query.from_user.id]:
            cache.pop(key, None)
        missing, errors = await _force_join_results(context, query.from_user.id, slots, refresh=True)
        if errors or missing:
            await _show_force_join_prompt(update, context, slots, errors=errors)
            return
        try:
            await query.answer("Membership verified.")
        except Exception:
            pass
        await _edit_or_reply(
            query,
            "✅ Membership verified. You may now use the bot. Send /start or retry your command.",
            InlineKeyboardMarkup([[InlineKeyboardButton("Begin", callback_data='start_battle')]]),
        )
        return

    if not is_admin(query.from_user.id):
        await query.answer("Admin access required.", show_alert=True)
        return
    try:
        if data == 'admin:dashboard':
            await query.answer()
            await _show_admin_dashboard(update, context, edit=True)
        elif data == 'admin:commands':
            await query.answer()
            await _show_admin_commands(update, context)
        elif data == 'fj:manage':
            context.user_data.pop('force_join_config_slot', None)
            context.user_data.pop('force_join_pending_chat', None)
            await query.answer()
            await _show_force_join_dashboard(update, context)
        elif data.startswith('fj:slot:'):
            context.user_data.pop('force_join_config_slot', None)
            context.user_data.pop('force_join_pending_chat', None)
            number = validate_slot_number(data.split(':')[2])
            await query.answer()
            await _show_force_join_slot(update, context, number)
        elif data.startswith('fj:configure:'):
            number = validate_slot_number(data.split(':')[2])
            context.user_data['force_join_config_slot'] = number
            context.user_data.pop('force_join_pending_chat', None)
            await query.answer()
            await _edit_or_reply(
                query,
                f"Configure force-join slot {number}. Send `@channel | https://t.me/invite | Display name` or a numeric chat ID. "
                "Public channels can omit the invite URL. You may also forward a channel post; private channels will need an invite link.",
                InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data='fj:manage')]]),
            )
        elif data.startswith('fj:toggle:'):
            _, _, raw_number, token = data.split(':', 3)
            number = validate_slot_number(raw_number)
            if not _consume_force_join_confirmation(context, f'toggle:{number}', token):
                await query.answer("This slot action is stale. Reopen the slot menu.", show_alert=True)
                return
            slot = next(item for item in db.get_force_join_slots() if int(item['slot']) == number)
            if slot.get('chat_id') is None:
                await query.answer("Configure this slot first.", show_alert=True)
                return
            enabled = not bool(slot.get('enabled'))
            if not db.set_force_join_slot_enabled(number, enabled):
                raise RuntimeError("The requested slot could not be updated.")
            context.application.bot_data.pop('force_join_cache', None)
            await query.answer("Slot enabled." if enabled else "Slot disabled.")
            await _show_force_join_slot(update, context, number)
        elif data == 'fj:enable_all':
            await query.answer()
            token = _issue_force_join_confirmation(context, 'enable_all')
            await _edit_or_reply(
                query,
                "Enable every configured force-join slot? New and existing non-admin users will need to join all enabled communities.",
                InlineKeyboardMarkup([
                    [InlineKeyboardButton("Confirm Enable All", callback_data=f'fj:confirm:enable_all:{token}')],
                    [InlineKeyboardButton("Cancel", callback_data='fj:manage')],
                ]),
            )
        elif data.startswith('fj:confirm:enable_all:'):
            token = data.rsplit(':', 1)[-1]
            if not _consume_force_join_confirmation(context, 'enable_all', token):
                await query.answer("This confirmation expired. Reopen the admin panel.", show_alert=True)
                return
            changed = db.set_all_force_join_slots_enabled(True)
            context.application.bot_data.pop('force_join_cache', None)
            await query.answer(f"Enabled {changed} configured slot(s).")
            await _show_force_join_dashboard(update, context, notice=f"Enabled {changed} configured slot(s).")
        elif data == 'fj:disable_all':
            await query.answer()
            token = _issue_force_join_confirmation(context, 'disable_all')
            await _edit_or_reply(
                query,
                "Disable membership checks for every configured community?",
                InlineKeyboardMarkup([
                    [InlineKeyboardButton("Confirm Disable All", callback_data=f'fj:confirm:disable_all:{token}')],
                    [InlineKeyboardButton("Cancel", callback_data='fj:manage')],
                ]),
            )
        elif data.startswith('fj:confirm:disable_all:'):
            token = data.rsplit(':', 1)[-1]
            if not _consume_force_join_confirmation(context, 'disable_all', token):
                await query.answer("This confirmation expired. Reopen the admin panel.", show_alert=True)
                return
            changed = db.set_all_force_join_slots_enabled(False)
            context.application.bot_data.pop('force_join_cache', None)
            await query.answer(f"Disabled {changed} configured slot(s).")
            await _show_force_join_dashboard(update, context, notice=f"Disabled {changed} configured slot(s).")
        elif data.startswith('fj:clear:'):
            number = validate_slot_number(data.split(':')[2])
            await query.answer()
            token = _issue_force_join_confirmation(context, f'clear:{number}')
            await _edit_or_reply(
                query,
                f"Clear slot {number}? This removes only that slot's saved channel settings.",
                InlineKeyboardMarkup([
                    [InlineKeyboardButton("Confirm Clear", callback_data=f'fj:confirm:clear:{number}:{token}')],
                    [InlineKeyboardButton("Cancel", callback_data=f'fj:slot:{number}')],
                ]),
            )
        elif data.startswith('fj:confirm:clear:'):
            _, _, _, raw_number, token = data.split(':', 4)
            number = validate_slot_number(raw_number)
            if not _consume_force_join_confirmation(context, f'clear:{number}', token):
                await query.answer("This confirmation expired. Reopen the admin panel.", show_alert=True)
                return
            if not db.clear_force_join_slot(number):
                raise RuntimeError("The requested slot was not cleared.")
            context.application.bot_data.pop('force_join_cache', None)
            context.user_data.pop('force_join_config_slot', None)
            context.user_data.pop('force_join_pending_chat', None)
            await query.answer("Slot cleared.")
            await _show_force_join_dashboard(update, context, notice=f"Slot {number} cleared.")
        else:
            await query.answer("This admin action is no longer available.", show_alert=True)
    except (ValueError, IndexError, StopIteration):
        await query.answer("Invalid or stale force-join action. Reopen the admin panel.", show_alert=True)
    except Exception as exc:
        logger.exception("Force-join admin callback failed (%s)", type(exc).__name__)
        try:
            await query.answer("Could not complete this action. Check the database and retry.", show_alert=True)
        except Exception:
            pass


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.effective_message.reply_text("⛔ **Admin access required.**", parse_mode='Markdown')
        return

    if not context.args:
        await _show_admin_dashboard(update, context)
        return

    sub = context.args[0].lower()

    if sub in ('help', 'commands'):
        await _show_admin_commands(update, context)
        return

    if sub in ('forcejoin', 'force-join'):
        await _show_force_join_dashboard(update, context, edit=False)
        return

    if sub in ('endbattle', 'endbattles'):
        await adminendbattle_command(update, context)
        return

    if sub in ('unban', 'adminunban'):
        await adminunban_command(update, context)
        return

    if sub in ('transferprogress', 'transfer'):
        target_args = [arg for arg in context.args[1:] if arg.lower() not in ('to', 'from')]
        if len(target_args) < 2:
            await update.effective_message.reply_text(
                "Usage: `/admin transferprogress @source @destination`", parse_mode='Markdown')
            return
        source = _resolve_admin_player(update, target_args[0])
        destination = _resolve_admin_player(update, target_args[1])
        if not source or not destination:
            await update.effective_message.reply_text("❌ Both source and destination players must exist.")
            return
        if db.transfer_progress(source['user_id'], destination['user_id']):
            await update.effective_message.reply_text(
                f"✅ Progress transferred from @{source.get('username') or source['display_name']} "
                f"to @{destination.get('username') or destination['display_name']}. "
                "Destination identity was preserved.")
        else:
            await update.effective_message.reply_text("❌ Progress transfer failed.")
        return

    if sub == "faction":
        if len(context.args) < 3:
            await update.effective_message.reply_text(
                "Usage: `/admin faction @user Sorcerer|Curse`",
                parse_mode='Markdown'
            )
            return
        target = db.get_user_by_username(context.args[1].lstrip("@"))
        faction = context.args[2].capitalize()
        if not target:
            await update.effective_message.reply_text("❌ Player not found.")
            return
        if faction not in ("Sorcerer", "Curse"):
            await update.effective_message.reply_text("❌ Faction must be Sorcerer or Curse.")
            return
        db.set_faction(target["user_id"], faction)
        await update.effective_message.reply_text(
            f"✅ {target.get('display_name') or target.get('username')} is now assigned to {faction}."
        )
        return

    if sub == 'recalc':
        if len(context.args) < 2:
            await update.effective_message.reply_text(
                "⚠️ Usage: `/admin recalc all` or `/admin recalc @user`",
                parse_mode='Markdown'
            )
            return

        target_arg = context.args[1]

        if target_arg.lower() == 'all':
            msg = await update.effective_message.reply_text("⏳ Recalculating all player stats...")
            players = db.get_all_players()
            count = sum(1 for p in players if db.recalc_player(p['user_id']))
            await msg.edit_text(
                f"✅ **Recalc complete!**\n🔄 Recalculated **{count}** player(s).",
                parse_mode='Markdown'
            )
        else:
            target_username = target_arg.replace('@', '')
            target = db.get_user_by_username(target_username)
            if not target:
                message = update.effective_message
                if message and message.entities:
                    for entity in message.entities:
                        if entity.type == 'text_mention' and entity.user:
                            target = db.get_player(entity.user.id)
                            break
            if not target:
                await update.effective_message.reply_text(f"❌ User @{target_username} not found!")
                return
            if db.recalc_player(target['user_id']):
                updated = db.get_player(target['user_id'])
                await update.effective_message.reply_text(
                    f"✅ **Recalculated @{target.get('username') or target['display_name']}**\n\n"
                    f"⚔️ ATK: {updated['attack']} | 🛡️ DEF: {updated['defense']} | 💨 SPD: {updated['speed']}\n"
                    f"❤️ HP: {updated['hp']}/{updated['max_hp']} | "
                    f"⚡ CE: {updated['cursed_energy']}/{updated['max_cursed_energy']}",
                    parse_mode='Markdown'
                )
            else:
                await update.effective_message.reply_text("❌ Recalculation failed.")


# ═══════════════════════════════════════════════════════════════
# OWNER COMMANDS  (dot prefix)
# ═══════════════════════════════════════════════════════════════

async def addadmin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Grant admin-command access; only the configured owner may use this."""
    if not is_owner(update.effective_user.id):
        return
    parts = (update.effective_message.text or '').split()
    if len(parts) < 2:
        await update.effective_message.reply_text("⚠️ Usage: `.addadmin @user`", parse_mode='Markdown')
        return
    target = _resolve_admin_player(update, parts[1])
    if not target:
        await update.effective_message.reply_text(f"❌ User `{parts[1]}` was not found. They must use /start first.", parse_mode='Markdown')
        return
    target_id = int(target['user_id'])
    db.add_admin(target_id, update.effective_user.id)
    ADMIN_IDS.add(target_id)
    label = target.get('username') or target.get('display_name') or str(target_id)
    await update.effective_message.reply_text(
        f"✅ @{label} is now a bot administrator. They can use admin commands only.")


async def deleteclan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner-only permanent clan deletion; members are returned to no clan."""
    if not is_owner(update.effective_user.id):
        return
    raw_parts = (update.effective_message.text or '').split()
    clan_args = list(context.args or [])
    if not clan_args:
        if raw_parts and raw_parts[0].casefold() == '.clan':
            clan_args = raw_parts[2:]
        else:
            clan_args = raw_parts[1:]
    if not clan_args:
        await update.effective_message.reply_text("Usage: `.clan delete <clan name>`")
        return
    clan_name = ' '.join(clan_args).strip()
    clans = db.get_clans()
    target = next((c for c in clans if c['clan_key'].casefold() == clan_name.casefold()), None)
    if not target:
        target = next((c for c in clans if c['name'].casefold() == clan_name.casefold()), None)
    if not target:
        await update.effective_message.reply_text("❌ Clan not found. Use `/clan status` to verify its name.")
        return
    db.delete_clan(target['clan_key'])
    expansion.clans.pop(target['clan_key'], None)
    await update.effective_message.reply_text(
        f"✅ Clan **{target['name']}** deleted. Its members were not deleted.", parse_mode='Markdown')


async def owner_clan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner dot-command alias: `.clan delete <clan name>`."""
    parts = (update.effective_message.text or '').split()
    if len(parts) < 3 or parts[1].casefold() != 'delete':
        await update.effective_message.reply_text("Usage: `.clan delete <clan name>`")
        return
    context.args = parts[2:]
    await deleteclan_command(update, context)


async def addyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ `.addyen @user <amount>`")
        return
    username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    new_bal = db.add_yen(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"✅ Added ¥{format_yen(amount)} to @{username}\n💰 New balance: ¥{format_yen(new_bal)}"
    )


async def removeyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ `.removeyen @user <amount>`")
        return
    username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    new_bal = db.remove_yen(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"✅ Removed ¥{format_yen(amount)} from @{username}\n💰 New balance: ¥{format_yen(new_bal)}"
    )


async def setrank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ `.setrank @user <rank>`")
        return
    username = parts[1].replace('@', '')
    rank = ' '.join(parts[2:])
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    db.set_rank(target['user_id'], rank)
    await update.effective_message.reply_text(
        f"✅ Set @{username}'s rank to **{rank}**", parse_mode='Markdown'
    )


async def removerank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 2:
        await update.effective_message.reply_text("⚠️ `.removerank @user`")
        return
    username = parts[1].replace('@', '')
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    rank_order = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
    try:
        idx = rank_order.index(target['rank'])
    except ValueError:
        await update.effective_message.reply_text(f"❌ Invalid rank: {target['rank']}")
        return
    if idx == 0:
        await update.effective_message.reply_text(f"❌ @{username} is already at Grade 4!")
        return
    new_rank = rank_order[idx - 1]
    db.set_rank(target['user_id'], new_rank)
    await update.effective_message.reply_text(
        f"✅ @{username}: {target['rank']} → {new_rank}", parse_mode='Markdown'
    )


async def addlevel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ `.addlevel @user <amount>`")
        return
    username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    old_level = target['level']
    new_level = db.add_level(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"✅ **Level added to @{username}**\n⭐ Level: {old_level} → {new_level}",
        parse_mode='Markdown'
    )


async def removelevel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ `.removelevel @user <amount>`")
        return
    username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    old_level = target['level']
    new_level = db.remove_level(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"✅ **Level removed from @{username}**\n⭐ Level: {old_level} → {new_level}",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# /debug — OWNER-ONLY DIAGNOSTIC COMMAND
# ═══════════════════════════════════════════════════════════════

async def debug_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    /debug  — Owner-only full diagnostic.

    Sections produced:
      1. Database connectivity & table row counts
      2. Player scan — validates every player record, reports / auto-repairs bad state
      3. Active battle audit — lists every live PvP battle and flags stuck ones
         (no moves submitted for 5+ minutes, or a pending move with no opponent move)
      4. Battle lock sweep — force-finishes genuinely stale battles
      5. Battle simulation — runs a headless PvP sim between two real players
         (or falls back to synthetic players) so damage / CE formulas can be spot-checked
      6. Game integrity checks — verifies character roster, technique table, shop items
      7. Summary & recommendations
    """
    if not is_owner(update.effective_user.id):
        return  # silently refuse — no leak of diagnostic info

    msg = await update.effective_message.reply_text(
        "🔍 *Running diagnostics…*\n_This may take a moment._",
        parse_mode='Markdown'
    )

    lines: list[str] = []
    separator = "─" * 28

    # ── Helper ─────────────────────────────────────────────────
    def section(title: str):
        lines.append(f"\n{separator}")
        lines.append(f"🧪 **{title}**")
        lines.append(separator)

    def ok(text: str):   lines.append(f"✅ {text}")
    def warn(text: str): lines.append(f"⚠️ {text}")
    def err(text: str):  lines.append(f"❌ {text}")
    def info(text: str): lines.append(f"ℹ️ {text}")

    # ─────────────────────────────────────────────────────────
    # 1. DATABASE CONNECTIVITY
    # ─────────────────────────────────────────────────────────
    section("DATABASE CONNECTIVITY")
    try:
        alive = db.verify_db_connection()
        if alive:
            ok("PostgreSQL connection: OK")
        else:
            err("PostgreSQL connection: FAILED")
    except Exception as exc:
        err(f"DB connection check raised: {exc}")
        alive = False

    if alive:
        try:
            counts = db.get_db_table_counts()
            for table, count in counts.items():
                if isinstance(count, str):
                    err(f"Table '{table}': {count}")
                else:
                    ok(f"Table '{table}': {count} rows")
        except Exception as exc:
            err(f"Table count query failed: {exc}")

    # ─────────────────────────────────────────────────────────
    # 2. PLAYER RECORD VALIDATION
    # ─────────────────────────────────────────────────────────
    section("PLAYER VALIDATION")
    try:
        all_players = db.get_all_players()
        info(f"Total registered players: {len(all_players)}")
        total_issues = 0
        total_repaired = 0
        bad_players: list[str] = []

        for p in all_players:
            report = db.validate_and_repair_player(p)
            if report['issues']:
                total_issues += len(report['issues'])
                pname = p.get('username') or p.get('display_name') or str(p['user_id'])
                bad_players.append(pname)
                for issue in report['issues']:
                    warn(f"  @{pname}: {issue}")
            if report['repaired']:
                total_repaired += len(report['repaired'])
                pname = p.get('username') or p.get('display_name') or str(p['user_id'])
                for fix in report['repaired']:
                    ok(f"  @{pname}: AUTO-FIXED → {fix}")

        if total_issues == 0:
            ok(f"All {len(all_players)} player records are valid.")
        else:
            warn(f"{total_issues} issue(s) found across {len(bad_players)} player(s); "
                 f"{total_repaired} auto-repaired.")
    except Exception as exc:
        err(f"Player scan failed: {exc}")
        all_players = []

    # ─────────────────────────────────────────────────────────
    # 3. ACTIVE PVP BATTLE AUDIT
    # ─────────────────────────────────────────────────────────
    section("ACTIVE PVP BATTLE AUDIT")
    try:
        active_battles = db.get_all_active_pvp_battles()
        info(f"Active PvP battles in DB: {len(active_battles)}")

        from datetime import datetime as _dt
        now_ts = _dt.now()
        stuck_ids: list[int] = []

        for battle in active_battles:
            bid    = battle['battle_id']
            p1_id  = battle['player1_id']
            p2_id  = battle['player2_id']
            p1_mv  = battle.get('p1_move')
            p2_mv  = battle.get('p2_move')
            rnd    = battle.get('round', 1)
            chat   = battle.get('chat_id')
            age_s  = None
            try:
                created = _dt.fromisoformat(str(battle['created_at']))
                age_s = (now_ts - created).total_seconds()
            except Exception:
                pass

            age_str = f"{int(age_s // 60)}m ago" if age_s is not None else "unknown age"
            info(f"  Battle #{bid} | Chat {chat} | R{rnd} | "
                 f"P1={p1_id}({p1_mv or 'pending'}) vs P2={p2_id}({p2_mv or 'pending'}) "
                 f"| {age_str}")

            # Flag as stuck if older than 2 hours
            if age_s is not None and age_s > 7200:
                warn(f"  ↳ Battle #{bid} is STALE (> 2 h old) — scheduled for cleanup")
                stuck_ids.append(bid)
            # Flag asymmetric lock: one player has a move set but the other doesn't, long wait
            elif age_s is not None and age_s > 300 and bool(p1_mv) != bool(p2_mv):
                warn(f"  ↳ Battle #{bid} has asymmetric move lock (possible Domain Expansion lock)")
                stuck_ids.append(bid)

        if not active_battles:
            ok("No active PvP battles — clean state.")
        elif not stuck_ids:
            ok(f"All {len(active_battles)} active battle(s) appear healthy.")
    except Exception as exc:
        err(f"Battle audit failed: {exc}")
        active_battles = []
        stuck_ids = []

    # ─────────────────────────────────────────────────────────
    # 4. BATTLE LOCK SWEEP (auto-repair)
    # ─────────────────────────────────────────────────────────
    section("BATTLE LOCK SWEEP")
    try:
        swept = db.cleanup_stale_battles()
        if swept > 0:
            ok(f"Force-finished {swept} stale battle(s) older than 2 h.")
        else:
            ok("No battles needed force-finishing — all are within the 2 h window.")
    except Exception as exc:
        err(f"Battle cleanup failed: {exc}")

    # ─────────────────────────────────────────────────────────
    # 5. BATTLE SIMULATION
    # ─────────────────────────────────────────────────────────
    section("BATTLE SIMULATION")
    try:
        # Pick two real players with characters if available, else synthesize
        sim_players = [p for p in all_players if p.get('character_id') and p.get('hp', 0) > 0]
        if len(sim_players) >= 2:
            import random as _rand
            a, b = _rand.sample(sim_players[:10], 2)
            info(f"Simulating: {a.get('display_name','P1')} vs {b.get('display_name','P2')}")
        else:
            a = {'user_id': 99991, 'display_name': 'SyntheticA',
                 'character_id': 1, 'hp': 120, 'max_hp': 120,
                 'cursed_energy': 80, 'max_cursed_energy': 80,
                 'attack': 85, 'defense': 70, 'speed': 95}
            b = {'user_id': 99992, 'display_name': 'SyntheticB',
                 'character_id': 5, 'hp': 210, 'max_hp': 210,
                 'cursed_energy': 210, 'max_cursed_energy': 210,
                 'attack': 155, 'defense': 125, 'speed': 135}
            info("No two real players with characters — using synthetic data.")

        char_a = db.get_character(a['character_id'])
        char_b = db.get_character(b['character_id'])

        if not char_a or not char_b:
            warn("Could not load characters for simulation — skipped.")
        else:
            # Headless simulation uses the live damage/passive/cap pipeline.
            def _sim_damage(attacker: dict, defender: dict, dmg_mult: float,
                            name: str = 'Basic Attack', domain: bool = False,
                            round_number: int = 1) -> int:
                return _calculate_move_damage(
                    attacker, defender,
                    {'name': name, 'damage_multiplier': dmg_mult,
                     'ultimate_domain': domain,
                     'damage_cap_ratio': DOMAIN_DAMAGE_CAP_RATIO if domain else DEFAULT_DAMAGE_CAP_RATIO},
                    defender.get('max_hp', defender.get('hp', 1)), round_number)

            a_atk = char_a['attacks'][0] if char_a.get('attacks') else None
            b_atk = char_b['attacks'][0] if char_b.get('attacks') else None

            if a_atk:
                dmg_a = _sim_damage(a, b, a_atk.get('dmg_mult', 2.0), a_atk.get('name', 'Attack'))
                ok(f"  {a['display_name']} → '{a_atk['name']}' deals ~{dmg_a} dmg to {b['display_name']}")
            if b_atk:
                dmg_b = _sim_damage(b, a, b_atk.get('dmg_mult', 2.0), b_atk.get('name', 'Attack'))
                ok(f"  {b['display_name']} → '{b_atk['name']}' deals ~{dmg_b} dmg to {a['display_name']}")

            # Check domain expansion attacks specifically
            for char, player in [(char_a, a), (char_b, b)]:
                for atk in (char.get('attacks') or []):
                    if 'domain' in atk['name'].lower() or 'expansion' in atk['name'].lower():
                        de_dmg = _sim_damage(player, b if player is a else a,
                                             atk.get('dmg_mult', 3.5), atk.get('name', 'Domain'), True)
                        ok(f"  Domain: '{atk['name']}' → ~{de_dmg} dmg (CE cost {atk.get('ce_cost','?')})")

            # Multi-round simulation
            hp_a, hp_b = a['hp'], b['hp']
            ce_a, ce_b = a.get('cursed_energy', 50), b.get('cursed_energy', 50)
            attacks_a = char_a.get('attacks', []) or []
            attacks_b = char_b.get('attacks', []) or []
            if not attacks_a:
                attacks_a = [{'name': 'Basic Attack', 'ce_cost': 10, 'dmg_mult': 1.5}]
            if not attacks_b:
                attacks_b = [{'name': 'Basic Attack', 'ce_cost': 10, 'dmg_mult': 1.5}]

            sim_rounds = 0
            max_rounds = 20
            while hp_a > 0 and hp_b > 0 and sim_rounds < max_rounds:
                sim_rounds += 1
                # Pick best affordable attack for each
                def _best_atk(attacks, ce):
                    affordable = [x for x in attacks if x.get('ce_cost', 0) <= ce]
                    if not affordable:
                        return {'name': 'Exhausted Strike', 'ce_cost': 0, 'dmg_mult': 1.0}
                    return max(affordable, key=lambda x: x.get('dmg_mult', 1.0))

                atk_a = _best_atk(attacks_a, ce_a)
                atk_b = _best_atk(attacks_b, ce_b)
                d_a_to_b = _sim_damage(a, b, atk_a['dmg_mult'], atk_a.get('name', 'Attack'),
                                        _is_domain_move_name(atk_a.get('name')), sim_rounds)
                d_b_to_a = _sim_damage(b, a, atk_b['dmg_mult'], atk_b.get('name', 'Attack'),
                                        _is_domain_move_name(atk_b.get('name')), sim_rounds)
                hp_b = max(0, hp_b - d_a_to_b)
                hp_a = max(0, hp_a - d_b_to_a)
                ce_a = max(0, ce_a - atk_a.get('ce_cost', 0))
                ce_b = max(0, ce_b - atk_b.get('ce_cost', 0))
                # CE regen (5/round)
                ce_a = min(a.get('max_cursed_energy', 80), ce_a + 5)
                ce_b = min(b.get('max_cursed_energy', 80), ce_b + 5)

            if hp_a > 0 and hp_b <= 0:
                winner = a['display_name']
                loser  = b['display_name']
            elif hp_b > 0 and hp_a <= 0:
                winner = b['display_name']
                loser  = a['display_name']
            else:
                winner = loser = None

            if winner:
                ok(f"  Sim concluded in {sim_rounds} round(s): **{winner}** defeated {loser}")
                ok(f"  Survivor HP: {max(hp_a, hp_b)} | Damage formula: VALIDATED ✓")
            else:
                warn(f"  Sim hit {max_rounds}-round cap — draw / infinite loop possible")
                warn("  Check CE regen vs CE cost balance.")
    except Exception as exc:
        err(f"Battle simulation crashed: {exc}")

    # ─────────────────────────────────────────────────────────
    # GEMINI AI REVIEW (optional; deterministic diagnostics remain authoritative)
    # ─────────────────────────────────────────────────────────
    try:
        ai_review = analyze_diagnostic("\n".join(lines))
        if ai_review:
            apply_review_to_diagnostic(lines, ai_review)
        else:
            info(apply_review_to_diagnostic(lines, None) or lines.pop())
    except Exception:
        info("Gemini AI review failed safely; deterministic diagnostics were retained.")

    # ─────────────────────────────────────────────────────────
    # 6. GAME INTEGRITY CHECKS
    # ─────────────────────────────────────────────────────────
    section("GAME INTEGRITY")
    try:
        chars = db.get_all_characters()
        if chars:
            ok(f"Characters loaded: {len(chars)}")
            no_attacks = [c['name'] for c in chars if not c.get('attacks')]
            if no_attacks:
                warn(f"Characters with no attacks: {', '.join(no_attacks)}")
            else:
                ok("All characters have attack lists.")
        else:
            err("No characters in DB — seed data may not have run!")

        techs = db.get_all_techniques()
        ok(f"Techniques in DB: {len(techs)}")

        items = db.get_shop_items()
        ok(f"Shop items in DB: {len(items)}")

        # Verify equipped characters for all players are valid
        orphan_chars = 0
        for p in all_players:
            cid = p.get('character_id')
            if cid is not None:
                c = db.get_character(cid)
                if not c:
                    orphan_chars += 1
                    warn(f"  Player {p.get('username') or p['user_id']} has orphaned character_id={cid}")
        if orphan_chars == 0:
            ok("No orphaned character references found.")
    except Exception as exc:
        err(f"Integrity check failed: {exc}")

    # ─────────────────────────────────────────────────────────
    # 7. SUMMARY
    # ─────────────────────────────────────────────────────────
    section("SUMMARY & RECOMMENDATIONS")

    warn_lines = [l for l in lines if l.startswith("⚠️")]
    err_lines  = [l for l in lines if l.startswith("❌")]

    if not err_lines and not warn_lines:
        ok("System is healthy — no issues detected.")
    else:
        if err_lines:
            err(f"{len(err_lines)} error(s) require attention.")
        if warn_lines:
            warn(f"{len(warn_lines)} warning(s) were found (some may have been auto-repaired).")

    info("Auto-repairs applied where possible (player fields, stale battles).")
    info("Use /flee to manually reset your own battle state.")
    info("Owner dot-commands: .addyen .addlevel .setrank etc.")
    info(f"Active stale battle(s) swept: see section 4 above.")

    # ─────────────────────────────────────────────────────────
    # OUTPUT — split into chunks to stay under Telegram's 4096-char limit
    # ─────────────────────────────────────────────────────────
    full_report = "\n".join(lines)
    chunk_size = 3800
    chunks = [full_report[i:i + chunk_size] for i in range(0, len(full_report), chunk_size)]

    try:
        await msg.delete()
    except Exception:
        pass

    header = (
        "🛠️ **JJK BOT — DIAGNOSTIC REPORT**\n"
        f"_Owner-only  •  {len(all_players)} players  •  {len(active_battles)} active battles_\n"
    )
    for idx, chunk in enumerate(chunks):
        prefix = header if idx == 0 else f"_(continued {idx+1}/{len(chunks)})_\n"
        try:
            await update.effective_message.reply_text(
                prefix + chunk,
                parse_mode='Markdown'
            )
        except Exception:
            # Markdown parse error fallback — send as plain text
            await update.effective_message.reply_text(prefix + chunk)


# ═══════════════════════════════════════════════════════════════
# CALLBACK HANDLERS
# ═══════════════════════════════════════════════════════════════

async def _dispatch_button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data

    if data.startswith(('fj:', 'admin:')):
        await force_join_callback(update, context)
        return

    # NOTE: do NOT call query.answer() here — sub-handlers call it themselves
    # so they can pass show_alert messages. Answering upfront blocks that.

    if data == 'noop' or data == 'chars_noop':
        await query.answer()
        return
    elif data.startswith('nav:'):
        if not query.message or getattr(query.message.chat, 'type', None) != 'private':
            await query.answer("Open a private chat with the bot to use personal navigation.", show_alert=True)
            return
        await query.answer()
        context.args = []
        destination = data.split(':', 1)[1]
        if destination == 'home':
            await start_command(update, context)
        elif destination == 'characters':
            await characters_command(update, context)
        elif destination == 'shop':
            await shop_command(update, context)
        elif destination == 'profile':
            await profile_command(update, context)
        else:
            await query.answer("That screen is unavailable.", show_alert=True)
    elif data.startswith('battle:'):
        if not query.message or getattr(query.message.chat, 'type', None) != 'private':
            await query.answer("Battle quick actions are available in your private chat.", show_alert=True)
            return
        await query.answer()
        action = data.split(':', 1)[1]
        if action == 'attack':
            context.args = ['attack']
            await attack_command(update, context)
        elif action == 'moves':
            context.args = []
            await attack_command(update, context)
        elif action == 'flee':
            context.args = []
            await flee_command(update, context)
    elif data == 'choose_char':
        await query.answer()
        context.args = []
        await characters_command(update, context)
    elif data == 'start_battle':
        await query.answer()
        context.args = []
        await battle_command(update, context)
    elif data == 'missions':
        await query.answer()
        context.args = []
        await missions_command(update, context)
    elif data.startswith('chars_page_'):
        # characters_page_callback calls its own query.answer()
        await characters_page_callback(update, context)
    elif data.startswith('select_char_'):
        # select_character calls its own query.answer()
        char_id = int(data.split('_')[2])
        await select_character(update, context, char_id)
    elif data.startswith('buy_'):
        # handle_purchase calls its own query.answer()
        item_id = int(data.split('_')[1])
        await handle_purchase(update, context, item_id)
    elif data.startswith('pvp_accept_'):
        parts = data.split('_')
        challenger_id = int(parts[2])
        opponent_id = int(parts[3]) if len(parts) > 3 else query.from_user.id
        await handle_pvp_accept(update, context, challenger_id, opponent_id)
    elif data.startswith('pvp_decline_'):
        parts = data.split('_')
        challenger_id = int(parts[2]) if len(parts) > 2 else 0
        opponent_id = int(parts[3]) if len(parts) > 3 else 0
        await handle_pvp_decline(update, context, challenger_id, opponent_id)
    elif data.startswith('help_page_'):
        page = int(data.split('_')[2])
        page = max(0, min(page, len(HELP_PAGES) - 1))
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"help_page_{page - 1}"))
        nav.append(InlineKeyboardButton(f"{page+1}/{len(HELP_PAGES)}", callback_data="noop"))
        if page < len(HELP_PAGES) - 1:
            nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"help_page_{page + 1}"))
        keyboard = InlineKeyboardMarkup([nav]) if nav else None
        await query.answer()
        try:
            await query.edit_message_text(HELP_PAGES[page], reply_markup=keyboard, parse_mode='Markdown')
        except Exception as exc:
            logger.warning("Help page edit failed (%s); sending a replacement card", type(exc).__name__)
            if query.message:
                await query.message.reply_text(
                    HELP_PAGES[page], reply_markup=keyboard, parse_mode='Markdown'
                )
    elif data.startswith('shop_page_'):
        await query.answer()
        page = int(data.split('_')[2])
        context.args = [str(page + 1)]
        await shop_command(update, context)
    elif data.startswith('inv_page_'):
        parts = data.split('_')
        owner_id = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else None
        if owner_id != query.from_user.id:
            await query.answer("This inventory page belongs to another player. Use /inventory to open yours.", show_alert=True)
            return
        await query.answer()
        page = int(parts[2])
        context.args = [str(page + 1)]
        await inventory_command(update, context, edit_from_callback=True)
    elif data.startswith('gear_page_'):
        parts = data.split('_')
        owner_id = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else None
        if owner_id != query.from_user.id:
            await query.answer("This gear page belongs to another player. Use /gear to open yours.", show_alert=True)
            return
        await query.answer()
        page = int(parts[2])
        context.args = [str(page + 1)]
        await gear_command(update, context)
    elif data.startswith('tech_page_'):
        parts = data.split('_')
        owner_id = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else None
        if owner_id != query.from_user.id:
            await query.answer("This techniques page belongs to another player. Use /techniques to open yours.", show_alert=True)
            return
        await query.answer()
        context.args = [str(int(parts[2]) + 1)]
        await techniques_command(update, context)
    else:
        await query.answer()


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Dispatch callbacks and clear Telegram's pending button spinner on errors."""
    query = getattr(update, 'callback_query', None)
    try:
        await _dispatch_button_callback(update, context)
    except Exception as exc:
        logger.exception("Callback action failed (%s)", type(exc).__name__)
        if query:
            try:
                await query.answer("That action could not be completed. Please try again.", show_alert=True)
            except Exception:
                # A sub-handler may already have answered before its failure.
                pass


async def select_character(update: Update, context: ContextTypes.DEFAULT_TYPE, char_id: int):
    query = update.callback_query
    user = query.from_user
    character = db.get_character(char_id)
    player = db.get_player(user.id)

    if not character:
        await query.answer("❌ Character not found!", show_alert=True)
        return
    if not player:
        player = db.get_or_create_player(user.id, user.username, user.first_name)

    result = db.purchase_character(user.id, char_id)
    if not result.get("ok"):
        if result.get("reason") == "funds":
            await query.answer(
                f"❌ Not enough yen! Need ¥{format_yen(result['price'])}", show_alert=True
            )
        else:
            await query.answer("❌ Character purchase failed.", show_alert=True)
        return
    try:
        db.recalc_player(user.id)
        reapply_artifacts = getattr(db, '_reapply_artifact_bonuses', None)
        if reapply_artifacts:
            reapply_artifacts(user.id)
    except Exception as exc:
        logger.warning("Character selected but stat synchronization failed (%s)", type(exc).__name__)
    attacks = _non_domain_attacks(character)
    atk_list = "\n".join(f"  {a['num']}. {a['name']}" for a in attacks)

    caption = (
        f"{'⚡ **Character Equipped!**' if result.get('owned') else '✅ **Character Purchased Permanently!**'}\n\n"
        f"🎭 *{character['name']}*\n"
        f"💬 \"{character['quote']}\"\n\n"
        f"🔮 **Signature:** {character['technique']}\n"
        f"⚔️ ATK: {character['attack']} | 🛡️ DEF: {character['defense']} | 💨 SPD: {character['speed']}\n\n"
        f"⚔️ **Attacks:**\n{atk_list}\n\n"
        f"💰 *Remaining Yen:* ¥{format_yen(result['remaining'])}\n"
        f"🎒 It is now in your permanent Character Inventory."
    )

    chat = getattr(getattr(query, "message", None), "chat", None)
    if chat and getattr(chat, "type", None) != "private":
        try:
            await context.bot.send_message(chat_id=user.id, text=caption, parse_mode="Markdown")
        except Exception as exc:
            logger.info("Could not DM character-selection receipt (%s)", type(exc).__name__)
        await query.answer("Character updated. Open the bot privately for your details.")
        return
    await query.answer("Equipped" if result.get("owned") else "Purchased permanently")
    await _edit_or_send_card(update, caption)


async def handle_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE, item_id: int):
    query = update.callback_query
    user = query.from_user
    player = db.get_player(user.id)
    if not player:
        await query.answer("❌ Error!", show_alert=True)
        return
    result = db.purchase_shop_item(user.id, item_id)
    if not result.get("ok"):
        if result.get("reason") == "removed":
            await query.answer("This shop item has been removed.", show_alert=True)
        elif result.get("reason") == "funds":
            await query.answer(
                f"❌ Not enough yen! Need ¥{format_yen(result['price'])}", show_alert=True
            )
        else:
            await query.answer("❌ Purchase failed.", show_alert=True)
        return
    item = result["item"]
    text = (
        f"✅ **Purchased!**\n\n"
        f"🎒 *{item['name']}* added to your bag!\n"
        f"💡 {item.get('use_description', item['description'])}\n\n"
        f"💰 Remaining: ¥{format_yen(result['remaining'])}"
    )
    try:
        purchase_image = image_gen.generate_elixir_image(item, player=player, quantity=1)
    except Exception as exc:
        logger.warning("Purchase image failed (%s)", type(exc).__name__)
        purchase_image = None
    chat = getattr(getattr(query, "message", None), "chat", None)
    if chat and getattr(chat, "type", None) != "private":
        # A group catalog is shared. Never replace it with one buyer's balance
        # or remove the Buy controls other players still need.
        try:
            if purchase_image is not None:
                await context.bot.send_photo(
                    chat_id=user.id, photo=purchase_image, caption=text, parse_mode="Markdown"
                )
            else:
                await context.bot.send_message(chat_id=user.id, text=text, parse_mode="Markdown")
        except Exception as exc:
            logger.info("Could not DM shop receipt to buyer (%s)", type(exc).__name__)
        try:
            await query.answer("Purchase complete. Check your private chat or /wallet.")
        except Exception:
            pass
        return
    await query.answer()
    if purchase_image is not None:
        try:
            await query.edit_message_media(
                media=InputMediaPhoto(
                    media=purchase_image, caption=text, parse_mode="Markdown"
                ),
                reply_markup=None,
            )
            return
        except Exception as exc:
            logger.info("Purchase image update failed (%s); using Rich Message text", type(exc).__name__)
    await _edit_or_send_card(update, text)


async def handle_pvp_accept(update: Update, context: ContextTypes.DEFAULT_TYPE,
                            challenger_id: int, opponent_id: int):
    query = update.callback_query
    user = query.from_user
    chat = update.effective_chat

    if user.id != opponent_id:
        await query.answer("❌ This challenge isn't for you!", show_alert=True)
        return

    if context.user_data.get('pve_battle') or context.user_data.get('bot_battle'):
        await query.answer("Finish your current battle before accepting PvP.", show_alert=True)
        return
    if (not chat or db.get_active_pvp_battle(challenger_id, chat.id)
            or db.get_active_pvp_battle(opponent_id, chat.id)):
        await query.answer("One of the players is already in an active PvP battle.", show_alert=True)
        return

    challenger = db.get_player(challenger_id)
    opponent = db.get_player(opponent_id)

    if not challenger or not opponent:
        await query.answer()
        await _edit_or_send_card(update, "❌ One of the players is not registered!", parse_mode=None)
        return

    c_char = db.get_character(challenger['character_id']) if challenger['character_id'] else None
    o_char = db.get_character(opponent['character_id']) if opponent['character_id'] else None

    if not c_char or not o_char:
        await query.answer()
        await _edit_or_send_card(update, "❌ Both players need a character!", parse_mode=None)
        return

    await query.answer()

    first = challenger if challenger['speed'] >= opponent['speed'] else opponent
    first_tag = (f"@{challenger.get('username') or challenger['display_name']}"
                 if first['user_id'] == challenger_id
                 else f"@{opponent.get('username') or opponent['display_name']}")
    second_tag = (f"@{opponent.get('username') or opponent['display_name']}"
                  if first['user_id'] == challenger_id
                  else f"@{challenger.get('username') or challenger['display_name']}")

    battle_id = db.create_pvp_battle(
        chat_id=chat.id,
        player1_id=challenger_id,
        player2_id=opponent_id,
        p1_hp=challenger['hp'], p2_hp=opponent['hp'],
        p1_max_hp=challenger['max_hp'], p2_max_hp=opponent['max_hp'],
        p1_ce=challenger['cursed_energy'], p2_ce=opponent['cursed_energy'],
        p1_max_ce=challenger['max_cursed_energy'], p2_max_ce=opponent['max_cursed_energy'],
        first_attacker=first['user_id'],
    )

    c_tag = f"@{challenger.get('username') or challenger['display_name']}"
    o_tag = f"@{opponent.get('username') or opponent['display_name']}"

    battle_text = (
        f"⚔️ **BATTLE ACCEPTED!**\n\n"
        f"👤 {challenger['display_name']} ({c_char['name']})\n"
        f"❤️ {challenger['hp']}/{challenger['max_hp']} ⚔️ {challenger['attack']}\n\n"
        f"⚔️ **VS** ⚔️\n\n"
        f"👤 {opponent['display_name']} ({o_char['name']})\n"
        f"❤️ {opponent['hp']}/{opponent['max_hp']} ⚔️ {opponent['attack']}\n\n"
        f"{'━' * 22}\n"
        f"🌀 **ROUND 1 — FIGHT!**\n\n"
        f"⚡ {first_tag}, lock in your move!\n"
        f"⚡ {second_tag}, lock in your move!\n\n"
        f"📋 `/a` — see your moves\n"
        f"⚔️ `/a <move or number>` — lock in your attack"
    )

    try:
        battle_image = image_gen.generate_pvp_battle_display(
            challenger, opponent, c_char, o_char, turn=1
        )
        sent = await query.edit_message_media(
            media=InputMediaPhoto(
                media=battle_image, caption=_safe_telegram_caption(battle_text),
                parse_mode='Markdown',
            ),
            reply_markup=None,
        )
    except Exception as exc:
        logger.error("Accepted PvP battle image failed (%s)", type(exc).__name__)
        sent = await _edit_or_send_card(update, battle_text)
    message_id = getattr(sent, "message_id", None) or getattr(query.message, "message_id", None)
    if message_id:
        PVP_HUD_MESSAGES[battle_id] = {'chat_id': chat.id, 'message_id': message_id}


async def handle_pvp_decline(update: Update, context: ContextTypes.DEFAULT_TYPE,
                             challenger_id: int, opponent_id: int):
    query = update.callback_query
    if opponent_id <= 0 or challenger_id <= 0 or challenger_id == opponent_id:
        await query.answer("This challenge button is no longer valid.", show_alert=True)
        return
    if query.from_user.id != opponent_id:
        await query.answer("❌ This challenge isn't for you!", show_alert=True)
        return
    await query.answer()
    text = "❌ **Challenge Declined**\n\nThe opponent chose not to fight..."
    if getattr(getattr(query, "message", None), "photo", None):
        try:
            await query.edit_message_caption(
                caption=_safe_telegram_caption(text), parse_mode="Markdown", reply_markup=None
            )
            return
        except Exception:
            pass
    await _edit_or_send_card(update, text)


# ═══════════════════════════════════════════════════════════════
# ERROR HANDLER
# ═══════════════════════════════════════════════════════════════

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Update caused error {context.error}", exc_info=context.error)


# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════

def main():
    # Bot API Rich Messages render bot text and their callback controls together
    # inside each message bubble. RichMessageBot transparently falls back to
    # PTB's existing text/keyboard methods when Telegram or a client lacks support.
    application = Application.builder().bot(RichMessageBot(BOT_TOKEN)).build()

    # ── General commands ──────────────────────────────────────
    application.add_handler(build_web_conversation(db))
    application.add_handler(build_web_reset_handler(db))
    application.add_handler(CommandHandler("start", start_command))

    # Profile aliases: /profile and /p
    application.add_handler(CommandHandler(["profile", "p"], profile_command))

    # Stats aliases: /stats and /s
    application.add_handler(CommandHandler(["stats", "s"], stats_command))

    # Characters
    application.add_handler(CommandHandler("characters", characters_command))

    # Battle
    application.add_handler(CommandHandler("battle", battle_command))
    application.add_handler(CommandHandler("flee", flee_command))
    application.add_handler(CommandHandler("a", attack_command))

    # Challenge aliases: /ch and /challenge
    application.add_handler(CommandHandler(["ch", "challenge"], ch_command))
    application.add_handler(MessageHandler(
        filters.Regex(r"^/(?:[cC][hH]|[cC][hH][aA][lL][lL][eE][nN][gG][eE])(?:@[A-Za-z0-9_]+)?(?:\s|$)"),
        ch_command,
    ))

    # Shop & Economy
    application.add_handler(CommandHandler("shop", shop_command))
    application.add_handler(CommandHandler("buy", buy_command))
    application.add_handler(CommandHandler("missions", missions_command))
    application.add_handler(CommandHandler(["leaderboard", "lb"], leaderboard_command))
    application.add_handler(CommandHandler("listplayers", listplayers_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("daily", daily_command))
    application.add_handler(CommandHandler("heal", heal_command))
    application.add_handler(CommandHandler("energy", energy_command))
    application.add_handler(CommandHandler("wallet", build_wallet_command(db, image_gen, format_yen)))
    application.add_handler(CommandHandler("giveyen", giveyen_command))
    application.add_handler(CommandHandler("buyyen", buyyen_command))
    application.add_handler(CommandHandler("rank", rank_command))

    # Inventory aliases: /inventory, /bag, /inv
    application.add_handler(CommandHandler(["inventory", "bag", "inv"], inventory_command))

    # Techniques and equip/learn/use
    application.add_handler(CommandHandler("techniques", techniques_command))
    application.add_handler(CommandHandler("equip", equip_command))
    application.add_handler(CommandHandler("unequip", unequip_command))
    application.add_handler(CommandHandler("learn", learn_command))
    application.add_handler(CommandHandler("use", use_command))

    # Deep JJK expansion systems. These are additive and do not replace the
    # existing /a, /battle, /ch, /shop, inventory, or mission handlers.
    application.add_handler(CommandHandler("technique", technique_command))
    application.add_handler(CommandHandler("domain", domain_expansion_command))
    application.add_handler(CommandHandler("maximum", maximum_command))
    application.add_handler(CommandHandler("rct", rct_command))
    application.add_handler(CommandHandler("blackflash", black_flash_command))
    application.add_handler(CommandHandler("vow", vow_command))
    application.add_handler(CommandHandler("origin", origin_command))
    application.add_handler(CommandHandler("restriction", restriction_command))
    application.add_handler(CommandHandler("evolve", evolve_command))
    application.add_handler(CommandHandler("school", school_command))
    application.add_handler(CommandHandler("reputation", reputation_command))
    application.add_handler(CommandHandler("gear", gear_command))
    application.add_handler(CommandHandler("shikigami", shikigami_command))
    application.add_handler(CommandHandler("raid", raid_command))
    application.add_handler(CommandHandler("event", event_command))
    application.add_handler(CommandHandler("story", story_command))
    application.add_handler(CommandHandler("npc", npc_command))
    application.add_handler(CommandHandler(["quests", "extendedmissions"], extended_missions_command))
    application.add_handler(CommandHandler("clan", clan_command))
    application.add_handler(CommandHandler("craft", craft_command))
    application.add_handler(CommandHandler(["materials", "mats"], materials_command))
    application.add_handler(CommandHandler("enchant", enchant_command))
    application.add_handler(CommandHandler("market", market_command))
    application.add_handler(CommandHandler("culling", culling_command))
    application.add_handler(CommandHandler("prestige", prestige_command))
    application.add_handler(CommandHandler(["achievements", "titles", "collection"], collection_command))
    application.add_handler(CommandHandler("cosmetics", cosmetics_command))
    application.add_handler(CommandHandler("weather", weather_command))
    application.add_handler(CommandHandler("endgame", endgame_command))

    # Admin
    application.add_handler(CommandHandler("adminendbattle", adminendbattle_command))
    application.add_handler(CommandHandler("adminban", adminban_command))
    application.add_handler(CommandHandler("admin", admin_command))
    application.add_handler(TypeHandler(Update, banned_user_guard), group=-1)
    application.add_handler(
        MessageHandler(
            filters.TEXT | filters.ATTACHMENT,
            force_join_config_input,
        ),
        group=1,
    )

    # Debug — owner-only full diagnostic
    application.add_handler(CommandHandler("debug", debug_command))
    application.add_handler(CommandHandler("restart", restart_command))

    # Owner dot-prefix commands
    for pattern, handler in [
        (r'^\.ban(?:\s|$)', ban_command),
        (r'^\.unban(?:\s|$)', unban_command),
        (r'^\.addadmin(?:\s|$)', addadmin_command),
        (r'^\.deleteclan(?:\s|$)', deleteclan_command),
        (r'^\.clan(?:\s|$)', owner_clan_command),
        (r'^\.addyen', addyen_command),
        (r'^\.removeyen', removeyen_command),
        (r'^\.setrank', setrank_command),
        (r'^\.removerank', removerank_command),
        (r'^\.addlevel', addlevel_command),
        (r'^\.removelevel', removelevel_command),
    ]:
        application.add_handler(MessageHandler(filters.TEXT & filters.Regex(pattern), handler))

    # Callbacks
    application.add_handler(CallbackQueryHandler(button_callback))

    # Error handler
    application.add_error_handler(error_handler)

    print("🌀 Jujutsu Kaisen Bot is running...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    import asyncio
    
    # Manually create and assign an event loop for Python 3.12+
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    # Run your main script
    main()
    

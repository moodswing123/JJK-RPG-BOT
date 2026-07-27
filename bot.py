"""
Jujutsu Kaisen Telegram Game Bot
Main Entry Point
"""

import logging
import asyncio
import random
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)
from config import BOT_TOKEN, OWNER_ID, ADMIN_IDS
from database import Database
from game_engine import GameEngine
from image_generator import ImageGenerator
from utils import is_owner, is_admin, format_yen

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

db = Database()
game = GameEngine(db)
image_gen = ImageGenerator()

# ═══════════════════════════════════════════════════════════════
# GENERAL COMMANDS
# ═══════════════════════════════════════════════════════════════

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_or_create_player(user.id, user.username, user.first_name)

    welcome_text = (
        f"🌀 **Welcome to Jujutsu Kaisen, {user.first_name}!**\n\n"
        f"Rank: {player['rank']}\n"
        f"💴 Yen: ¥{format_yen(player['yen'])}\n"
        f"⚡ Cursed Energy: {player['cursed_energy']}/{player['max_cursed_energy']}\n\n"
        f"🎮 **Commands:**\n"
        f"• `/profile` — View your stats\n"
        f"• `/characters` — Choose your fighter\n"
        f"• `/battle` — Fight cursed spirits\n"
        f"• `/ch @user` — Challenge a sorcerer\n"
        f"• `/shop` — Buy items & techniques\n"
        f"• `/missions` — Daily missions\n"
        f"• `/leaderboard` — Top sorcerers\n"
        f"• `/help` — Full command list\n\n"
        f"🔥 *Become the strongest sorcerer!*"
    )

    keyboard = [
        [InlineKeyboardButton("🎭 Choose Character", callback_data='choose_char')],
        [InlineKeyboardButton("⚔️ Start Battle", callback_data='start_battle')],
        [InlineKeyboardButton("📜 Missions", callback_data='missions')]
    ]
    await update.effective_message.reply_text(
        welcome_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown'
    )


async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)

    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return

    character = db.get_character(player['character_id']) if player['character_id'] else None

    profile_text = (
        f"🌀 **{player['display_name']}**\n"
        f"{'━' * 20}\n"
        f"🏅 *Rank:* {player['rank']}\n"
        f"⭐ *Level:* {player['level']} ({player['xp']}/{player['xp_needed']} XP)\n"
        f"🎭 *Character:* {character['name'] if character else 'None'}\n"
        f"{'━' * 20}\n"
        f"💴 *Yen:* ¥{format_yen(player['yen'])}\n"
        f"⚡ *Cursed Energy:* {player['cursed_energy']}/{player['max_cursed_energy']}\n"
        f"❤️ *Health:* {player['hp']}/{player['max_hp']}\n"
        f"{'━' * 20}\n"
        f"⚔️ *Attack:* {player['attack']}\n"
        f"🛡️ *Defense:* {player['defense']}\n"
        f"💨 *Speed:* {player['speed']}\n"
        f"{'━' * 20}\n"
        f"🏆 *Wins:* {player['wins']} | 💀 *Losses:* {player['losses']}\n"
        f"📊 *Win Rate:* {player['win_rate']}%\n"
        f"{'━' * 20}\n"
        f"🔮 *Techniques:* {', '.join(player['techniques']) if player['techniques'] else 'None'}\n"
        f"🎒 *Inventory:* {len(player['inventory'])} items\n"
    )

    if character:
        try:
            char_image = image_gen.generate_character_skin(character, player)
            await update.effective_message.reply_photo(
                photo=char_image, caption=profile_text, parse_mode='Markdown'
            )
            return
        except Exception as e:
            logger.error(f"Error generating character image: {e}")
    await update.effective_message.reply_text(profile_text, parse_mode='Markdown')


# ═══════════════════════════════════════════════════════════════
# CHARACTERS — PAGINATED
# ═══════════════════════════════════════════════════════════════

def _build_char_page(characters, page: int, player=None):
    """Build text + keyboard for a character page."""
    char = characters[page]
    total = len(characters)

    text = (
        f"🎭 **{char['name']}**\n"
        f"{'━' * 22}\n"
        f"🏅 *Grade:* {char['grade']}\n"
        f"💬 *\"{char['quote']}\"*\n"
        f"{'━' * 22}\n"
        f"⚔️ ATK: {char['attack']}  |  🛡️ DEF: {char['defense']}  |  💨 SPD: {char['speed']}\n"
        f"❤️ Max HP: {char['max_hp']}  |  ⚡ Max CE: {char['max_ce']}\n"
        f"🔮 *Technique:* {char['technique']}\n"
        f"💰 *Cost:* ¥{format_yen(char['cost'])}\n"
        f"{'━' * 22}\n"
        f"Page {page + 1}/{total}"
    )

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"chars_page_{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/{total}", callback_data="chars_noop"))
    if page < total - 1:
        nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"chars_page_{page + 1}"))

    select_btn = [InlineKeyboardButton(f"✅ Select {char['name']}", callback_data=f"select_char_{char['id']}")]
    keyboard = InlineKeyboardMarkup([nav, select_btn])

    return text, keyboard, char


async def characters_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show characters one per page with picture."""
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        player = db.get_or_create_player(user.id, user.username, user.first_name)

    characters = db.get_all_characters()
    if not characters:
        await update.effective_message.reply_text("❌ No characters available.")
        return

    text, keyboard, char = _build_char_page(characters, 0, player)

    try:
        img = image_gen.generate_character_skin(char, player or {})
        await update.effective_message.reply_photo(
            photo=img, caption=text, reply_markup=keyboard, parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Character image error: {e}")
        await update.effective_message.reply_text(text, reply_markup=keyboard, parse_mode='Markdown')


async def characters_page_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle character pagination buttons."""
    query = update.callback_query
    await query.answer()

    page = int(query.data.split('_')[2])
    user = query.from_user
    player = db.get_player(user.id)
    characters = db.get_all_characters()

    if page < 0 or page >= len(characters):
        return

    text, keyboard, char = _build_char_page(characters, page, player)

    try:
        img = image_gen.generate_character_skin(char, player or {})
        await query.edit_message_media(
            media=InputMediaPhoto(media=img, caption=text, parse_mode='Markdown'),
            reply_markup=keyboard
        )
    except Exception as e:
        logger.error(f"Character page image error: {e}")
        try:
            await query.edit_message_caption(caption=text, reply_markup=keyboard, parse_mode='Markdown')
        except Exception:
            await query.edit_message_text(text, reply_markup=keyboard, parse_mode='Markdown')


# ═══════════════════════════════════════════════════════════════
# PVE BATTLE  (uses /a command — no buttons)
# ═══════════════════════════════════════════════════════════════

async def battle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start PvE battle against a cursed spirit."""
    user = update.effective_user
    player = db.get_player(user.id)

    if not player or not player['character_id']:
        await update.effective_message.reply_text("❌ Choose a character first! Use /characters")
        return

    # Check not already in PvP
    pvp = db.get_active_pvp_battle(user.id, update.effective_chat.id)
    if pvp:
        await update.effective_message.reply_text("❌ You're in a PvP battle! Finish it first.")
        return

    spirit = game.generate_cursed_spirit(player['level'])

    context.user_data['pve_battle'] = {
        'spirit': spirit,
        'turn': 1,
        'player_hp': player['hp'],
        'spirit_hp': spirit['hp'],
    }

    text = (
        f"👹 **CURSED SPIRIT APPEARS!**\n\n"
        f"*{spirit['name']}* (Grade {spirit['grade']})\n"
        f"❤️ HP: {spirit['hp']}\n"
        f"⚔️ ATK: {spirit['attack']}\n"
        f"🛡️ DEF: {spirit['defense']}\n\n"
        f"💰 *Reward:* ¥{format_yen(spirit['reward'])}\n"
        f"⭐ *XP:* {spirit['xp']}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚔️ Use `/a <attack>` to fight!\n"
        f"📋 Use `/a` to see your moves.\n"
        f"💨 Use `/flee` to escape."
    )
    await update.effective_message.reply_text(text, parse_mode='Markdown')


async def flee_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Flee from PvE battle."""
    if context.user_data.pop('pve_battle', None):
        await update.effective_message.reply_text(
            "💨 **You fled the battle!**\n\nSometimes retreat is the best strategy...",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text("❌ You're not in a battle!")


# ═══════════════════════════════════════════════════════════════
# /a  ATTACK COMMAND  (PvE + PvP)
# ═══════════════════════════════════════════════════════════════

async def attack_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    /a              — list equipped moves
    /a <move name>  — execute a move (works in both PvE and PvP)
    """
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return

    # ── No arguments: show move list ──────────────────────────
    if not context.args:
        char = db.get_character(player['character_id']) if player['character_id'] else None
        techs = player.get('techniques') or []
        text = "🔮 **Your Equipped Moves**\n" + "━" * 24 + "\n\n"
        text += f"⚔️ **attack** — Basic strike (free, no CE cost)\n\n"
        if techs:
            for t_name in techs:
                tech = db.get_technique(t_name)
                if tech:
                    text += (f"🌀 **{tech['name']}**\n"
                             f"   CE cost: {tech['energy_cost']} | DMG: {tech['damage_multiplier']}x\n"
                             f"   {tech['description']}\n\n")
                else:
                    text += f"🌀 **{t_name}**\n\n"
        else:
            text += "_No techniques learned yet. Buy them in /shop and use /learn_\n"
        if char:
            text += f"\n🎭 *Character technique:* {char['technique']}"
        text += f"\n\n⚡ CE: {player['cursed_energy']}/{player['max_cursed_energy']}"
        await update.effective_message.reply_text(text, parse_mode='Markdown')
        return

    move_name = ' '.join(context.args).strip()

    # ── Check which battle the user is in ─────────────────────
    chat = update.effective_chat
    pvp = db.get_active_pvp_battle(user.id, chat.id) if chat.type != 'private' else None
    pve = context.user_data.get('pve_battle')

    if pvp:
        await _handle_pvp_move(update, context, player, pvp, move_name)
    elif pve:
        await _handle_pve_move(update, context, player, pve, move_name)
    else:
        await update.effective_message.reply_text(
            "❌ You're not in a battle!\nUse /battle for PvE or /ch @user for PvP."
        )


# ── PvE move handler ──────────────────────────────────────────

async def _handle_pve_move(update, context, player, battle, move_name: str):
    user = update.effective_user
    spirit = battle['spirit']

    # Validate move
    move_name_lower = move_name.lower()
    if move_name_lower == 'attack':
        damage = game.calculate_damage(player['attack'], spirit['defense'])
        action_text = f"⚔️ **Basic Attack** — {damage} damage!"
        ce_cost = 0
    else:
        # Find technique
        tech = None
        for t_name in (player.get('techniques') or []):
            if t_name.lower() == move_name_lower:
                tech = db.get_technique(t_name)
                break
        if not tech:
            await update.effective_message.reply_text(
                f"❌ Unknown move: *{move_name}*\nUse `/a` to see your moves.",
                parse_mode='Markdown'
            )
            return
        if player['cursed_energy'] < tech['energy_cost']:
            await update.effective_message.reply_text(
                f"❌ Not enough cursed energy!\n"
                f"⚡ Need: {tech['energy_cost']} | Have: {player['cursed_energy']}"
            )
            return
        damage = game.calculate_damage(int(player['attack'] * tech['damage_multiplier']), spirit['defense'])
        ce_cost = tech['energy_cost']
        action_text = f"🌀 **{tech['name']}** — {damage} damage!"
        db.update_cursed_energy(user.id, -ce_cost)
        player['cursed_energy'] -= ce_cost

    battle['spirit_hp'] -= damage

    # Spirit defeated?
    if battle['spirit_hp'] <= 0:
        db.add_yen(user.id, spirit['reward'])
        db.add_xp(user.id, spirit['xp'])
        db.update_mission_progress(user.id, 'battle_wins')
        db.update_mission_progress(user.id, 'yen_earned', spirit['reward'])
        context.user_data.pop('pve_battle', None)

        updated = db.get_player(user.id)
        level_up = f"\n🆙 **LEVEL UP! Now Level {updated['level']}!**" if updated['level'] > player['level'] else ""

        await update.effective_message.reply_text(
            f"🎉 **VICTORY!**\n\n"
            f"{action_text}\n\n"
            f"👹 *{spirit['name']}* has been exorcised!\n\n"
            f"💰 **Reward:** ¥{format_yen(spirit['reward'])}\n"
            f"⭐ **XP:** +{spirit['xp']}{level_up}\n\n"
            f"🔥 *Domain Expansion... of your wallet!*",
            parse_mode='Markdown'
        )
        return

    # Spirit counterattacks
    spirit_damage = game.calculate_damage(spirit['attack'], player['defense'])
    battle['player_hp'] -= spirit_damage
    battle['turn'] += 1

    if battle['player_hp'] <= 0:
        db.update_hp(user.id, 0)
        context.user_data.pop('pve_battle', None)
        await update.effective_message.reply_text(
            f"💀 **DEFEAT...**\n\n"
            f"{action_text}\n"
            f"👹 *{spirit['name']}* struck back for {spirit_damage} damage — you fell!\n\n"
            f"🔄 Use /heal to recover.",
            parse_mode='Markdown'
        )
        return

    # Battle continues
    refreshed = db.get_player(user.id)
    await update.effective_message.reply_text(
        f"⚔️ **TURN {battle['turn']}**\n\n"
        f"{action_text}\n"
        f"👹 *{spirit['name']}* counterattacks for {spirit_damage} damage!\n\n"
        f"👤 Your HP: {battle['player_hp']}/{player['max_hp']}  "
        f"⚡ CE: {refreshed['cursed_energy']}/{player['max_cursed_energy']}\n"
        f"👹 Spirit HP: {battle['spirit_hp']}/{spirit['hp']}\n\n"
        f"Use `/a <move>` to continue | `/a` to see moves | `/flee` to run",
        parse_mode='Markdown'
    )


# ── PvP move handler ──────────────────────────────────────────

async def _handle_pvp_move(update, context, player, battle, move_name: str):
    user = update.effective_user
    battle_id = battle['battle_id']

    # Validate it's this player's battle
    if user.id not in (battle['player1_id'], battle['player2_id']):
        return

    # Check if already locked in
    is_p1 = (user.id == battle['player1_id'])
    existing = battle['p1_move'] if is_p1 else battle['p2_move']
    if existing:
        await update.effective_message.reply_text(
            f"⏳ You've already locked in **{existing}**. Waiting for your opponent...",
            parse_mode='Markdown'
        )
        return

    # Validate move
    move_name_lower = move_name.lower()
    valid_move = None
    if move_name_lower == 'attack':
        valid_move = 'attack'
    else:
        for t_name in (player.get('techniques') or []):
            if t_name.lower() == move_name_lower:
                valid_move = t_name
                break

    if not valid_move:
        await update.effective_message.reply_text(
            f"❌ Unknown move: *{move_name}*\nUse `/a` to see your moves.",
            parse_mode='Markdown'
        )
        return

    # Lock in the move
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
        # One player locked, waiting on the other
        waiting_tag = p2_tag if is_p1 else p1_tag
        await update.effective_message.reply_text(
            f"✅ **Move locked!** *{valid_move}*\n\n"
            f"⏳ Waiting for {waiting_tag} to lock in their move with `/a <move>`...",
            parse_mode='Markdown'
        )
        return

    # Both locked — resolve the round
    await _resolve_pvp_round(update, context, updated_battle, p1, p2, p1_tag, p2_tag)


async def _resolve_pvp_round(update, context, battle, p1, p2, p1_tag, p2_tag):
    """Calculate and post round results, then start next round or end battle."""
    battle_id = battle['battle_id']
    rnd = battle['round']

    p1_move = battle['p1_move']
    p2_move = battle['p2_move']

    p1_hp = battle['player1_hp']
    p2_hp = battle['player2_hp']
    p1_ce = battle['player1_ce']
    p2_ce = battle['player2_ce']

    # ── Calculate P1 → P2 damage ──────────────────────────────
    def _calc_move_damage(attacker, defender, move_name, ce):
        if move_name.lower() == 'attack':
            dmg = game.calculate_damage(attacker['attack'], defender['defense'])
            ce_used = 0
            label = "⚔️ Basic Attack"
        else:
            tech = db.get_technique(move_name)
            if tech and ce >= tech['energy_cost']:
                dmg = game.calculate_damage(
                    int(attacker['attack'] * tech['damage_multiplier']),
                    defender['defense']
                )
                ce_used = tech['energy_cost']
                label = f"🌀 {tech['name']}"
            else:
                # Not enough CE — fall back to basic
                dmg = game.calculate_damage(attacker['attack'], defender['defense'])
                ce_used = 0
                label = "⚔️ Basic Attack *(no CE, fell back)*"
        return dmg, ce_used, label

    p1_dmg, p1_ce_used, p1_label = _calc_move_damage(p1, p2, p1_move, p1_ce)
    p2_dmg, p2_ce_used, p2_label = _calc_move_damage(p2, p1, p2_move, p2_ce)

    # Apply damage
    p1_hp = max(0, p1_hp - p2_dmg)
    p2_hp = max(0, p2_hp - p1_dmg)
    p1_ce = max(0, p1_ce - p1_ce_used)
    p2_ce = max(0, p2_ce - p2_ce_used)

    result_text = (
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚔️ **ROUND {rnd} RESULTS**\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"**{p1_tag}** used {p1_label}\n"
        f"  → Dealt **{p1_dmg}** damage to {p2_tag}\n\n"
        f"**{p2_tag}** used {p2_label}\n"
        f"  → Dealt **{p2_dmg}** damage to {p1_tag}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"❤️ {p1_tag}: {p1_hp}/{battle['player1_max_hp']}\n"
        f"❤️ {p2_tag}: {p2_hp}/{battle['player2_max_hp']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━"
    )

    await update.effective_message.reply_text(result_text, parse_mode='Markdown')

    # ── Battle over? ──────────────────────────────────────────
    p1_dead = p1_hp <= 0
    p2_dead = p2_hp <= 0

    if p1_dead or p2_dead:
        db.finish_pvp_battle(battle_id)

        if p1_dead and p2_dead:
            winner_tag = "— Both fighters fell —"
            winner_id = None
        elif p2_dead:
            winner_tag = p1_tag
            winner_id = battle['player1_id']
        else:
            winner_tag = p2_tag
            winner_id = battle['player2_id']

        loser_id = battle['player2_id'] if winner_id == battle['player1_id'] else battle['player1_id']

        xp_gain = max(50, int((p1['level'] + p2['level']) * 15))
        yen_gain = max(500, int((p1['level'] + p2['level']) * 50))

        if winner_id:
            db.add_yen(winner_id, yen_gain)
            db.add_xp(winner_id, xp_gain)
            db.add_win(winner_id)
            db.add_loss(loser_id)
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
                f"📊 **Battle Results**\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"💰 Yen earned: ¥{format_yen(yen_gain)}\n"
                f"⭐ XP earned: +{xp_gain}{level_up}\n"
                f"━━━━━━━━━━━━━━━━━━━━━"
            )
        else:
            final_text = (
                f"🤝 **DRAW!**\n\n"
                f"Both sorcerers fell at the same time!\n"
                f"No rewards — but respect earned."
            )

        await update.effective_message.reply_text(final_text, parse_mode='Markdown')
        return

    # ── Next round ────────────────────────────────────────────
    next_battle = db.advance_pvp_round(battle_id, p1_hp, p2_hp, p1_ce, p2_ce)
    next_rnd = next_battle['round'] if next_battle else rnd + 1

    # Determine who moves first next round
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
        f"⚔️ Use `/a <move>` to attack",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# /ch — CHALLENGE (PvP)
# ═══════════════════════════════════════════════════════════════

async def ch_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Challenge another player: /ch @user  or  /ch bot"""
    user = update.effective_user
    chat = update.effective_chat

    if chat.type == 'private':
        await update.effective_message.reply_text("❌ PvP only works in groups!")
        return

    if len(context.args) < 1:
        await update.effective_message.reply_text(
            "⚠️ Usage: `/ch @username` or `/ch bot`", parse_mode='Markdown'
        )
        return

    target_arg = context.args[0].lower()

    if target_arg == 'bot':
        return await pvp_bot_command(update, context)

    # Resolve target
    target = None
    message = update.effective_message
    if message and message.entities:
        for entity in message.entities:
            if entity.type == 'text_mention' and entity.user:
                target = db.get_player(entity.user.id)
                break

    if not target:
        target_username = context.args[0].replace('@', '')
        target = db.get_user_by_username(target_username)

    if not target:
        await update.effective_message.reply_text(
            "❌ User not found! Make sure they have started the bot with /start first."
        )
        return

    if target['user_id'] == user.id:
        await update.effective_message.reply_text("❌ You can't fight yourself, Gojo!")
        return

    challenger = db.get_player(user.id)
    opponent = db.get_player(target['user_id'])

    if not challenger or not opponent:
        await update.effective_message.reply_text("❌ Both players must start the game first!")
        return

    challenger_char = db.get_character(challenger['character_id']) if challenger['character_id'] else None
    opponent_char = db.get_character(opponent['character_id']) if opponent['character_id'] else None

    if not challenger_char or not opponent_char:
        await update.effective_message.reply_text("❌ Both players must choose a character first!")
        return

    first_player = challenger if challenger['speed'] >= opponent['speed'] else opponent
    first_tag = (f"@{user.username}" if first_player['user_id'] == user.id
                 else f"@{target.get('username') or target['display_name']}")
    opp_tag = f"@{target.get('username') or target['display_name']}"

    text = (
        f"⚔️ **PVP CHALLENGE**\n\n"
        f"👤 {challenger['display_name']} vs {opponent['display_name']}\n"
        f"🎭 {challenger_char['name']} vs {opponent_char['name']}\n\n"
        f"🏃 **First to move:** {first_tag}\n\n"
        f"{opp_tag}, do you accept?"
    )

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Accept", callback_data=f"pvp_accept_{user.id}_{target['user_id']}"),
        InlineKeyboardButton("❌ Decline", callback_data=f"pvp_decline_{user.id}"),
    ]])

    try:
        battle_image = image_gen.generate_pvp_battle_display(
            challenger, opponent, challenger_char, opponent_char, turn=1
        )
        await update.effective_message.reply_photo(
            photo=battle_image, caption=text, reply_markup=keyboard, parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Battle image error: {e}")
        await update.effective_message.reply_text(text, reply_markup=keyboard, parse_mode='Markdown')


async def pvp_bot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fight against the bot AI (button-less, uses /a)."""
    user = update.effective_user
    player = db.get_player(user.id)

    if not player or not player['character_id']:
        await update.effective_message.reply_text("❌ Choose a character first! Use /characters")
        return

    bot_player = {
        'user_id': 0,
        'display_name': '🤖 Bot Opponent',
        'username': 'bot',
        'character_id': 1,
        'level': player['level'],
        'rank': player['rank'],
        'hp': int(player['max_hp'] * 1.1),
        'max_hp': int(player['max_hp'] * 1.1),
        'cursed_energy': int(player['max_cursed_energy'] * 1.1),
        'max_cursed_energy': int(player['max_cursed_energy'] * 1.1),
        'attack': int(player['attack'] * 1.1),
        'defense': int(player['defense'] * 0.9),
        'speed': int(player['speed'] * 1.05),
        'wins': 50, 'losses': 10, 'win_rate': 83.3,
        'techniques': [],
    }

    context.user_data['bot_battle'] = {
        'bot_player': bot_player,
        'bot_char': db.get_character(bot_player['character_id']),
        'turn': 1,
        'player_hp': player['hp'],
        'bot_hp': bot_player['hp'],
    }

    player_char = db.get_character(player['character_id'])
    bot_char = context.user_data['bot_battle']['bot_char']
    first = "You" if player['speed'] >= bot_player['speed'] else "Bot"

    text = (
        f"⚔️ **BOT CHALLENGE**\n\n"
        f"👤 {player['display_name']} vs {bot_player['display_name']}\n"
        f"🎭 {player_char['name']} vs {bot_char['name']}\n\n"
        f"🏃 **First to move:** {first}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚔️ Use `/a <move>` to attack!\n"
        f"📋 Use `/a` to see your moves.\n"
        f"💨 Use `/flee` to escape."
    )

    try:
        img = image_gen.generate_pvp_battle_display(player, bot_player, player_char, bot_char, turn=1)
        await update.effective_message.reply_photo(photo=img, caption=text, parse_mode='Markdown')
    except Exception as e:
        logger.error(f"Bot battle image error: {e}")
        await update.effective_message.reply_text(text, parse_mode='Markdown')


# Bot battle is handled through /a (pve_battle style but in bot_battle key)
# Extend the attack command to handle bot battles too
# We plug bot battles into the PvE path by storing them in pve_battle

async def _original_attack_command(update, context):
    """Wrapper to also check bot_battle."""
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return

    if not context.args:
        # show moves — fall through to main handler
        await attack_command.__wrapped__(update, context)
        return

    # Bot battle: treat bot_player like a spirit
    bot_battle = context.user_data.get('bot_battle')
    pve = context.user_data.get('pve_battle')

    if bot_battle and not pve:
        # Temporarily map bot_battle to pve_battle format and handle it
        await _handle_bot_battle_move(update, context, player, bot_battle, ' '.join(context.args))
    else:
        await attack_command(update, context)


async def _handle_bot_battle_move(update, context, player, battle, move_name: str):
    user = update.effective_user
    bot_player = battle['bot_player']

    move_name_lower = move_name.lower()
    if move_name_lower == 'attack':
        damage = game.calculate_damage(player['attack'], bot_player['defense'])
        action_text = f"⚔️ **Basic Attack** — {damage} damage!"
        ce_cost = 0
    else:
        tech = None
        for t_name in (player.get('techniques') or []):
            if t_name.lower() == move_name_lower:
                tech = db.get_technique(t_name)
                break
        if not tech:
            await update.effective_message.reply_text(
                f"❌ Unknown move: *{move_name}*\nUse `/a` to see your moves.",
                parse_mode='Markdown'
            )
            return
        if player['cursed_energy'] < tech['energy_cost']:
            await update.effective_message.reply_text(
                f"❌ Not enough cursed energy! Need: {tech['energy_cost']}"
            )
            return
        damage = game.calculate_damage(int(player['attack'] * tech['damage_multiplier']), bot_player['defense'])
        ce_cost = tech['energy_cost']
        action_text = f"🌀 **{tech['name']}** — {damage} damage!"
        db.update_cursed_energy(user.id, -ce_cost)

    battle['bot_hp'] -= damage

    if battle['bot_hp'] <= 0:
        reward = max(1000, int(2000 * (player['level'] / 10)))
        db.add_yen(user.id, reward)
        db.add_xp(user.id, int(reward * 0.5))
        context.user_data.pop('bot_battle', None)
        updated = db.get_player(user.id)
        level_up = f"\n🆙 **LEVEL UP! Now Level {updated['level']}!**" if updated['level'] > player['level'] else ""
        await update.effective_message.reply_text(
            f"🎉 **VICTORY AGAINST THE BOT!**\n\n"
            f"{action_text}\n"
            f"🤖 Bot defeated!\n\n"
            f"💰 Reward: ¥{format_yen(reward)}\n"
            f"⭐ XP: +{int(reward * 0.5)}{level_up}",
            parse_mode='Markdown'
        )
        return

    # Bot attacks back
    bot_actions = ['attack', 'attack', 'defend']
    bot_choice = random.choice(bot_actions)
    if bot_choice == 'attack':
        bot_dmg = game.calculate_damage(bot_player['attack'], player['defense'])
        bot_text = f"🤖 Bot attacked for {bot_dmg} damage!"
    else:
        bot_dmg = 0
        bot_text = "🤖 Bot defended!"

    battle['player_hp'] -= bot_dmg
    battle['turn'] += 1

    if battle['player_hp'] <= 0:
        db.update_hp(user.id, 0)
        context.user_data.pop('bot_battle', None)
        await update.effective_message.reply_text(
            f"💀 **DEFEAT BY THE BOT!**\n\n"
            f"{action_text}\n{bot_text}\n\n"
            f"🔄 Use /heal and try again!",
            parse_mode='Markdown'
        )
        return

    refreshed = db.get_player(user.id)
    await update.effective_message.reply_text(
        f"⚔️ **BOT BATTLE — Turn {battle['turn']}**\n\n"
        f"{action_text}\n{bot_text}\n\n"
        f"👤 Your HP: {battle['player_hp']}/{player['max_hp']}  "
        f"⚡ CE: {refreshed['cursed_energy']}/{player['max_cursed_energy']}\n"
        f"🤖 Bot HP: {battle['bot_hp']}/{bot_player['hp']}\n\n"
        f"Use `/a <move>` to continue | `/a` to see moves | `/flee` to run",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# SHOP / ECONOMY
# ═══════════════════════════════════════════════════════════════

async def shop_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    items = db.get_shop_items()
    text = "🏪 **Jujutsu Shop**\n\n"
    for item in items:
        text += (f"**{item['name']}**\n"
                 f"📖 {item['description']}\n"
                 f"💰 ¥{format_yen(item['price'])}\n\n")
    keyboard = [[InlineKeyboardButton(
        f"Buy {item['name']} - ¥{format_yen(item['price'])}",
        callback_data=f"buy_{item['id']}"
    )] for item in items]
    await update.effective_message.reply_text(
        text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown'
    )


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
    cost = db.heal_player(user.id)
    if cost is not None:
        await update.effective_message.reply_text(
            f"❤️ **Healed!**\n\n💰 Cost: ¥{format_yen(cost)}\n✅ HP restored to full!",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text("❌ Not enough yen to heal! (Cost: ¥500)")


async def energy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if player['cursed_energy'] >= player['max_cursed_energy']:
        await update.effective_message.reply_text(
            f"⚡ Cursed energy is full! ({player['cursed_energy']}/{player['max_cursed_energy']})"
        )
        return
    if player['yen'] < 300:
        await update.effective_message.reply_text(f"❌ Need ¥300. You have ¥{format_yen(player['yen'])}")
        return
    db.deduct_yen(user.id, 300)
    db.update_cursed_energy(user.id, 50)
    refreshed = db.get_player(user.id)
    await update.effective_message.reply_text(
        f"⚡ **Cursed Energy Restored!**\n\n"
        f"✅ +50 CE\n"
        f"⚡ Energy: {refreshed['cursed_energy']}/{refreshed['max_cursed_energy']}\n"
        f"💰 Cost: ¥300\n💴 Remaining: ¥{format_yen(refreshed['yen'])}",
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
            f"❌ Not enough yen!\n💴 You have: ¥{format_yen(sender['yen'])}"
        )
        return
    db.deduct_yen(user.id, amount)
    new_receiver = db.add_yen(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"💸 **Yen Transferred!**\n\n"
        f"👤 From: {sender['display_name']}\n"
        f"👤 To: {target['display_name']}\n"
        f"💴 Amount: ¥{format_yen(amount)}\n\n"
        f"💰 Your balance: ¥{format_yen(sender['yen'] - amount)}\n"
        f"💰 Their balance: ¥{format_yen(new_receiver)}",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# INVENTORY / TECHNIQUES
# ═══════════════════════════════════════════════════════════════

async def inventory_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    items = db.get_inventory(user.id)
    if not items:
        await update.effective_message.reply_text("🎒 Your inventory is empty!")
        return
    text = "🎒 **Your Inventory**\n" + "━" * 30 + "\n\n"
    for i, item in enumerate(items, 1):
        text += (f"**{i}. {item['name']}**\n"
                 f"   📖 {item['description']}\n"
                 f"   💰 ¥{format_yen(item['price'])} | Type: {item['type']}\n\n")
    text += f"{'━' * 30}\nTotal: {len(items)} items\n*Use `/equip [item name]` or `/learn [skill name]`*"
    await update.effective_message.reply_text(text, parse_mode='Markdown')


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
    items = db.get_inventory(user.id)
    item = next((i for i in items if i['name'].lower() == item_name.lower()), None)
    if not item:
        await update.effective_message.reply_text(f"❌ Item '{item_name}' not found in inventory!")
        return
    if item['type'] == 'weapon':
        effect = {}
        try:
            import json
            effect = json.loads(item['effect']) if item['effect'] else {}
        except Exception:
            pass
        if 'attack' in effect:
            db.update_player_stat(user.id, 'attack', player['attack'] + effect['attack'])
        if 'defense' in effect:
            db.update_player_stat(user.id, 'defense', player['defense'] + effect.get('defense', 0))
    await update.effective_message.reply_text(
        f"✅ **Item Equipped!**\n\n🎒 *{item['name']}* equipped successfully!",
        parse_mode='Markdown'
    )


async def learn_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    if not context.args:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `/learn [skill name]`", parse_mode='Markdown'
        )
        return
    skill_name = ' '.join(context.args)
    items = db.get_inventory(user.id)
    skill = next((i for i in items if i['type'] == 'technique' and i['name'].lower() == skill_name.lower()), None)
    if not skill:
        await update.effective_message.reply_text(f"❌ Technique '{skill_name}' not in inventory!")
        return
    if skill['name'] in player['techniques']:
        await update.effective_message.reply_text(f"❌ Already learned **{skill['name']}**!")
        return
    db.learn_technique(user.id, skill['name'])
    await update.effective_message.reply_text(
        f"✅ **Technique Learned!**\n\n🔮 **{skill['name']}**\n📖 {skill['description']}\n\nUse it in battle with `/a {skill['name']}`",
        parse_mode='Markdown'
    )


async def techniques_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    player = db.get_player(user.id)
    if not player:
        await update.effective_message.reply_text("❌ Use /start first!")
        return
    text = "🔮 **Your Techniques**\n\n"
    if not player['techniques']:
        text += "No techniques learned yet!\nBuy them from /shop and use `/learn [skill name]`"
    else:
        for i, tech in enumerate(player['techniques'], 1):
            t = db.get_technique(tech)
            if t:
                text += f"{i}. **{t['name']}** — CE: {t['energy_cost']} | {t['damage_multiplier']}x dmg\n"
            else:
                text += f"{i}. **{tech}**\n"
    await update.effective_message.reply_text(text, parse_mode='Markdown')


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
    await update.effective_message.reply_text(
        f"⚔️ **Combat Stats — {player['display_name']}**\n{'━' * 24}\n"
        f"🎭 Character: {char['name'] if char else 'None'}\n"
        f"🏅 Rank: {player['rank']} | ⭐ Lv.{player['level']}\n{'━' * 24}\n"
        f"❤️ HP:            {player['hp']}/{player['max_hp']}\n"
        f"⚡ Cursed Energy: {player['cursed_energy']}/{player['max_cursed_energy']}\n"
        f"⚔️ Attack:        {player['attack']}\n"
        f"🛡️ Defense:       {player['defense']}\n"
        f"💨 Speed:         {player['speed']}\n{'━' * 24}\n"
        f"🏆 Wins: {player['wins']}  💀 Losses: {player['losses']}  📊 WR: {player['win_rate']}%",
        parse_mode='Markdown'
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
            f"⭐ Level: {player['level']}\n"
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
    await update.effective_message.reply_text(text, parse_mode='Markdown')


async def missions_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    missions = db.get_daily_missions(user.id)
    text = "📜 **Daily Missions**\n\n"
    for m in missions:
        status = "✅" if m['completed'] else "⬜"
        text += (f"{status} **{m['name']}**\n"
                 f"📖 {m['description']}\n"
                 f"💰 ¥{format_yen(m['reward_yen'])} | ⭐ {m['reward_xp']} XP\n\n")
    await update.effective_message.reply_text(text, parse_mode='Markdown')


async def leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type == 'private':
        leaders = db.get_global_leaderboard(10)
        text = "🏆 **Global Sorcerer Rankings**\n\n"
    else:
        leaders = db.get_group_leaderboard(chat.id, 10)
        text = f"🏆 **{chat.title} Rankings**\n\n"
    medals = ['🥇', '🥈', '🥉']
    for i, p in enumerate(leaders):
        medal = medals[i] if i < 3 else f"{i + 1}."
        text += (f"{medal} **{p['display_name']}**\n"
                 f"   ⭐ Lv.{p['level']} | 💴 ¥{format_yen(p['yen'])} | 🏆 {p['wins']}W\n\n")
    await update.effective_message.reply_text(text, parse_mode='Markdown')


# ═══════════════════════════════════════════════════════════════
# HELP
# ═══════════════════════════════════════════════════════════════

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "🌀 **Jujutsu Kaisen Bot — All Commands**\n\n"
        f"{'━' * 28}\n"
        "**🎮 General**\n"
        "/start — Begin your journey\n"
        "/profile — View your full stats\n"
        "/stats — Quick combat stats\n"
        "/characters — Browse & choose fighter\n"
        "/inventory — Your items\n"
        "/techniques — Your unlocked techniques\n"
        f"{'━' * 28}\n"
        "**⚔️ Combat**\n"
        "/battle — Fight a cursed spirit\n"
        "/ch @user — Challenge a player (groups only)\n"
        "/ch bot — Fight the bot AI (groups only)\n"
        "/a <move> — Attack in battle\n"
        "/a — Show your equipped moves\n"
        "/flee — Flee from PvE battle\n"
        "/heal — Restore HP (¥500)\n"
        "/energy — Restore cursed energy (¥300)\n"
        f"{'━' * 28}\n"
        "**🎒 Inventory & Skills**\n"
        "/equip [item] — Equip an item\n"
        "/learn [skill] — Learn a technique\n"
        f"{'━' * 28}\n"
        "**💰 Economy**\n"
        "/shop — Buy items & techniques\n"
        "/daily — Claim daily reward\n"
        "/giveyen @user <amount> — Send yen\n"
        "/missions — Daily quests\n"
        "/leaderboard — Top rankings\n"
        "/rank — Your rank & requirements\n"
        f"{'━' * 28}\n"
        "**🛡️ Admin Commands**\n"
        "/admin recalc all — Recalc all player stats\n"
        "/admin recalc @user — Recalc a player's stats\n"
        f"{'━' * 28}\n"
        "**👑 Owner Commands**\n"
        "`.addyen @user <amount>` — Add yen\n"
        "`.removeyen @user <amount>` — Remove yen\n"
        "`.setrank @user <rank>` — Set rank\n"
        "`.removerank @user` — Reduce rank by 1\n"
        "`.addlevel @user <amount>` — Add levels\n"
        "`.removelevel @user <amount>` — Remove levels\n"
        f"{'━' * 28}\n\n"
        "🔥 *Become the strongest sorcerer!*"
    )
    await update.effective_message.reply_text(text, parse_mode='Markdown')


# ═══════════════════════════════════════════════════════════════
# ADMIN COMMANDS  (/admin recalc)
# ═══════════════════════════════════════════════════════════════

async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.effective_message.reply_text(
            "⛔ **Admin access required.**", parse_mode='Markdown'
        )
        return

    if not context.args:
        await update.effective_message.reply_text(
            "⚠️ **Admin Commands:**\n"
            "/admin recalc all — Recalculate all player stats\n"
            "/admin recalc @user — Recalculate a player's stats",
            parse_mode='Markdown'
        )
        return

    sub = context.args[0].lower()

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
            count = 0
            for p in players:
                if db.recalc_player(p['user_id']):
                    count += 1
            await msg.edit_text(
                f"✅ **Recalc complete!**\n\n"
                f"🔄 Recalculated **{count}** player(s).\n"
                f"All stats are now consistent.",
                parse_mode='Markdown'
            )

        else:
            # Lookup user
            target_username = target_arg.replace('@', '')
            target = db.get_user_by_username(target_username)

            # Also try entity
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
    else:
        await update.effective_message.reply_text(
            "❌ Unknown subcommand. Use `/admin recalc all` or `/admin recalc @user`",
            parse_mode='Markdown'
        )


# ═══════════════════════════════════════════════════════════════
# OWNER COMMANDS  (dot prefix)
# ═══════════════════════════════════════════════════════════════

def _parse_owner_cmd(text: str, min_args: int) -> Optional[tuple]:
    """Parse '.command @user [amount]'. Returns (username, *rest) or None."""
    parts = text.split()
    if len(parts) < min_args + 1:
        return None
    return tuple(parts[1:])


async def addyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ Usage: `.addyen @user <amount>`")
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
        await update.effective_message.reply_text("⚠️ Usage: `.removeyen @user <amount>`")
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
        await update.effective_message.reply_text("⚠️ Usage: `.setrank @user <rank>`")
        return
    username = parts[1].replace('@', '')
    rank = ' '.join(parts[2:])
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    db.set_rank(target['user_id'], rank)
    await update.effective_message.reply_text(f"✅ Set @{username}'s rank to **{rank}**", parse_mode='Markdown')


async def removerank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 2:
        await update.effective_message.reply_text("⚠️ Usage: `.removerank @user`")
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
        await update.effective_message.reply_text("⚠️ Usage: `.addlevel @user <amount>`")
        return
    username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    if amount <= 0:
        await update.effective_message.reply_text("❌ Amount must be positive!")
        return
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    old_level = target['level']
    new_level = db.add_level(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"✅ **Level added to @{username}**\n"
        f"⭐ Level: {old_level} → {new_level}",
        parse_mode='Markdown'
    )


async def removelevel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        return
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ Usage: `.removelevel @user <amount>`")
        return
    username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    if amount <= 0:
        await update.effective_message.reply_text("❌ Amount must be positive!")
        return
    target = db.get_user_by_username(username)
    if not target:
        await update.effective_message.reply_text(f"❌ User @{username} not found!")
        return
    old_level = target['level']
    new_level = db.remove_level(target['user_id'], amount)
    await update.effective_message.reply_text(
        f"✅ **Level removed from @{username}**\n"
        f"⭐ Level: {old_level} → {new_level}",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# CALLBACK HANDLERS
# ═══════════════════════════════════════════════════════════════

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == 'choose_char':
        await characters_command(update, context)
    elif data == 'start_battle':
        await battle_command(update, context)
    elif data == 'missions':
        await missions_command(update, context)
    elif data.startswith('chars_page_'):
        await characters_page_callback(update, context)
    elif data == 'chars_noop':
        pass
    elif data.startswith('select_char_'):
        char_id = int(data.split('_')[2])
        await select_character(update, context, char_id)
    elif data.startswith('buy_'):
        item_id = int(data.split('_')[1])
        await handle_purchase(update, context, item_id)
    elif data.startswith('pvp_accept_'):
        parts = data.split('_')
        challenger_id = int(parts[2])
        opponent_id = int(parts[3]) if len(parts) > 3 else query.from_user.id
        await handle_pvp_accept(update, context, challenger_id, opponent_id)
    elif data.startswith('pvp_decline_'):
        await handle_pvp_decline(update, context)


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

    if player['yen'] < character['cost']:
        await query.answer(
            f"❌ Not enough yen! Need ¥{format_yen(character['cost'])}", show_alert=True
        )
        return

    if character['cost'] > 0:
        db.deduct_yen(user.id, character['cost'])
    db.set_player_character(user.id, char_id)

    try:
        await query.edit_message_caption(
            caption=(
                f"✅ **Character Unlocked!**\n\n"
                f"🎭 *{character['name']}*\n"
                f"💬 \"{character['quote']}\"\n\n"
                f"🔮 **Technique:** {character['technique']}\n"
                f"⚔️ ATK: {character['attack']} | 🛡️ DEF: {character['defense']} | 💨 SPD: {character['speed']}\n\n"
                f"💰 *Remaining Yen:* ¥{format_yen(player['yen'] - character['cost'])}"
            ),
            parse_mode='Markdown',
            reply_markup=None
        )
    except Exception:
        await query.edit_message_text(
            f"✅ **{character['name']}** selected! Use /profile to see your stats.",
            parse_mode='Markdown'
        )


async def handle_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE, item_id: int):
    query = update.callback_query
    user = query.from_user
    item = db.get_shop_item(item_id)
    player = db.get_player(user.id)
    if not item or not player:
        await query.answer("❌ Error!", show_alert=True)
        return
    if player['yen'] < item['price']:
        await query.answer("❌ Not enough yen!", show_alert=True)
        return
    db.deduct_yen(user.id, item['price'])
    db.add_to_inventory(user.id, item_id)
    await query.edit_message_text(
        f"✅ **Purchased!**\n\n"
        f"🎒 *{item['name']}* added to inventory!\n"
        f"💰 Remaining: ¥{format_yen(player['yen'] - item['price'])}",
        parse_mode='Markdown'
    )


async def handle_pvp_accept(update: Update, context: ContextTypes.DEFAULT_TYPE,
                             challenger_id: int, opponent_id: int):
    query = update.callback_query
    user = query.from_user
    chat = update.effective_chat

    # Only the challenged player can accept
    if user.id != opponent_id:
        await query.answer("❌ This challenge isn't for you!", show_alert=True)
        return

    challenger = db.get_player(challenger_id)
    opponent = db.get_player(opponent_id)

    if not challenger or not opponent:
        await query.edit_message_text("❌ One of the players is not registered!")
        return

    c_char = db.get_character(challenger['character_id']) if challenger['character_id'] else None
    o_char = db.get_character(opponent['character_id']) if opponent['character_id'] else None

    if not c_char or not o_char:
        await query.edit_message_text("❌ Both players need a character!")
        return

    first = challenger if challenger['speed'] >= opponent['speed'] else opponent
    first_tag = (f"@{challenger.get('username') or challenger['display_name']}"
                 if first['user_id'] == challenger_id
                 else f"@{opponent.get('username') or opponent['display_name']}")
    second_tag = (f"@{opponent.get('username') or opponent['display_name']}"
                  if first['user_id'] == challenger_id
                  else f"@{challenger.get('username') or challenger['display_name']}")

    # Create battle in DB
    db.create_pvp_battle(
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

    try:
        await query.edit_message_caption(
            caption=(
                f"⚔️ **BATTLE ACCEPTED!**\n\n"
                f"👤 {challenger['display_name']} ({c_char['name']})\n"
                f"vs\n"
                f"👤 {opponent['display_name']} ({o_char['name']})\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"🌀 **ROUND 1**\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n\n"
                f"⚡ {first_tag}, lock in your attack!\n"
                f"⚡ {second_tag}, lock in your attack!\n\n"
                f"📋 `/a` — see your moves\n"
                f"⚔️ `/a <move>` — lock in your attack"
            ),
            parse_mode='Markdown',
            reply_markup=None
        )
    except Exception:
        await query.edit_message_text(
            f"⚔️ **BATTLE START!**\n\n"
            f"{c_tag} vs {o_tag}\n\n"
            f"🌀 **ROUND 1**\n"
            f"⚡ {first_tag} & {second_tag} — use `/a <move>` to lock in your attacks!",
            parse_mode='Markdown'
        )


async def handle_pvp_decline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.edit_message_text(
        "❌ **Challenge Declined**\n\nThe opponent chose not to fight...",
        parse_mode='Markdown'
    )


# ═══════════════════════════════════════════════════════════════
# ERROR HANDLER
# ═══════════════════════════════════════════════════════════════

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Update {update} caused error {context.error}", exc_info=context.error)


# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════

def main():
    application = Application.builder().token(BOT_TOKEN).build()

    # General commands
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("profile", profile_command))
    application.add_handler(CommandHandler("characters", characters_command))
    application.add_handler(CommandHandler("battle", battle_command))
    application.add_handler(CommandHandler("flee", flee_command))
    application.add_handler(CommandHandler("a", attack_command))
    application.add_handler(CommandHandler("ch", ch_command))
    application.add_handler(CommandHandler("shop", shop_command))
    application.add_handler(CommandHandler("missions", missions_command))
    application.add_handler(CommandHandler("leaderboard", leaderboard_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("daily", daily_command))
    application.add_handler(CommandHandler("heal", heal_command))
    application.add_handler(CommandHandler("energy", energy_command))
    application.add_handler(CommandHandler("inventory", inventory_command))
    application.add_handler(CommandHandler("equip", equip_command))
    application.add_handler(CommandHandler("learn", learn_command))
    application.add_handler(CommandHandler("techniques", techniques_command))
    application.add_handler(CommandHandler("giveyen", giveyen_command))
    application.add_handler(CommandHandler("rank", rank_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("admin", admin_command))

    # Owner dot-prefix commands
    for pattern, handler in [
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
    main()

"""
Jujutsu Kaisen Telegram Game Bot
Main Entry Point
"""

import logging
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    ContextTypes,
    filters
)
from config import BOT_TOKEN, OWNER_ID, DATABASE_URL
from database import Database
from game_engine import GameEngine
from utils import is_owner, format_yen

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Initialize database and game engine
db = Database(DATABASE_URL)
game = GameEngine(db)

# Conversation states
BATTLE, SHOP, TRADE = range(3)

# ═══════════════════════════════════════════════════════════════
# OWNER COMMANDS
# ═══════════════════════════════════════════════════════════════

async def addyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Owner-only command: .addyen @username amount
    Usage: .addyen @user 1000
    """
    user = update.effective_user
    
    # Check if owner
    if not is_owner(user.id):
        await update.effective_message.reply_text(
            "⛔ **Forbidden.**\n"
            "Only the Six Eyes can use this command.",
            parse_mode='Markdown'
        )
        return
    
    # Parse arguments from message text (MessageHandler doesn't populate context.args)
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `.addyen @username <amount>`\n"
            "Example: `.addyen @itadori 5000`",
            parse_mode='Markdown'
        )
        return
    
    target_username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    
    if amount <= 0:
        await update.effective_message.reply_text("❌ Amount must be positive!")
        return
    
    # Find user by username
    target_user = db.get_user_by_username(target_username)
    
    if not target_user:
        await update.effective_message.reply_text(f"❌ User @{target_username} not found!")
        return
    
    # Add yen
    new_balance = db.add_yen(target_user['user_id'], amount)
    
    await update.effective_message.reply_text(
        f"✅ **Yen Transferred**\n\n"
        f"👤 Recipient: @{target_username}\n"
        f"💴 Amount: ¥{format_yen(amount)}\n"
        f"💰 New Balance: ¥{format_yen(new_balance)}\n\n"
        f"🌀 *Cursed energy flows...*",
        parse_mode='Markdown'
    )

# ═══════════════════════════════════════════════════════════════
# GENERAL COMMANDS
# ═══════════════════════════════════════════════════════════════

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Welcome new players"""
    user = update.effective_user
    chat = update.effective_chat
    
    # Register user if new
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
        f"• `/pvp @user` — Challenge a sorcerer\n"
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
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.effective_message.reply_text(welcome_text, reply_markup=reply_markup, parse_mode='Markdown')

async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show player profile"""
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
    
    await update.effective_message.reply_text(profile_text, parse_mode='Markdown')

async def characters_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show available characters"""
    characters = db.get_all_characters()
    
    text = "🎭 **Choose Your Sorcerer:**\n\n"
    
    for char in characters:
        text += (
            f"**{char['name']}** ({char['grade']})\n"
            f"💬 *\"{char['quote']}\"*\n"
            f"⚔️ ATK: {char['attack']} | 🛡️ DEF: {char['defense']} | 💨 SPD: {char['speed']}\n"
            f"🔮 *Technique:* {char['technique']}\n"
            f"💰 *Cost:* ¥{format_yen(char['cost'])}\n\n"
        )
    
    keyboard = []
    for char in characters:
        keyboard.append([InlineKeyboardButton(
            f"Select {char['name']}", 
            callback_data=f"select_char_{char['id']}"
        )])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def battle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start PvE battle against cursed spirit"""
    user = update.effective_user
    player = db.get_player(user.id)
    
    if not player or not player['character_id']:
        await update.effective_message.reply_text("❌ Choose a character first! Use /characters")
        return
    
    # Generate cursed spirit based on player level
    spirit = game.generate_cursed_spirit(player['level'])
    
    text = (
        f"👹 **CURSED SPIRIT APPEARS!**\n\n"
        f"*{spirit['name']}* (Grade {spirit['grade']})\n"
        f"❤️ HP: {spirit['hp']}\n"
        f"⚔️ ATK: {spirit['attack']}\n"
        f"🛡️ DEF: {spirit['defense']}\n\n"
        f"💰 *Reward:* ¥{format_yen(spirit['reward'])}\n"
        f"⭐ *XP:* {spirit['xp']}\n\n"
        f"⚔️ What will you do?"
    )
    
    keyboard = [
        [
            InlineKeyboardButton("⚔️ Attack", callback_data=f"battle_attack_{spirit['id']}"),
            InlineKeyboardButton("🔮 Technique", callback_data=f"battle_tech_{spirit['id']}")
        ],
        [
            InlineKeyboardButton("🛡️ Defend", callback_data=f"battle_defend_{spirit['id']}"),
            InlineKeyboardButton("💨 Flee", callback_data="battle_flee")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    # Store battle state
    context.user_data['current_battle'] = {
        'spirit': spirit,
        'turn': 1,
        'player_hp': player['hp'],
        'spirit_hp': spirit['hp']
    }
    
    await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def pvp_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Challenge another player to PvP"""
    user = update.effective_user
    chat = update.effective_chat
    
    if chat.type == 'private':
        await update.effective_message.reply_text("❌ PvP only works in groups!")
        return
    
    if len(context.args) < 1:
        await update.effective_message.reply_text("⚠️ Usage: `/pvp @username`", parse_mode='Markdown')
        return
    
    # Try entity-based lookup first (works for users with no @username)
    target = None
    message = update.effective_message
    if message and message.entities:
        for entity in message.entities:
            if entity.type == 'text_mention' and entity.user:
                target = db.get_player(entity.user.id)
                break
    
    # Fall back to username / display name search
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
    
    text = (
        f"⚔️ **PVP CHALLENGE**\n\n"
        f"👤 {challenger['display_name']} vs {opponent['display_name']}\n\n"
        f"@{target_username}, do you accept?"
    )
    
    keyboard = [
        [
            InlineKeyboardButton("✅ Accept", callback_data=f"pvp_accept_{user.id}"),
            InlineKeyboardButton("❌ Decline", callback_data=f"pvp_decline_{user.id}")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def shop_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Open the shop"""
    items = db.get_shop_items()
    
    text = "🏪 **Jujutsu Shop**\n\n"
    
    for item in items:
        text += (
            f"**{item['name']}**\n"
            f"📖 {item['description']}\n"
            f"💰 ¥{format_yen(item['price'])}\n\n"
        )
    
    keyboard = []
    for item in items:
        keyboard.append([InlineKeyboardButton(
            f"Buy {item['name']} - ¥{format_yen(item['price'])}",
            callback_data=f"buy_{item['id']}"
        )])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def missions_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show daily missions"""
    user = update.effective_user
    missions = db.get_daily_missions(user.id)
    
    text = "📜 **Daily Missions**\n\n"
    
    for mission in missions:
        status = "✅" if mission['completed'] else "⬜"
        text += (
            f"{status} **{mission['name']}**\n"
            f"📖 {mission['description']}\n"
            f"💰 ¥{format_yen(mission['reward_yen'])} | ⭐ {mission['reward_xp']} XP\n\n"
        )
    
    await update.effective_message.reply_text(text, parse_mode='Markdown')

async def leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show group leaderboard"""
    chat = update.effective_chat
    
    if chat.type == 'private':
        # Global leaderboard
        leaders = db.get_global_leaderboard(10)
        text = "🏆 **Global Sorcerer Rankings**\n\n"
    else:
        # Group leaderboard
        leaders = db.get_group_leaderboard(chat.id, 10)
        text = f"🏆 **{chat.title} Rankings**\n\n"
    
    medals = ['🥇', '🥈', '🥉']
    
    for i, player in enumerate(leaders):
        medal = medals[i] if i < 3 else f"{i+1}."
        text += (
            f"{medal} **{player['display_name']}**\n"
            f"   ⭐ Lv.{player['level']} | 💴 ¥{format_yen(player['yen'])} | 🏆 {player['wins']}W\n\n"
        )
    
    await update.effective_message.reply_text(text, parse_mode='Markdown')

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show help message"""
    text = (
        "🌀 **Jujutsu Kaisen Bot — All Commands**\n\n"
        f"{'━' * 28}\n"
        f"**🎮 General**\n"
        f"/start — Begin your journey\n"
        f"/profile — View your full stats\n"
        f"/stats — Quick combat stats\n"
        f"/characters — Browse & choose fighter\n"
        f"/inventory — Your items\n"
        f"/techniques — Your unlocked techniques\n"
        f"{'━' * 28}\n"
        f"**⚔️ Combat**\n"
        f"/battle — Fight a cursed spirit\n"
        f"/pvp @user — Challenge a player (groups only)\n"
        f"/heal — Restore HP (¥500)\n"
        f"/energy — Restore cursed energy (¥300)\n"
        f"{'━' * 28}\n"
        f"**💰 Economy**\n"
        f"/shop — Buy items & techniques\n"
        f"/daily — Claim daily reward\n"
        f"/giveyen @user <amount> — Send yen to a player\n"
        f"/missions — View daily quests\n"
        f"/leaderboard — Top sorcerer rankings\n"
        f"/rank — Your rank & promotion requirements\n"
        f"{'━' * 28}\n"
        f"**👑 Admin (Owner Only)**\n"
        f"`.addyen @user <amount>` — Add yen\n"
        f"`.removeyen @user <amount>` — Remove yen\n"
        f"`.setrank @user <rank>` — Set rank\n"
        f"{'━' * 28}\n\n"
        f"🔥 *Become the strongest sorcerer!*"
    )
    await update.effective_message.reply_text(text, parse_mode='Markdown')


# ═══════════════════════════════════════════════════════════════
# NEW COMMANDS
# ═══════════════════════════════════════════════════════════════

async def giveyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Transfer yen from one player to another"""
    user = update.effective_user
    sender = db.get_player(user.id)

    if not sender:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return

    if len(context.args) < 2:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `/giveyen @username <amount>`\n"
            "Example: `/giveyen @itadori 1000`",
            parse_mode='Markdown'
        )
        return

    # Entity-based lookup (handles users with no @username)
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
        await update.effective_message.reply_text("❌ You can't send yen to yourself!")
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
            f"❌ Not enough yen!\n"
            f"💴 You have: ¥{format_yen(sender['yen'])}\n"
            f"💸 You need: ¥{format_yen(amount)}"
        )
        return

    db.deduct_yen(user.id, amount)
    new_receiver_balance = db.add_yen(target['user_id'], amount)
    new_sender_balance = sender['yen'] - amount

    await update.effective_message.reply_text(
        f"💸 **Yen Transferred!**\n\n"
        f"👤 From: {sender['display_name']}\n"
        f"👤 To: {target['display_name']}\n"
        f"💴 Amount: ¥{format_yen(amount)}\n\n"
        f"💰 Your balance: ¥{format_yen(new_sender_balance)}\n"
        f"💰 Their balance: ¥{format_yen(new_receiver_balance)}\n\n"
        f"🌀 *The yen flows like cursed energy...*",
        parse_mode='Markdown'
    )


async def rank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show rank progress and promotion requirements"""
    user = update.effective_user
    player = db.get_player(user.id)

    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return

    rank_order = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
    rank_emojis = {
        'Grade 4': '🔰', 'Grade 3': '⚔️', 'Grade 2': '💠',
        'Grade 1': '👑', 'Special Grade': '✨'
    }
    requirements = {
        'Grade 3': {'level': 5, 'wins': 10, 'yen': 10000},
        'Grade 2': {'level': 15, 'wins': 30, 'yen': 30000},
        'Grade 1': {'level': 30, 'wins': 60, 'yen': 80000},
        'Special Grade': {'level': 50, 'wins': 100, 'yen': 200000},
    }

    current = player['rank']
    emoji = rank_emojis.get(current, '❓')
    idx = rank_order.index(current) if current in rank_order else 0

    text = (
        f"{emoji} **Rank Status: {current}**\n"
        f"{'━' * 22}\n"
        f"⭐ Level: {player['level']}\n"
        f"🏆 Wins: {player['wins']} | 💀 Losses: {player['losses']}\n"
        f"💴 Yen: ¥{format_yen(player['yen'])}\n"
        f"{'━' * 22}\n"
    )

    if idx >= len(rank_order) - 1:
        text += "\n✨ *You have reached the highest rank — Special Grade Sorcerer!*"
    else:
        next_rank = rank_order[idx + 1]
        req = requirements[next_rank]
        next_emoji = rank_emojis[next_rank]
        lv_ok = "✅" if player['level'] >= req['level'] else f"❌ (need {req['level']})"
        win_ok = "✅" if player['wins'] >= req['wins'] else f"❌ (need {req['wins']})"
        yen_ok = "✅" if player['yen'] >= req['yen'] else f"❌ (need ¥{format_yen(req['yen'])})"
        text += (
            f"\n**Next rank:** {next_emoji} {next_rank}\n"
            f"{'━' * 22}\n"
            f"⭐ Level {req['level']}: {lv_ok}\n"
            f"🏆 {req['wins']} Wins: {win_ok}\n"
            f"💴 ¥{format_yen(req['yen'])}: {yen_ok}\n"
        )

    await update.effective_message.reply_text(text, parse_mode='Markdown')


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Quick combat stats card"""
    user = update.effective_user
    player = db.get_player(user.id)

    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return

    character = db.get_character(player['character_id']) if player['character_id'] else None
    char_name = character['name'] if character else 'None chosen'

    text = (
        f"⚔️ **Combat Stats — {player['display_name']}**\n"
        f"{'━' * 24}\n"
        f"🎭 Character: {char_name}\n"
        f"🏅 Rank: {player['rank']} | ⭐ Lv.{player['level']}\n"
        f"{'━' * 24}\n"
        f"❤️ HP:            {player['hp']}/{player['max_hp']}\n"
        f"⚡ Cursed Energy: {player['cursed_energy']}/{player['max_cursed_energy']}\n"
        f"⚔️ Attack:        {player['attack']}\n"
        f"🛡️ Defense:       {player['defense']}\n"
        f"💨 Speed:         {player['speed']}\n"
        f"{'━' * 24}\n"
        f"🏆 Wins: {player['wins']}  💀 Losses: {player['losses']}  📊 WR: {player['win_rate']}%\n"
    )

    await update.effective_message.reply_text(text, parse_mode='Markdown')


async def energy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Restore cursed energy for yen"""
    user = update.effective_user
    player = db.get_player(user.id)

    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return

    cost = 300
    restore = 50

    if player['cursed_energy'] >= player['max_cursed_energy']:
        await update.effective_message.reply_text(
            f"⚡ Your cursed energy is already full! ({player['cursed_energy']}/{player['max_cursed_energy']})"
        )
        return

    if player['yen'] < cost:
        await update.effective_message.reply_text(
            f"❌ Not enough yen!\n"
            f"💸 Cost: ¥{format_yen(cost)}\n"
            f"💴 You have: ¥{format_yen(player['yen'])}"
        )
        return

    db.deduct_yen(user.id, cost)
    db.update_cursed_energy(user.id, restore)
    refreshed = db.get_player(user.id)

    await update.effective_message.reply_text(
        f"⚡ **Cursed Energy Restored!**\n\n"
        f"✅ +{restore} CE\n"
        f"⚡ Energy: {refreshed['cursed_energy']}/{refreshed['max_cursed_energy']}\n"
        f"💰 Cost: ¥{format_yen(cost)}\n"
        f"💴 Remaining: ¥{format_yen(refreshed['yen'])}\n\n"
        f"🌀 *Channel the cursed energy within you...*",
        parse_mode='Markdown'
    )

# ═══════════════════════════════════════════════════════════════
# CALLBACK HANDLERS
# ═══════════════════════════════════════════════════════════════

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard callbacks"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    
    if data == 'choose_char':
        await characters_command(update, context)
    elif data == 'start_battle':
        await battle_command(update, context)
    elif data == 'missions':
        await missions_command(update, context)
    elif data.startswith('select_char_'):
        char_id = int(data.split('_')[2])
        await select_character(update, context, char_id)
    elif data.startswith('battle_attack_'):
        await handle_battle_action(update, context, 'attack')
    elif data.startswith('battle_tech_'):
        await handle_battle_action(update, context, 'technique')
    elif data.startswith('battle_defend_'):
        await handle_battle_action(update, context, 'defend')
    elif data == 'battle_flee':
        await handle_battle_flee(update, context)
    elif data.startswith('buy_'):
        item_id = int(data.split('_')[1])
        await handle_purchase(update, context, item_id)
    elif data.startswith('pvp_accept_'):
        challenger_id = int(data.split('_')[2])
        await handle_pvp_accept(update, context, challenger_id)
    elif data.startswith('pvp_decline_'):
        await handle_pvp_decline(update, context)

async def select_character(update: Update, context: ContextTypes.DEFAULT_TYPE, char_id: int):
    """Handle character selection"""
    query = update.callback_query
    user = query.from_user
    
    character = db.get_character(char_id)
    player = db.get_player(user.id)
    
    if player['yen'] < character['cost']:
        await query.edit_message_text(
            f"❌ **Not enough yen!**\n"
            f"💰 Cost: ¥{format_yen(character['cost'])}\n"
            f"💴 You have: ¥{format_yen(player['yen'])}",
            parse_mode='Markdown'
        )
        return
    
    # Deduct yen and assign character
    db.deduct_yen(user.id, character['cost'])
    db.set_player_character(user.id, char_id)
    
    await query.edit_message_text(
        f"✅ **Character Unlocked!**\n\n"
        f"🎭 *{character['name']}*\n"
        f"💬 \"{character['quote']}\"\n\n"
        f"🔮 **Technique:** {character['technique']}\n"
        f"⚔️ ATK: {character['attack']}\n"
        f"🛡️ DEF: {character['defense']}\n"
        f"💨 SPD: {character['speed']}\n\n"
        f"💰 *Remaining Yen:* ¥{format_yen(player['yen'] - character['cost'])}",
        parse_mode='Markdown'
    )

async def handle_battle_action(update: Update, context: ContextTypes.DEFAULT_TYPE, action: str):
    """Handle battle actions"""
    query = update.callback_query
    user = query.from_user
    battle = context.user_data.get('current_battle')
    
    if not battle:
        await query.edit_message_text("❌ Battle expired! Start a new one with /battle")
        return
    
    player = db.get_player(user.id)
    spirit = battle['spirit']
    
    # Player turn
    if action == 'attack':
        damage = game.calculate_damage(player['attack'], spirit['defense'])
        battle['spirit_hp'] -= damage
        action_text = f"⚔️ You attacked for {damage} damage!"
    elif action == 'technique':
        if player['cursed_energy'] >= 20:
            damage = game.calculate_damage(player['attack'] * 2, spirit['defense'])
            battle['spirit_hp'] -= damage
            db.update_cursed_energy(user.id, -20)
            action_text = f"🔮 **{player['techniques'][0] if player['techniques'] else 'Cursed Technique'}!** {damage} damage!"
        else:
            await query.answer("❌ Not enough cursed energy!", show_alert=True)
            return
    elif action == 'defend':
        action_text = "🛡️ You brace for impact!"
    
    # Check if spirit defeated
    if battle['spirit_hp'] <= 0:
        # Victory!
        db.add_yen(user.id, spirit['reward'])
        db.add_xp(user.id, spirit['xp'])
        
        await query.edit_message_text(
            f"🎉 **VICTORY!**\n\n"
            f"👹 *{spirit['name']}* has been exorcised!\n\n"
            f"💰 **Reward:** ¥{format_yen(spirit['reward'])}\n"
            f"⭐ **XP:** +{spirit['xp']}\n\n"
            f"🔥 *Domain Expansion... of your wallet!*",
            parse_mode='Markdown'
        )
        context.user_data.pop('current_battle', None)
        return
    
    # Spirit turn
    spirit_damage = game.calculate_damage(spirit['attack'], player['defense'])
    if action == 'defend':
        spirit_damage = int(spirit_damage * 0.5)
    
    battle['player_hp'] -= spirit_damage
    
    # Check if player defeated
    if battle['player_hp'] <= 0:
        db.update_hp(user.id, 0)
        await query.edit_message_text(
            f"💀 **DEFEAT...**\n\n"
            f"👹 *{spirit['name']}* was too strong...\n\n"
            f"🔄 Use /heal to recover and try again!",
            parse_mode='Markdown'
        )
        context.user_data.pop('current_battle', None)
        return
    
    # Update display
    battle['turn'] += 1
    
    text = (
        f"⚔️ **BATTLE — Turn {battle['turn']}**\n\n"
        f"👤 *You* | ❤️ {battle['player_hp']}/{player['max_hp']} | ⚡ {player['cursed_energy']}\n"
        f"👹 *{spirit['name']}* | ❤️ {battle['spirit_hp']}/{spirit['hp']}\n\n"
        f"{action_text}\n"
        f"👹 The spirit counterattacks for {spirit_damage} damage!\n\n"
        f"⚔️ What will you do?"
    )
    
    keyboard = [
        [
            InlineKeyboardButton("⚔️ Attack", callback_data=f"battle_attack_{spirit['id']}"),
            InlineKeyboardButton("🔮 Technique", callback_data=f"battle_tech_{spirit['id']}")
        ],
        [
            InlineKeyboardButton("🛡️ Defend", callback_data=f"battle_defend_{spirit['id']}"),
            InlineKeyboardButton("💨 Flee", callback_data="battle_flee")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def handle_battle_flee(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle fleeing from battle"""
    query = update.callback_query
    
    context.user_data.pop('current_battle', None)
    
    await query.edit_message_text(
        "💨 **You fled the battle!**\n\n"
        "Sometimes retreat is the best strategy...\n"
        "Use /battle to fight again!",
        parse_mode='Markdown'
    )

async def handle_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE, item_id: int):
    """Handle shop purchases"""
    query = update.callback_query
    user = query.from_user
    
    item = db.get_shop_item(item_id)
    player = db.get_player(user.id)
    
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

async def handle_pvp_accept(update: Update, context: ContextTypes.DEFAULT_TYPE, challenger_id: int):
    """Handle PvP accept"""
    query = update.callback_query
    user = query.from_user
    
    # Start PvP battle logic here
    await query.edit_message_text(
        f"⚔️ **BATTLE START!**\n\n"
        f"@{db.get_player(challenger_id)['username']} vs @{user.username}\n\n"
        f"🎲 Rolling for first move...",
        parse_mode='Markdown'
    )

async def handle_pvp_decline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle PvP decline"""
    query = update.callback_query
    
    await query.edit_message_text(
        "❌ **Challenge Declined**\n\n"
        "The opponent chose not to fight...",
        parse_mode='Markdown'
    )

# ═══════════════════════════════════════════════════════════════
# ADDITIONAL OWNER COMMANDS
# ═══════════════════════════════════════════════════════════════

async def removeyen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner command to remove yen"""
    if not is_owner(update.effective_user.id):
        return
    
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ Usage: `.removeyen @username <amount>`")
        return
    
    target_username = parts[1].replace('@', '')
    try:
        amount = int(parts[2])
    except ValueError:
        await update.effective_message.reply_text("❌ Amount must be a number!")
        return
    
    target = db.get_user_by_username(target_username)
    if target:
        new_balance = db.remove_yen(target['user_id'], amount)
        await update.effective_message.reply_text(
            f"✅ Removed ¥{format_yen(amount)} from @{target_username}\n"
            f"💰 New Balance: ¥{format_yen(new_balance)}"
        )
    else:
        await update.effective_message.reply_text(f"❌ User @{target_username} not found!")

async def setrank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner command to set player rank"""
    if not is_owner(update.effective_user.id):
        return
    
    parts = update.effective_message.text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text("⚠️ Usage: `.setrank @username <rank>`")
        return
    
    target_username = parts[1].replace('@', '')
    rank = ' '.join(parts[2:])  # rank may contain spaces e.g. "Special Grade"
    
    target = db.get_user_by_username(target_username)
    if target:
        db.set_rank(target['user_id'], rank)
        await update.effective_message.reply_text(
            f"✅ Set @{target_username}'s rank to **{rank}**",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text(f"❌ User @{target_username} not found!")

async def daily_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Daily reward"""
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
            "⏰ **Already claimed!**\n\n"
            "Come back in 24 hours...",
            parse_mode='Markdown'
        )

async def heal_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Heal player"""
    user = update.effective_user
    cost = db.heal_player(user.id)
    
    if cost is not None:
        await update.effective_message.reply_text(
            f"❤️ **Healed!**\n\n"
            f"💰 Cost: ¥{format_yen(cost)}\n"
            f"✅ HP restored to full!",
            parse_mode='Markdown'
        )
    else:
        await update.effective_message.reply_text("❌ Not enough yen to heal!")

async def inventory_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show inventory"""
    user = update.effective_user
    items = db.get_inventory(user.id)
    
    if not items:
        await update.effective_message.reply_text("🎒 Your inventory is empty!")
        return
    
    text = "🎒 **Inventory**\n\n"
    for item in items:
        text += f"• **{item['name']}** x{item['quantity']}\n"
    
    await update.effective_message.reply_text(text, parse_mode='Markdown')

async def techniques_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show techniques"""
    user = update.effective_user
    player = db.get_player(user.id)
    
    text = "🔮 **Your Techniques**\n\n"
    
    if not player['techniques']:
        text += "No techniques unlocked yet!\nBuy them from /shop"
    else:
        for tech in player['techniques']:
            tech_info = db.get_technique(tech)
            text += (
                f"**{tech_info['name']}**\n"
                f"📖 {tech_info['description']}\n"
                f"⚡ Cost: {tech_info['energy_cost']} CE\n\n"
            )
    
    await update.effective_message.reply_text(text, parse_mode='Markdown')

# ═══════════════════════════════════════════════════════════════
# ERROR HANDLER
# ═══════════════════════════════════════════════════════════════

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Log errors"""
    logger.error(f"Update {update} caused error {context.error}")

# ═══════════════════════════════════════════════════════════════
# MAIN FUNCTION
# ═══════════════════════════════════════════════════════════════

def main():
    """Start the bot"""
    application = Application.builder().token(BOT_TOKEN).build()
    
    # Command handlers
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("profile", profile_command))
    application.add_handler(CommandHandler("characters", characters_command))
    application.add_handler(CommandHandler("battle", battle_command))
    application.add_handler(CommandHandler("pvp", pvp_command))
    application.add_handler(CommandHandler("shop", shop_command))
    application.add_handler(CommandHandler("missions", missions_command))
    application.add_handler(CommandHandler("leaderboard", leaderboard_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("daily", daily_command))
    application.add_handler(CommandHandler("heal", heal_command))
    application.add_handler(CommandHandler("inventory", inventory_command))
    application.add_handler(CommandHandler("techniques", techniques_command))
    application.add_handler(CommandHandler("giveyen", giveyen_command))
    application.add_handler(CommandHandler("rank", rank_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("energy", energy_command))
    
    # Owner commands (using MessageHandler for dot prefix)
    application.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r'^\.addyen'),
        addyen_command
    ))
    application.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r'^\.removeyen'),
        removeyen_command
    ))
    application.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r'^\.setrank'),
        setrank_command
    ))
    
    # Callback handlers
    application.add_handler(CallbackQueryHandler(button_callback))
    
    # Error handler
    application.add_error_handler(error_handler)
    
    # Start bot
    print("🌀 Jujutsu Kaisen Bot is running...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()

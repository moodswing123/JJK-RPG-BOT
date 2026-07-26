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
from image_generator import ImageGenerator
from utils import is_owner, format_yen

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Initialize database, game engine, and image generator
db = Database(DATABASE_URL)
game = GameEngine(db)
image_gen = ImageGenerator()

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
        f"• `/pvp bot` — Fight the bot\n"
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
    """Show player profile with character skin image"""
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
    
    # Send character skin image if character is selected
    if character:
        try:
            char_image = image_gen.generate_character_skin(character, player)
            await update.effective_message.reply_photo(
                photo=char_image,
                caption=profile_text,
                parse_mode='Markdown'
            )
        except Exception as e:
            logger.error(f"Error generating character image: {e}")
            await update.effective_message.reply_text(profile_text, parse_mode='Markdown')
    else:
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
    """Challenge another player to PvP or fight the bot"""
    user = update.effective_user
    chat = update.effective_chat
    
    if chat.type == 'private':
        await update.effective_message.reply_text("❌ PvP only works in groups!")
        return
    
    if len(context.args) < 1:
        await update.effective_message.reply_text("⚠️ Usage: `/pvp @username` or `/pvp bot`", parse_mode='Markdown')
        return
    
    target_arg = context.args[0].lower()
    
    # Check if fighting bot
    if target_arg == 'bot':
        return await pvp_bot_command(update, context)
    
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
    
    # Get characters for both players
    challenger_char = db.get_character(challenger['character_id']) if challenger['character_id'] else None
    opponent_char = db.get_character(opponent['character_id']) if opponent['character_id'] else None
    
    if not challenger_char or not opponent_char:
        await update.effective_message.reply_text("❌ Both players must choose a character first!")
        return
    
    # Determine who goes first
    first_player = challenger if challenger['speed'] >= opponent['speed'] else opponent
    first_tag = f"@{user.username or user.first_name}" if first_player['user_id'] == user.id else f"@{target['username'] or target['display_name']}"
    
    text = (
        f"⚔️ **PVP CHALLENGE**\n\n"
        f"👤 {challenger['display_name']} vs {opponent['display_name']}\n"
        f"🎭 {challenger_char['name']} vs {opponent_char['name']}\n\n"
        f"🏃 **First to move:** {first_tag}\n\n"
        f"@{target['username'] or target['display_name']}, do you accept?"
    )
    
    keyboard = [
        [
            InlineKeyboardButton("✅ Accept", callback_data=f"pvp_accept_{user.id}"),
            InlineKeyboardButton("❌ Decline", callback_data=f"pvp_decline_{user.id}")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    # Generate battle image
    try:
        battle_image = image_gen.generate_pvp_battle_display(
            challenger, opponent, challenger_char, opponent_char, turn=1
        )
        await update.effective_message.reply_photo(
            photo=battle_image,
            caption=text,
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Error generating battle image: {e}")
        await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')

async def pvp_bot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fight against the bot AI"""
    user = update.effective_user
    player = db.get_player(user.id)
    
    if not player or not player['character_id']:
        await update.effective_message.reply_text("❌ Choose a character first! Use /characters")
        return
    
    # Create bot opponent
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
        'wins': 50,
        'losses': 10,
        'win_rate': 83.3
    }
    
    player_char = db.get_character(player['character_id'])
    bot_char = db.get_character(bot_player['character_id']) if bot_player['character_id'] else player_char
    
    # Determine who goes first
    first_player = "You" if player['speed'] >= bot_player['speed'] else "Bot"
    
    text = (
        f"⚔️ **BOT CHALLENGE**\n\n"
        f"👤 {player['display_name']} vs {bot_player['display_name']}\n"
        f"🎭 {player_char['name']} vs {bot_char['name']}\n\n"
        f"🏃 **First to move:** {first_player}\n\n"
        f"⚠️ The bot awaits your move!"
    )
    
    keyboard = [
        [
            InlineKeyboardButton("⚔️ Attack", callback_data="pvp_bot_attack"),
            InlineKeyboardButton("🔮 Technique", callback_data="pvp_bot_technique")
        ],
        [
            InlineKeyboardButton("🛡️ Defend", callback_data="pvp_bot_defend"),
            InlineKeyboardButton("💨 Flee", callback_data="pvp_bot_flee")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    # Generate battle image
    try:
        battle_image = image_gen.generate_pvp_battle_display(
            player, bot_player, player_char, bot_char, turn=1
        )
        await update.effective_message.reply_photo(
            photo=battle_image,
            caption=text,
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Error generating bot battle image: {e}")
        await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')
    
    # Store bot battle state
    context.user_data['bot_battle'] = {
        'bot_player': bot_player,
        'bot_char': bot_char,
        'turn': 1,
        'player_hp': player['hp'],
        'bot_hp': bot_player['hp']
    }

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
        f"/pvp bot — Fight the bot AI (groups only)\n"
        f"/heal — Restore HP (¥500)\n"
        f"/energy — Restore cursed energy (¥300)\n"
        f"{'━' * 28}\n"
        f"**🎒 Inventory & Skills**\n"
        f"/inventory — View all your items\n"
        f"/equip [item name] — Equip an item\n"
        f"/learn [skill name] — Learn a technique\n"
        f"/techniques — View learned techniques\n"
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
        f"`.removerank @user` — Reduce rank by 1 grade\n"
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
        'Grade 3': {'level': 5, 'wins': 100, 'yen': 10000},
        'Grade 2': {'level': 15, 'wins': 300, 'yen': 3000000},
        'Grade 1': {'level': 30, 'wins': 600, 'yen': 800000000},
        'Special Grade': {'level': 50, 'wins': 1000, 'yen': 200000000000},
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

async def inventory_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show full inventory"""
    user = update.effective_user
    player = db.get_player(user.id)
    
    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return
    
    items = db.get_inventory(user.id)
    
    if not items:
        await update.effective_message.reply_text("🎒 Your inventory is empty!")
        return
    
    text = "🎒 **Your Inventory**\n"
    text += f"{'━' * 30}\n\n"
    
    for i, item in enumerate(items, 1):
        text += (
            f"**{i}. {item['name']}**\n"
            f"   📖 {item['description']}\n"
            f"   💰 Value: ¥{format_yen(item['price'])}\n"
            f"   Type: {item['type']}\n\n"
        )
    
    text += f"{'━' * 30}\n"
    text += f"**Total Items:** {len(items)}\n\n"
    text += f"*Use `/equip [item name]` to equip an item*"
    
    await update.effective_message.reply_text(text, parse_mode='Markdown')

async def equip_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Equip an item from inventory"""
    user = update.effective_user
    player = db.get_player(user.id)
    
    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return
    
    if len(context.args) < 1:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `/equip [item name]`\n"
            "Example: `/equip Cursed Tool: Slaughter Demon`\n\n"
            "Use `/inventory` to see available items",
            parse_mode='Markdown'
        )
        return
    
    item_name = ' '.join(context.args)
    items = db.get_inventory(user.id)
    
    item = None
    for inv_item in items:
        if inv_item['name'].lower() == item_name.lower():
            item = inv_item
            break
    
    if not item:
        await update.effective_message.reply_text(
            f"❌ Item '{item_name}' not found in your inventory!\n"
            f"Use `/inventory` to check your items."
        )
        return
    
    # Apply item effects
    if item['type'] == 'weapon':
        effect = eval(item['effect']) if item['effect'] else {}
        if 'attack' in effect:
            new_attack = player['attack'] + effect['attack']
            db.update_player_stat(user.id, 'attack', new_attack)
            player['attack'] = new_attack
        if 'defense' in effect:
            new_defense = player['defense'] + effect['defense']
            db.update_player_stat(user.id, 'defense', new_defense)
            player['defense'] = new_defense
    
    await update.effective_message.reply_text(
        f"✅ **Item Equipped!**\n\n"
        f"🎒 *{item['name']}* equipped successfully!\n"
        f"⚔️ Attack: {player['attack']}\n"
        f"🛡️ Defense: {player['defense']}",
        parse_mode='Markdown'
    )

async def learn_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Learn a technique from inventory"""
    user = update.effective_user
    player = db.get_player(user.id)
    
    if not player:
        await update.effective_message.reply_text("❌ You haven't started yet! Use /start")
        return
    
    if len(context.args) < 1:
        await update.effective_message.reply_text(
            "⚠️ **Usage:** `/learn [skill name]`\n"
            "Example: `/learn Reverse Cursed Technique Scroll`\n\n"
            "Use `/inventory` to see available skills",
            parse_mode='Markdown'
        )
        return
    
    skill_name = ' '.join(context.args)
    items = db.get_inventory(user.id)
    
    skill = None
    for item in items:
        if item['type'] == 'technique' and item['name'].lower() == skill_name.lower():
            skill = item
            break
    
    if not skill:
        await update.effective_message.reply_text(
            f"❌ Technique '{skill_name}' not found in your inventory!\n"
            f"Use `/inventory` to check your available techniques."
        )
        return
    
    # Check if already learned
    if skill['name'] in player['techniques']:
        await update.effective_message.reply_text(
            f"❌ You have already learned **{skill['name']}**!"
        )
        return
    
    # Learn the technique
    db.learn_technique(user.id, skill['name'])
    
    await update.effective_message.reply_text(
        f"✅ **Technique Learned!**\n\n"
        f"🔮 **{skill['name']}**\n"
        f"📖 {skill['description']}\n\n"
        f"You can now use this technique in battle!",
        parse_mode='Markdown'
    )

async def techniques_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show techniques"""
    user = update.effective_user
    player = db.get_player(user.id)
    
    text = "🔮 **Your Techniques**\n\n"
    
    if not player['techniques']:
        text += "No techniques unlocked yet!\nBuy them from /shop and use `/learn [skill name]`"
    else:
        for i, tech in enumerate(player['techniques'], 1):
            text += f"{i}. **{tech}**\n"
    
    await update.effective_message.reply_text(text, parse_mode='Markdown')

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
    elif data.startswith('pvp_bot_'):
        await handle_pvp_bot_action(update, context, data)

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
        
        victory_text = (
            f"🎉 **VICTORY!**\n\n"
            f"👹 *{spirit['name']}* has been exorcised!\n\n"
            f"💰 **Reward:** ¥{format_yen(spirit['reward'])}\n"
            f"⭐ **XP:** +{spirit['xp']}\n\n"
            f"🔥 *Domain Expansion... of your wallet!*"
        )
        
        # Try to send victory image
        try:
            victory_image = image_gen.generate_battle_result(player, spirit, 
                                                             db.get_character(player['character_id']), 
                                                             spirit['reward'])
            await query.edit_message_media(
                media=victory_image,
                caption=victory_text,
                parse_mode='Markdown'
            )
        except:
            await query.edit_message_text(victory_text, parse_mode='Markdown')
        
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

async def handle_pvp_bot_action(update: Update, context: ContextTypes.DEFAULT_TYPE, data: str):
    """Handle bot PvP actions"""
    query = update.callback_query
    user = query.from_user
    player = db.get_player(user.id)
    bot_battle = context.user_data.get('bot_battle')
    
    if not bot_battle:
        await query.edit_message_text("❌ Bot battle expired!")
        return
    
    action = data.split('_')[2]  # attack, technique, defend, flee
    
    bot_player = bot_battle['bot_player']
    bot_char = bot_battle['bot_char']
    player_char = db.get_character(player['character_id'])
    
    # Player action
    if action == 'attack':
        damage = game.calculate_damage(player['attack'], bot_player['defense'])
        bot_battle['bot_hp'] -= damage
        action_text = f"⚔️ You attacked for {damage} damage!"
    elif action == 'technique':
        if player['cursed_energy'] >= 20:
            damage = game.calculate_damage(player['attack'] * 2, bot_player['defense'])
            bot_battle['bot_hp'] -= damage
            db.update_cursed_energy(user.id, -20)
            action_text = f"🔮 **Technique!** {damage} damage!"
        else:
            await query.answer("❌ Not enough cursed energy!", show_alert=True)
            return
    elif action == 'defend':
        action_text = "🛡️ You brace for impact!"
    elif action == 'flee':
        await query.edit_message_text(
            "💨 **You fled from the bot!**\n\n"
            "Even the strongest sorcerers retreat sometimes...",
            parse_mode='Markdown'
        )
        context.user_data.pop('bot_battle', None)
        return
    
    # Check if bot defeated
    if bot_battle['bot_hp'] <= 0:
        reward = int(2000 * (player['level'] / 10))
        db.add_yen(user.id, reward)
        db.add_xp(user.id, int(reward * 0.5))
        
        victory_text = (
            f"🎉 **VICTORY AGAINST THE BOT!**\n\n"
            f"🤖 *{bot_player['display_name']}* has been defeated!\n\n"
            f"💰 **Reward:** ¥{format_yen(reward)}\n"
            f"⭐ **XP:** +{int(reward * 0.5)}\n\n"
            f"🔥 *Impressive! You defeated the AI!*"
        )
        await query.edit_message_text(victory_text, parse_mode='Markdown')
        context.user_data.pop('bot_battle', None)
        return
    
    # Bot turn - random action
    import random
    bot_action = random.choice(['attack', 'technique', 'defend', 'defend'])
    
    if bot_action == 'attack':
        bot_damage = game.calculate_damage(bot_player['attack'], player['defense'])
        bot_battle['player_hp'] -= bot_damage
        bot_action_text = f"🤖 Bot attacked for {bot_damage} damage!"
    elif bot_action == 'technique':
        bot_damage = game.calculate_damage(int(bot_player['attack'] * 1.5), player['defense'])
        bot_battle['player_hp'] -= bot_damage
        bot_action_text = f"🤖 Bot used Technique for {bot_damage} damage!"
    else:
        bot_damage = 0
        bot_action_text = "🤖 Bot defended!"
    
    if bot_action == 'defend':
        bot_damage = 0
    
    # Check if player defeated
    if bot_battle['player_hp'] <= 0:
        db.update_hp(user.id, 0)
        await query.edit_message_text(
            f"💀 **DEFEAT BY THE BOT!**\n\n"
            f"🤖 The bot was too strong...\n\n"
            f"🔄 Use /heal and try again!",
            parse_mode='Markdown'
        )
        context.user_data.pop('bot_battle', None)
        return
    
    # Update display
    bot_battle['turn'] += 1
    
    text = (
        f"⚔️ **BOT BATTLE — Turn {bot_battle['turn']}**\n\n"
        f"👤 *You* | ❤️ {bot_battle['player_hp']}/{player['max_hp']}\n"
        f"🤖 *Bot* | ❤️ {bot_battle['bot_hp']}/{bot_player['hp']}\n\n"
        f"{action_text}\n"
        f"{bot_action_text}\n\n"
        f"⚔️ What will you do?"
    )
    
    keyboard = [
        [
            InlineKeyboardButton("⚔️ Attack", callback_data="pvp_bot_attack"),
            InlineKeyboardButton("🔮 Technique", callback_data="pvp_bot_technique")
        ],
        [
            InlineKeyboardButton("🛡️ Defend", callback_data="pvp_bot_defend"),
            InlineKeyboardButton("💨 Flee", callback_data="pvp_bot_flee")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')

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

async def removerank_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner command to reduce player rank by one grade"""
    if not is_owner(update.effective_user.id):
        await update.effective_message.reply_text(
            "⛔ **Forbidden.**\n"
            "Only the Six Eyes can use this command.",
            parse_mode='Markdown'
        )
        return
    
    parts = update.effective_message.text.split()
    if len(parts) < 2:
        await update.effective_message.reply_text("⚠️ Usage: `.removerank @username`")
        return
    
    target_username = parts[1].replace('@', '')
    target = db.get_user_by_username(target_username)
    
    if not target:
        await update.effective_message.reply_text(f"❌ User @{target_username} not found!")
        return
    
    rank_order = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']
    current_rank = target['rank']
    
    try:
        current_idx = rank_order.index(current_rank)
        if current_idx == 0:
            await update.effective_message.reply_text(
                f"❌ @{target_username} is already at the lowest rank (Grade 4)!"
            )
            return
        
        new_rank = rank_order[current_idx - 1]
        db.set_rank(target['user_id'], new_rank)
        
        await update.effective_message.reply_text(
            f"✅ Reduced @{target_username}'s rank\n"
            f"📉 {current_rank} → {new_rank}",
            parse_mode='Markdown'
        )
    except ValueError:
        await update.effective_message.reply_text(f"❌ Invalid rank: {current_rank}")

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
    application.add_handler(CommandHandler("equip", equip_command))
    application.add_handler(CommandHandler("learn", learn_command))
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
    application.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r'^\.removerank'),
        removerank_command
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

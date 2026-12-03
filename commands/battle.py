"""Core PvE battle entry and battle-state reset commands.

Combat move resolution remains in the existing battle engine for compatibility;
this module owns the user-facing battle start and flee command handlers.
"""
from telegram import Update
from telegram.ext import ContextTypes
import time


def build_battle_commands(db, game, format_yen, image_gen=None):
    async def battle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        player = db.get_player(user.id)
        if context.args and context.args[0].casefold() in {"stats", "status"}:
            if not player:
                await update.effective_message.reply_text("❌ Use /start first!")
                return
            stats = db.get_battle_statistics(user.id)
            vows = player.get("vows") or []
            shikigami = player.get("shikigami") or []
            lines = ["⚔️ **Battle Statistics & Active Effects**", ""]
            lines.append("⚖️ **Active Vows**")
            if vows:
                lines.extend(f"• {v.get('key', 'Unknown vow')} — {int(v.get('uses', 0))} attacks" for v in vows)
            else:
                lines.append("• None")
            lines.append("\n🐺 **Active Shikigami**")
            active_shikigami = [s for s in shikigami if s.get("active", True)]
            if active_shikigami:
                lines.extend(f"• {s.get('name', 'Unknown')} — Lv.{s.get('level', 1)} | Mastery {s.get('mastery', 0)}" for s in active_shikigami)
            else:
                lines.append("• None")
            lines.extend([
                "\n📊 **Lifetime Battle Record**",
                f"• Battles: {stats['total_battles']} | PvP wins: {stats['pvp_wins']}",
                f"• Best combo: {stats['best_combo']} | Combo milestones: {stats['combo_milestones']}",
                f"• Perfect moments: {stats['perfect_moments']} | Black Flashes: {stats['black_flash_moments']}",
            ])
            live = context.user_data.get("pve_battle") or context.user_data.get("bot_battle")
            if not live and update.effective_chat:
                live = db.get_active_pvp_battle(user.id, update.effective_chat.id)
            if live:
                lines.extend(["\n🔥 **Current Battle**", f"• Turn: {live.get('turn', 1)} | Combo: {live.get('combo', 0)}"])
                if "spirit_hp" in live:
                    lines.append(f"• Enemy HP: {live.get('spirit_hp', 0)}")
                elif "bot_hp" in live:
                    lines.append(f"• Enemy HP: {live.get('bot_hp', 0)}")
                elif "round" in live:
                    lines.append(f"• PvP round: {live.get('round', 1)} | Battle ID: {live.get('battle_id', '?')}")
            else:
                lines.append("\nNo active PvE or bot battle. Use `/battle` to begin.")
            await update.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")
            return
        if not player or not player["character_id"]:
            await update.effective_message.reply_text("❌ Choose a character first! Use /characters")
            return
        if context.user_data.get("pve_battle"):
            await update.effective_message.reply_text("❌ You're already in a PvE battle! Use /flee to escape.")
            return
        if context.user_data.get("bot_battle"):
            await update.effective_message.reply_text("❌ You're already in a bot battle! Use /flee to escape.")
            return
        if update.effective_chat and db.get_active_pvp_battle(user.id, update.effective_chat.id):
            await update.effective_message.reply_text(
                "❌ Finish your active PvP battle first. Use /flee to escape."
            )
            return

        # Pass the complete current player record so enemy power follows the
        # equipped character and recalculated stats, not only an old level.
        spirit = game.generate_cursed_spirit(player)
        context.user_data["pve_battle"] = {
            "spirit": spirit,
            "turn": 1,
            "player_hp": player["hp"],
            "spirit_hp": spirit["hp"],
            "initiative": "player" if player.get("speed", 10) >= spirit.get("speed", 10) else "spirit",
            "started_at": time.time(),
            "unlimited_ce": bool(context.user_data.pop("unlimited_ce_battles", 0)),
        }
        char = db.get_character(player["character_id"])
        attacks = char.get("attacks", []) if char else []
        atk_hint = "\n".join(f"  /a {a['num']} — {a['name']}" for a in attacks)
        text = (
            "👹 **CURSED SPIRIT APPEARS!**\n\n"
            f"*{spirit['name']}* (Grade {spirit['grade']})\n"
            f"❤️ HP: {spirit['hp']}\n"
            f"⚔️ ATK: {spirit['attack']} | 🛡️ DEF: {spirit['defense']} | 💨 SPD: {spirit.get('speed', 0)}\n\n"
            f"**YOU**\n❤️ HP: {player['hp']}/{player['max_hp']} | ⚡ CE: {player['cursed_energy']}/{player['max_cursed_energy']}\n"
            f"⚔️ ATK: {player['attack']} | 🛡️ DEF: {player['defense']} | 💨 SPD: {player['speed']}\n\n"
            f"💰 *Reward:* ¥{format_yen(spirit['reward'])}\n"
            f"⭐ *XP:* {spirit['xp']}\n\n"
            f"{'━' * 22}\n"
            "**Your Attacks:**\n"
            "  /a attack — Basic strike (free)\n"
            f"{atk_hint}\n\n"
            "📋 /a — See all moves | 💨 /flee — Escape"
        )
        if image_gen:
            try:
                battle_image = image_gen.generate_pvp_battle_display(
                    player, spirit, char,
                    {"name": spirit["name"], "grade": spirit["grade"]}, turn=1,
                )
                sent = await update.effective_message.reply_photo(
                    photo=battle_image, caption=text, parse_mode="Markdown"
                )
                context.user_data['pve_battle']['hud_message'] = {
                    'chat_id': update.effective_chat.id,
                    'message_id': sent.message_id,
                }
                return
            except Exception:
                pass
        sent = await update.effective_message.reply_text(text, parse_mode="Markdown")
        context.user_data['pve_battle']['hud_message'] = {
            'chat_id': update.effective_chat.id,
            'message_id': sent.message_id,
        }

    async def flee_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        chat = update.effective_chat
        popped = False
        for key in ("pve_battle", "bot_battle"):
            battle = context.user_data.pop(key, None)
            if battle:
                # Temporary battle HP is authoritative until the battle ends.
                # Preserve it on flee instead of restoring a stale DB value.
                if key == "pve_battle" and battle.get("player_hp") is not None:
                    db.update_hp(user.id, max(0, int(battle["player_hp"])))
                elif key == "bot_battle" and battle.get("player_hp") is not None:
                    db.update_hp(user.id, max(0, int(battle["player_hp"])))
                popped = True
        if chat:
            pvp = db.get_active_pvp_battle(user.id, chat.id)
            if pvp:
                db.finish_pvp_battle(pvp["battle_id"])
                popped = True
        cleared = db.clear_player_battles(user.id)
        if cleared and not popped:
            popped = True
        if popped:
            await update.effective_message.reply_text(
                "💨 **You fled the battle!**\n\n"
                "Sometimes retreat is the best strategy...\n"
                "_All battle state has been fully reset._",
                parse_mode="Markdown",
            )
        else:
            await update.effective_message.reply_text("❌ You're not in a battle!")

    return battle_command, flee_command

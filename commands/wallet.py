"""Wallet command for the JJK RPG Telegram bot.

The command is dependency-injected so it can be tested independently from the
monolithic bot entrypoint and reused by future command registration modules.
"""
from telegram import Update
from telegram.ext import ContextTypes
import re


def _safe_caption(text: str) -> str:
    if len(text) <= 1024:
        return text
    plain = re.sub(r"[*_`~\[\]()\\]", "", text)
    return plain[:1022].rstrip() + "…"


def build_wallet_command(db, image_gen, format_yen):
    async def wallet_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show the player's yen balance with an image and text fallback."""
        user = update.effective_user
        player = db.get_player(user.id)
        if not player:
            await update.effective_message.reply_text("❌ Use /start first!")
            return

        # Keep this as a string: a trailing comma would create a tuple and make
        # Telegram reject both the image caption and text fallback.
        wallet_text = (
            f"💴 **{player['display_name']}'s Wallet**\n"
            f"{'━' * 22}\n"
            f"💰 Balance: ¥{format_yen(player['yen'])}\n"
            f"⭐ Level: {player['level']} | 🏅 Rank: {player['rank']}\n"
            f"{'━' * 22}\n"
            f"💸 Use /shop to spend • /daily for free yen"
        )
        chat = update.effective_chat
        try:
            wallet_image = image_gen.generate_wallet_image(player) if image_gen else None
        except Exception:
            wallet_image = None

        if chat and chat.type != "private":
            try:
                if wallet_image is not None:
                    await context.bot.send_photo(
                        chat_id=user.id, photo=wallet_image, caption=wallet_text,
                        parse_mode="Markdown",
                    )
                else:
                    await context.bot.send_message(
                        chat_id=user.id, text=wallet_text, parse_mode="Markdown"
                    )
                notice = "🔒 Your wallet card was sent to your private chat with the bot."
            except Exception:
                notice = "🔒 Wallet balances are private. Open a private chat with the bot and run /wallet there."
            await update.effective_message.reply_text(notice)
            return

        if wallet_image is not None:
            try:
                await update.effective_message.reply_photo(
                    photo=wallet_image, caption=wallet_text, parse_mode="Markdown"
                )
                return
            except Exception:
                pass
        await update.effective_message.reply_text(wallet_text, parse_mode="Markdown")

    return wallet_command

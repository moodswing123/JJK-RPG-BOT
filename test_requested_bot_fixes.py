from pathlib import Path

ROOT = Path(__file__).parent
BOT = (ROOT / 'bot.py').read_text()
DB = (ROOT / 'database.py').read_text()
EXPANSION = (ROOT / 'expansion_system.py').read_text()
BATTLE = (ROOT / 'commands' / 'battle.py').read_text()
ENGINE = (ROOT / 'game_engine.py').read_text()
CONFIG = (ROOT / 'config.py').read_text()

assert 'CommandHandler("adminendbattle", adminendbattle_command)' in BOT
assert 'CommandHandler("buy", buy_command)' in BOT
assert 'if action in ("acquire", "equip", "upgrade") and name.isdigit()' in BOT
assert 'def clear_all_active_pvp_battles' in DB
assert 'self.db.deduct_yen(user_id, price)' in EXPANSION
assert 'GEAR_PRICES = {' in EXPANSION
assert "bot_starts = random.choice([True, False])" in BOT
assert "'initiative': 'bot' if bot_starts else 'player'" in BOT
assert "'reward': 20000" in ENGINE
assert EXPANSION.index('if any(g.get("gear_name"') < EXPANSION.index('self.db.deduct_yen(user_id, price)')
assert "opening_player_hp}/{player['max_hp']}" in BOT
assert 'ORDER BY type,price,id' in DB
assert 'generate_battle_gif' not in BOT
assert 'reply_animation' not in BOT
assert 'reply_video' not in BOT
assert 'BATTLE_GIF_URLS' not in BOT
assert 'ULTIMATE_DOMAIN_DAMAGE = 0' in CONFIG
assert "is_escanor_ultimate" in BOT
assert "move['damage_override'] = ULTIMATE_DOMAIN_DAMAGE" not in BOT
assert "move['ultimate_domain'] = True" in BOT
assert "move['instant_defeat'] = True" not in BOT
assert "Domain Expansion" in BOT and "DOMAIN_DAMAGE_CAP_RATIO" in BOT
assert "p1_escanor_used" in DB and "p2_escanor_used" in DB
assert "character_id = int(player.get('character_id'))" in BOT
assert "move.get('ultimate_domain')" in BOT
assert "_resolve_learned_technique" in BOT
assert "normalized.isdigit()" in BOT
assert "innate_name = player.get('innate_technique')" in BOT
assert "db.set_innate_technique(user_id, None)" in BOT
assert "cached['innate_technique'] = None" in BOT
assert "/technique awaken <name>" in BOT
assert "`/clan rename <name>`" in BOT
assert "`/clan transfer @member`" in BOT
assert "`.clan delete <name>`" in BOT
assert "`/gear acquire <name>`" in BOT
assert "`/craft [recipe]`" in BOT
assert "`/enchant <gear> <element>`" in BOT
assert "`/buy <item number or name>`" in BOT
assert "def vow_status" in EXPANSION
assert "def break_vow" in EXPANSION
assert "VOW_RULES" in EXPANSION
assert "self.db.update_vows(user_id, vows)" in EXPANSION
assert "combat_effect" in EXPANSION and "Overtime" in EXPANSION
assert "SHIKIGAMI_RULES" in EXPANSION
assert "def dismiss_shikigami" in EXPANSION
assert "self.db.update_shikigami(user_id" in EXPANSION
assert "Active Vows" in BATTLE
assert "get_battle_statistics" in BATTLE
assert '"stats", "status"' in BATTLE
assert "`/battle stats` or `/battle status`" in BOT
assert "`/shikigami` or `/shikigami status`" in BOT
assert "`/shikigami dismiss <name>` / `/shikigami train <name>`" in BOT
assert "already at full health" in EXPANSION
assert "Cosmetic name cannot be empty" in EXPANSION
assert "def update_cosmetics" in DB
assert "COSMETIC_CATALOG" in EXPANSION
assert "Unknown cosmetic" in EXPANSION
assert "Gojo Six Eyes" in EXPANSION
assert '"price": 750000' in EXPANSION
assert "Not enough yen" in EXPANSION
assert "row['price']" in BOT
assert "owner_clan_command" in BOT
assert "(r'^\\.clan(?:\\s|$)', owner_clan_command)" in BOT
assert 'def rename_clan' in DB
assert 'def transfer_clan_ownership' in DB
assert 'CREATE TABLE IF NOT EXISTS player_gear' in DB
assert 'def get_saved_gear' in DB
assert 'DELETE FROM shop_items' not in DB
print('requested bot-fix assertions passed')

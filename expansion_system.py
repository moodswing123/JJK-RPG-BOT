class ExpansionSystem:
    """
    Minimal, no-op stub of the ExpansionSystem used by bot.py.
    Replace with your full implementation later.
    """

    def __init__(self, db=None):
        self.db = db

    # Basic lifecycle / player setup
    def ensure_player(self, user_id):
        return True

    # Move resolution - return None when no expansion move found
    def resolve_move(self, user_id, move_input):
        return None

    def domain_move(self, user_id):
        # (ok, move) -> ok=False or (True, move_dict)
        return False, "No domain available"

    # Domain functions
    def unlock_domain(self, user_id):
        return False, "Domain unlock not implemented"

    def domain_clash(self, user_id, opponent_id):
        return {"winner": user_id, "score": "0-0"}

    def progress(self, user_id):
        return {
            "domain_name": None,
            "domain_refinement": 0,
            "domain_mastery": 0,
            "prestige": 0
        }

    # Profile / awakening / maximum
    def maximum(self, user_id):
        return False, "Maximum not available"

    def rct(self, user_id, mode):
        return False, "RCT not available"

    def black_flash(self, user_id, timing):
        return False, "Black Flash not available", None

    def create_vow(self, user_id, name, permanent=False):
        return True, f"Vow '{name}' created (stub)"

    def awaken_origin(self, user_id, origin):
        return True, f"Origin set to {origin}"

    def awaken_restriction(self, user_id, variant):
        return True, f"Heavenly restriction {variant} attempted (stub)"

    def evolve(self, user_id):
        return True, "Evolved (stub)"

    def set_school(self, user_id, school_name):
        return True, f"School set to {school_name}"

    # Reputation / gear / shikigami
    def reputation(self, user_id, query=""):
        return {}

    def gear(self, user_id):
        return []

    def acquire_gear(self, user_id, name):
        return False, "Gear system not implemented"

    def equip_gear(self, user_id, name):
        return False, "Gear system not implemented"

    def upgrade_gear(self, user_id, name):
        return False, "Gear system not implemented"

    def shikigami(self, user_id):
        return []

    def summon(self, user_id, name):
        return False, "Summon unavailable"

    # Raids / events / story / NPCs
    def raid_attack(self, user_id, raid_id, damage):
        return False, "Raids not implemented"

    def list_events(self):
        return []

    def join_event(self, user_id, event_id):
        return False, "Events not implemented"

    def claim_event(self, user_id, event_id):
        return False, "Events not implemented"

    def story(self, user_id, choice=None):
        return {"chapter": 1, "scene": 1}

    def npcs(self):
        return []

    def extended_missions(self, user_id):
        return []

    # Clan / crafting / materials / enchant / market / culling / prestige
    def clan(self, user_id, action, value):
        return False, "Clan system not implemented"

    def craft(self, user_id, recipe):
        return False, "Crafting not implemented"

    def recipes(self):
        return []

    def material_summary(self, user_id):
        return "No materials."

    def enchant(self, user_id, gear_name, effect_name):
        return False, "Enchanting not implemented"

    def market(self, user_id, action, item=None, price=0, listing_id=None):
        return False, "Market not implemented"

    def culling(self, user_id, action, colony):
        return False, "Culling not implemented"

    def prestige(self, user_id):
        return False, "Prestige not implemented"

    # Achievements / titles / cosmetics
    def achievements(self, user_id):
        return []

    def titles(self, user_id):
        return []

    def cosmetics(self, user_id):
        return []

    def unlock_cosmetic(self, user_id, name):
        return False, "Unlock not implemented"

    def equip_cosmetic(self, user_id, name):
        return False, "Equip not implemented"

    def weather(self):
        return {"name": "Clear", "effect": "No effect"}

    # Endgame / endless
    def endless(self, user_id, action, floor):
        return False, "Endless not implemented"

    # Profile view for /profile
    def profile(self, user_id):
        return {
            "innate_technique": None,
            "technique_mastery": 0,
            "domain_name": None,
            "domain_refinement": 0,
            "awakening": None,
            "prestige": 0,
            "school": None,
            "clan": None,
            "black_flash_record": 0,
            "black_flash_total": 0,
            "gear": [],
            "cosmetics": [],
            "title_count": 0,
            "achievement_count": 0,
            "technique": {}
        }

    # Combat integration
    def combat_effect(self, user_id, move_name, damage):
        # Return (damage, optional_text)
        return damage, ""

    def award_battle_loot(self, user_id, grade):
        return "None", 0

    def awaken_from_trigger(self, user_id, trigger):
        return None

    def unlock_achievement(self, user_id, name):
        return None

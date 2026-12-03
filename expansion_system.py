import random
import time
from datetime import datetime, timedelta
from config import (
    OWNER_ID, DOMAIN_MIN_LEVEL, DOMAIN_UNLOCK_WINS, DOMAIN_REFINEMENT_WINS,
    DOMAIN_MIN_PVP_WINS, DOMAIN_MIN_COMBO_MILESTONES, DOMAIN_MIN_PERFECT_MOMENTS,
)


GEAR_PRICES = {
    "sacred axe rita": 25000000,
    "playful cloud": 500000,
    "split soul katana": 750000,
    "inverted spear of heaven": 1000000,
    "dragon bone": 650000,
    "chain of a thousand miles": 550000,
    "black rope": 900000,
    "tokyo jujutsu robes": 250000,
    "simple domain vestments": 450000,
    "disaster curse mantle": 700000,
    "heavenly body wraps": 600000,
}

VOW_RULES = {
    "overtime": {
        "name": "Overtime",
        "aliases": ("overtime", "nanami", "after hours"),
        "effect": "Deal 25% more damage and pay 5 CE per attack.",
        "multiplier": 1.25,
        "ce_cost": 5,
    },
    "revealing one's hand": {
        "name": "Revealing One's Hand",
        "aliases": ("revealing one's hand", "revealing hand", "reveal hand"),
        "effect": "Announcing your technique increases its output by 15%.",
        "multiplier": 1.15,
    },
    "last stand": {
        "name": "Last Stand",
        "aliases": ("last stand", "sacrifice"),
        "effect": "When HP falls to 25% or lower, deal 50% more damage.",
        "low_hp_multiplier": 1.50,
    },
    "binding blade": {
        "name": "Binding Blade",
        "aliases": ("binding blade", "blade vow"),
        "effect": "Deal 30% more damage, but sacrifice 5% of current HP per attack.",
        "multiplier": 1.30,
        "hp_cost_ratio": 0.05,
    },
    "black flash oath": {
        "name": "Black Flash Oath",
        "aliases": ("black flash oath", "flash oath"),
        "effect": "Every fifth attack receives an 80% surge; other attacks lose 10% output.",
        "milestone": 5,
        "milestone_multiplier": 1.80,
        "normal_multiplier": 0.90,
    },
    "iron body": {
        "name": "Iron Body",
        "aliases": ("iron body", "body vow"),
        "effect": "Gain a steady 10% attack increase, but sacrifice 2% of current HP per attack.",
        "multiplier": 1.10,
        "hp_cost_ratio": 0.02,
    },
}

SHIKIGAMI_RULES = {
    "nue": {"name": "Nue", "aliases": ("nue",), "effect": "+12% damage; lightning support." , "multiplier": 1.12},
    "divine dogs": {"name": "Divine Dogs", "aliases": ("divine dogs", "divine dog", "black dog", "white dog"), "effect": "+10% damage; tracks the target.", "multiplier": 1.10},
    "great serpent": {"name": "Great Serpent", "aliases": ("great serpent", "serpent"), "effect": "+15% damage; constricting strike.", "multiplier": 1.15},
    "max elephant": {"name": "Max Elephant", "aliases": ("max elephant", "elephant"), "effect": "+8% damage; costs 4 CE per attack.", "multiplier": 1.08, "ce_cost": 4},
    "rabbit escape": {"name": "Rabbit Escape", "aliases": ("rabbit escape", "rabbits"), "effect": "+5% damage and evasive support.", "multiplier": 1.05},
    "round deer": {"name": "Round Deer", "aliases": ("round deer", "deer"), "effect": "+6% damage; restorative positive energy.", "multiplier": 1.06},
    "piercing ox": {"name": "Piercing Ox", "aliases": ("piercing ox", "ox"), "effect": "Every third attack receives a 35% charge bonus.", "milestone": 3, "milestone_multiplier": 1.35},
    "mahoraga": {"name": "Mahoraga", "aliases": ("mahoraga", "eight handled sword", "eight handled wheel"), "effect": "+35% damage, but costs 8% current HP per attack.", "multiplier": 1.35, "hp_cost_ratio": 0.08},
}

COSMETIC_CATALOG = {
    "gojo six eyes": {
        "name": "Gojo Six Eyes", "aliases": ("gojo six eyes", "six eyes"),
        "description": "A luminous Six Eyes aura surrounding your profile and battle display.", "price": 750000,
    },
    "sukuna markings": {
        "name": "Sukuna Markings", "aliases": ("sukuna markings", "sukuna marks"),
        "description": "Sukuna's iconic cursed markings.", "price": 650000,
    },
    "ryomen sukuna aura": {
        "name": "Ryomen Sukuna Aura", "aliases": ("ryomen sukuna aura", "sukuna aura"),
        "description": "A dark King of Curses aura for your profile.", "price": 900000,
    },
    "toji heavenly shadow": {
        "name": "Toji Heavenly Shadow", "aliases": ("toji heavenly shadow", "toji shadow"),
        "description": "A weapon-master shadow effect inspired by Toji Fushiguro.", "price": 500000,
    },
    "maki cursed flame": {
        "name": "Maki Cursed Flame", "aliases": ("maki cursed flame", "maki flame"),
        "description": "A blazing awakened-warrior visual effect.", "price": 450000,
    },
    "yuta rika": {
        "name": "Yuta & Rika", "aliases": ("yuta rika", "rika"),
        "description": "Rika's ring and cursed-spirit aura.", "price": 800000,
    },
    "mahito patchwork": {
        "name": "Mahito Patchwork", "aliases": ("mahito patchwork", "patchwork"),
        "description": "A stitched transfigured-soul visual effect.", "price": 400000,
    },
    "nobara rose": {
        "name": "Nobara Rose", "aliases": ("nobara rose", "rose"),
        "description": "A rose-and-nail cursed-energy effect.", "price": 300000,
    },
    "nanami overtime": {
        "name": "Nanami Overtime", "aliases": ("nanami overtime", "overtime aura"),
        "description": "A restrained overtime glow inspired by Nanami.", "price": 350000,
    },
    "ten shadows": {
        "name": "Ten Shadows", "aliases": ("ten shadows", "shadow technique"),
        "description": "A shikigami-shadow aura for Ten Shadows users.", "price": 550000,
    },
    "domain barrier": {
        "name": "Domain Barrier", "aliases": ("domain barrier", "barrier"),
        "description": "A rotating domain-barrier profile frame.", "price": 600000,
    },
    "black flash": {
        "name": "Black Flash", "aliases": ("black flash", "black flash effect"),
        "description": "A crackling black-and-red impact effect.", "price": 250000,
    },
}

class ExpansionSystem:
    """
    ExpansionSystem — in-memory world/progression/gear/technique/clan/market/raid system.
    Data is not persisted between bot restarts (use a DB-backed version for production).
    """

    def __init__(self, db=None):
        self.db = db

        self.players      = {}   # user_id -> player expansion data
        self.raids        = {}   # raid_id -> raid dict
        self.next_raid_id = 1
        self.events       = {}   # event_id -> event dict
        self.next_event_id = 1
        self._listings    = {}   # listing_id -> market listing dict (renamed to avoid shadowing method)
        self.next_listing_id = 1
        self.weather_state = {"name": "Clear", "effect": "No special effects."}
        self.clans        = {}   # clan_name (lower) -> clan dict

        self._seed_sample_world()
        self._load_persistent_clans()

    @staticmethod
    def _is_configured_owner(user_id):
        try:
            owner_id = int(OWNER_ID or 0)
            return owner_id > 0 and int(user_id) == owner_id
        except (TypeError, ValueError, OverflowError):
            return False

    # ─── Internal helpers ────────────────────────────────────────────────────

    def _load_persistent_clans(self):
        """Load clans from PostgreSQL; the database is the source of truth."""
        if not self.db:
            return
        try:
            self.clans = {c["clan_key"]: c for c in self.db.get_clans()}
        except Exception:
            # A database error must not silently replace durable data with a
            # destructive empty state. Keep the in-memory map unchanged.
            return

    def _persist_clan(self, clan):
        if self.db:
            self.db.upsert_clan(clan)

    def _seed_sample_world(self):
        bosses = [
            {"boss": "Giant Cursed Spirit",    "grade": "Special", "hp": 5000,  "max_hp": 5000},
            {"boss": "Corrupted Shikigami",     "grade": "Grade 1", "hp": 2500,  "max_hp": 2500},
            {"boss": "Vengeful Spirit Horde",   "grade": "Grade 2", "hp": 1200,  "max_hp": 1200},
        ]
        for b in bosses:
            b["id"]     = self.next_raid_id
            b["status"] = "open"
            b["attackers"] = {}   # user_id -> total damage dealt
            self.raids[self.next_raid_id] = b
            self.next_raid_id += 1

        e = {
            "id": self.next_event_id,
            "name": "Festival Disturbance",
            "description": "Local shrine cursed energy spike",
            "joined": []
        }
        self.events[self.next_event_id] = e
        self.next_event_id += 1

    def _ensure(self, user_id):
        if user_id in self.players:
            return self.players[user_id]
        p = {
            "user_id": user_id,
            "innate_technique": None,
            "technique_mastery": 0,
            "technique_mastery_exp": 0,
            "vows": [],
            "shikigami": [],
            "domain": None,
            "awakening": None,
            "prestige": 0,
            "school": None,
            "clan": None,
            "gear": [],
            "cosmetics": [],
            "titles": [],
            "achievements": [],
            "materials": {},
            "shikigami": [],
            "events_joined": set(),
            "market_listings": [],
            "story": {"chapter": 1, "scene": 1},
        }
        if self.db:
            try:
                player = self.db.get_player(user_id)
                if player:
                    p["clan"] = player.get("clan_key")
                    p["innate_technique"] = player.get("innate_technique")
                    saved_vows = player.get("vows") or []
                    if isinstance(saved_vows, list):
                        p["vows"] = saved_vows
                    saved_shikigami = player.get("shikigami") or []
                    if isinstance(saved_shikigami, list):
                        p["shikigami"] = saved_shikigami
                    saved_cosmetics = player.get("cosmetics") or []
                    if isinstance(saved_cosmetics, list):
                        p["cosmetics"] = saved_cosmetics
                    saved_materials = player.get("materials") or {}
                    if isinstance(saved_materials, dict):
                        p["materials"] = {str(k): int(v) for k, v in saved_materials.items() if int(v) > 0}
                    saved_gear = player.get("gear") or []
                    if isinstance(saved_gear, list):
                        p["gear"] = saved_gear
                    durable_gear = self.db.get_saved_gear(user_id)
                    if durable_gear:
                        p["gear"] = durable_gear
                    elif saved_gear:
                        # One-time migration for purchases made before the
                        # dedicated ownership table was introduced.
                        self.db.save_gear(user_id, saved_gear)
                domain = self.db.get_user_domain(user_id)
                if domain:
                    p["domain"] = {
                        "name": domain.get("domain_name"),
                        "power": int(domain.get("power") or 0),
                        "equipped": bool(domain.get("equipped")),
                        "refinement": int(domain.get("refinement") or 1),
                        "mastery": int(domain.get("mastery") or 0),
                        "wins_at_unlock": int(domain.get("wins_at_unlock") or 0),
                    }
            except Exception:
                pass
        self.players[user_id] = p
        return p

    # ─── Player & profile ────────────────────────────────────────────────────

    def ensure_player(self, user_id):
        self._ensure(user_id)
        return True

    def profile(self, user_id):
        p = self._ensure(user_id)
        gear_list = p.get("gear", [])
        cosm_list = p.get("cosmetics", [])
        return {
            "innate_technique":   p["innate_technique"],
            "technique_mastery":  p["technique_mastery"],
            "domain_name":        p["domain"]["name"] if p.get("domain") else None,
            "domain_refinement":  p["domain"]["refinement"] if p.get("domain") else 0,
            "awakening":          p.get("awakening"),
            "prestige":           p.get("prestige", 0),
            "school":             p.get("school"),
            "clan":               p.get("clan"),
            "black_flash_record": 0,
            "black_flash_total":  0,
            "gear":               gear_list,
            "cosmetics":          cosm_list,
            "title_count":        len(p.get("titles", [])),
            "achievement_count":  len(p.get("achievements", [])),
            "technique":          {},
            "vows":               p.get("vows", []),
            "shikigami":          p.get("shikigami", []),
        }

    # ─── Techniques / awakening ──────────────────────────────────────────────

    def awaken(self, user_id, name):
        p = self._ensure(user_id)
        p["innate_technique"] = name
        p["technique_mastery"] = 0
        p["technique_mastery_exp"] = 0
        if self.db:
            try:
                self.db.set_innate_technique(user_id, name)
            except Exception:
                pass
        return True, f"Awakened innate technique: {name}"

    def technique(self, user_id):
        p = self._ensure(user_id)
        if not p["innate_technique"]:
            return None
        return {
            "name": p["innate_technique"],
            "passive": "A subtle passive benefit.",
            "active_skills": ["Pulse", "Surge"],
            "ultimate": "Awakened Domain",
            "maximum": "Maximum Technique (experimental)",
            "affinity": "Neutral",
            "progress": {"mastery": p["technique_mastery"],
                         "mastery_exp": p["technique_mastery_exp"]},
        }

    def maximum(self, user_id):
        p = self._ensure(user_id)
        if p["technique_mastery"] >= 100:
            return True, "Maximum activated!"
        return False, "Not enough mastery to achieve Maximum Technique."

    def rct(self, user_id, mode):
        p = self._ensure(user_id)
        if self.db:
            player = self.db.get_player(user_id)
            if not player:
                return False, "Use /start first."
            if str(mode).casefold() not in {"heal", "restore"}:
                return False, "RCT mode must be `heal` or `restore`."
            before = int(player.get("hp", 0) or 0)
            maximum = int(player.get("max_hp", before) or before)
            if before >= maximum:
                return False, f"RCT cannot restore HP because you are already at full health ({before}/{maximum})."
            healed = self.db.heal_player(user_id)
            if healed is None:
                return False, "Not enough yen for RCT healing (Cost: ¥500)."
            refreshed = self.db.get_player(user_id) or player
            actual = max(0, int(refreshed.get('hp', before)) - before)
            return True, f"RCT ({mode}) restored {actual} HP for ¥500 ({before} → {refreshed.get('hp', before)})."
        p["last_rct"] = str(mode)
        return True, f"RCT ({mode}) performed."

    def black_flash(self, user_id, timing):
        success = random.random() < (0.35 if timing == "perfect" else 0.12)
        if success:
            p = self._ensure(user_id)
            p["technique_mastery_exp"] += 5
            p["technique_mastery"] = min(
                100, p["technique_mastery"] + p["technique_mastery_exp"] // 10
            )
            return True, "Perfect Black Flash! Massive damage bonus.", 1.5
        return False, "Black Flash failed.", 1.0

    def _find_vow_rule(self, name):
        normalized = " ".join(str(name or '').casefold().split())
        for rule in VOW_RULES.values():
            if normalized in {alias.casefold() for alias in rule["aliases"]}:
                return rule
        return None

    def create_vow(self, user_id, name, permanent=False):
        p = self._ensure(user_id)
        rule = self._find_vow_rule(name)
        if not rule:
            available = ", ".join(rule["name"] for rule in VOW_RULES.values())
            return False, f"Unknown vow. Choose one of: {available}."
        vows = p.setdefault("vows", [])
        if any(str(v.get("key", "")).casefold() == rule["name"].casefold() for v in vows):
            return False, f"You already have **{rule['name']}** active."
        if len(vows) >= 3:
            return False, "You can maintain at most three binding vows at once. Break one before creating another."
        vow = {
            "key": rule["name"], "permanent": bool(permanent), "uses": 0,
            "created_at": int(time.time()),
        }
        vows.append(vow)
        if self.db:
            self.db.update_vows(user_id, vows)
        permanence = "permanently" if permanent else "until you break it"
        return True, f"Binding vow **{rule['name']}** declared {permanence}.\n⚖️ {rule['effect']}"

    def vow_status(self, user_id):
        p = self._ensure(user_id)
        vows = p.get("vows", [])
        if not vows:
            return True, "No active binding vows. Create one with `/vow create Overtime`."
        lines = ["⚖️ **Active Binding Vows**"]
        for vow in vows:
            rule = VOW_RULES.get(str(vow.get("key", "")).casefold())
            if not rule:
                continue
            permanence = "Permanent" if vow.get("permanent") else "Breakable"
            lines.append(f"• **{rule['name']}** ({permanence}, {int(vow.get('uses', 0))} attacks)\n  {rule['effect']}")
        return True, "\n".join(lines)

    def break_vow(self, user_id, name):
        p = self._ensure(user_id)
        vows = p.setdefault("vows", [])
        target = self._find_vow_rule(name)
        if not target:
            return False, "Unknown vow. Use `/vow status` to see your active vows."
        for index, vow in enumerate(vows):
            if str(vow.get("key", "")).casefold() == target["name"].casefold():
                if vow.get("permanent"):
                    return False, f"**{target['name']}** is permanent and cannot be broken."
                vows.pop(index)
                if self.db:
                    self.db.update_vows(user_id, vows)
                return True, f"Binding vow **{target['name']}** broken. Its benefits are gone."
        return False, f"You do not have **{target['name']}** active."

    def awaken_origin(self, user_id, origin):
        p = self._ensure(user_id)
        p["origin"] = origin
        return True, f"Origin set to {origin}"

    def awaken_restriction(self, user_id, variant):
        p = self._ensure(user_id)
        p["restriction"] = variant
        return True, f"Restriction {variant} applied."

    def evolve(self, user_id):
        p = self._ensure(user_id)
        p["awakening"] = "Evolved"
        return True, "Evolved!"

    def set_school(self, user_id, school_name):
        p = self._ensure(user_id)
        p["school"] = school_name
        return True, f"School set to {school_name}"

    # ─── Domain ──────────────────────────────────────────────────────────────

    @staticmethod
    def _domain_requirements(player):
        """Return unmet supporting milestones for Domain Expansion."""
        if not player:
            return []
        pvp_wins = int(player.get('pvp_wins', 0) or 0)
        combo_milestones = int(player.get('combo_milestones', 0) or 0)
        perfect_moments = int(player.get('perfect_moments', 0) or 0)
        unmet = []
        if pvp_wins < DOMAIN_MIN_PVP_WINS:
            unmet.append(f"{DOMAIN_MIN_PVP_WINS} PvP wins ({DOMAIN_MIN_PVP_WINS - pvp_wins} remaining)")
        if combo_milestones < DOMAIN_MIN_COMBO_MILESTONES:
            unmet.append(f"{DOMAIN_MIN_COMBO_MILESTONES} combo milestones ({DOMAIN_MIN_COMBO_MILESTONES - combo_milestones} remaining)")
        if perfect_moments < DOMAIN_MIN_PERFECT_MOMENTS:
            unmet.append(f"{DOMAIN_MIN_PERFECT_MOMENTS} Perfect/Black Flash moments ({DOMAIN_MIN_PERFECT_MOMENTS - perfect_moments} remaining)")
        return unmet

    def progress(self, user_id):
        p = self._ensure(user_id)
        # Refresh persisted domain progress so wins earned by gameplay are
        # immediately reflected even after a process restart.
        if self.db:
            try:
                domain = self.db.get_user_domain(user_id)
                if domain:
                    p["domain"] = {
                        "name": domain.get("domain_name"),
                        "power": int(domain.get("power") or 0),
                        "equipped": bool(domain.get("equipped")),
                        "refinement": int(domain.get("refinement") or 1),
                        "mastery": int(domain.get("mastery") or 0),
                        "wins_at_unlock": int(domain.get("wins_at_unlock") or 0),
                    }
            except Exception:
                pass
        dom = p.get("domain")
        player = self.db.get_player(user_id) if self.db else None
        total_wins = int(player.get("wins", 0)) if player else 0
        supporting_requirements = self._domain_requirements(player)
        if dom and int(dom.get("refinement", 0)) > 0:
            wins_at_unlock = int(dom.get("wins_at_unlock", 0))
            cycle_wins = max(0, total_wins - wins_at_unlock)
            battle_progress = cycle_wins % DOMAIN_REFINEMENT_WINS
        else:
            wins_at_unlock = 0
            battle_progress = min(total_wins, DOMAIN_UNLOCK_WINS)
        return {
            "domain_name":       dom["name"]      if dom else None,
            "domain_refinement": dom["refinement"] if dom else 0,
            "domain_mastery":    dom["mastery"]    if dom else 0,
            "prestige":          p.get("prestige", 0),
            "domain_power":      dom.get("power", 0) if dom else 0,
            "wins_at_unlock":    wins_at_unlock,
            "total_wins":        total_wins,
            "battle_progress":   battle_progress,
            "battles_required":  DOMAIN_REFINEMENT_WINS if dom else DOMAIN_UNLOCK_WINS,
            "supporting_requirements": supporting_requirements,
        }

    def unlock_domain(self, user_id):
        """Domain unlock is earned through gameplay, not a manual command.

        The configured win milestone produces Refinement 1 and automatically
        unlocks the player's domain. The configured level and an awakened innate technique remain the
        basic eligibility requirements.
        """
        player = self.db.get_player(user_id) if self.db else None
        if player and int(player.get("level", 1)) < DOMAIN_MIN_LEVEL:
            return False, f"Domain Expansion is restricted to level {DOMAIN_MIN_LEVEL} and above."
        wins = int(player.get("wins", 0)) if player else 0
        if wins < DOMAIN_UNLOCK_WINS:
            return False, f"Domain Expansion requires Refinement 1 — you need {DOMAIN_UNLOCK_WINS - wins} more wins."
        unmet = self._domain_requirements(player)
        if unmet:
            return False, "Domain Expansion also requires: " + "; ".join(unmet) + "."
        p = self._ensure(user_id)
        if self.db and self.db.get_user_domain(user_id):
            return False, "Your Domain is already unlocked."
        domain_name = f"{p['innate_technique']} Domain" if p.get('innate_technique') else "Domain Expansion"
        self.db.create_domain(user_id, domain_name, 100 + int(p.get("technique_mastery", 0)))
        return True, f"Domain '{domain_name}' unlocked at Refinement 1!"

    def record_battle_win(self, user_id):
        """Record a win and automatically apply Domain progression."""
        p = self._ensure(user_id)
        player = self.db.get_player(user_id) if self.db else None
        level = int(player.get("level", 1)) if player else 1
        eligible = (
            level >= DOMAIN_MIN_LEVEL and bool(p.get("innate_technique"))
            and not self._domain_requirements(player)
        )
        self.db.add_win(
            user_id,
            domain_name=f"{p['innate_technique']} Domain" if p.get("innate_technique") else "Domain Expansion",
            domain_power=100 + int(p.get("technique_mastery", 0)),
            domain_eligible=eligible,
        )
        domain = self.db.get_user_domain(user_id) if self.db else None
        return {
            "wins": int(self.db.get_player(user_id).get("wins", 0)) if self.db else 0,
            "unlocked": bool(domain and int(domain.get("refinement") or 0) >= 1),
            "refinement": int(domain.get("refinement") or 0) if domain else 0,
            "mastery": int(domain.get("mastery") or 0) if domain else 0,
            "domain": domain,
        }

    def domain_clash(self, user_id, opponent_id):
        for participant in (user_id, opponent_id):
            player = self.db.get_player(participant) if self.db else None
            if not self._is_configured_owner(participant) and player and int(player.get("level", 1)) < DOMAIN_MIN_LEVEL:
                return {"winner": None, "score": f"Domain clash requires level {DOMAIN_MIN_LEVEL}+"}
            if not self._is_configured_owner(participant) and player and int(player.get("wins", 0)) < DOMAIN_UNLOCK_WINS:
                return {"winner": None, "score": f"Domain clash requires Refinement 1 ({DOMAIN_UNLOCK_WINS} wins)"}
            if self._is_configured_owner(participant):
                continue
            unmet = self._domain_requirements(player)
            if unmet:
                return {"winner": None, "score": "Domain clash requires: " + "; ".join(unmet)}
        p = self._ensure(user_id)
        o = self._ensure(opponent_id)
        p_dom = p.get("domain") or {}
        o_dom = o.get("domain") or {}
        p_score = (int(p_dom.get("refinement", 0)) * 100) + int(p_dom.get("mastery", 0))
        o_score = (int(o_dom.get("refinement", 0)) * 100) + int(o_dom.get("mastery", 0))
        if not p_dom:
            return {"winner": None, "score": f"{p_score}-{o_score}", "error": f"You do not have an unlocked Domain. Reach {DOMAIN_UNLOCK_WINS} wins for Refinement 1."}
        if not o_dom:
            return {"winner": None, "score": f"{p_score}-{o_score}", "error": "Your opponent does not have an unlocked Domain."}
        winner  = user_id if p_score >= o_score else opponent_id
        return {"winner": winner, "score": f"{p_score}-{o_score}"}

    def domain_move(self, user_id):
        player = self.db.get_player(user_id) if self.db else None
        if not self._is_configured_owner(user_id):
            if player and int(player.get("level", 1)) < DOMAIN_MIN_LEVEL:
                return False, f"Domain Expansion is restricted to level {DOMAIN_MIN_LEVEL} and above."
            if player and int(player.get("wins", 0)) < DOMAIN_UNLOCK_WINS:
                return False, f"Domain Expansion requires Refinement 1 — you need {DOMAIN_UNLOCK_WINS - int(player.get('wins', 0))} more wins."
            unmet = self._domain_requirements(player)
            if unmet:
                return False, "Domain Expansion also requires: " + "; ".join(unmet) + "."
        p = self._ensure(user_id)
        dom = p.get("domain")
        if not dom or not dom.get("equipped"):
            return False, "You don't have an equipped domain."
        return True, {
            "name": dom["name"], "ce_cost": 0,
            "damage_multiplier": 3.0, "description": "Unleash your domain!"
        }

    # ─── Gear ────────────────────────────────────────────────────────────────

    def gear(self, user_id):
        return self._ensure(user_id).get("gear", [])

    def acquire_gear(self, user_id, name):
        p = self._ensure(user_id)
        normalized_name = name.strip().lower()
        price = GEAR_PRICES.get(normalized_name)
        if price is None:
            return False, "That gear is not in the catalog. Use `/gear` to see purchasable gear."
        if any(g.get("gear_name", "").lower() == normalized_name for g in p.setdefault("gear", [])):
            return False, "You already own that gear."
        if self.db:
            player = self.db.get_player(user_id)
            if not player:
                return False, "Use /start first."
            if int(player.get("yen", 0)) < price:
                return False, f"Not enough yen. This gear costs ¥{price:,}; you have ¥{int(player.get('yen', 0)):,}."
            self.db.deduct_yen(user_id, price)
        p["gear"].append({"gear_name": name, "level": 1, "equipped": False, "purchase_price": price})
        if self.db:
            self.db.save_gear(user_id, p["gear"])
        return True, f"Purchased gear: {name} for ¥{price:,}"

    def equip_gear(self, user_id, name):
        p = self._ensure(user_id)
        for g in p.setdefault("gear", []):
            if g["gear_name"].lower() == name.lower():
                for other in p["gear"]:
                    other["equipped"] = False
                g["equipped"] = True
                if self.db:
                    self.db.save_gear(user_id, p["gear"])
                return True, f"Equipped {g['gear_name']}"
        return False, "Gear not found."

    def unequip_gear(self, user_id, name=None):
        p = self._ensure(user_id)
        changed = []
        for gear in p.setdefault("gear", []):
            if gear.get("equipped") and (name is None or gear.get("gear_name", "").casefold() == name.casefold()):
                gear["equipped"] = False
                changed.append(gear.get("gear_name", "gear"))
        if changed and self.db:
            self.db.save_gear(user_id, p["gear"])
        return bool(changed), changed

    def unequip_all_gear(self, user_id):
        return self.unequip_gear(user_id)

    def upgrade_gear(self, user_id, name):
        p = self._ensure(user_id)
        for g in p.setdefault("gear", []):
            if g["gear_name"].lower() == name.lower():
                g["level"] += 1
                if self.db:
                    self.db.save_gear(user_id, p["gear"])
                return True, f"Upgraded {g['gear_name']} to Lv.{g['level']}"
        return False, "Gear not found."

    # ─── Shikigami ───────────────────────────────────────────────────────────

    def shikigami(self, user_id):
        return self._ensure(user_id).get("shikigami", [])

    def summon(self, user_id, name):
        p = self._ensure(user_id)
        normalized = " ".join(str(name or '').casefold().split())
        rule = next((r for r in SHIKIGAMI_RULES.values() if normalized in {a.casefold() for a in r["aliases"]}), None)
        if not rule:
            return False, "Unknown shikigami. Choose Nue, Divine Dogs, Great Serpent, Max Elephant, Rabbit Escape, Round Deer, Piercing Ox, or Mahoraga."
        roster = p.setdefault("shikigami", [])
        existing = next((s for s in roster if str(s.get("name", "")).casefold() == rule["name"].casefold()), None)
        if existing:
            existing["active"] = True
            if self.db:
                self.db.update_shikigami(user_id, roster)
            return True, f"{rule['name']} is already tamed and has been resummoned. {rule['effect']}"
        if sum(bool(s.get("active", True)) for s in roster) >= 3:
            return False, "You can have at most three active shikigami. Use `/shikigami dismiss <name>` first."
        roster.append({"name": rule["name"], "level": 1, "mastery": 0, "adaptation": 0, "active": True, "uses": 0})
        if self.db:
            self.db.update_shikigami(user_id, roster)
        return True, f"Summoned **{rule['name']}**! {rule['effect']}"

    def dismiss_shikigami(self, user_id, name):
        p = self._ensure(user_id)
        normalized = " ".join(str(name or '').casefold().split())
        for shiki in p.setdefault("shikigami", []):
            if str(shiki.get("name", "")).casefold() == normalized:
                shiki["active"] = False
                if self.db:
                    self.db.update_shikigami(user_id, p["shikigami"])
                return True, f"{shiki['name']} dismissed. Its mastery and adaptation are preserved."
        return False, "That shikigami is not in your roster."

    def train_shikigami(self, user_id, name):
        p = self._ensure(user_id)
        normalized = " ".join(str(name or '').casefold().split())
        for shiki in p.setdefault("shikigami", []):
            if str(shiki.get("name", "")).casefold() == normalized:
                shiki["mastery"] = int(shiki.get("mastery", 0)) + 1
                shiki["level"] = 1 + shiki["mastery"] // 5
                if self.db:
                    self.db.update_shikigami(user_id, p["shikigami"])
                return True, f"{shiki['name']} trained: Lv.{shiki['level']} | Mastery {shiki['mastery']}."
        return False, "That shikigami is not in your roster. Summon it first."

    # ─── Raids ───────────────────────────────────────────────────────────────

    def get_raids(self):
        """Return list of all raid dicts."""
        return list(self.raids.values())

    def raid_attack(self, user_id, raid_id, damage):
        raid = self.raids.get(raid_id)
        if not raid or raid.get("status") != "open":
            return False, "Raid not available or already defeated."
        raid["hp"] = max(0, raid["hp"] - damage)
        raid.setdefault("attackers", {})[user_id] = \
            raid["attackers"].get(user_id, 0) + damage
        if raid["hp"] <= 0:
            raid["status"] = "defeated"
            return True, f"You dealt {damage} damage — **{raid['boss']}** has been defeated! 🎉"
        pct = int(100 * raid["hp"] / raid["max_hp"])
        bar = "█" * (pct // 10) + "░" * (10 - pct // 10)
        return True, (
            f"You dealt **{damage}** damage to {raid['boss']}!\n"
            f"Boss HP: {raid['hp']}/{raid['max_hp']} [{bar}] {pct}%"
        )

    # ─── Events ──────────────────────────────────────────────────────────────

    def list_events(self):
        return list(self.events.values())

    def join_event(self, user_id, event_id):
        ev = self.events.get(event_id)
        if not ev:
            return False, "Event not found."
        ev.setdefault("joined", []).append(user_id)
        self._ensure(user_id)["events_joined"].add(event_id)
        return True, f"Joined event: {ev['name']}"

    def claim_event(self, user_id, event_id):
        ev = self.events.get(event_id)
        if not ev:
            return False, "Event not found."
        if user_id not in ev.get("joined", []):
            return False, "You didn't join this event."
        reward_yen, reward_xp = 1000, 50
        try:
            if self.db:
                self.db.add_yen(user_id, reward_yen)
                self.db.add_xp(user_id, reward_xp)
        except Exception:
            pass
        return True, f"Claimed event reward: ¥{reward_yen:,}, {reward_xp} XP"

    # ─── Clan ────────────────────────────────────────────────────────────────

    def clan(self, user_id, action: str, value: str = ""):
        """
        Full clan system.
        Actions: create <name> | join <name> | leave | status | contribute <amount> |
        rename <name> | transfer <username> | info <name>
        """
        p = self._ensure(user_id)
        action = action.lower().strip()

        if action == "status":
            self._load_persistent_clans()
            cname = p.get("clan")
            if not cname:
                return True, (
                    "🏯 You are not in a clan.\n"
                    "• `/clan create <name>` — found a new clan\n"
                    "• `/clan join <name>` — join an existing clan\n"
                    f"• Active clans: {len(self.clans)}"
                )
            c = self.clans.get(cname)
            if not c:
                return False, "Your clan could not be loaded. No data was deleted."
            members = c.get("members", [])
            titles = c.get("member_titles", {})
            return True, (
                f"🏯 **{c['name']}**\n"
                f"👑 Leader: {c.get('leader_name', 'Unknown')}\n"
                f"👥 Members: {len(members)}\n"
                f"🏷️ Your title: {titles.get(str(user_id), 'Member')}\n"
                f"💰 Treasury: ¥{c.get('treasury', 0):,}\n"
                f"⭐ Level: {c.get('level', 1)}\n"
                f"📜 {c.get('description', 'A clan of powerful sorcerers.')}"
            )

        if action == "create":
            if not value:
                return False, "Usage: `/clan create <clan name>`"
            self._load_persistent_clans()
            if len(self.clans) >= 3:
                return False, "The game currently supports only three clans. Join an existing clan."
            cname_key = value.lower().strip()
            if p.get("clan"):
                return False, f"You are already in clan **{p['clan']}**. Leave first with `/clan leave`."
            if cname_key in self.clans:
                return False, f"A clan named **{value}** already exists. Try `/clan join {value}`."
            clan = {
                "name":        value,
                "key":         cname_key,
                "clan_key":    cname_key,
                "leader":      user_id,
                "leader_name": (self.db.get_player(user_id).get("display_name")
                                if self.db and self.db.get_player(user_id) else "Leader"),
                "members":     [user_id],
                "member_titles": {str(user_id): "Leader"},
                "treasury":    0,
                "level":       1,
                "description": f"The {value} clan stands strong.",
            }
            self._persist_clan(clan)
            self.clans[cname_key] = clan
            p["clan"] = cname_key
            if self.db:
                self.db.set_player_clan(user_id, cname_key)
            return True, (
                f"🏯 Clan **{value}** has been founded!\n"
                f"Invite others with `/clan join {value}`\n"
                f"Grow your clan with `/clan contribute <yen>`"
            )

        if action == "join":
            if not value:
                return False, "Usage: `/clan join <clan name>`"
            cname_key = value.lower().strip()
            if p.get("clan"):
                return False, f"You are already in clan **{p['clan']}**. Use `/clan leave` first."
            self._load_persistent_clans()
            c = self.clans.get(cname_key)
            if not c:
                # Show available clans
                if self.clans:
                    names = ", ".join(v['name'] for v in self.clans.values())
                    return False, f"Clan **{value}** not found.\nAvailable clans: {names}"
                return False, "Clan not found. Create one with `/clan create <name>`."
            if user_id not in c.setdefault("members", []):
                c["members"].append(user_id)
            c.setdefault("member_titles", {})[str(user_id)] = "Member"
            p["clan"] = cname_key
            if self.db:
                self.db.set_player_clan(user_id, cname_key)
                self._persist_clan(c)
            return True, f"🏯 You joined clan **{c['name']}** as **Member**! ({len(c['members'])} members)"

        if action == "leave":
            cname_key = p.get("clan")
            if not cname_key:
                return False, "You are not in a clan."
            self._load_persistent_clans()
            c = self.clans.get(cname_key)
            if c:
                c.setdefault("members", [])
                if user_id in c["members"]:
                    c["members"].remove(user_id)
                c.setdefault("member_titles", {}).pop(str(user_id), None)
                # Never delete a clan automatically. Preserve its record even
                # when its last member leaves, so crashes/restarts cannot
                # destroy treasury, inventory, upgrades, or statistics.
                if c.get("leader") == user_id and c["members"]:
                    # Transfer leadership
                    c["leader"] = c["members"][0]
                    c.setdefault("member_titles", {})[str(c["leader"])] = "Leader"
                self._persist_clan(c)
            p["clan"] = None
            if self.db:
                self.db.set_player_clan(user_id, None)
            clan_name = c['name'] if c else cname_key
            return True, f"You have left clan **{clan_name}**."

        if action in {"rename", "edit"}:
            cname_key = p.get("clan")
            new_name = str(value or '').strip()
            if not cname_key:
                return False, "You are not in a clan."
            if not new_name:
                return False, "Usage: `/clan rename <new clan name>`"
            self._load_persistent_clans()
            clan = self.clans.get(cname_key)
            if not clan:
                return False, "Your clan could not be loaded."
            if int(clan.get("leader", 0)) != int(user_id):
                return False, "Only the clan leader may rename the clan."
            old_name = clan.get("name", cname_key)
            new_key = new_name.casefold()
            if self.db:
                result = self.db.rename_clan(cname_key, user_id, new_name)
                if not result.get("ok"):
                    messages = {
                        "name": "Clan names must be 1–40 characters.",
                        "exists": "That clan name is already in use.",
                        "leader": "Only the clan leader may rename the clan.",
                        "clan": "Your clan no longer exists.",
                    }
                    return False, messages.get(result.get("reason"), "Clan rename failed.")
                new_key = result["clan_key"]
            elif new_key != cname_key and new_key in self.clans:
                return False, "That clan name is already in use."
            clan["name"] = new_name
            clan["key"] = new_key
            clan["clan_key"] = new_key
            self.clans.pop(cname_key, None)
            self.clans[new_key] = clan
            for member_id in clan.get("members", []):
                member = self.players.get(member_id)
                if member:
                    member["clan"] = new_key
            p["clan"] = new_key
            return True, f"🏯 Clan renamed from **{old_name}** to **{new_name}**."

        if action in {"transfer", "owner", "leadership"}:
            cname_key = p.get("clan")
            target_name = str(value or '').strip().lstrip('@')
            if not cname_key:
                return False, "You are not in a clan."
            if not target_name:
                return False, "Usage: `/clan transfer @member`"
            self._load_persistent_clans()
            clan = self.clans.get(cname_key)
            if not clan:
                return False, "Your clan could not be loaded."
            if int(clan.get("leader", 0)) != int(user_id):
                return False, "Only the clan leader may transfer ownership."
            target = self.db.get_user_by_username(target_name) if self.db else None
            target_id = target.get("user_id") if target else None
            if target_id is None:
                try:
                    target_id = int(target_name)
                except ValueError:
                    return False, "Member not found. Use their @username."
            member_ids = {int(member_id) for member_id in clan.get("members", [])}
            if int(target_id) not in member_ids:
                return False, "Ownership can only be transferred to a member of your clan."
            target_display = (target.get("display_name") or target.get("username") or str(target_id)) if target else str(target_id)
            if self.db:
                result = self.db.transfer_clan_ownership(cname_key, user_id, int(target_id))
                if not result.get("ok"):
                    return False, {
                        "member": "Ownership can only be transferred to a member of your clan.",
                        "leader": "Only the clan leader may transfer ownership.",
                        "clan": "Your clan no longer exists.",
                    }.get(result.get("reason"), "Ownership transfer failed.")
                target_display = result.get("leader_name", target_display)
            clan["leader"] = int(target_id)
            clan["leader_name"] = target_display
            clan.setdefault("member_titles", {})[str(user_id)] = "Member"
            clan["member_titles"][str(target_id)] = "Leader"
            return True, f"👑 **{target_display}** is now the leader of **{clan['name']}**."

        if action == "contribute":
            try:
                amount = int(value)
            except (ValueError, TypeError):
                return False, "Usage: `/clan contribute <amount>` — amount must be a number."
            if amount <= 0:
                return False, "Contribution must be positive."
            cname_key = p.get("clan")
            if not cname_key:
                return False, "You are not in a clan. Join one first."
            if self.db:
                result = self.db.clan_contribute(cname_key, user_id, amount)
                if not result.get('ok'):
                    if result.get('reason') == 'funds':
                        return False, f"Not enough yen. You have ¥{result.get('balance', 0):,}."
                    return False, "Your clan no longer exists." if result.get('reason') == 'clan' else "Contribution failed."
            self._load_persistent_clans()
            c = self.clans.get(cname_key)
            if not c:
                return False, "Your clan no longer exists."
            if not self.db:
                c["treasury"] = c.get("treasury", 0) + amount
            # Level up clan every 1,000,000 yen
            level = max(1, c["treasury"] // 1_000_000 + 1)
            c["level"] = level
            self._persist_clan(c)
            return True, (
                f"💰 Contributed ¥{amount:,} to **{c['name']}**!\n"
                f"🏯 Treasury: ¥{c['treasury']:,} | Level: {c['level']}"
            )

        if action == "info":
            self._load_persistent_clans()
            cname_key = (value or p.get("clan") or "").lower().strip()
            if not cname_key:
                return False, "Usage: `/clan info <name>` or use `/clan status` for your own clan."
            c = self.clans.get(cname_key)
            if not c:
                return False, f"Clan **{value}** not found."
            members = c.get("members", [])
            return True, (
                f"🏯 **{c['name']}** (Level {c.get('level', 1)})\n"
                f"👑 Leader ID: {c.get('leader', '?')}\n"
                f"👥 Members: {len(members)}\n"
                f"💰 Treasury: ¥{c.get('treasury', 0):,}\n"
                f"📜 {c.get('description', '')}"
            )

        if action == "list":
            self._load_persistent_clans()
            if not self.clans:
                return True, "No clans exist yet. Be the first! `/clan create <name>`"
            lines = [f"🏯 **Active Clans** ({len(self.clans)} total)\n"]
            for c in list(self.clans.values())[:10]:
                lines.append(
                    f"• **{c['name']}** — {len(c.get('members', []))} members | "
                    f"Lv.{c.get('level', 1)} | ¥{c.get('treasury', 0):,}"
                )
            return True, "\n".join(lines)

        return False, (
            "❓ Unknown action. Available:\n"
            "• `/clan status` — your clan info\n"
            "• `/clan create <name>` — found a clan\n"
            "• `/clan join <name>` — join a clan\n"
            "• `/clan leave` — leave your clan\n"
            "• `/clan contribute <yen>` — donate to treasury\n"
            "• `/clan rename <name>` — leader-only rename\n"
            "• `/clan transfer @member` — leader-only ownership transfer\n"
            "• `/clan info <name>` — inspect any clan\n"
            "• `/clan list` — all clans"
        )

    # ─── Story / NPC / missions ──────────────────────────────────────────────

    def story(self, user_id, choice=None):
        p = self._ensure(user_id)
        if not choice:
            return p["story"]
        if choice.lower().startswith("investigate"):
            p["story"]["scene"] += 1
        else:
            p["story"]["scene"] += 1
        return p["story"]

    def npcs(self):
        return [
            {"name": "Principal Yaga",  "kind": "mentor", "description": "Guides new sorcerers."},
            {"name": "Cursed Merchant", "kind": "vendor", "description": "Sells rare tools."},
        ]

    def extended_missions(self, user_id):
        return [
            {"name": "Purge the Alley", "completed": False, "progress": 0,
             "target": 10, "reward_yen": 5000, "reward_xp": 200, "period": "weekly"}
        ]

    # ─── Crafting / materials / market ───────────────────────────────────────

    def recipes(self):
        return [
            {"name": "Healing Potion", "requirements": "3 Herbs", "output": "Health Potion"},
            {"name": "Cursed Energy Tonic", "requirements": "2 Essence + 1 Scrap", "output": "Cursed Energy Potion"},
        ]

    def material_summary(self, user_id):
        p = self._ensure(user_id)
        if not p["materials"]:
            return "No materials. Earn them by winning battles!"
        return "\n".join(f"• {k}: {v}" for k, v in p["materials"].items())

    def craft(self, user_id, recipe):
        normalized = " ".join(str(recipe or "").casefold().split())
        recipes = {
            "healing potion": ({"Herb": 3}, "Health Potion"),
            "health potion": ({"Herb": 3}, "Health Potion"),
            "cursed energy tonic": ({"Essence": 2, "Scrap": 1}, "Cursed Energy Potion"),
            "cursed energy potion": ({"Essence": 2, "Scrap": 1}, "Cursed Energy Potion"),
        }
        recipe_data = recipes.get(normalized)
        if not recipe_data:
            return False, "Recipe unknown. Use `/craft` to see available recipes."
        requirements, output_name = recipe_data
        p = self._ensure(user_id)
        materials = p.setdefault("materials", {})
        missing = [f"{amount} {name}" for name, amount in requirements.items()
                   if int(materials.get(name, 0)) < amount]
        if missing:
            return False, "Not enough materials: " + ", ".join(missing) + "."

        item = None
        if self.db:
            item = self.db.get_shop_item_by_name(output_name)
            if not item:
                return False, f"Crafting output {output_name} is unavailable."

        # Consume only after validation, then put a real usable shop item in the
        # player's inventory. This makes crafting have a durable, observable
        # result instead of merely returning a success message.
        for name, amount in requirements.items():
            materials[name] = int(materials.get(name, 0)) - amount
        if self.db:
            self.db.update_materials(user_id, materials)
            self.db.add_to_inventory(user_id, int(item["id"]))
        return True, f"Crafted {output_name}. It was added to your inventory; use `/use {output_name}`."

    def enchant(self, user_id, gear_name, effect_name):
        p = self._ensure(user_id)
        for g in p.get("gear", []):
            if g["gear_name"].lower() == gear_name.lower():
                g["enchant"] = effect_name
                if self.db:
                    self.db.save_gear(user_id, p["gear"])
                return True, f"Enchanted {gear_name} with {effect_name}!"
        return False, f"Gear '{gear_name}' not found in your inventory."

    # ─── Market ──────────────────────────────────────────────────────────────

    def market(self, user_id, action, item=None, price=0, listing_id=None):
        """
        Player-to-player marketplace.
        action: 'listings' | 'list' | 'buy'
        Note: self._listings is the dict — never self.market (that's this method).
        """
        if action == "listings":
            if not self._listings:
                return True, (
                    "🛒 **Market is empty!**\n"
                    "List items with `/market list <item> <price>`"
                )
            lines = []
            for lid, lst in self._listings.items():
                lines.append(
                    f"#{lid} **{lst['item']}** — ¥{lst['price']:,} "
                    f"(seller: {lst['seller_name']})"
                )
            return True, "🛒 **Market Listings**\n" + "\n".join(lines) + "\n\nBuy with `/market buy <#id>`"

        if action == "list":
            if not item:
                return False, "Usage: `/market list <item name> <price>`"
            if price <= 0:
                return False, "Price must be greater than 0."
            item_record = self.db.get_shop_item_by_name(item) if self.db else None
            if self.db and not item_record:
                return False, "That item does not exist in the shop."
            if self.db:
                seller = self.db.get_player(user_id)
                if not seller or item_record['id'] not in seller.get('inventory', []):
                    return False, "You do not own that item. Buy it first with /buy."
            lid = self.next_listing_id
            seller_name = "Sorcerer"
            if self.db:
                seller_data = self.db.get_player(user_id)
                if seller_data:
                    seller_name = seller_data.get("display_name", "Sorcerer")
            self._listings[lid] = {
                "id":          lid,
                "item":        item,
                "price":       price,
                "seller":      user_id,
                "seller_name": seller_name,
                "item_id":     item_record['id'] if item_record else None,
            }
            if self.db:
                self.db.remove_from_inventory(user_id, item_record['id'])
            self.next_listing_id += 1
            return True, f"✅ Listed **{item}** for ¥{price:,} (listing #{lid})"

        if action == "buy":
            if listing_id is None:
                return False, "Usage: `/market buy <listing id>`"
            lst = self._listings.get(listing_id)
            if not lst:
                return False, f"Listing #{listing_id} not found."
            if lst["seller"] == user_id:
                return False, "You can't buy your own listing!"
            if self.db:
                buyer = self.db.get_player(user_id)
                if not buyer or buyer.get("yen", 0) < lst["price"]:
                    return False, f"Not enough yen. Need ¥{lst['price']:,}."
                if not lst.get('item_id'):
                    return False, "This legacy listing has no transferable item record."
                self.db.deduct_yen(user_id, lst["price"])
                self.db.add_yen(lst["seller"], lst["price"])
                self.db.add_to_inventory(user_id, lst['item_id'])
            del self._listings[listing_id]
            return True, f"✅ Purchased **{lst['item']}** for ¥{lst['price']:,}!"

        return False, "Usage: `/market` | `/market list <item> <price>` | `/market buy <id>`"

    # ─── Culling / prestige / endgame ────────────────────────────────────────

    def culling(self, user_id, action, colony):
        p = self._ensure(user_id)
        action = str(action or "status").casefold()
        if action in {"enter", "join", "start"}:
            if not colony:
                return False, "Choose a colony: `/culling enter Tokyo`."
            p["culling_colony"] = colony
            return True, f"Entered the **{colony}** colony. Win battles to earn points."
        points = int(p.get("culling_points", 0))
        if action in {"status", "leaderboard", "points"}:
            colony_name = p.get("culling_colony") or "none"
            return True, (
                f"⚔️ **Culling Game**\nColony: **{colony_name}**\n"
                f"Your points: **{points}**\nUse `/culling enter <colony>` to participate."
            )
        return False, "Usage: `/culling`, `/culling enter <colony>`, or `/culling points`."

    def prestige(self, user_id):
        p = self._ensure(user_id)
        p["prestige"] = p.get("prestige", 0) + 1
        return True, f"⭐ Prestiged! You are now Prestige **{p['prestige']}**."

    def endless(self, user_id, action, floor):
        mode = str(action or "status").lower()
        player = self.db.get_player(user_id) if self.db else None
        last = player.get("endgame_last_played") if player else None
        ready = None
        if last:
            try:
                ready = datetime.fromisoformat(str(last)) + timedelta(days=7)
            except ValueError:
                pass
        if mode == "status":
            if ready and datetime.utcnow() < ready:
                return True, f"🏯 Endgame already attempted. Try again in **{ready - datetime.utcnow()}**."
            return True, "🏯 Face **100 powerful cursed spirits at once**. Use `/endgame fight` (once weekly)."
        if mode != "fight":
            return False, "Use `/endgame` to fight or `/endgame status` to view the cooldown."
        if ready and datetime.utcnow() < ready:
            return False, f"Endgame is on cooldown. Try again in **{ready - datetime.utcnow()}**."
        if self.db:
            self.db.set_endgame_last_played(user_id, datetime.utcnow().isoformat())
        if random.random() < 0.5:
            if self.db:
                self.db.add_yen(user_id, 600000)
                self.db.add_xp(user_id, 10000)
            return True, "🏯 **ENDGAME VICTORY!**\nYou defeated all **100 powerful cursed spirits at once**.\nReward: **¥600,000** and 10,000 XP.\nNext attempt available in 7 days."
        return False, "🏯 **ENDGAME DEFEAT**\nThe 100 cursed spirits overwhelmed you.\nThe 50/50 challenge is complete; try again in 7 days."

    # ─── Achievements / cosmetics ────────────────────────────────────────────

    def achievements(self, user_id):
        p = self._ensure(user_id)
        return [{"name": a, "description": "Achievement unlocked.", "unlocked_at": True}
                for a in p.get("achievements", [])]

    def titles(self, user_id):
        p = self._ensure(user_id)
        return [{"name": t, "unlocked_at": True} for t in p.get("titles", [])]

    def cosmetics(self, user_id):
        p = self._ensure(user_id)
        unlocked = {
            (c if isinstance(c, str) else c.get("cosmetic_name", "")).casefold()
            for c in p.get("cosmetics", [])
        }
        return [{"name": item["name"], "kind": "skin", "description": item["description"], "price": item["price"],
                 "unlocked_at": item["name"].casefold() in unlocked}
                for item in COSMETIC_CATALOG.values()]

    def unlock_cosmetic(self, user_id, name):
        p = self._ensure(user_id)
        name = " ".join(str(name or "").split()).strip()
        if not name:
            return False, "Cosmetic name cannot be empty. Use `/cosmetics` to view your collection."
        normalized = name.casefold()
        catalog_item = next((item for item in COSMETIC_CATALOG.values()
                             if normalized in {alias.casefold() for alias in item["aliases"]}), None)
        if not catalog_item:
            available = ", ".join(item["name"] for item in COSMETIC_CATALOG.values())
            return False, f"Unknown cosmetic. Use `/cosmetics` to view the available catalog.\nAvailable: {available}"
        name = catalog_item["name"]
        cosmetics = p.setdefault("cosmetics", [])
        if any((c if isinstance(c, str) else c.get("cosmetic_name", "")).casefold() == name.casefold() for c in cosmetics):
            return False, f"Cosmetic **{name}** is already unlocked."
        price = int(catalog_item["price"])
        if self.db:
            player = self.db.get_player(user_id)
            balance = int((player or {}).get("yen", 0) or 0)
            if balance < price:
                return False, f"Not enough yen. **{name}** costs ¥{price:,}; you have ¥{balance:,}."
            if not self.db.deduct_yen(user_id, price):
                return False, f"The purchase could not be completed. **{name}** costs ¥{price:,}."
        else:
            balance = int(p.setdefault("yen", 5000))
            if balance < price:
                return False, f"Not enough yen. **{name}** costs ¥{price:,}; you have ¥{balance:,}."
            p["yen"] = balance - price
        cosmetics.append({"cosmetic_name": name, "equipped": False})
        if self.db:
            self.db.update_cosmetics(user_id, cosmetics)
        return True, f"Unlocked cosmetic: {name} for ¥{price:,}."

    def equip_cosmetic(self, user_id, name):
        p = self._ensure(user_id)
        for c in p.get("cosmetics", []):
            cname = c if isinstance(c, str) else c.get("cosmetic_name", "")
            if cname.casefold() == str(name or "").strip().casefold():
                for other in p.get("cosmetics", []):
                    if isinstance(other, dict):
                        other["equipped"] = False
                if isinstance(c, dict):
                    c["equipped"] = True
                if self.db:
                    self.db.update_cosmetics(user_id, p.get("cosmetics", []))
                return True, f"Equipped cosmetic: {name}"
        return False, "Cosmetic not unlocked."

    def unequip_cosmetic(self, user_id, name=None):
        p = self._ensure(user_id)
        changed = []
        for cosmetic in p.get("cosmetics", []):
            if isinstance(cosmetic, str):
                continue
            if cosmetic.get("equipped") and (name is None or cosmetic.get("cosmetic_name", "").casefold() == name.casefold()):
                cosmetic["equipped"] = False
                changed.append(cosmetic.get("cosmetic_name", "cosmetic"))
        if changed and self.db:
            self.db.update_cosmetics(user_id, p.get("cosmetics", []))
        return bool(changed), changed

    def weather(self):
        return self.weather_state

    # ─── Combat integration ──────────────────────────────────────────────────

    def combat_effect(self, user_id, move_name, damage):
        """Apply active binding-vow trade-offs and the normal synergy bonus."""
        p = self._ensure(user_id)
        player = self.db.get_player(user_id) if self.db else None
        messages = []
        adjusted = float(damage)
        for vow in p.get("vows", []):
            rule = VOW_RULES.get(str(vow.get("key", "")).casefold())
            if not rule:
                continue
            uses = int(vow.get("uses", 0)) + 1
            vow["uses"] = uses
            if rule.get("multiplier"):
                adjusted *= rule["multiplier"]
            if rule.get("low_hp_multiplier") and player:
                if int(player.get("hp", 0)) <= max(1, int(player.get("max_hp", 1) * 0.25)):
                    adjusted *= rule["low_hp_multiplier"]
                    messages.append("Last Stand activated")
            if rule.get("hp_cost_ratio") and player:
                hp_loss = max(1, int(player.get("hp", 1) * rule["hp_cost_ratio"]))
                self.db.update_player_stat(user_id, "hp", max(1, int(player.get("hp", 1)) - hp_loss))
                messages.append(f"Binding Blade sacrificed {hp_loss} HP")
            if rule.get("ce_cost") and self.db:
                self.db.update_cursed_energy(user_id, -int(rule["ce_cost"]))
                messages.append(f"Overtime cost {int(rule['ce_cost'])} CE")
            if rule.get("milestone"):
                if uses % rule["milestone"] == 0:
                    adjusted *= rule["milestone_multiplier"]
                    messages.append("Black Flash Oath surge")
                else:
                    adjusted *= rule["normal_multiplier"]
        for shiki in p.get("shikigami", []):
            if not shiki.get("active", True):
                continue
            rule = next((r for r in SHIKIGAMI_RULES.values()
                         if r["name"].casefold() == str(shiki.get("name", "")).casefold()), None)
            if not rule:
                continue
            shiki["uses"] = int(shiki.get("uses", 0)) + 1
            shiki["mastery"] = int(shiki.get("mastery", 0)) + 1
            adjusted *= rule.get("multiplier", 1.0)
            if rule.get("ce_cost") and self.db:
                self.db.update_cursed_energy(user_id, -int(rule["ce_cost"]))
                messages.append(f"{rule['name']} cost {int(rule['ce_cost'])} CE")
            if rule.get("hp_cost_ratio") and player:
                hp_loss = max(1, int(player.get("hp", 1) * rule["hp_cost_ratio"]))
                self.db.update_player_stat(user_id, "hp", max(1, int(player.get("hp", 1)) - hp_loss))
                messages.append(f"{rule['name']} cost {hp_loss} HP")
            if rule.get("milestone") and shiki["uses"] % rule["milestone"] == 0:
                adjusted *= rule["milestone_multiplier"]
                messages.append(f"{rule['name']} charge")
        if self.db:
            self.db.update_vows(user_id, p.get("vows", []))
            self.db.update_shikigami(user_id, p.get("shikigami", []))
        if random.random() < 0.05:
            adjusted *= 1.1
            messages.append("Technique synergy! +10% damage")
        return max(1, int(adjusted)), " | ".join(messages)

    def award_battle_loot(self, user_id, grade):
        loot_table = {
            'Grade 4':       [("Scrap", 1),       ("Herb", 2)],
            'Grade 3':       [("Scrap", 2),       ("Essence", 1)],
            'Grade 2':       [("Essence", 2),     ("Rare Core", 1)],
            'Grade 1':       [("Rare Core", 1),   ("Essence", 3)],
            'Special Grade': [("Rare Core", 2),   ("Cursed Shard", 1)],
        }
        table  = loot_table.get(grade, loot_table['Grade 4'])
        mat, amount = random.choice(table)
        p = self._ensure(user_id)
        p.setdefault("materials", {})[mat] = p["materials"].get(mat, 0) + amount
        if self.db:
            self.db.update_materials(user_id, p["materials"])
        return mat, amount

    def awaken_from_trigger(self, user_id, trigger):
        p = self._ensure(user_id)
        gained = random.randint(1, 5)
        p["technique_mastery_exp"] += gained
        p["technique_mastery"] = min(
            100, p["technique_mastery"] + p["technique_mastery_exp"] // 10
        )
        if gained:
            return f"Gained {gained} technique mastery EXP from {trigger}."
        return None

    def unlock_achievement(self, user_id, name):
        p = self._ensure(user_id)
        if name not in p.setdefault("achievements", []):
            p["achievements"].append(name)
        return True

    def resolve_move(self, user_id, move_input: str):
        """
        Hook for expansion skill-tree moves.
        Returns a move dict if the input matches a known expansion move,
        or None to fall through to the regular move resolver.
        Currently a stub — returns None so the regular flow handles everything.
        """
        return None

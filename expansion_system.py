import random
import time


class ExpansionSystem:
    """In-memory ExpansionSystem to enable world/progression/gear/technique commands.

    This keeps all data in-process (not persistent). It's intended for quick testing
    and should be replaced with a DB-backed implementation later.
    """

    def __init__(self, db=None):
        self.db = db
        self.players = {}  # user_id -> player expansion data
        self.raids = {}  # raid_id -> raid dict
        self.next_raid_id = 1
        self.events = {}  # event_id -> event dict
        self.next_event_id = 1
        self.market = {}  # listing_id -> listing dict
        self.next_listing_id = 1
        self.weather_state = {"name": "Clear", "effect": "No effect"}

        # seed a sample raid and event
        self._seed_sample_world()

    # -------------------- internal helpers --------------------
    def _seed_sample_world(self):
        r = {
            "id": self.next_raid_id,
            "boss": "Giant Cursed Spirit",
            "grade": "Special",
            "hp": 5000,
            "max_hp": 5000,
            "status": "open"
        }
        self.raids[self.next_raid_id] = r
        self.next_raid_id += 1

        e = {"id": self.next_event_id, "name": "Festival Disturbance", "description": "Local shrine cursed energy spike", "joined": []}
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
            "domain": None,  # {name,power,equipped,refinement,mastery}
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
        self.players[user_id] = p
        return p

    # -------------------- player & profile --------------------
    def ensure_player(self, user_id):
        self._ensure(user_id)
        return True

    def profile(self, user_id):
        p = self._ensure(user_id)
        return {
            "innate_technique": p["innate_technique"],
            "technique_mastery": p["technique_mastery"],
            "domain_name": p["domain"]["name"] if p.get("domain") else None,
            "domain_refinement": p["domain"]["refinement"] if p.get("domain") else 0,
            "awakening": p.get("awakening"),
            "prestige": p.get("prestige", 0),
            "school": p.get("school"),
            "clan": p.get("clan"),
            "black_flash_record": 0,
            "black_flash_total": 0,
            "gear": p.get("gear", []),
            "cosmetics": p.get("cosmetics", []),
            "title_count": len(p.get("titles", [])),
            "achievement_count": len(p.get("achievements", [])),
            "technique": {},
        }

    # -------------------- techniques / awakening --------------------
    def awaken(self, user_id, name):
        p = self._ensure(user_id)
        # accept any name; set base properties
        p["innate_technique"] = name
        p["technique_mastery"] = 0
        p["technique_mastery_exp"] = 0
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
            "progress": {"mastery": p["technique_mastery"], "mastery_exp": p["technique_mastery_exp"]},
        }

    def maximum(self, user_id):
        # simplistic: require mastery >= 100
        p = self._ensure(user_id)
        if p["technique_mastery"] >= 100:
            return True, "Maximum activated!"
        return False, "Not enough mastery to achieve Maximum Technique."

    def rct(self, user_id, mode):
        return True, f"RCT ({mode}) performed (stub)."

    def black_flash(self, user_id, timing):
        # random chance of perfect black flash
        success = random.random() < (0.35 if timing == "perfect" else 0.12)
        if success:
            # small mastery gain
            p = self._ensure(user_id)
            p["technique_mastery_exp"] += 5
            p["technique_mastery"] = min(100, p["technique_mastery"] + p["technique_mastery_exp"] // 10)
            return True, "Perfect Black Flash! Massive damage bonus.", 1.5
        return False, "Black Flash failed.", 1.0

    def create_vow(self, user_id, name, permanent=False):
        p = self._ensure(user_id)
        # store vow as a title/achievement for stub purposes
        p.setdefault("titles", []).append(name)
        return True, f"Vow '{name}' created{' permanently' if permanent else ''}."

    def awaken_origin(self, user_id, origin):
        p = self._ensure(user_id)
        p["origin"] = origin
        return True, f"Origin set to {origin}"

    def awaken_restriction(self, user_id, variant):
        p = self._ensure(user_id)
        p["restriction"] = variant
        return True, f"Restriction {variant} applied (stub)."

    def evolve(self, user_id):
        p = self._ensure(user_id)
        p["awakening"] = "Evolved"
        return True, "Evolved (stub)"

    def set_school(self, user_id, school_name):
        p = self._ensure(user_id)
        p["school"] = school_name
        return True, f"School set to {school_name}"

    # -------------------- domain --------------------
    def progress(self, user_id):
        p = self._ensure(user_id)
        dom = p.get("domain")
        return {
            "domain_name": dom["name"] if dom else None,
            "domain_refinement": dom["refinement"] if dom else 0,
            "domain_mastery": dom["mastery"] if dom else 0,
            "prestige": p.get("prestige", 0),
        }

    def unlock_domain(self, user_id):
        p = self._ensure(user_id)
        if not p.get("innate_technique"):
            return False, "You must awaken an innate technique first."
        # require some mastery
        if p["technique_mastery"] < 20:
            return False, "Technique not refined enough to unlock a domain."
        # create a domain
        p["domain"] = {"name": f"{p['innate_technique']} Domain", "power": 100 + p["technique_mastery"], "equipped": False, "refinement": 1, "mastery": p["technique_mastery"]}
        return True, f"Domain '{p['domain']['name']}' unlocked!"

    def domain_clash(self, user_id, opponent_id):
        p = self._ensure(user_id)
        o = self._ensure(opponent_id)
        p_score = p.get("domain", {}).get("mastery", 0)
        o_score = o.get("domain", {}).get("mastery", 0)
        winner = user_id if p_score >= o_score else opponent_id
        return {"winner": winner, "score": f"{p_score}-{o_score}"}

    def domain_move(self, user_id):
        p = self._ensure(user_id)
        dom = p.get("domain")
        if not dom or not dom.get("equipped"):
            return False, "You don't have an equipped domain."
        # return move dict expected by bot
        return True, {"name": dom["name"], "ce_cost": 0, "damage_multiplier": 3.0, "description": "Unleash your domain!"}

    # -------------------- gear --------------------
    def gear(self, user_id):
        p = self._ensure(user_id)
        return p.get("gear", [])

    def acquire_gear(self, user_id, name):
        p = self._ensure(user_id)
        g = {"gear_name": name, "level": 1, "equipped": False}
        p.setdefault("gear", []).append(g)
        return True, f"Acquired gear: {name}"

    def equip_gear(self, user_id, name):
        p = self._ensure(user_id)
        for g in p.setdefault("gear", []):
            if g["gear_name"].lower() == name.lower():
                g["equipped"] = True
                return True, f"Equipped {g['gear_name']}"
        return False, "Gear not found."

    def upgrade_gear(self, user_id, name):
        p = self._ensure(user_id)
        for g in p.setdefault("gear", []):
            if g["gear_name"].lower() == name.lower():
                g["level"] += 1
                return True, f"Upgraded {g['gear_name']} to Lv.{g['level']}"
        return False, "Gear not found."

    # -------------------- shikigami --------------------
    def shikigami(self, user_id):
        p = self._ensure(user_id)
        return p.get("shikigami", [])

    def summon(self, user_id, name):
        p = self._ensure(user_id)
        s = {"name": name, "level": 1, "mastery": 0, "adaptation": 0}
        p.setdefault("shikigami", []).append(s)
        return True, f"Summoned {name}!"

    # -------------------- raids & events --------------------
    def list_events(self):
        return list(self.events.values())

    def join_event(self, user_id, event_id):
        ev = self.events.get(event_id)
        if not ev:
            return False, "Event not found."
        ev.setdefault("joined", []).append(user_id)
        self._ensure(user_id)["events_joined"].add(event_id)
        return True, f"Joined event {ev['name']}"

    def claim_event(self, user_id, event_id):
        ev = self.events.get(event_id)
        if not ev:
            return False, "Event not found."
        if user_id not in ev.get("joined", []):
            return False, "You didn't join this event."
        # reward: some yen + xp via db if available
        reward_yen = 1000
        reward_xp = 50
        try:
            if self.db:
                self.db.add_yen(user_id, reward_yen)
                self.db.add_xp(user_id, reward_xp)
        except Exception:
            pass
        return True, f"Claimed event reward: ¥{reward_yen}, {reward_xp} XP"

    def raid_attack(self, user_id, raid_id, damage):
        raid = self.raids.get(raid_id)
        if not raid or raid.get("status") != "open":
            return False, "Raid not available."
        raid["hp"] = max(0, raid["hp"] - damage)
        if raid["hp"] <= 0:
            raid["status"] = "defeated"
            return True, f"You dealt {damage} damage — boss defeated!"
        return True, f"You dealt {damage} damage — boss has {raid['hp']} HP left."

    # -------------------- story / npc / missions --------------------
    def story(self, user_id, choice=None):
        p = self._ensure(user_id)
        if not choice:
            # return state
            return p["story"]
        # simple branch
        if choice.lower().startswith("investigate"):
            p["story"]["scene"] += 1
        elif choice.lower().startswith("protect"):
            p["story"]["chapter"] += 0
            p["story"]["scene"] += 1
        else:
            p["story"]["chapter"] += 0
            p["story"]["scene"] += 1
        return p["story"]

    def npcs(self):
        return [
            {"name": "Principal", "kind": "mentor", "description": "Guides new sorcerers."},
            {"name": "Merchant", "kind": "vendor", "description": "Sells rare tools."},
        ]

    def extended_missions(self, user_id):
        return [
            {"name": "Purge the Alley", "completed": False, "progress": 0, "target": 10, "reward_yen": 5000, "reward_xp": 200, "period": "weekly"}
        ]

    # -------------------- crafting / materials / market --------------------
    def recipes(self):
        return [{"name": "Healing Potion", "requirements": "3 Herbs"}]

    def material_summary(self, user_id):
        p = self._ensure(user_id)
        if not p["materials"]:
            return "No materials."
        return "\n".join(f"• {k}: {v}" for k, v in p["materials"].items())

    def craft(self, user_id, recipe):
        # naive: always fail unless recipe is Healing Potion
        if recipe.lower() == "healing potion":
            return True, "Crafted Healing Potion."
        return False, "Recipe unknown or requirements unmet."

    def enchant(self, user_id, gear_name, effect_name):
        return False, "Enchanting is not implemented in this stub."

    # -------------------- market --------------------
    def market(self, user_id, action, item=None, price=0, listing_id=None):
        if action == "listings":
            if not self.market:
                return True, "No market listings."
            lines = []
            for lid, l in self.market.items():
                lines.append(f"#{lid} {l['item']} — ¥{l['price']} (seller: {l['seller']})")
            return True, "\n".join(lines)

        if action == "list":
            # item is name, price is price
            lid = self.next_listing_id
            self.market[lid] = {"id": lid, "item": item, "price": price, "seller": user_id}
            self.next_listing_id += 1
            return True, f"Listing created: #{lid} {item} for ¥{price}"

        if action == "buy":
            lid = listing_id
            listing = self.market.get(lid)
            if not listing:
                return False, "Listing not found."
            # attempt to transfer funds and assign item
            try:
                buyer = self.db.get_player(user_id) if self.db else None
                if buyer and buyer['yen'] < listing['price']:
                    return False, "Not enough yen to buy."
                if self.db:
                    self.db.deduct_yen(user_id, listing['price'])
                    self.db.add_yen(listing['seller'], listing['price'])
                    # try to add to inventory if shop item id not available, skip
                    try:
                        self.db.add_to_inventory(user_id, 0)  # may be no-op in user's db
                    except Exception:
                        pass
            except Exception:
                return False, "Purchase failed due to DB error."
            del self.market[lid]
            return True, f"Purchased {listing['item']} for ¥{listing['price']}"

        return False, "Unknown market action."

    # -------------------- culling / prestige / endgame --------------------
    def culling(self, user_id, action, colony):
        return True, "Culling feature stubbed."

    def prestige(self, user_id):
        p = self._ensure(user_id)
        p["prestige"] = p.get("prestige", 0) + 1
        return True, f"Prestiged! Now {p['prestige']}"

    def endless(self, user_id, action, floor):
        return True, f"Endless {action} on floor {floor} (stub)"

    # -------------------- achievements / cosmetics --------------------
    def achievements(self, user_id):
        p = self._ensure(user_id)
        return [{"name": a, "unlocked_at": True} for a in p.get("achievements", [])]

    def titles(self, user_id):
        p = self._ensure(user_id)
        return [{"name": t, "unlocked_at": True} for t in p.get("titles", [])]

    def cosmetics(self, user_id):
        p = self._ensure(user_id)
        return [{"name": c, "kind": "skin", "description": "Cosmetic.", "unlocked_at": True} for c in p.get("cosmetics", [])]

    def unlock_cosmetic(self, user_id, name):
        p = self._ensure(user_id)
        p.setdefault("cosmetics", []).append({"cosmetic_name": name})
        return True, f"Unlocked cosmetic {name}"

    def equip_cosmetic(self, user_id, name):
        # stub: equipping is always successful if unlocked
        p = self._ensure(user_id)
        for c in p.get("cosmetics", []):
            if (c.get("cosmetic_name") or c.get("name") or c) == name:
                return True, f"Equipped cosmetic {name}"
        return False, "Cosmetic not unlocked."

    def weather(self):
        return self.weather_state

    # -------------------- combat integration --------------------
    def combat_effect(self, user_id, move_name, damage):
        # small chance for technique synergy to add +10% damage
        if random.random() < 0.05:
            return int(damage * 1.1), "Technique synergy!"
        return damage, ""

    def award_battle_loot(self, user_id, grade):
        # return material name and amount
        materials = [("Scrap", 1), ("Essence", 2), ("Rare Core", 0)]
        mat = random.choice(materials)
        p = self._ensure(user_id)
        p.setdefault("materials", {})[mat[0]] = p.setdefault("materials", {}).get(mat[0], 0) + mat[1]
        return mat[0], mat[1]

    def awaken_from_trigger(self, user_id, trigger):
        # small chance to grant mastery exp
        p = self._ensure(user_id)
        gained = random.randint(1, 5)
        p["technique_mastery_exp"] += gained
        p["technique_mastery"] = min(100, p["technique_mastery"] + p["technique_mastery_exp"] // 10)
        if gained:
            return f"Gained {gained} technique mastery EXP from {trigger}."
        return None

    def unlock_achievement(self, user_id, name):
        p = self._ensure(user_id)
        if name not in p.setdefault("achievements", []):
            p["achievements"].append(name)
        return True

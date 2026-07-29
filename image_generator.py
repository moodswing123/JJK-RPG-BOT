"""
Image Generator for JJK Bot
Generates character skins, shop displays, battle scenes, and PvP displays
"""

from PIL import Image, ImageDraw, ImageFont
import io
import random
from typing import Dict, Tuple, Optional

class ImageGenerator:
    def __init__(self):
        self.char_width = 460
        self.char_height = 560
        self.battle_width = 820
        self.battle_height = 620

        self.colors = {
            'bg': (12, 12, 28),
            'bg2': (20, 20, 45),
            'card': (28, 28, 58),
            'text_white': (240, 240, 255),
            'text_gold': (255, 210, 50),
            'text_green': (60, 220, 120),
            'text_red': (255, 70, 70),
            'text_blue': (100, 170, 255),
            'text_purple': (200, 120, 255),
            'border_gold': (255, 210, 50),
            'border_red': (255, 70, 70),
            'border_blue': (80, 140, 255),
            'hp_bar': (50, 210, 80),
            'hp_low': (255, 70, 70),
            'hp_bg': (60, 60, 80),
            'ce_bar': (80, 140, 255),
            'ce_bg': (60, 60, 80),
            'xp_bar': (200, 120, 255),
            'xp_bg': (60, 60, 80),
        }

        self.grade_colors = {
            'Grade 4': (140, 200, 255),
            'Grade 3': (160, 160, 255),
            'Grade 2': (200, 100, 255),
            'Grade 1': (255, 120, 80),
            'Special Grade': (255, 215, 0),
            'Grade 1 (Curse)': (255, 100, 60),
        }

        self.grade_bg_colors = {
            'Grade 4': (20, 40, 60),
            'Grade 3': (30, 30, 60),
            'Grade 2': (40, 20, 60),
            'Grade 1': (60, 25, 20),
            'Special Grade': (60, 50, 10),
            'Grade 1 (Curse)': (60, 20, 10),
        }

    def _get_font(self, size: int = 12, bold: bool = False) -> ImageFont.FreeTypeFont:
        try:
            path = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
                    else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
            return ImageFont.truetype(path, size)
        except Exception:
            return ImageFont.load_default()

    def _draw_rounded_rect(self, draw, x1, y1, x2, y2, fill, outline=None, radius=8, width=2):
        draw.rounded_rectangle([x1, y1, x2, y2], radius=radius, fill=fill,
                                outline=outline, width=width)

    def _draw_bar(self, draw, x, y, w, h, current, maximum, fg_color, bg_color, label=""):
        draw.rounded_rectangle([x, y, x+w, y+h], radius=4, fill=bg_color)
        if maximum > 0:
            ratio = max(0.0, min(1.0, current / maximum))
            bar_w = int(w * ratio)
            if bar_w > 0:
                draw.rounded_rectangle([x, y, x+bar_w, y+h], radius=4, fill=fg_color)
        if label:
            draw.text((x + w//2, y + h//2), label,
                      fill=self.colors['text_white'], anchor='mm',
                      font=self._get_font(8))

    def _character_portrait(self, draw, x, y, w, h, character):
        """Draw a styled character portrait placeholder."""
        grade = character.get('grade', 'Grade 4')
        bg = self.grade_bg_colors.get(grade, (20, 20, 40))
        gc = self.grade_colors.get(grade, self.colors['text_white'])

        # Portrait background
        self._draw_rounded_rect(draw, x, y, x+w, y+h, fill=bg, outline=gc, radius=12, width=3)

        # Character silhouette (abstract cursed energy circles)
        cx, cy = x + w//2, y + h//2
        for r, alpha in [(60, 30), (45, 60), (30, 100)]:
            # Use lighter/darker tones to simulate depth
            energy_col = tuple(min(255, int(c * (1 + (100-alpha)/200))) for c in gc)
            draw.ellipse([cx-r, cy-r, cx+r, cy+r], outline=energy_col, width=2)

        # Character initial large
        initial = character['name'][0].upper()
        draw.text((cx, cy), initial, fill=gc, anchor='mm',
                  font=self._get_font(64, bold=True))

        # Grade badge
        grade_short = grade.replace('Grade ', 'G').replace('Special Grade', 'SG')
        badge_w = min(w - 20, len(grade_short) * 9 + 16)
        bx = x + (w - badge_w) // 2
        self._draw_rounded_rect(draw, bx, y+h-28, bx+badge_w, y+h-8,
                                fill=gc, outline=None, radius=6)
        draw.text((bx + badge_w//2, y+h-18), grade_short,
                  fill=self.colors['bg'], anchor='mm',
                  font=self._get_font(9, bold=True))

    def generate_character_skin(self, character: Dict, player: Dict) -> io.BytesIO:
        """Generate character skin card for profile display."""
        img = Image.new('RGB', (self.char_width, self.char_height), self.colors['bg'])
        draw = ImageDraw.Draw(img)

        grade = character.get('grade', 'Grade 4')
        gc = self.grade_colors.get(grade, self.colors['text_white'])

        # Outer border
        self._draw_rounded_rect(draw, 4, 4, self.char_width-4, self.char_height-4,
                                fill=self.colors['card'], outline=gc, radius=14, width=3)

        # Portrait area
        self._character_portrait(draw, 20, 16, self.char_width-40, 180, character)

        # Character name
        draw.text((self.char_width//2, 216), character['name'],
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(20, bold=True))

        # Technique
        draw.text((self.char_width//2, 242), f"✦ {character['technique']} ✦",
                  fill=gc, anchor='mm', font=self._get_font(12))

        # Divider
        draw.line([(30, 258), (self.char_width-30, 258)], fill=gc, width=1)

        # Stats row
        sy = 272
        stats = [
            ("⚔️", "ATK", player.get('attack', character['attack'])),
            ("🛡️", "DEF", player.get('defense', character['defense'])),
            ("💨", "SPD", player.get('speed', character['speed'])),
        ]
        col_w = (self.char_width - 40) // 3
        for i, (icon, label, val) in enumerate(stats):
            cx = 20 + col_w * i + col_w // 2
            draw.text((cx, sy), f"{val}", fill=self.colors['text_white'],
                      anchor='mm', font=self._get_font(16, bold=True))
            draw.text((cx, sy+20), label, fill=gc, anchor='mm',
                      font=self._get_font(9))

        # HP bar
        hp = player.get('hp', character['max_hp'])
        max_hp = player.get('max_hp', character['max_hp'])
        hp_color = self.colors['hp_low'] if hp < max_hp * 0.3 else self.colors['hp_bar']
        draw.text((30, 308), "❤️ HP", fill=self.colors['text_white'], font=self._get_font(10))
        self._draw_bar(draw, 30, 324, self.char_width-60, 14, hp, max_hp,
                       hp_color, self.colors['hp_bg'], f"{hp}/{max_hp}")

        # CE bar
        ce = player.get('cursed_energy', character['max_ce'])
        max_ce = player.get('max_cursed_energy', character['max_ce'])
        draw.text((30, 346), "⚡ CE", fill=self.colors['text_white'], font=self._get_font(10))
        self._draw_bar(draw, 30, 362, self.char_width-60, 14, ce, max_ce,
                       self.colors['ce_bar'], self.colors['ce_bg'], f"{ce}/{max_ce}")

        # XP bar
        if player.get('level'):
            xp = player.get('xp', 0)
            xp_needed = player.get('xp_needed', 100)
            draw.text((30, 384), f"⭐ Level {player['level']} XP", fill=self.colors['text_white'],
                      font=self._get_font(10))
            self._draw_bar(draw, 30, 400, self.char_width-60, 14, xp, xp_needed,
                           self.colors['xp_bar'], self.colors['xp_bg'], f"{xp}/{xp_needed}")

        # Attacks preview
        attacks = character.get('attacks', [])
        ay = 426
        draw.text((30, ay), "⚔️ Attacks:", fill=self.colors['text_gold'],
                  font=self._get_font(10, bold=True))
        for atk in attacks[:3]:
            ay += 18
            draw.text((30, ay), f"  {atk['num']}. {atk['name']} — {atk['dmg_mult']}x",
                      fill=self.colors['text_white'], font=self._get_font(9))

        # Cost
        cost = character.get('cost', 0)
        cost_str = "FREE 🎁" if cost == 0 else f"¥{cost:,}"
        draw.text((self.char_width//2, self.char_height-18), f"Cost: {cost_str}",
                  fill=self.colors['text_green'], anchor='mm', font=self._get_font(11, bold=True))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def generate_character_shop_display(self, character: Dict, player: Dict) -> io.BytesIO:
        """Generate character display for the /characters shop browser."""
        img = Image.new('RGB', (self.char_width, self.char_height + 60), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        h = self.char_height + 60

        grade = character.get('grade', 'Grade 4')
        gc = self.grade_colors.get(grade, self.colors['text_white'])

        self._draw_rounded_rect(draw, 4, 4, self.char_width-4, h-4,
                                fill=self.colors['card'], outline=gc, radius=14, width=3)

        # Portrait
        self._character_portrait(draw, 20, 16, self.char_width-40, 200, character)

        # Name + grade
        draw.text((self.char_width//2, 228), character['name'],
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(22, bold=True))
        draw.text((self.char_width//2, 252), f"[ {grade} ]",
                  fill=gc, anchor='mm', font=self._get_font(12, bold=True))

        draw.line([(30, 266), (self.char_width-30, 266)], fill=gc, width=1)

        # Base stats
        col_w = (self.char_width - 40) // 3
        for i, (label, val) in enumerate([("ATK", character['attack']),
                                           ("DEF", character['defense']),
                                           ("SPD", character['speed'])]):
            cx = 20 + col_w * i + col_w // 2
            draw.text((cx, 278), f"{val}", fill=self.colors['text_white'],
                      anchor='mm', font=self._get_font(17, bold=True))
            draw.text((cx, 298), label, fill=gc, anchor='mm', font=self._get_font(9))

        # HP/CE
        draw.text((self.char_width//2, 318),
                  f"❤️ {character['max_hp']}  ⚡ {character['max_ce']}",
                  fill=self.colors['text_white'], anchor='mm', font=self._get_font(11))

        # Technique
        draw.text((self.char_width//2, 340), f"✦ {character['technique']}",
                  fill=gc, anchor='mm', font=self._get_font(11, bold=True))

        draw.line([(30, 356), (self.char_width-30, 356)], fill=gc, width=1)

        # Attacks list
        attacks = character.get('attacks', [])
        ay = 364
        draw.text((30, ay), "⚔️ Character Attacks:", fill=self.colors['text_gold'],
                  font=self._get_font(10, bold=True))
        for atk in attacks[:3]:
            ay += 19
            draw.text((30, ay), f"  {atk['num']}. {atk['name']}",
                      fill=self.colors['text_white'], font=self._get_font(10, bold=True))
            draw.text((260, ay), f"CE:{atk['ce_cost']} | {atk['dmg_mult']}x",
                      fill=self.colors['text_blue'], font=self._get_font(9))

        # Quote
        ay += 24
        quote = character['quote']
        if len(quote) > 55:
            quote = quote[:52] + "..."
        draw.text((self.char_width//2, ay), f'"{quote}"',
                  fill=self.colors['text_white'], anchor='mm', font=self._get_font(9))

        # Cost badge
        cost = character.get('cost', 0)
        cost_str = "FREE 🎁" if cost == 0 else f"¥{cost:,}"
        cost_color = self.colors['text_green'] if cost == 0 else self.colors['text_gold']
        draw.text((self.char_width//2, h-24), f"💰 {cost_str}",
                  fill=cost_color, anchor='mm', font=self._get_font(13, bold=True))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def generate_pvp_battle_display(self, player1: Dict, player2: Dict,
                                    char1: Optional[Dict], char2: Optional[Dict],
                                    turn: int = 1) -> io.BytesIO:
        """Generate PvP battle screen with both fighters shown."""
        img = Image.new('RGB', (self.battle_width, self.battle_height), self.colors['bg'])
        draw = ImageDraw.Draw(img)

        # Title bar
        self._draw_rounded_rect(draw, 4, 4, self.battle_width-4, 48,
                                fill=self.colors['card'], outline=self.colors['border_gold'],
                                radius=10, width=2)
        draw.text((self.battle_width//2, 26), "⚔️  PvP  BATTLE  ⚔️",
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(20, bold=True))

        # Player 1 card (left)
        self._draw_battle_card(draw, 14, 60, 360, 520, player1, char1, is_player1=True)

        # VS separator
        mid = self.battle_width // 2
        draw.text((mid, 290), "VS", fill=self.colors['text_gold'],
                  anchor='mm', font=self._get_font(36, bold=True))
        draw.line([(mid, 60), (mid, 520)], fill=self.colors['border_gold'], width=1)

        # Player 2 card (right)
        self._draw_battle_card(draw, mid + 6, 60, self.battle_width - 14, 520,
                               player2, char2, is_player1=False)

        # Turn indicator
        self._draw_rounded_rect(draw, 14, 530, self.battle_width-14, 570,
                                fill=self.colors['card'], outline=self.colors['border_blue'],
                                radius=8, width=2)
        draw.text((self.battle_width//2, 550), f"Turn {turn}  —  Use /a <move or number> to attack",
                  fill=self.colors['text_white'], anchor='mm', font=self._get_font(12))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def _draw_battle_card(self, draw, x1, y1, x2, y2, player, char, is_player1=True):
        """Draw a fighter's battle card."""
        gc = self.grade_colors.get(player.get('rank', 'Grade 4'), self.colors['text_white'])
        self._draw_rounded_rect(draw, x1+4, y1+4, x2-4, y2-4,
                                fill=self.colors['card'], outline=gc, radius=10, width=2)

        cx = (x1 + x2) // 2
        w = x2 - x1 - 8

        # Portrait
        portrait_h = 140
        if char:
            self._character_portrait(draw, x1+10, y1+10, w-12, portrait_h, char)
        else:
            self._draw_rounded_rect(draw, x1+10, y1+10, x2-10, y1+portrait_h+10,
                                   fill=self.colors['bg2'], outline=gc, radius=8, width=2)
            draw.text((cx, y1+portrait_h//2+10), "?", fill=gc, anchor='mm',
                      font=self._get_font(48, bold=True))

        ty = y1 + portrait_h + 20

        # Player name
        name = player.get('display_name', 'Player')
        if len(name) > 16:
            name = name[:14] + ".."
        draw.text((cx, ty), name, fill=self.colors['text_gold'],
                  anchor='mm', font=self._get_font(14, bold=True))

        # Character
        if char:
            draw.text((cx, ty+18), char.get('name', ''), fill=self.colors['text_white'],
                      anchor='mm', font=self._get_font(10))

        # Level & rank
        draw.text((cx, ty+34), f"Lv.{player.get('level', 1)} | {player.get('rank', '?')}",
                  fill=gc, anchor='mm', font=self._get_font(9))

        # HP bar
        hp = player.get('hp', 100)
        max_hp = player.get('max_hp', 100)
        hp_color = self.colors['hp_low'] if hp < max_hp * 0.3 else self.colors['hp_bar']
        draw.text((x1+14, ty+50), "❤️", fill=self.colors['text_white'], font=self._get_font(9))
        self._draw_bar(draw, x1+14, ty+62, w-16, 12, hp, max_hp,
                       hp_color, self.colors['hp_bg'], f"{hp}/{max_hp}")

        # CE bar
        ce = player.get('cursed_energy', 50)
        max_ce = player.get('max_cursed_energy', 50)
        draw.text((x1+14, ty+80), "⚡", fill=self.colors['text_white'], font=self._get_font(9))
        self._draw_bar(draw, x1+14, ty+92, w-16, 12, ce, max_ce,
                       self.colors['ce_bar'], self.colors['ce_bg'], f"{ce}/{max_ce}")

        # Stats
        draw.text((x1+14, ty+112), f"⚔️ {player.get('attack', 0)}",
                  fill=self.colors['text_white'], font=self._get_font(10))
        draw.text((cx+10, ty+112), f"🛡️ {player.get('defense', 0)}",
                  fill=self.colors['text_white'], font=self._get_font(10))
        draw.text((x1+14, ty+128), f"💨 {player.get('speed', 0)}",
                  fill=self.colors['text_white'], font=self._get_font(10))
        draw.text((cx+10, ty+128), f"🏆 {player.get('wins', 0)}W",
                  fill=self.colors['text_green'], font=self._get_font(10))

    def generate_battle_result(self, winner: Dict, loser: Dict,
                               winner_char: Dict, reward: int) -> io.BytesIO:
        """Generate battle result image."""
        img = Image.new('RGB', (self.battle_width, 400), self.colors['bg'])
        draw = ImageDraw.Draw(img)

        self._draw_rounded_rect(draw, 4, 4, self.battle_width-4, 396,
                                fill=self.colors['card'], outline=self.colors['text_gold'],
                                radius=14, width=3)

        draw.text((self.battle_width//2, 50), "🎉  VICTORY!  🎉",
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(32, bold=True))

        draw.text((self.battle_width//2, 110), f"{winner['display_name']} WINS!",
                  fill=self.colors['text_green'], anchor='mm',
                  font=self._get_font(22, bold=True))

        if winner_char:
            draw.text((self.battle_width//2, 148), f"Character: {winner_char['name']}",
                      fill=self.colors['text_white'], anchor='mm', font=self._get_font(14))

        draw.line([(80, 175), (self.battle_width-80, 175)],
                  fill=self.colors['border_gold'], width=2)

        draw.text((self.battle_width//2, 210), "REWARDS",
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(18, bold=True))

        draw.text((self.battle_width//2, 256), f"💰 Yen: +{reward:,}",
                  fill=self.colors['text_green'], anchor='mm', font=self._get_font(16))
        draw.text((self.battle_width//2, 296), f"⭐ XP: +{int(reward * 0.5):,}",
                  fill=self.colors['text_green'], anchor='mm', font=self._get_font(16))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

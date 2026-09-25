"""
Image Generator for JJK Bot
Generates stylized character cards and battle scenes
using PIL with JJK-themed dark cursed energy aesthetic.
"""

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps
import io
import math
import os
import random
import re
from pathlib import Path
from urllib.request import Request, urlopen
from typing import Dict, Tuple, Optional, List


# ─── Character visual themes ────────────────────────────────────────────────
CHARACTER_THEMES = {
    'Yuji Itadori':   {'primary': (220, 40, 40),   'secondary': (180, 20, 20),  'accent': (255, 120, 80)},
    'Megumi Fushiguro':{'primary': (40, 60, 160),  'secondary': (20, 40, 120),  'accent': (100, 140, 255)},
    'Nobara Kugisaki': {'primary': (200, 80, 200), 'secondary': (160, 40, 160), 'accent': (255, 140, 255)},
    'Satoru Gojo':    {'primary': (30, 180, 255),  'secondary': (10, 120, 200), 'accent': (180, 240, 255)},
    'Ryomen Sukuna':  {'primary': (180, 0, 0),     'secondary': (100, 0, 0),    'accent': (255, 80, 30)},
    'Yuta Okkotsu':   {'primary': (80, 200, 120),  'secondary': (40, 140, 80),  'accent': (140, 255, 180)},
    'Kinji Hakari':   {'primary': (220, 160, 30),  'secondary': (160, 100, 10), 'accent': (255, 220, 80)},
    'Aoi Todo':       {'primary': (160, 60, 200),  'secondary': (100, 20, 140), 'accent': (200, 100, 255)},
    'Choso':          {'primary': (180, 30, 60),   'secondary': (120, 10, 30),  'accent': (255, 80, 100)},
    'Kento Nanami':   {'primary': (180, 150, 60),  'secondary': (120, 100, 20), 'accent': (240, 210, 120)},
    'Maki Zenin':     {'primary': (60, 180, 80),   'secondary': (20, 120, 40),  'accent': (100, 240, 120)},
    'Toge Inumaki':   {'primary': (80, 120, 200),  'secondary': (40, 80, 150),  'accent': (140, 180, 255)},
    'Jogo':           {'primary': (220, 80, 10),   'secondary': (160, 40, 0),   'accent': (255, 160, 60)},
    'Mahito':         {'primary': (100, 100, 200), 'secondary': (60, 60, 140),  'accent': (180, 160, 255)},
    'Panda':          {'primary': (200, 200, 200), 'secondary': (140, 140, 140),'accent': (255, 255, 255)},
    'default':        {'primary': (100, 80, 200),  'secondary': (60, 40, 140),  'accent': (160, 140, 255)},
}


def _theme(character: Dict) -> Dict:
    name = character.get('name', '')
    for key in CHARACTER_THEMES:
        if key in name:
            return CHARACTER_THEMES[key]
    return CHARACTER_THEMES['default']


class ImageGenerator:
    def __init__(self):
        self.char_width = 500
        self.char_height = 640
        self.battle_width = 860
        self.battle_height = 480

        self.colors = {
            'bg':         (8,  8,  22),
            'bg2':        (16, 16, 40),
            'card':       (22, 22, 50),
            'text_white': (240, 240, 255),
            'text_gold':  (255, 210, 50),
            'text_green': (50,  220, 110),
            'text_red':   (255, 70,  70),
            'text_blue':  (100, 170, 255),
            'text_purple':(200, 120, 255),
            'hp_bar':     (50,  210, 80),
            'hp_low':     (255, 70,  70),
            'hp_bg':      (50,  50,  70),
            'ce_bar':     (70,  130, 255),
            'ce_bg':      (50,  50,  70),
            'xp_bar':     (200, 120, 255),
            'xp_bg':      (50,  50,  70),
        }

        self.grade_colors = {
            'Grade 4':          (140, 200, 255),
            'Grade 3':          (160, 160, 255),
            'Grade 2':          (200, 100, 255),
            'Grade 1':          (255, 130, 80),
            'Special Grade':    (255, 215, 0),
            'Grade 1 (Curse)':  (255, 100, 60),
        }

    # ─── Fonts ──────────────────────────────────────────────────────────────

    def _get_font(self, size: int = 12, bold: bool = False) -> ImageFont.FreeTypeFont:
        paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
        for p in paths:
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
        return ImageFont.load_default()

    # ─── Drawing primitives ─────────────────────────────────────────────────

    def _draw_rounded_rect(self, draw, x1, y1, x2, y2, fill, outline=None,
                           radius=8, width=2):
        draw.rounded_rectangle([x1, y1, x2, y2], radius=radius, fill=fill,
                                outline=outline, width=width)

    def _draw_bar(self, draw, x, y, w, h, current, maximum, fg, bg, label=""):
        draw.rounded_rectangle([x, y, x+w, y+h], radius=4, fill=bg)
        if maximum > 0:
            ratio = max(0.0, min(1.0, current / maximum))
            bw = int(w * ratio)
            if bw > 0:
                draw.rounded_rectangle([x, y, x+bw, y+h], radius=4, fill=fg)
        if label:
            draw.text((x + w//2, y + h//2), label,
                      fill=self.colors['text_white'], anchor='mm',
                      font=self._get_font(8))

    def _glow_circle(self, draw, cx, cy, r, color, alpha_factor=0.6):
        """Draw a glowing circle outline."""
        for dr in range(4, 0, -1):
            faded = tuple(int(c * alpha_factor * (dr / 4)) for c in color)
            draw.ellipse([cx-r-dr, cy-r-dr, cx+r+dr, cy+r+dr],
                         outline=faded, width=2)
        draw.ellipse([cx-r, cy-r, cx+r, cy+r], outline=color, width=2)

    def _draw_energy_aura(self, draw, cx, cy, theme, intensity=1.0):
        """Draw layered cursed energy aura rings."""
        primary = theme['primary']
        accent = theme['accent']
        radii = [90, 70, 55, 40, 28]
        for i, r in enumerate(radii):
            alpha = intensity * (0.15 + i * 0.12)
            col = tuple(int(c * alpha) for c in (accent if i % 2 == 0 else primary))
            draw.ellipse([cx-r, cy-r, cx+r, cy+r], outline=col, width=2)

    def _draw_character_figure(self, draw, cx, cy, w, h, theme):
        """Draw an anime-style stylized character silhouette."""
        primary = theme['primary']
        secondary = theme['secondary']
        accent = theme['accent']

        scale = h / 200.0

        # Body glow aura
        for r, alpha in [(int(70*scale), 0.15), (int(55*scale), 0.25), (int(42*scale), 0.35)]:
            glow = tuple(int(c * alpha) for c in accent)
            draw.ellipse([cx-r, cy-r, cx+r, cy+r], fill=glow)

        # Legs
        leg_w = int(10*scale)
        leg_h = int(60*scale)
        leg_y = cy + int(20*scale)
        draw.rounded_rectangle([cx - int(18*scale), leg_y,
                                 cx - int(8*scale),  leg_y + leg_h],
                                radius=4, fill=secondary)
        draw.rounded_rectangle([cx + int(8*scale),  leg_y,
                                 cx + int(18*scale), leg_y + leg_h],
                                radius=4, fill=secondary)

        # Torso
        torso_w = int(38*scale)
        torso_h = int(55*scale)
        torso_y = cy - int(30*scale)
        self._draw_rounded_rect(draw,
                                 cx - torso_w//2, torso_y,
                                 cx + torso_w//2, torso_y + torso_h,
                                 fill=primary, outline=accent, radius=8, width=2)

        # Arms
        arm_w = int(10*scale)
        arm_h = int(48*scale)
        arm_y = torso_y + int(6*scale)
        draw.rounded_rectangle([cx - torso_w//2 - arm_w - 2, arm_y,
                                 cx - torso_w//2 - 2, arm_y + arm_h],
                                radius=4, fill=secondary)
        draw.rounded_rectangle([cx + torso_w//2 + 2, arm_y,
                                 cx + torso_w//2 + arm_w + 2, arm_y + arm_h],
                                radius=4, fill=secondary)

        # Head
        head_r = int(22*scale)
        head_cy = torso_y - head_r - int(4*scale)
        draw.ellipse([cx-head_r, head_cy-head_r, cx+head_r, head_cy+head_r],
                     fill=secondary, outline=accent, width=2)

        # Eyes (glowing)
        ey = head_cy - int(3*scale)
        er = max(2, int(4*scale))
        draw.ellipse([cx-int(8*scale)-er, ey-er, cx-int(8*scale)+er, ey+er],
                     fill=accent)
        draw.ellipse([cx+int(8*scale)-er, ey-er, cx+int(8*scale)+er, ey+er],
                     fill=accent)

        # Cursed energy tendrils
        for angle_deg in range(0, 360, 45):
            angle = math.radians(angle_deg)
            t_start = int(50*scale)
            t_end = int(75*scale) + random.randint(-5, 5)
            x1 = cx + int(math.cos(angle) * t_start)
            y1 = cy + int(math.sin(angle) * t_start)
            x2 = cx + int(math.cos(angle + 0.3) * t_end)
            y2 = cy + int(math.sin(angle + 0.3) * t_end)
            draw.line([x1, y1, x2, y2], fill=accent, width=2)

    def _draw_hex_pattern(self, draw, x, y, w, h, color, alpha=0.05):
        """Draw a subtle hex grid pattern in the background."""
        faded = tuple(int(c * alpha) for c in color)
        size = 20
        for gy in range(y, y+h, size):
            for gx in range(x, x+w, size * 2):
                offset = size if ((gy - y) // size) % 2 else 0
                pts = [
                    (gx+offset+size//2, gy),
                    (gx+offset+size, gy+size//2),
                    (gx+offset+size//2, gy+size),
                    (gx+offset-size//2+size, gy+size),
                    (gx+offset-size//2, gy+size//2),
                ]
                try:
                    draw.polygon(pts, outline=faded)
                except Exception:
                    pass

    # ─── Character portrait (panel) ─────────────────────────────────────────

    def _character_portrait(self, draw, x, y, w, h, character):
        theme = _theme(character)
        grade = character.get('grade', 'Grade 4')
        gc = self.grade_colors.get(grade, self.colors['text_white'])
        primary = theme['primary']
        accent = theme['accent']

        # Panel bg
        self._draw_rounded_rect(draw, x, y, x+w, y+h,
                                 fill=(12, 12, 30), outline=gc, radius=10, width=3)

        # Hex pattern bg
        self._draw_hex_pattern(draw, x, y, w, h, primary, alpha=0.06)

        # Aura background glow
        cx, cy = x + w//2, y + h//2
        for r, a in [(min(w,h)//2-5, 0.12), (min(w,h)//3, 0.20), (min(w,h)//4, 0.28)]:
            glow = tuple(int(c * a) for c in primary)
            draw.ellipse([cx-r, cy-r, cx+r, cy+r], fill=glow)

        # Cursed energy rings
        self._draw_energy_aura(draw, cx, cy, theme, intensity=0.9)

        # Character figure
        fig_h = min(h - 30, 160)
        self._draw_character_figure(draw, cx, cy - 5, w - 20, fig_h, theme)

        # Grade badge at bottom
        grade_short = grade.replace('Grade ', 'G').replace('Special Grade', 'SG')
        badge_w = max(40, len(grade_short) * 9 + 16)
        bx = x + (w - badge_w) // 2
        self._draw_rounded_rect(draw, bx, y+h-26, bx+badge_w, y+h-8,
                                 fill=gc, outline=None, radius=5)
        draw.text((bx + badge_w//2, y+h-17), grade_short,
                  fill=self.colors['bg'], anchor='mm',
                  font=self._get_font(9, bold=True))

    # ─── Public generators ──────────────────────────────────────────────────

    def generate_faction_awakening(self, player: Dict) -> io.BytesIO:
        """Themed faction assignment card shown when a player first starts."""
        faction = player.get('faction') or 'Sorcerer'
        primary = (35, 150, 255) if faction == 'Sorcerer' else (190, 45, 80)
        accent = (150, 235, 255) if faction == 'Sorcerer' else (255, 150, 90)
        W, H = 700, 360
        img = Image.new('RGB', (W, H), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        self._draw_hex_pattern(draw, 0, 0, W, H, primary, 0.10)
        for r, alpha in [(155, .08), (125, .14), (95, .22)]:
            col = tuple(int(c * alpha) for c in primary)
            draw.ellipse([W // 2 - r, 145 - r, W // 2 + r, 145 + r], fill=col)
        draw.rounded_rectangle([12, 12, W - 12, H - 12], radius=18,
                               fill=self.colors['card'], outline=accent, width=3)
        draw.text((W // 2, 62), "CURSED ENERGY AWAKENING",
                  fill=accent, anchor='mm', font=self._get_font(20, bold=True))
        draw.text((W // 2, 145), faction.upper(),
                  fill=self.colors['text_gold'], anchor='mm', font=self._get_font(42, bold=True))
        draw.text((W // 2, 205), player.get('display_name', 'Player')[:28],
                  fill=self.colors['text_white'], anchor='mm', font=self._get_font(18))
        draw.text((W // 2, 270),
                  "Your faction is permanent unless changed by an administrator.",
                  fill=(190, 190, 215), anchor='mm', font=self._get_font(12))
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def generate_wallet_image(self, player: Dict) -> io.BytesIO:
        """Wallet card with current balance and progression."""
        W, H = 600, 300
        img = Image.new('RGB', (W, H), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        primary = (35, 150, 255) if player.get('faction') == 'Sorcerer' else (190, 45, 80)
        self._draw_hex_pattern(draw, 0, 0, W, H, primary, 0.08)
        draw.rounded_rectangle([10, 10, W - 10, H - 10], radius=16,
                               fill=self.colors['card'], outline=primary, width=3)
        draw.text((30, 48), f"{player.get('display_name', 'Player')}'s WALLET",
                  fill=self.colors['text_white'], font=self._get_font(20, bold=True))
        draw.text((30, 122), f"¥{int(player.get('yen', 0)):,}",
                  fill=self.colors['text_gold'], font=self._get_font(40, bold=True))
        draw.text((30, 185), f"Level {player.get('level', 1)}  •  {player.get('faction') or 'Unassigned'}",
                  fill=self.colors['text_blue'], font=self._get_font(15))
        draw.text((30, 230), "Use /shop to spend your yen",
                  fill=(190, 190, 215), font=self._get_font(13))
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def _paste_remote_portrait(self, img: Image.Image, url: str, box: Tuple[int, int, int, int]) -> bool:
        """Paste a configured URL portrait into a generated stat card."""
        try:
            request = Request(url, headers={'User-Agent': 'JJK-RPG-BOT/1.0'})
            with urlopen(request, timeout=8) as response:
                raw = response.read(8 * 1024 * 1024)
            portrait = Image.open(io.BytesIO(raw)).convert('RGB')
            left, top, right, bottom = box
            portrait = ImageOps.fit(portrait, (right - left, bottom - top), method=Image.Resampling.LANCZOS)
            mask = Image.new('L', portrait.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, portrait.width - 1, portrait.height - 1], radius=12, fill=255)
            img.paste(portrait, (left, top), mask)
            return True
        except Exception:
            return False

    def generate_character_skin(self, character: Dict, player: Dict, image_url: str = None) -> io.BytesIO:
        """Character card shown on /profile."""
        img = Image.new('RGB', (self.char_width, self.char_height), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        theme = _theme(character)
        grade = character.get('grade', 'Grade 4')
        gc = self.grade_colors.get(grade, self.colors['text_white'])
        primary = theme['primary']
        accent = theme['accent']

        # Background hex pattern
        self._draw_hex_pattern(draw, 0, 0, self.char_width, self.char_height, primary, 0.04)

        # Outer glow border
        for offset, alpha in [(0, 0.6), (3, 0.3), (6, 0.1)]:
            col = tuple(int(c * alpha) for c in primary)
            draw.rounded_rectangle([offset, offset, self.char_width-offset, self.char_height-offset],
                                   radius=14, outline=col, width=2)

        # Main card
        self._draw_rounded_rect(draw, 4, 4, self.char_width-4, self.char_height-4,
                                 fill=self.colors['card'], outline=gc, radius=14, width=2)

        # Portrait area
        self._character_portrait(draw, 18, 14, self.char_width-36, 230, character)
        if image_url:
            self._paste_remote_portrait(img, image_url, (18, 14, self.char_width - 18, 244))

        # Name banner
        name_y = 256
        self._draw_rounded_rect(draw, 18, name_y-2, self.char_width-18, name_y+28,
                                 fill=tuple(int(c*0.3) for c in primary), outline=None, radius=6)
        draw.text((self.char_width//2, name_y+12), character['name'],
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(20, bold=True))

        # Technique
        draw.text((self.char_width//2, name_y+42), f"✦ {character['technique']} ✦",
                  fill=accent, anchor='mm', font=self._get_font(11))

        # Divider
        draw.line([(28, name_y+58), (self.char_width-28, name_y+58)], fill=gc, width=1)

        # Stats row
        sy = name_y + 70
        stats = [
            ("ATK", player.get('attack', character['attack'])),
            ("DEF", player.get('defense', character['defense'])),
            ("SPD", player.get('speed', character['speed'])),
        ]
        col_w = (self.char_width - 36) // 3
        for i, (label, val) in enumerate(stats):
            cx = 18 + col_w * i + col_w // 2
            # Stat box
            self._draw_rounded_rect(draw, cx-28, sy-4, cx+28, sy+32,
                                     fill=self.colors['bg2'], outline=None, radius=6)
            draw.text((cx, sy+10), str(val), fill=self.colors['text_white'],
                      anchor='mm', font=self._get_font(18, bold=True))
            draw.text((cx, sy+28), label, fill=gc, anchor='mm', font=self._get_font(9))

        # HP bar
        hp  = player.get('hp', character['max_hp'])
        mhp = player.get('max_hp', character['max_hp'])
        hp_color = self.colors['hp_low'] if hp < mhp * 0.3 else self.colors['hp_bar']
        draw.text((28, sy+48), "❤️ HP", fill=self.colors['text_white'], font=self._get_font(10))
        self._draw_bar(draw, 28, sy+64, self.char_width-56, 14, hp, mhp,
                       hp_color, self.colors['hp_bg'], f"{hp}/{mhp}")

        # CE bar
        ce  = player.get('cursed_energy', character['max_ce'])
        mce = player.get('max_cursed_energy', character['max_ce'])
        draw.text((28, sy+86), "⚡ CE", fill=self.colors['text_white'], font=self._get_font(10))
        self._draw_bar(draw, 28, sy+102, self.char_width-56, 14, ce, mce,
                       self.colors['ce_bar'], self.colors['ce_bg'], f"{ce}/{mce}")

        # XP bar
        if player.get('level'):
            xp  = player.get('xp', 0)
            xpn = player.get('xp_needed', 100)
            draw.text((28, sy+124), f"⭐ Level {player['level']} XP",
                      fill=self.colors['text_white'], font=self._get_font(10))
            self._draw_bar(draw, 28, sy+140, self.char_width-56, 14, xp, xpn,
                           self.colors['xp_bar'], self.colors['xp_bg'], f"{xp}/{xpn}")

        # Attacks preview
        attacks = character.get('attacks', [])
        ay = sy + 165
        draw.text((28, ay), "⚔️ Attacks:", fill=self.colors['text_gold'],
                  font=self._get_font(10, bold=True))
        for atk in attacks[:3]:
            ay += 18
            draw.text((28, ay), f"  {atk['num']}. {atk['name']} — {atk['dmg_mult']}x",
                      fill=self.colors['text_white'], font=self._get_font(9))

        # Cost
        cost = character.get('cost', 0)
        cost_str = "FREE 🎁" if cost == 0 else f"¥{cost:,}"
        draw.text((self.char_width//2, self.char_height-16), f"Cost: {cost_str}",
                  fill=self.colors['text_green'], anchor='mm', font=self._get_font(11, bold=True))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def generate_character_shop_display(self, character: Dict, player: Dict, image_url: str = None) -> io.BytesIO:
        """Character card for /characters browser."""
        h = self.char_height + 80
        img = Image.new('RGB', (self.char_width, h), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        theme = _theme(character)
        grade = character.get('grade', 'Grade 4')
        gc = self.grade_colors.get(grade, self.colors['text_white'])
        primary = theme['primary']
        accent = theme['accent']

        self._draw_hex_pattern(draw, 0, 0, self.char_width, h, primary, 0.04)

        # Glow border
        for offset, alpha in [(0, 0.5), (3, 0.25), (6, 0.08)]:
            col = tuple(int(c * alpha) for c in primary)
            draw.rounded_rectangle([offset, offset, self.char_width-offset, h-offset],
                                   radius=14, outline=col, width=2)

        self._draw_rounded_rect(draw, 4, 4, self.char_width-4, h-4,
                                 fill=self.colors['card'], outline=gc, radius=14, width=2)

        # Portrait
        self._character_portrait(draw, 18, 14, self.char_width-36, 240, character)
        if image_url:
            self._paste_remote_portrait(img, image_url, (18, 14, self.char_width - 18, 254))

        # Name + grade
        draw.text((self.char_width//2, 268), character['name'],
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(22, bold=True))
        draw.text((self.char_width//2, 292), f"[ {grade} ]",
                  fill=gc, anchor='mm', font=self._get_font(12, bold=True))

        draw.line([(28, 308), (self.char_width-28, 308)], fill=gc, width=1)

        # Stats row
        col_w = (self.char_width - 36) // 3
        for i, (label, val) in enumerate([("ATK", character['attack']),
                                           ("DEF", character['defense']),
                                           ("SPD", character['speed'])]):
            cx = 18 + col_w*i + col_w//2
            self._draw_rounded_rect(draw, cx-26, 316, cx+26, 348,
                                     fill=self.colors['bg2'], outline=None, radius=6)
            draw.text((cx, 328), str(val), fill=self.colors['text_white'],
                      anchor='mm', font=self._get_font(16, bold=True))
            draw.text((cx, 344), label, fill=gc, anchor='mm', font=self._get_font(8))

        # HP/CE
        draw.text((self.char_width//2, 362),
                  f"❤️ {character['max_hp']}  ⚡ {character['max_ce']}",
                  fill=self.colors['text_white'], anchor='mm', font=self._get_font(11))

        # Technique
        draw.text((self.char_width//2, 382), f"✦ {character['technique']}",
                  fill=accent, anchor='mm', font=self._get_font(11, bold=True))

        draw.line([(28, 368), (self.char_width-28, 368)], fill=gc, width=1)

        # Attacks
        attacks = character.get('attacks', [])
        ay = 376
        draw.text((28, ay), "⚔️ Character Attacks:",
                  fill=self.colors['text_gold'], font=self._get_font(10, bold=True))
        for atk in attacks[:3]:
            ay += 20
            draw.text((28, ay), f"  {atk['num']}. {atk['name']}",
                      fill=self.colors['text_white'], font=self._get_font(10, bold=True))
            draw.text((280, ay), f"CE:{atk['ce_cost']} | {atk['dmg_mult']}x",
                      fill=self.colors['text_blue'], font=self._get_font(9))

        # Quote
        ay += 26
        quote = character.get('quote', '')
        if len(quote) > 55:
            quote = quote[:52] + "..."
        draw.text((self.char_width//2, ay), f'"{quote}"',
                  fill=(180, 180, 200), anchor='mm', font=self._get_font(9))

        # Cost badge
        cost = character.get('cost', 0)
        cost_str = "FREE 🎁" if cost == 0 else f"¥{cost:,}"
        cost_color = self.colors['text_green'] if cost == 0 else self.colors['text_gold']
        draw.text((self.char_width//2, h-22), f"💰 {cost_str}",
                  fill=cost_color, anchor='mm', font=self._get_font(13, bold=True))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def generate_pvp_battle_display(self, player1: Dict, player2: Dict,
                                    char1: Optional[Dict], char2: Optional[Dict],
                                    turn: int = 1) -> io.BytesIO:
        """Render the supplied JJK battle HUD with live fighter information."""
        template_path = Path(__file__).resolve().parent / 'assets' / 'jjk_battle_template.jpg'
        try:
            img = Image.open(template_path).convert('RGB')
        except Exception:
            img = Image.new('RGB', (1280, 739), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        w, h = self.battle_width, self.battle_height

        # The source template is 1280x739; keep its exact HUD coordinates.
        self._draw_template_fighter(img, draw, player1, char1, side='left')
        self._draw_template_fighter(img, draw, player2, char2, side='right')
        draw.rectangle((550, 100, 730, 128), fill=(28, 14, 40))
        draw.text((640, 114), f"TURN {int(turn):02d}", fill=(245, 245, 255),
                  anchor='mm', font=self._get_font(22, bold=True),
                  stroke_width=2, stroke_fill=(20, 10, 40))

        # Fill the template's log/action/current-turn boxes with useful state.
        left_name = (char1 or {}).get('name', 'Player')
        right_name = (char2 or {}).get('name', 'Opponent')
        log_lines = [
            f"TURN {int(turn):02d} — BATTLE READY",
            f"{self._short_name(player1, left_name)} vs {self._short_name(player2, right_name)}",
            f"HP {player1.get('hp', 0)}/{player1.get('max_hp', 0)}  |  {player2.get('hp', 0)}/{player2.get('max_hp', 0)}",
            "Choose a move with /a <number>",
        ]
        self._draw_template_text(draw, (28, 548, 370, 672), log_lines, (95, 205, 255))
        self._draw_template_text(draw, (950, 655, 1248, 720),
                                 [f"ROUND {int(turn):02d}", "Awaiting move...", "/a <move>  |  /flee"],
                                 (255, 210, 230), size=14, line_gap=17)

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def _short_name(self, player: Dict, character_name: str) -> str:
        name = str(player.get('display_name') or character_name or 'Fighter')
        return name[:18]

    def _draw_template_text(self, draw, box, lines, color, size=13, line_gap=19):
        left, top, right, bottom = box
        font = self._get_font(size, bold=True)
        y = top
        for line in lines:
            text = str(line)
            while draw.textbbox((0, 0), text, font=font)[2] > right - left and len(text) > 8:
                text = text[:-4].rstrip() + '…'
            draw.text((left, y), text, fill=color, font=font,
                      stroke_width=1, stroke_fill=(8, 8, 20))
            y += line_gap
            if y > bottom:
                break

    def _template_character_url(self, character: Optional[Dict]) -> Optional[str]:
        if not character:
            return None
        url = character.get('image_url')
        key = re.sub(r'[^a-z0-9]+', '_', str(character.get('name', '')).lower()).strip('_')
        if not url and key:
            env_key = f"CHARACTER_IMAGE_URL_{key.upper()}"
            url = os.getenv(env_key, '')
        return url if str(url or '').lower().startswith(('http://', 'https://')) else None

    def _draw_template_fighter(self, img, draw, player: Dict, character: Optional[Dict], side: str):
        left = side == 'left'
        panel = (28, 174, 244, 487) if left else (1036, 174, 1252, 487)
        primary = (35, 175, 255) if left else (235, 45, 90)
        # Cover only the marked portrait well, preserving the template frame.
        url = self._template_character_url(character)
        if url and self._paste_remote_portrait(img, url, panel):
            pass
        else:
            portrait = Image.new('RGB', (panel[2] - panel[0], panel[3] - panel[1]), (10, 18, 35) if left else (35, 10, 25))
            portrait_draw = ImageDraw.Draw(portrait)
            self._character_portrait(portrait_draw, 0, 0, portrait.width, portrait.height,
                                     character or {'name': '?', 'grade': player.get('rank', 'Grade 4')})
            img.paste(portrait, (panel[0], panel[1]))

        name_x = 180 if left else 1100
        align = 'lm' if left else 'lm'
        char_name = (character or {}).get('name', 'Unknown')
        display = str(player.get('display_name') or ('PLAYER' if left else 'OPPONENT'))[:18]
        draw.text((name_x, 48), display, fill=(230, 245, 255) if left else (255, 220, 235),
                  anchor=align, font=self._get_font(13, bold=True), stroke_width=1, stroke_fill=(10, 8, 25))
        draw.text((name_x, 158), f"{char_name[:18]}  |  Lv. {player.get('level', 1)}",
                  fill=primary, anchor='mm', font=self._get_font(11, bold=True),
                  stroke_width=1, stroke_fill=(8, 8, 20))
        x = 128 if left else 1065
        bar_w = 255 if left else 165
        value_x = 414 if left else 1230
        self._template_bar(draw, x, 82, bar_w, player.get('hp', 0), player.get('max_hp', 1), (40, 220, 240) if left else (245, 55, 110))
        self._template_bar(draw, x, 111, bar_w, player.get('cursed_energy', 0), player.get('max_cursed_energy', 1), (65, 70, 235))
        draw.text((value_x, 84), f"{player.get('hp', 0)}/{player.get('max_hp', 0)}", fill=(245, 245, 255),
                  anchor='rm', font=self._get_font(10, bold=True), stroke_width=1, stroke_fill=(8, 8, 20))
        draw.text((value_x, 113), f"{player.get('cursed_energy', 0)}/{player.get('max_cursed_energy', 0)}", fill=(245, 245, 255),
                  anchor='rm', font=self._get_font(10, bold=True), stroke_width=1, stroke_fill=(8, 8, 20))
        draw.text((value_x, 145), str(player.get('speed', 0)), fill=(245, 245, 255),
                  anchor='rm', font=self._get_font(10, bold=True), stroke_width=1, stroke_fill=(8, 8, 20))
        self._draw_template_text(draw, (panel[0] + 12, panel[1] + 12, panel[2] - 8, panel[1] + 52),
                                 [f"ATK {player.get('attack', 0)}  DEF {player.get('defense', 0)}"], primary, size=12)

    def _template_bar(self, draw, x, y, width, value, maximum, color):
        maximum = max(1, int(maximum or 1))
        ratio = max(0.0, min(1.0, float(value or 0) / maximum))
        draw.rounded_rectangle((x, y, x + width, y + 12), radius=5, fill=(25, 20, 55), outline=(95, 95, 150), width=1)
        draw.rounded_rectangle((x + 2, y + 2, x + max(2, int((width - 4) * ratio)), y + 10), radius=4, fill=color)

    def _draw_battle_card(self, draw, x1, y1, x2, y2, player, char, theme):
        gc = self.grade_colors.get(player.get('rank', 'Grade 4'),
                                   self.colors['text_white'])
        primary = theme['primary']
        accent  = theme['accent']

        self._draw_rounded_rect(draw, x1+3, y1+3, x2-3, y2-3,
                                 fill=self.colors['card'], outline=gc, radius=10, width=2)

        cx = (x1+x2)//2
        cw = x2 - x1 - 8

        # Portrait
        ph = 140
        self._character_portrait(draw, x1+6, y1+6, cw-2, ph, char if char else {'name': '?', 'grade': player.get('rank', 'Grade 4')})

        ty = y1 + ph + 16

        # Name
        name = player.get('display_name', 'Player')[:16]
        draw.text((cx, ty), name, fill=self.colors['text_gold'],
                  anchor='mm', font=self._get_font(13, bold=True))

        if char:
            draw.text((cx, ty+17), char.get('name', ''), fill=self.colors['text_white'],
                      anchor='mm', font=self._get_font(9))

        draw.text((cx, ty+32), f"Lv.{player.get('level', 1)} | {player.get('rank', '?')}",
                  fill=gc, anchor='mm', font=self._get_font(9))

        # HP
        hp  = player.get('hp', 100)
        mhp = player.get('max_hp', 100)
        hp_col = self.colors['hp_low'] if hp < mhp * 0.3 else self.colors['hp_bar']
        draw.text((x1+10, ty+48), "HP", fill=self.colors['text_white'], font=self._get_font(8))
        self._draw_bar(draw, x1+10, ty+60, cw-10, 11, hp, mhp, hp_col,
                       self.colors['hp_bg'], f"{hp}/{mhp}")

        # CE
        ce  = player.get('cursed_energy', 50)
        mce = player.get('max_cursed_energy', 50)
        draw.text((x1+10, ty+78), "CE", fill=self.colors['text_white'], font=self._get_font(8))
        self._draw_bar(draw, x1+10, ty+90, cw-10, 11, ce, mce,
                       self.colors['ce_bar'], self.colors['ce_bg'], f"{ce}/{mce}")

        # Stats
        draw.text((x1+10, ty+110), f"ATK:{player.get('attack',0)}",
                  fill=self.colors['text_white'], font=self._get_font(9))
        draw.text((cx+4,  ty+110), f"DEF:{player.get('defense',0)}",
                  fill=self.colors['text_white'], font=self._get_font(9))
        draw.text((x1+10, ty+124), f"SPD:{player.get('speed',0)}",
                  fill=self.colors['text_white'], font=self._get_font(9))
        draw.text((cx+4,  ty+124), f"🏆{player.get('wins',0)}W",
                  fill=self.colors['text_green'], font=self._get_font(9))

    def generate_battle_result(self, winner: Dict, loser: Dict,
                               winner_char: Dict, reward: int) -> io.BytesIO:
        """Victory screen image."""
        img = Image.new('RGB', (self.battle_width, 400), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        w = self.battle_width
        theme = _theme(winner_char) if winner_char else CHARACTER_THEMES['default']
        primary = theme['primary']

        self._draw_hex_pattern(draw, 0, 0, w, 400, primary, 0.06)

        for off, alpha in [(0, 0.7), (3, 0.3), (7, 0.1)]:
            col = tuple(int(c*alpha) for c in primary)
            draw.rounded_rectangle([off, off, w-off, 400-off], radius=14, outline=col, width=2)

        self._draw_rounded_rect(draw, 4, 4, w-4, 396,
                                 fill=self.colors['card'],
                                 outline=self.colors['text_gold'], radius=14, width=3)

        draw.text((w//2, 55), "🎉  VICTORY!  🎉",
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(32, bold=True))

        draw.text((w//2, 110), f"{winner['display_name']} WINS!",
                  fill=self.colors['text_green'], anchor='mm',
                  font=self._get_font(22, bold=True))

        if winner_char:
            draw.text((w//2, 148), f"Character: {winner_char['name']}",
                      fill=self.colors['text_white'], anchor='mm', font=self._get_font(14))

        draw.line([(80, 175), (w-80, 175)], fill=self.colors['text_gold'], width=2)

        draw.text((w//2, 210), "REWARDS",
                  fill=self.colors['text_gold'], anchor='mm',
                  font=self._get_font(18, bold=True))
        draw.text((w//2, 256), f"💰 Yen: +{reward:,}",
                  fill=self.colors['text_green'], anchor='mm', font=self._get_font(16))
        draw.text((w//2, 296), f"⭐ XP: +{int(reward * 0.5):,}",
                  fill=self.colors['text_green'], anchor='mm', font=self._get_font(16))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

    def generate_elixir_image(self, item: Dict, player: Optional[Dict] = None,
                              quantity: int = 1) -> io.BytesIO:
        """Generate a themed purchase card for any shop item."""
        W, H = 300, 360
        img  = Image.new('RGB', (W, H), self.colors['bg'])
        draw = ImageDraw.Draw(img)

        # Pick color by item type
        itype = item.get('type', 'elixir')
        if itype == 'elixir':
            colors = [(80, 40, 180), (140, 60, 255), (200, 140, 255)]
        elif itype == 'weapon':
            colors = [(180, 60, 20), (240, 100, 40), (255, 200, 100)]
        elif itype == 'consumable':
            colors = [(20, 140, 80), (40, 200, 120), (120, 255, 180)]
        else:
            colors = [(60, 100, 200), (100, 160, 255), (200, 220, 255)]

        primary, secondary, accent = colors

        self._draw_hex_pattern(draw, 0, 0, W, H, primary, 0.08)

        # Glow background
        cx, cy = W//2, H//2 - 20
        for r, a in [(100, 0.1), (80, 0.18), (60, 0.28)]:
            glow = tuple(int(c*a) for c in secondary)
            draw.ellipse([cx-r, cy-r, cx+r, cy+r], fill=glow)

        # Bottle shape
        # Body
        bx, by, bw, bh = cx-35, cy-45, 70, 80
        draw.rounded_rectangle([bx, by, bx+bw, by+bh], radius=20,
                                fill=secondary, outline=accent, width=3)
        # Liquid fill
        liq_h = int(bh * 0.65)
        draw.rounded_rectangle([bx+4, by+bh-liq_h, bx+bw-4, by+bh-4],
                                radius=16, fill=accent)
        # Shine
        draw.ellipse([bx+10, by+8, bx+22, by+20], fill=(255, 255, 255, 180))

        # Neck
        nx, nw, nh = cx-12, 24, 20
        draw.rectangle([nx, by-nh, nx+nw, by], fill=secondary)
        draw.rectangle([nx, by-nh, nx+nw, by-nh+4], fill=accent)

        # Cork
        draw.rounded_rectangle([nx-4, by-nh-12, nx+nw+4, by-nh+2],
                                radius=4, fill=(160, 100, 40), outline=(100, 60, 10), width=2)

        # Sparkles around bottle
        for ang in range(0, 360, 45):
            rad = math.radians(ang)
            sx = cx + int(math.cos(rad) * 70)
            sy = cy + int(math.sin(rad) * 70)
            sr = random.randint(3, 6)
            draw.ellipse([sx-sr, sy-sr, sx+sr, sy+sr], fill=accent)

        # Item name, rarity, quantity, and purchase details
        name = item.get('name', 'Item')
        if len(name) > 22:
            name = name[:20] + ".."
        draw.text((W//2, H-60), name, fill=self.colors['text_gold'],
                  anchor='mm', font=self._get_font(13, bold=True))

        rarity = {
            'weapon': 'RARE', 'technique': 'EPIC', 'consumable': 'COMMON',
            'elixir': 'LEGENDARY', 'special': 'MYTHIC', 'upgrade': 'RARE'
        }.get(itype, 'COMMON')
        draw.text((W//2, H-82), f"{rarity}  •  QTY {quantity}",
                  fill=accent, anchor='mm', font=self._get_font(10, bold=True))
        price = item.get('price', 0)
        draw.text((W//2, H-38), f"¥{price:,}" +
                  (f"  •  {player.get('display_name', '')[:18]}" if player else ""),
                  fill=self.colors['text_green'], anchor='mm',
                  font=self._get_font(11))

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return buf

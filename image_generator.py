"""
Image Generator for JJK Bot
Generates character skins, battle scenes, and PvP displays
"""

from PIL import Image, ImageDraw, ImageFont
import io
import random
from typing import Dict, Tuple

class ImageGenerator:
    def __init__(self):
        # Image dimensions
        self.char_width = 400
        self.char_height = 500
        self.battle_width = 800
        self.battle_height = 600
        
        # Colors
        self.colors = {
            'bg': (20, 20, 40),  # Dark blue
            'text_white': (255, 255, 255),
            'text_gold': (255, 215, 0),
            'text_green': (0, 255, 100),
            'text_red': (255, 50, 50),
            'border_gold': (255, 215, 0),
            'border_red': (255, 50, 50),
            'hp_bar': (50, 200, 50),
            'hp_bg': (100, 100, 100),
            'ce_bar': (100, 150, 255),
            'ce_bg': (100, 100, 100),
        }
    
    def generate_character_skin(self, character: Dict, player: Dict) -> io.BytesIO:
        """Generate a character skin image"""
        img = Image.new('RGB', (self.char_width, self.char_height), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        
        # Character border (decorative frame)
        self._draw_border(draw, 10, 10, self.char_width - 10, self.char_height - 10, 
                         self.colors['border_gold'], 4)
        
        # Character name and grade
        grade_colors = {
            'Grade 4': (100, 200, 255),
            'Grade 3': (150, 150, 255),
            'Grade 2': (200, 100, 255),
            'Grade 1': (255, 100, 100),
            'Special Grade': (255, 215, 0)
        }
        grade_color = grade_colors.get(character.get('grade', 'Grade 4'), self.colors['text_white'])
        
        # Character name
        draw.text((self.char_width // 2, 40), character['name'], 
                 fill=self.colors['text_gold'], anchor='mm', font=self._get_font(24, bold=True))
        
        # Grade with colored background
        grade_text = f"Grade: {character['grade']}"
        draw.text((self.char_width // 2, 80), grade_text, 
                 fill=grade_color, anchor='mm', font=self._get_font(18, bold=True))
        
        # Quote
        quote_text = character['quote']
        self._draw_wrapped_text(draw, 30, 130, self.char_width - 60, quote_text, 
                               self.colors['text_white'], 12)
        
        # Stats section
        stats_y = 220
        self._draw_stat_bar(draw, 30, stats_y, "ATK", character['attack'], 150)
        self._draw_stat_bar(draw, 30, stats_y + 40, "DEF", character['defense'], 120)
        self._draw_stat_bar(draw, 30, stats_y + 80, "SPD", character['speed'], 150)
        
        # Technique info
        draw.text((30, 380), f"Technique: {character['technique']}", 
                 fill=self.colors['text_gold'], font=self._get_font(12, bold=True))
        
        # Cost
        draw.text((30, 420), f"Cost: ¥{character['cost']:,}", 
                 fill=self.colors['text_green'], font=self._get_font(12, bold=True))
        
        # Convert to BytesIO
        img_bytes = io.BytesIO()
        img.save(img_bytes, format='PNG')
        img_bytes.seek(0)
        return img_bytes
    
    def generate_pvp_battle_display(self, player1: Dict, player2: Dict, 
                                   char1: Dict, char2: Dict, turn: int = 1) -> io.BytesIO:
        """Generate PvP battle display image"""
        img = Image.new('RGB', (self.battle_width, self.battle_height), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        
        # Title
        draw.text((self.battle_width // 2, 20), "⚔️ PvP BATTLE ⚔️", 
                 fill=self.colors['text_gold'], anchor='mm', font=self._get_font(24, bold=True))
        
        # Divider line
        draw.line([(0, 50), (self.battle_width, 50)], fill=self.colors['border_gold'], width=2)
        
        # Left side - Player 1
        left_x = 50
        self._draw_player_battle_card(draw, left_x, 80, player1, char1, 'left')
        
        # VS in the middle
        draw.text((self.battle_width // 2, self.battle_height // 2 - 30), "VS", 
                 fill=self.colors['text_gold'], anchor='mm', font=self._get_font(32, bold=True))
        
        # Right side - Player 2
        right_x = self.battle_width - 300
        self._draw_player_battle_card(draw, right_x, 80, player2, char2, 'right')
        
        # Battle info at bottom
        draw.line([(0, self.battle_height - 100), (self.battle_width, self.battle_height - 100)], 
                 fill=self.colors['border_gold'], width=2)
        
        draw.text((self.battle_width // 2, self.battle_height - 70), f"Turn: {turn}", 
                 fill=self.colors['text_white'], anchor='mm', font=self._get_font(16, bold=True))
        draw.text((self.battle_width // 2, self.battle_height - 35), 
                 "Choose your move: Attack | Technique | Defend", 
                 fill=self.colors['text_white'], anchor='mm', font=self._get_font(12))
        
        img_bytes = io.BytesIO()
        img.save(img_bytes, format='PNG')
        img_bytes.seek(0)
        return img_bytes
    
    def generate_battle_result(self, winner: Dict, loser: Dict, 
                              winner_char: Dict, reward: int) -> io.BytesIO:
        """Generate battle result display"""
        img = Image.new('RGB', (self.battle_width, self.battle_height), self.colors['bg'])
        draw = ImageDraw.Draw(img)
        
        # Victory banner
        draw.text((self.battle_width // 2, 40), "🎉 VICTORY! 🎉", 
                 fill=self.colors['text_gold'], anchor='mm', font=self._get_font(32, bold=True))
        
        # Winner info
        draw.text((self.battle_width // 2, 120), f"{winner['display_name']} WINS!", 
                 fill=self.colors['text_green'], anchor='mm', font=self._get_font(24, bold=True))
        
        draw.text((self.battle_width // 2, 180), f"Character: {winner_char['name']}", 
                 fill=self.colors['text_white'], anchor='mm', font=self._get_font(16))
        
        # Reward info
        draw.line([(100, 250), (self.battle_width - 100, 250)], fill=self.colors['border_gold'], width=2)
        
        draw.text((self.battle_width // 2, 300), "REWARDS", 
                 fill=self.colors['text_gold'], anchor='mm', font=self._get_font(18, bold=True))
        
        draw.text((self.battle_width // 2, 360), f"💰 Yen: +{reward:,}", 
                 fill=self.colors['text_green'], anchor='mm', font=self._get_font(16))
        
        draw.text((self.battle_width // 2, 410), f"⭐ XP: +{int(reward * 0.5):,}", 
                 fill=self.colors['text_green'], anchor='mm', font=self._get_font(16))
        
        img_bytes = io.BytesIO()
        img.save(img_bytes, format='PNG')
        img_bytes.seek(0)
        return img_bytes
    
    def _draw_player_battle_card(self, draw: ImageDraw.ImageDraw, x: int, y: int, 
                                player: Dict, character: Dict, side: str):
        """Draw a player's battle card"""
        card_width = 280
        card_height = 350
        
        # Card background
        draw.rectangle([x, y, x + card_width, y + card_height], 
                      fill=(30, 30, 60), outline=self.colors['border_gold'], width=2)
        
        # Player name
        draw.text((x + card_width // 2, y + 15), player['display_name'], 
                 fill=self.colors['text_gold'], anchor='mm', font=self._get_font(14, bold=True))
        
        # Character
        draw.text((x + card_width // 2, y + 40), character['name'], 
                 fill=self.colors['text_white'], anchor='mm', font=self._get_font(12))
        
        # Level and rank
        draw.text((x + 10, y + 65), f"Lv.{player['level']} | {player['rank']}", 
                 fill=self.colors['text_white'], font=self._get_font(11))
        
        # HP bar
        self._draw_hp_bar(draw, x + 10, y + 90, card_width - 20, player['hp'], player['max_hp'])
        
        # CE bar
        self._draw_ce_bar(draw, x + 10, y + 125, card_width - 20, 
                         player['cursed_energy'], player['max_cursed_energy'])
        
        # Stats
        stats_y = y + 165
        draw.text((x + 10, stats_y), f"⚔️ ATK: {player['attack']}", 
                 fill=self.colors['text_white'], font=self._get_font(10))
        draw.text((x + 140, stats_y), f"🛡️ DEF: {player['defense']}", 
                 fill=self.colors['text_white'], font=self._get_font(10))
        
        draw.text((x + 10, stats_y + 25), f"💨 SPD: {player['speed']}", 
                 fill=self.colors['text_white'], font=self._get_font(10))
        draw.text((x + 140, stats_y + 25), f"📊 WR: {player.get('win_rate', 0)}%", 
                 fill=self.colors['text_white'], font=self._get_font(10))
        
        # Win/Loss record
        draw.text((x + 10, stats_y + 55), f"🏆 Wins: {player['wins']}", 
                 fill=self.colors['text_green'], font=self._get_font(10))
        draw.text((x + 140, stats_y + 55), f"💀 Losses: {player['losses']}", 
                 fill=self.colors['text_red'], font=self._get_font(10))
        
        # Technique
        tech_y = stats_y + 90
        draw.text((x + 10, tech_y), f"🔮 {character['technique']}", 
                 fill=self.colors['text_gold'], font=self._get_font(10))
    
    def _draw_hp_bar(self, draw: ImageDraw.ImageDraw, x: int, y: int, width: int, 
                    current: int, max_hp: int):
        """Draw HP bar"""
        # Background
        draw.rectangle([x, y, x + width, y + 15], fill=self.colors['hp_bg'])
        
        # HP fill
        hp_ratio = max(0, min(1, current / max_hp))
        draw.rectangle([x, y, x + (width * hp_ratio), y + 15], fill=self.colors['hp_bar'])
        
        # Text
        draw.text((x + width // 2, y + 7), f"❤️ {current}/{max_hp}", 
                 fill=self.colors['text_white'], anchor='mm', font=self._get_font(9))
    
    def _draw_ce_bar(self, draw: ImageDraw.ImageDraw, x: int, y: int, width: int, 
                    current: int, max_ce: int):
        """Draw Cursed Energy bar"""
        # Background
        draw.rectangle([x, y, x + width, y + 15], fill=self.colors['ce_bg'])
        
        # CE fill
        ce_ratio = max(0, min(1, current / max_ce))
        draw.rectangle([x, y, x + (width * ce_ratio), y + 15], fill=self.colors['ce_bar'])
        
        # Text
        draw.text((x + width // 2, y + 7), f"⚡ {current}/{max_ce}", 
                 fill=self.colors['text_white'], anchor='mm', font=self._get_font(9))
    
    def _draw_stat_bar(self, draw: ImageDraw.ImageDraw, x: int, y: int, 
                      stat_name: str, value: int, max_value: int):
        """Draw a stat bar"""
        bar_width = 300
        
        # Label
        draw.text((x, y), stat_name, fill=self.colors['text_gold'], font=self._get_font(12, bold=True))
        
        # Background bar
        draw.rectangle([x + 80, y, x + 80 + bar_width, y + 20], 
                      fill=self.colors['hp_bg'], outline=self.colors['border_gold'])
        
        # Filled bar
        ratio = min(1, value / max_value)
        draw.rectangle([x + 80, y, x + 80 + (bar_width * ratio), y + 20], 
                      fill=self.colors['hp_bar'])
        
        # Value text
        draw.text((x + 390, y + 10), f"{value}", fill=self.colors['text_white'], 
                 anchor='lm', font=self._get_font(11))
    
    def _draw_border(self, draw: ImageDraw.ImageDraw, x1: int, y1: int, x2: int, y2: int, 
                    color: Tuple, width: int):
        """Draw a decorative border"""
        draw.rectangle([x1, y1, x2, y2], outline=color, width=width)
    
    def _draw_wrapped_text(self, draw: ImageDraw.ImageDraw, x: int, y: int, max_width: int, 
                          text: str, color: Tuple, font_size: int):
        """Draw text wrapped to fit max_width"""
        words = text.split()
        lines = []
        current_line = []
        
        for word in words:
            current_line.append(word)
            line = ' '.join(current_line)
            # Rough estimation (adjust as needed)
            if len(line) * (font_size // 2) > max_width:
                current_line.pop()
                lines.append(' '.join(current_line))
                current_line = [word]
        
        if current_line:
            lines.append(' '.join(current_line))
        
        font = self._get_font(font_size)
        line_height = font_size + 5
        
        for i, line in enumerate(lines):
            draw.text((x + max_width // 2, y + (i * line_height)), line, 
                     fill=color, anchor='mm', font=font)
    
    def _get_font(self, size: int = 12, bold: bool = False) -> ImageFont.FreeTypeFont:
        """Get a font object"""
        try:
            font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
            return ImageFont.truetype(font_path, size)
        except:
            # Fallback to default font
            return ImageFont.load_default()

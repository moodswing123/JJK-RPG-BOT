"""
Configuration file for JJK Bot
"""

import os
from dotenv import load_dotenv

load_dotenv()

# Bot Configuration
BOT_TOKEN = os.getenv('BOT_TOKEN', '8732200577:AAG4Uo26SDn2UIgG8ePodO4kfF6L4KIuMYI')
OWNER_ID = int(os.getenv('OWNER_ID', '8732200577'))

# Database
DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///jjk_bot.db')

# Game Settings
DAILY_REWARD_YEN = 1000
DAILY_REWARD_XP = 100
HEAL_COST = 500

# Ranks
RANKS = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']

# Cursed Spirit Grades
SPIRIT_GRADES = ['Grade 4', 'Grade 3', 'Grade 2', 'Grade 1', 'Special Grade']

# Starting stats for new players
STARTING_STATS = {
    'hp': 100,
    'max_hp': 100,
    'cursed_energy': 50,
    'max_cursed_energy': 50,
    'attack': 10,
    'defense': 5,
    'speed': 10,
    'yen': 5000,
    'level': 1,
    'xp': 0,
    'rank': 'Grade 4'
}

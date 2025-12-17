#!/usr/bin/env python3
"""
FaerionAuth Combined App: Flask API + Discord Bot
Runs both in parallel threads for cloud deployment
"""

import threading
import os
import sys
from dotenv import load_dotenv

load_dotenv()  # Load .env file if present

# Environment Variables (set on Render or locally)
TOKEN = os.getenv('DISCORD_TOKEN')
API_KEY = os.getenv('API_KEY')
PORT = int(os.getenv('PORT', 5000))
HOST = os.getenv('HOST', '0.0.0.0')

# Check for missing environment variables
if not TOKEN:
    print("[ERROR] DISCORD_TOKEN environment variable is not set. Please set it and try again.")
    sys.exit(1)
if not API_KEY:
    print("[ERROR] API_KEY environment variable is not set. Please set it and try again.")
    sys.exit(1)

# ===== FIX DATABASE PATHS BEFORE IMPORTING =====
# Set persistent paths for Render or local
if os.path.exists('/bennyauth-main'):
    DB_PATH = '/bennyauth-main/FaerionAuth.db'
    AUTH_FILES_DIR = '/bennyauth-main/auth_files'
    BOT_FILES_DIR = '/bennyauth-main/AeroniteAuthFiles_files'
else:
    # Local development
    DB_PATH = 'Aeronite.db'
    AUTH_FILES_DIR = 'AeroniteFiles'
    BOT_FILES_DIR = 'AeroniteAuthFiles_files'

# Update auth.py module variables BEFORE importing
import auth
auth.DB_PATH = DB_PATH
auth.FILES_DIR = AUTH_FILES_DIR
auth.API_KEY = API_KEY

# Update main.py module variables BEFORE importing
import main
main.DB_PATH = DB_PATH
main.FILES_DIR = BOT_FILES_DIR
main.TOKEN = TOKEN

# Now import the app and bot
from auth import app
from main import bot, init_database

def run_flask():
    """Run Flask API"""
    print(f"[FLASK] Starting Flask API on {HOST}:{PORT}...")
    app.run(host=HOST, port=PORT, debug=False)

def run_bot():
    """Run Discord Bot"""
    print("[BOT] Initializing database...")
    init_database()  # Initialize DB on startup
    print("[BOT] Starting Discord bot...")
    bot.run(TOKEN)

if __name__ == '__main__':
    print("🚀 Starting FaerionAuth Combined App...")
    print(f"[CONFIG] Database: {DB_PATH}")
    print(f"[CONFIG] Auth Files: {AUTH_FILES_DIR}")
    print(f"[CONFIG] Bot Files: {BOT_FILES_DIR}")
    
    # Create directories
    os.makedirs(AUTH_FILES_DIR, exist_ok=True)
    os.makedirs(BOT_FILES_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(DB_PATH) if os.path.dirname(DB_PATH) else '.', exist_ok=True)
    print(f"[SETUP] Ensured directories exist")
    
    # Initialize database first
    print("[SETUP] Initializing database...")
    init_database()
    
    # Start bot in thread
    bot_thread = threading.Thread(target=run_bot, daemon=True)
    bot_thread.start()
    
    # Start Flask (blocking)
    run_flask()
"""
FaerionAuth Discord Bot (Enhanced)
With Subscription Levels & Webhook Logging
"""

import discord
from discord import app_commands
from discord.ext import commands
import sqlite3
import os
from datetime import datetime, timedelta
from typing import Optional
import secrets
import random
import string
import requests

# Module-level variables (can be overridden by app.py)
TOKEN = os.getenv('DISCORD_TOKEN')
ADMINS = [1415649969888563241]  # Add your Discord user ID here
DB_PATH = "FaerionAuth.db"
FILES_DIR = "FaerionAuth_files"
WEBHOOK_URL = "https://discord.com/api/webhooks/1450879580842889257/7cC80agw-fi7qIgD9DhUVPz4H9e1iGHP9cwB0Uv1sRcHwiiu8HWMmvFCaV291J_1Ke68"

SUBSCRIPTION_LEVELS = {
    0: "Free",
    1: "Bronze",
    2: "Silver",
    3: "Gold",
    4: "Platinum",
    5: "Diamond"
}

LEVEL_COLORS = {
    0: 0x808080,  # Gray
    1: 0xCD7F32,  # Bronze
    2: 0xC0C0C0,  # Silver
    3: 0xFFD700,  # Gold
    4: 0xE5E4E2,  # Platinum
    5: 0xB9F2FF   # Diamond
}

def send_webhook_log(title, description, color=0x5865F2, fields=None):
    """Send log to Discord webhook"""
    try:
        embed = {
            "title": title,
            "description": description,
            "color": color,
            "timestamp": datetime.utcnow().isoformat(),
            "footer": {"text": "FaerionAuth System"}
        }
        
        if fields:
            embed["fields"] = fields
        
        payload = {"embeds": [embed]}
        response = requests.post(WEBHOOK_URL, json=payload, timeout=5)
        if response.status_code != 204:
            print(f"[WEBHOOK ERROR] Status {response.status_code}")
    except Exception as e:
        print(f"[WEBHOOK ERROR] {e}")

def init_database():
    """Initialize SQLite database"""
    print(f"[DB] Initializing database at: {DB_PATH}")
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS licenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            license_key TEXT UNIQUE NOT NULL,
            hwid TEXT,
            days INTEGER NOT NULL,
            expiry TIMESTAMP,
            subscription_level INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP,
            banned INTEGER DEFAULT 0,
            ban_reason TEXT,
            note TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS variables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT UNIQUE NOT NULL,
            filepath TEXT NOT NULL,
            min_level INTEGER DEFAULT 0,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            license_key TEXT,
            hwid TEXT,
            result TEXT,
            details TEXT,
            user_id TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()
    print(f"[DB] Database initialized successfully at {DB_PATH}")

def log_action(action: str, license_key: str = None, hwid: str = None, result: str = None, details: str = None, user_id: str = None):
    """Log action to database and webhook"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO logs (action, license_key, hwid, result, details, user_id)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (action, license_key, hwid, result, details, user_id))
        conn.commit()
        conn.close()
        print(f"[LOG] {action} | {license_key} | {result}")
        
        # Send to webhook (non-blocking)
        color = 0x00ff00 if result == "SUCCESS" else 0xff0000
        fields = []
        
        if license_key:
            fields.append({"name": "License", "value": f"`{license_key}`", "inline": True})
        if user_id:
            fields.append({"name": "User", "value": f"<@{user_id}>", "inline": True})
        if details:
            fields.append({"name": "Details", "value": details, "inline": False})
        
        send_webhook_log(
            title=f"📋 {action}",
            description=f"**Result:** {result}",
            color=color,
            fields=fields
        )
    except Exception as e:
        print(f"[LOG ERROR] {e}")

def format_time_left(expiry: datetime) -> str:
    """Format time left until expiry"""
    if not expiry:
        return "Not activated"
    
    time_left = expiry - datetime.now()
    if time_left.total_seconds() <= 0:
        return "Expired"
    
    days = time_left.days
    hours = time_left.seconds // 3600
    minutes = (time_left.seconds % 3600) // 60
    return f"{days}d {hours}h {minutes}m"

def is_expired(expiry: datetime) -> bool:
    """Check if subscription is expired"""
    if not expiry:
        return True
    return datetime.now() > expiry

def generate_license_key() -> str:
    """Generate a random license key"""
    return secrets.token_urlsafe(7).replace('-', '').replace('_', '')[:7].upper()

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ==================== ADMIN COMMANDS ====================

@bot.tree.command(name="createkey", description="[ADMIN] Create a new license key")
@app_commands.describe(
    days="License duration in days",
    subscription_level="Subscription level (0=Free, 1=Bronze, 2=Silver, 3=Gold, 4=Platinum, 5=Diamond)",
    custom_key="Optional custom key (auto-generated if not provided)",
    note="Optional note about this license"
)
async def createkey(
    interaction: discord.Interaction,
    days: int,
    subscription_level: int = 0,
    custom_key: Optional[str] = None,
    note: Optional[str] = None
):
    """Create a new license key with subscription level"""
    if interaction.user.id not in ADMINS:
        return await interaction.response.send_message("❌ Admin only!", ephemeral=True)
    
    if subscription_level not in SUBSCRIPTION_LEVELS:
        return await interaction.response.send_message(
            f"❌ Invalid subscription level! Valid levels: {list(SUBSCRIPTION_LEVELS.keys())}", 
            ephemeral=True
        )
    
    COMPANY_NAME = "FAERION"
    raw_key = custom_key if custom_key else generate_license_key()
    license_key = f"{COMPANY_NAME}-{raw_key.upper()}"

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        cursor.execute('''
            INSERT INTO licenses (license_key, days, subscription_level, note)
            VALUES (?, ?, ?, ?)
        ''', (license_key, days, subscription_level, note))
        conn.commit()
        conn.close()

        log_action("CREATE_LICENSE", license_key, None, "SUCCESS", 
                  f"Days: {days}, Level: {SUBSCRIPTION_LEVELS[subscription_level]}", 
                  str(interaction.user.id))

        embed = discord.Embed(
            title="🔑 License Key Created",
            color=LEVEL_COLORS.get(subscription_level, discord.Color.blue())
        )
        embed.add_field(name="License Key", value=f"`{license_key}`", inline=False)
        embed.add_field(name="Duration", value=f"{days} days", inline=True)
        embed.add_field(name="Subscription", value=SUBSCRIPTION_LEVELS[subscription_level], inline=True)
        embed.add_field(name="Status", value="Unused", inline=True)
        if note:
            embed.add_field(name="Note", value=note, inline=False)

        await interaction.response.send_message(embed=embed, ephemeral=True)

    except sqlite3.IntegrityError:
        conn.close()
        await interaction.response.send_message("❌ License key already exists!", ephemeral=True)

@bot.tree.command(name="keyinfo", description="[ADMIN] View license key information")
@app_commands.describe(license_key="The license key to check")
async def keyinfo(interaction: discord.Interaction, license_key: str):
    """View license key information"""
    if interaction.user.id not in ADMINS:
        return await interaction.response.send_message("❌ Admin only!", ephemeral=True)
    
    await interaction.response.defer(ephemeral=True)
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT license_key, hwid, days, expiry, subscription_level, created_at, 
               last_login, banned, ban_reason, note
        FROM licenses WHERE license_key = ?
    ''', (license_key,))
    
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        return await interaction.followup.send("❌ License key not found!", ephemeral=True)
    
    license_key, hwid, days, expiry, sub_level, created_at, last_login, banned, ban_reason, note = result
    
    embed = discord.Embed(
        title=f"🔑 License: {license_key}",
        color=discord.Color.red() if banned else LEVEL_COLORS.get(sub_level, discord.Color.blue())
    )
    
    status = "🔴 Banned" if banned else ("🟢 Active" if hwid else "🔵 Unused")
    embed.add_field(name="Status", value=status, inline=True)
    embed.add_field(name="Subscription", value=SUBSCRIPTION_LEVELS.get(sub_level, 'Unknown'), inline=True)
    embed.add_field(name="Duration", value=f"{days} days", inline=True)
    embed.add_field(name="HWID", value=hwid or "Not activated", inline=False)
    
    if expiry:
        expiry_dt = datetime.fromisoformat(expiry)
        embed.add_field(name="Expires", value=expiry_dt.strftime("%Y-%m-%d %H:%M:%S"), inline=True)
        embed.add_field(name="Time Left", value=format_time_left(expiry_dt), inline=True)
    
    embed.add_field(name="Created", value=created_at, inline=True)
    
    if last_login:
        embed.add_field(name="Last Login", value=last_login, inline=True)
    
    if note:
        embed.add_field(name="Note", value=note, inline=False)
    
    if banned and ban_reason:
        embed.add_field(name="Ban Reason", value=ban_reason, inline=False)
    
    await interaction.followup.send(embed=embed, ephemeral=True)

@bot.tree.command(name="stats", description="[ADMIN] View system statistics")
async def stats(interaction: discord.Interaction):
    """View system statistics"""
    if interaction.user.id not in ADMINS:
        return await interaction.response.send_message("❌ Admin only!", ephemeral=True)
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Total licenses
    cursor.execute("SELECT COUNT(*) FROM licenses")
    total_licenses = cursor.fetchone()[0]
    
    # Active licenses
    cursor.execute("SELECT COUNT(*) FROM licenses WHERE hwid IS NOT NULL AND banned = 0")
    active_licenses = cursor.fetchone()[0]
    
    # Banned licenses
    cursor.execute("SELECT COUNT(*) FROM licenses WHERE banned = 1")
    banned_licenses = cursor.fetchone()[0]
    
    # Subscription breakdown
    sub_stats = {}
    for level in SUBSCRIPTION_LEVELS.keys():
        cursor.execute("SELECT COUNT(*) FROM licenses WHERE subscription_level = ?", (level,))
        count = cursor.fetchone()[0]
        sub_stats[SUBSCRIPTION_LEVELS[level]] = count
    
    conn.close()
    
    embed = discord.Embed(
        title="📊 FaerionAuth Statistics",
        color=discord.Color.blue()
    )
    
    embed.add_field(name="Total Licenses", value=str(total_licenses), inline=True)
    embed.add_field(name="Active Licenses", value=str(active_licenses), inline=True)
    embed.add_field(name="Banned Licenses", value=str(banned_licenses), inline=True)
    
    sub_text = "\n".join([f"{name}: {count}" for name, count in sub_stats.items()])
    embed.add_field(name="Subscription Breakdown", value=sub_text, inline=False)
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.event
async def on_ready():
    """Bot ready event"""
    print(f"[BOT] Logged in as {bot.user}")
    print(f"[BOT] Bot ID: {bot.user.id}")
    print(f"[BOT] Database: {DB_PATH}")
    print(f"[BOT] Syncing commands...")
    
    try:
        synced = await bot.tree.sync()
        print(f"[BOT] Synced {len(synced)} command(s)")
    except Exception as e:
        print(f"[BOT] Failed to sync commands: {e}")
    
    print(f"[BOT] Ready!")
    
    # Send startup notification
    send_webhook_log(
        title="🤖 Discord Bot Started",
        description=f"**{bot.user.name}** is now online!",
        color=0x00ff00,
        fields=[
            {"name": "Bot ID", "value": str(bot.user.id), "inline": True},
            {"name": "Database", "value": DB_PATH, "inline": True}
        ]
    )

if __name__ == "__main__":
    if not os.path.exists(FILES_DIR):
        os.makedirs(FILES_DIR)
    
    init_database()
    
    print("=" * 60)
    print("FaerionAuth Discord Bot")
    print("=" * 60)
    print(f"Database: {DB_PATH}")
    print(f"Files Directory: {FILES_DIR}")
    print("=" * 60)
    
    if not TOKEN:
        print("[ERROR] DISCORD_TOKEN not set!")
        exit(1)
    
    try:
        bot.run(TOKEN)
    except discord.LoginFailure:
        print("[ERROR] Invalid bot token!")
    except Exception as e:
        print(f"[ERROR] Failed to start: {e}")
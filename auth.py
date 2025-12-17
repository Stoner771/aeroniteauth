"""
FaerionAuth-Style REST API Server
With Subscription Levels & Discord Webhook Logging
"""

from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import sqlite3
from datetime import datetime, timedelta
import os
import secrets
from functools import wraps
import requests
import json

app = Flask(__name__)
CORS(app)

DB_PATH = "Aeronite.db"
FILES_DIR = "AeroniteFiles"
API_KEY = os.getenv('API_KEY', 'your-admin-api-key')
PORT = int(os.getenv('PORT', 5000))
HOST = "0.0.0.0"
WEBHOOK_URL = "https://discord.com/api/webhooks/1426847151727579298/M3vsaL92TgjWIniscQECZ44qeULtrHOXzXMHEIAasB004dLBwaD_y6iIAu9TYDNbTGMl"

active_sessions = {}

# Subscription levels (like KeyAuth)
SUBSCRIPTION_LEVELS = {
    0: "Free",
    1: "Bronze",
    2: "Silver", 
    3: "Gold",
    4: "Platinum",
    5: "Diamond"
}

def send_discord_log(title, description, color=0x5865F2, fields=None):
    """Send log to Discord webhook"""
    try:
        embed = {
            "title": title,
            "description": description,
            "color": color,
            "timestamp": datetime.utcnow().isoformat(),
            "footer": {
                "text": "FaerionAuth System"
            }
        }
        
        if fields:
            embed["fields"] = fields
        
        payload = {
            "embeds": [embed]
        }
        
        response = requests.post(WEBHOOK_URL, json=payload)
        if response.status_code != 204:
            print(f"[WEBHOOK ERROR] Status {response.status_code}")
    except Exception as e:
        print(f"[WEBHOOK ERROR] {e}")

def init_database():
    """Initialize SQLite database"""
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
            ip_address TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()
    print(f"[DB] Database initialized at {DB_PATH}")

def is_expired(expiry_str: str) -> bool:
    """Check if subscription is expired"""
    if not expiry_str:
        return True
    try:
        expiry = datetime.fromisoformat(expiry_str)
        return datetime.now() > expiry
    except:
        return True

def format_time_left(expiry_str: str) -> str:
    """Format time left until expiry"""
    if not expiry_str:
        return "No subscription"
    
    try:
        expiry = datetime.fromisoformat(expiry_str)
        time_left = expiry - datetime.now()
        
        if time_left.total_seconds() <= 0:
            return "Expired"
        
        days = time_left.days
        hours = time_left.seconds // 3600
        minutes = (time_left.seconds % 3600) // 60
        return f"{days}d {hours}h {minutes}m"
    except:
        return "Invalid"

def generate_token() -> str:
    """Generate session token"""
    return secrets.token_urlsafe(32)

def get_client_ip():
    """Get client IP address"""
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For').split(',')[0]
    return request.remote_addr

def log_action(action: str, license_key: str = None, hwid: str = None, result: str = None, details: str = None):
    """Log action to database and Discord"""
    try:
        ip_address = get_client_ip()
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO logs (action, license_key, hwid, result, details, ip_address)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (action, license_key, hwid, result, details, ip_address))
        conn.commit()
        conn.close()
        
        print(f"[LOG] {action} | {license_key} | {result}")
        
        # Send to Discord
        color = 0x00ff00 if result == "SUCCESS" else 0xff0000
        fields = []
        
        if license_key:
            fields.append({"name": "License", "value": f"`{license_key}`", "inline": True})
        if hwid:
            fields.append({"name": "HWID", "value": f"`{hwid[:20]}...`", "inline": True})
        if ip_address:
            fields.append({"name": "IP Address", "value": f"`{ip_address}`", "inline": True})
        if details:
            fields.append({"name": "Details", "value": details, "inline": False})
        
        send_discord_log(
            title=f"🔐 {action}",
            description=f"**Result:** {result}",
            color=color,
            fields=fields
        )
        
    except Exception as e:
        print(f"[LOG ERROR] {e}")

def require_api_key(f):
    """Decorator to require API key for admin endpoints"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        api_key = request.headers.get('X-API-Key')
        if api_key != API_KEY:
            return jsonify({
                'success': False,
                'message': 'Invalid or missing API key'
            }), 401
        return f(*args, **kwargs)
    return decorated_function

@app.route('/api/init', methods=['POST'])
def initialize():
    try:
        # ✅ SAFE JSON READ
        data = request.get_json(silent=True)
        if not data:
            return jsonify({
                'success': False,
                'message': 'Missing JSON body'
            }), 400

        license_key = data.get('license')
        hwid = data.get('hwid')

        if not license_key or not hwid:
            return jsonify({
                'success': False,
                'message': 'Missing license key or HWID'
            }), 400

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT hwid, expiry, banned, ban_reason, days, subscription_level
            FROM licenses WHERE license_key = ?
        """, (license_key,))

        result = cursor.fetchone()
        if not result:
            conn.close()
            log_action("INIT", license_key, hwid, "FAILED", "Invalid license key")
            return jsonify({
                'success': False,
                'message': 'Invalid license key'
            }), 401

        stored_hwid, expiry, banned, ban_reason, days, sub_level = result

        if banned:
            conn.close()
            return jsonify({
                'success': False,
                'message': 'License banned',
                'ban_reason': ban_reason or 'No reason provided'
            }), 403

        # ✅ FIRST LOGIN
        if not stored_hwid:
            expiry_dt = datetime.now() + timedelta(days=days)
            cursor.execute("""
                UPDATE licenses
                SET hwid = ?, expiry = ?, last_login = CURRENT_TIMESTAMP
                WHERE license_key = ?
            """, (hwid, expiry_dt.isoformat(), license_key))
            conn.commit()
            expiry = expiry_dt.isoformat()
        else:
            if stored_hwid != hwid:
                conn.close()
                return jsonify({
                    'success': False,
                    'message': 'HWID mismatch'
                }), 403

        # ✅ EXPIRY CHECK (SAFE)
        if is_expired(expiry):
            conn.close()
            return jsonify({
                'success': False,
                'message': 'License expired'
            }), 403

        conn.close()

        # ✅ SESSION TOKEN
        token = generate_token()
        active_sessions[token] = {
            'license_key': license_key,
            'hwid': hwid,
            'subscription_level': sub_level,
            'created_at': datetime.now().isoformat()
        }

        log_action("INIT", license_key, hwid, "SUCCESS",
                   f"Level: {SUBSCRIPTION_LEVELS.get(sub_level)}")

        return jsonify({
            'success': True,
            'message': 'Authentication successful',
            'token': token,
            'license': license_key,
            'hwid': hwid,
            'expiry': expiry,
            'time_left': format_time_left(expiry),
            'subscription_level': sub_level,
            'subscription_name': SUBSCRIPTION_LEVELS.get(sub_level)
        }), 200

    except Exception as e:
        print("[INIT ERROR]", e)
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/verify', methods=['POST'])
def verify_session():
    """Verify session token"""
    try:
        data = request.get_json()
        token = data.get('token')
        
        if not token or token not in active_sessions:
            return jsonify({
                'success': False,
                'message': 'Invalid or expired token'
            }), 401
        
        session = active_sessions[token]
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT expiry, banned, subscription_level FROM licenses WHERE license_key = ?
        ''', (session['license_key'],))
        
        result = cursor.fetchone()
        conn.close()
        
        if not result:
            del active_sessions[token]
            return jsonify({
                'success': False,
                'message': 'License no longer exists'
            }), 401
        
        expiry, banned, sub_level = result
        
        if banned or is_expired(expiry):
            del active_sessions[token]
            return jsonify({
                'success': False,
                'message': 'License expired or banned'
            }), 401
        
        return jsonify({
            'success': True,
            'license': session['license_key'],
            'hwid': session['hwid'],
            'expiry': expiry,
            'time_left': format_time_left(expiry),
            'subscription_level': sub_level,
            'subscription_name': SUBSCRIPTION_LEVELS.get(sub_level, 'Unknown')
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Verify: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/variable/<name>', methods=['GET'])
def get_variable(name):
    """Get variable value"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute("SELECT value FROM variables WHERE name = ?", (name,))
        result = cursor.fetchone()
        
        conn.close()
        
        if not result:
            return jsonify({
                'success': False,
                'message': 'Variable not found'
            }), 404
        
        return jsonify({
            'success': True,
            'name': name,
            'value': result[0]
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Get Variable: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/download/<filename>', methods=['GET'])
def download_file(filename):
    """Download file (requires valid token and sufficient subscription level)"""
    try:
        token = request.args.get('token')
        
        if not token or token not in active_sessions:
            return jsonify({
                'success': False,
                'message': 'Invalid or expired token'
            }), 401
        
        session = active_sessions[token]
        license_key = session['license_key']
        user_level = session.get('subscription_level', 0)
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT expiry, banned FROM licenses WHERE license_key = ?
        ''', (license_key,))
        
        license_result = cursor.fetchone()
        
        if not license_result:
            conn.close()
            return jsonify({
                'success': False,
                'message': 'License not found'
            }), 404
        
        expiry, banned = license_result
        
        if banned or is_expired(expiry):
            conn.close()
            return jsonify({
                'success': False,
                'message': 'License expired or banned'
            }), 403
        
        cursor.execute("SELECT filepath, min_level FROM files WHERE filename = ?", (filename,))
        file_result = cursor.fetchone()
        
        conn.close()
        
        if not file_result:
            return jsonify({
                'success': False,
                'message': 'File not found'
            }), 404
        
        filepath, min_level = file_result
        
        # Check subscription level
        if user_level < min_level:
            log_action("DOWNLOAD", license_key, None, "FAILED", f"Insufficient level for {filename}")
            return jsonify({
                'success': False,
                'message': f'Requires {SUBSCRIPTION_LEVELS.get(min_level, "Unknown")} subscription or higher'
            }), 403
        
        if not os.path.exists(filepath):
            return jsonify({
                'success': False,
                'message': 'File not found on disk'
            }), 404
        
        log_action("DOWNLOAD", license_key, None, "SUCCESS", filename)
        
        return send_file(filepath, as_attachment=True, download_name=os.path.basename(filepath))
        
    except Exception as e:
        print(f"[ERROR] Download: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/files', methods=['GET'])
def list_files():
    """List available files"""
    try:
        token = request.args.get('token')
        user_level = 0
        
        if token and token in active_sessions:
            user_level = active_sessions[token].get('subscription_level', 0)
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute("SELECT filename, uploaded_at, min_level FROM files")
        results = cursor.fetchall()
        
        conn.close()
        
        files = []
        for filename, uploaded_at, min_level in results:
            files.append({
                'filename': filename,
                'uploaded_at': uploaded_at,
                'required_level': min_level,
                'required_subscription': SUBSCRIPTION_LEVELS.get(min_level, 'Unknown'),
                'accessible': user_level >= min_level
            })
        
        return jsonify({
            'success': True,
            'files': files,
            'your_level': user_level,
            'your_subscription': SUBSCRIPTION_LEVELS.get(user_level, 'Unknown')
        }), 200
        
    except Exception as e:
        print(f"[ERROR] List Files: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/subscription-levels', methods=['GET'])
def get_subscription_levels():
    """Get available subscription levels"""
    return jsonify({
        'success': True,
        'levels': SUBSCRIPTION_LEVELS
    }), 200

# ==================== ADMIN ENDPOINTS ====================

@app.route('/api/admin/create-license', methods=['POST'])
@require_api_key
def create_license():
    """Create a new license key"""
    try:
        data = request.get_json()
        
        license_key = data.get('license_key')
        days = data.get('days')
        subscription_level = data.get('subscription_level', 0)
        note = data.get('note', '')
        
        if not license_key or not days:
            return jsonify({
                'success': False,
                'message': 'Missing license_key or days'
            }), 400
        
        if subscription_level not in SUBSCRIPTION_LEVELS:
            return jsonify({
                'success': False,
                'message': f'Invalid subscription level. Valid: {list(SUBSCRIPTION_LEVELS.keys())}'
            }), 400
        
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
                      f"Days: {days}, Level: {SUBSCRIPTION_LEVELS[subscription_level]}")
            
            return jsonify({
                'success': True,
                'message': 'License created successfully',
                'license_key': license_key,
                'days': days,
                'subscription_level': subscription_level,
                'subscription_name': SUBSCRIPTION_LEVELS[subscription_level]
            }), 201
            
        except sqlite3.IntegrityError:
            conn.close()
            return jsonify({
                'success': False,
                'message': 'License key already exists'
            }), 400
            
    except Exception as e:
        print(f"[ERROR] Create License: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/admin/set-subscription', methods=['POST'])
@require_api_key
def set_subscription():
    """Change license subscription level"""
    try:
        data = request.get_json()
        
        license_key = data.get('license_key')
        subscription_level = data.get('subscription_level')
        
        if not license_key or subscription_level is None:
            return jsonify({
                'success': False,
                'message': 'Missing license_key or subscription_level'
            }), 400
        
        if subscription_level not in SUBSCRIPTION_LEVELS:
            return jsonify({
                'success': False,
                'message': f'Invalid subscription level. Valid: {list(SUBSCRIPTION_LEVELS.keys())}'
            }), 400
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE licenses SET subscription_level = ?
            WHERE license_key = ?
        ''', (subscription_level, license_key))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({
                'success': False,
                'message': 'License not found'
            }), 404
        
        conn.commit()
        conn.close()
        
        log_action("SET_SUBSCRIPTION", license_key, None, "SUCCESS", 
                  f"Level: {SUBSCRIPTION_LEVELS[subscription_level]}")
        
        return jsonify({
            'success': True,
            'message': 'Subscription level updated',
            'subscription_level': subscription_level,
            'subscription_name': SUBSCRIPTION_LEVELS[subscription_level]
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Set Subscription: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/admin/upload-file', methods=['POST'])
@require_api_key
def upload_file():
    """Upload a file with minimum subscription level requirement"""
    try:
        if 'file' not in request.files:
            return jsonify({
                'success': False,
                'message': 'No file provided'
            }), 400
        
        file = request.files['file']
        filename = request.form.get('filename', file.filename)
        min_level = int(request.form.get('min_level', 0))
        
        if min_level not in SUBSCRIPTION_LEVELS:
            return jsonify({
                'success': False,
                'message': f'Invalid min_level. Valid: {list(SUBSCRIPTION_LEVELS.keys())}'
            }), 400
        
        if not os.path.exists(FILES_DIR):
            os.makedirs(FILES_DIR)
        
        filepath = os.path.join(FILES_DIR, file.filename)
        file.save(filepath)
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT OR REPLACE INTO files (filename, filepath, min_level, uploaded_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ''', (filename, filepath, min_level))
        
        conn.commit()
        conn.close()
        
        log_action("UPLOAD_FILE", None, None, "SUCCESS", 
                  f"{filename} - Min Level: {SUBSCRIPTION_LEVELS[min_level]}")
        
        return jsonify({
            'success': True,
            'message': 'File uploaded successfully',
            'filename': filename,
            'min_level': min_level,
            'required_subscription': SUBSCRIPTION_LEVELS[min_level]
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Upload File: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/admin/ban-license', methods=['POST'])
@require_api_key
def ban_license():
    """Ban a license"""
    try:
        data = request.get_json()
        
        license_key = data.get('license_key')
        reason = data.get('reason', 'No reason provided')
        
        if not license_key:
            return jsonify({
                'success': False,
                'message': 'Missing license_key'
            }), 400
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE licenses SET banned = 1, ban_reason = ?
            WHERE license_key = ?
        ''', (reason, license_key))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({
                'success': False,
                'message': 'License not found'
            }), 404
        
        conn.commit()
        conn.close()
        
        log_action("BAN_LICENSE", license_key, None, "SUCCESS", reason)
        
        return jsonify({
            'success': True,
            'message': 'License banned successfully'
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Ban License: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/admin/license-info/<license_key>', methods=['GET'])
@require_api_key
def license_info(license_key):
    """Get license information"""
    try:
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
            return jsonify({
                'success': False,
                'message': 'License not found'
            }), 404
        
        license_key, hwid, days, expiry, sub_level, created_at, last_login, banned, ban_reason, note = result
        
        info = {
            'success': True,
            'license_key': license_key,
            'hwid': hwid,
            'days': days,
            'expiry': expiry,
            'subscription_level': sub_level,
            'subscription_name': SUBSCRIPTION_LEVELS.get(sub_level, 'Unknown'),
            'created_at': created_at,
            'last_login': last_login,
            'banned': bool(banned),
            'ban_reason': ban_reason,
            'note': note,
            'is_expired': is_expired(expiry) if expiry else True,
            'time_left': format_time_left(expiry) if expiry else 'Not activated'
        }
        
        return jsonify(info), 200
        
    except Exception as e:
        print(f"[ERROR] License Info: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

@app.route('/api/admin/logs', methods=['GET'])
@require_api_key
def get_logs():
    """Get system logs"""
    try:
        limit = request.args.get('limit', 50, type=int)
        action_filter = request.args.get('action', None)
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        if action_filter:
            cursor.execute('''
                SELECT action, license_key, hwid, result, details, ip_address, timestamp
                FROM logs WHERE action = ? ORDER BY timestamp DESC LIMIT ?
            ''', (action_filter, limit))
        else:
            cursor.execute('''
                SELECT action, license_key, hwid, result, details, ip_address, timestamp
                FROM logs ORDER BY timestamp DESC LIMIT ?
            ''', (limit,))
        
        results = cursor.fetchall()
        conn.close()
        
        logs = []
        for action, license_key, hwid, result, details, ip_address, timestamp in results:
            logs.append({
                'action': action,
                'license_key': license_key,
                'hwid': hwid,
                'result': result,
                'details': details,
                'ip_address': ip_address,
                'timestamp': timestamp
            })
        
        return jsonify({
            'success': True,
            'logs': logs,
            'count': len(logs)
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Get Logs: {e}")
        return jsonify({
            'success': False,
            'message': 'Internal server error'
        }), 500

# Other admin endpoints (unban, reset hwid, extend, set variable, etc.)
@app.route('/api/admin/unban-license', methods=['POST'])
@require_api_key
def unban_license():
    try:
        data = request.get_json()
        license_key = data.get('license_key')
        
        if not license_key:
            return jsonify({'success': False, 'message': 'Missing license_key'}), 400
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('UPDATE licenses SET banned = 0, ban_reason = NULL WHERE license_key = ?', (license_key,))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'success': False, 'message': 'License not found'}), 404
        
        conn.commit()
        conn.close()
        log_action("UNBAN_LICENSE", license_key, None, "SUCCESS", None)
        
        return jsonify({'success': True, 'message': 'License unbanned successfully'}), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/api/admin/reset-hwid', methods=['POST'])
@require_api_key
def reset_hwid():
    try:
        data = request.get_json()
        license_key = data.get('license_key')
        
        if not license_key:
            return jsonify({'success': False, 'message': 'Missing license_key'}), 400
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('UPDATE licenses SET hwid = NULL WHERE license_key = ?', (license_key,))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'success': False, 'message': 'License not found'}), 404
        
        conn.commit()
        conn.close()
        log_action("RESET_HWID", license_key, None, "SUCCESS", None)
        
        return jsonify({'success': True, 'message': 'HWID reset successfully'}), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/api/admin/extend-license', methods=['POST'])
@require_api_key
def extend_license():
    try:
        data = request.get_json()
        license_key = data.get('license_key')
        days = data.get('days')
        
        if not license_key or not days:
            return jsonify({'success': False, 'message': 'Missing license_key or days'}), 400
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('SELECT expiry FROM licenses WHERE license_key = ?', (license_key,))
        result = cursor.fetchone()
        
        if not result:
            conn.close()
            return jsonify({'success': False, 'message': 'License not found'}), 404
        
        current_expiry = result[0]
        if current_expiry:
            expiry_dt = datetime.fromisoformat(current_expiry)
            new_expiry = expiry_dt + timedelta(days=days) if not is_expired(current_expiry) else datetime.now() + timedelta(days=days)
        else:
            new_expiry = datetime.now() + timedelta(days=days)
        
        cursor.execute('UPDATE licenses SET expiry = ? WHERE license_key = ?', (new_expiry, license_key))
        conn.commit()
        conn.close()
        
        log_action("EXTEND_LICENSE", license_key, None, "SUCCESS", f"Extended by {days} days")
        return jsonify({'success': True, 'message': 'License extended successfully', 'new_expiry': new_expiry.isoformat()}), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/api/admin/set-variable', methods=['POST'])
@require_api_key
def set_variable():
    try:
        data = request.get_json()
        name = data.get('name')
        value = data.get('value')
        
        if not name or value is None:
            return jsonify({'success': False, 'message': 'Missing name or value'}), 400
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('INSERT OR REPLACE INTO variables (name, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)', (name, value))
        conn.commit()
        conn.close()
        
        log_action("SET_VAR", None, None, "SUCCESS", f"{name} = {value}")
        return jsonify({'success': True, 'message': 'Variable set successfully'}), 200
    except Exception as e:
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    return jsonify({'success': True, 'status': 'online', 'timestamp': datetime.now().isoformat()}), 200

@app.route('/', methods=['GET'])
def index():
    return jsonify({
        'name': 'FaerionAuth API (Enhanced)',
        'version': '2.0.0',
        'status': 'online',
        'features': ['License Authentication', 'Subscription Levels', 'Discord Logging'],
        'subscription_levels': SUBSCRIPTION_LEVELS,
        'endpoints': {
            'POST /api/init': 'Initialize/Login with license key',
            'POST /api/verify': 'Verify session token',
            'GET /api/variable/<name>': 'Get variable',
            'GET /api/download/<filename>': 'Download file (subscription level required)',
            'GET /api/files': 'List all files with access info',
            'GET /api/subscription-levels': 'Get subscription level info',
            'GET /api/health': 'Health check',
            'POST /api/admin/create-license': '[ADMIN] Create license',
            'POST /api/admin/set-subscription': '[ADMIN] Set subscription level',
            'POST /api/admin/ban-license': '[ADMIN] Ban license',
            'POST /api/admin/unban-license': '[ADMIN] Unban license',
            'POST /api/admin/reset-hwid': '[ADMIN] Reset HWID',
            'POST /api/admin/extend-license': '[ADMIN] Extend license',
            'POST /api/admin/set-variable': '[ADMIN] Set variable',
            'POST /api/admin/upload-file': '[ADMIN] Upload file with min level',
            'GET /api/admin/license-info/<key>': '[ADMIN] Get license info',
            'GET /api/admin/logs': '[ADMIN] Get system logs'
        }
    }), 200

@app.errorhandler(404)
def not_found(error):
    return jsonify({'success': False, 'message': 'Endpoint not found'}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({'success': False, 'message': 'Internal server error'}), 500

if __name__ == '__main__':
    if not os.path.exists(FILES_DIR):
        os.makedirs(FILES_DIR)
    
    init_database()
    
    # Send startup notification
    send_discord_log(
        title="🚀 FaerionAuth Server Started",
        description="Authentication server is now online",
        color=0x00ff00,
        fields=[
            {"name": "Host", "value": f"{HOST}:{PORT}", "inline": True},
            {"name": "Database", "value": DB_PATH, "inline": True},
            {"name": "Subscription Levels", "value": str(len(SUBSCRIPTION_LEVELS)), "inline": True}
        ]
    )
    
    print("=" * 60)
    print("FaerionAuth REST API Server (Enhanced)")
    print("=" * 60)
    print(f"Database: {DB_PATH}")
    print(f"Files Directory: {FILES_DIR}")
    print(f"Host: {HOST}:{PORT}")
    print(f"Discord Webhook: Enabled")
    print("=" * 60)
    print("\nSubscription Levels:")
    for level, name in SUBSCRIPTION_LEVELS.items():
        print(f"  Level {level}: {name}")
    print("=" * 60)
    print(f"\nAPI Key: {API_KEY}")
    print("=" * 60)
    
    app.run(host=HOST, port=PORT, debug=True)

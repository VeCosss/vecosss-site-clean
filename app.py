# ============================================================================
#   VECOSSS — BACKEND
#   Один Flask-файл. Содержит 3 независимых подсистемы:
#     1) FELIX       — плагины/релизы (Blueprint)
#     2) OTP AUTH    — вход по коду с почты (для Android + PyQt6)
#     3) CHAT/MESSENGER — API для мессенджера (SQLite)
#     4) PROJECTS    — CRUD проектов + генерация HTML-страниц
#     5) STATIC      — отдача frontend/
#   Мессенджер общается ТОЛЬКО через HTTP. Общих файлов с клиентом нет.
# ============================================================================

import os
import json
import secrets
import hashlib
import hmac
import smtplib
import random
import string
import re
import requests
from dotenv import load_dotenv

load_dotenv()

from chatdb import sqlite3
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import Flask, jsonify, send_from_directory, request, abort, render_template
from flask_cors import CORS
from markupsafe import escape
from config import Config
from models import db, Project, slugify
from storage import save_upload, serve_upload

from felix import felix_bp, init_felix, register_felix_static
from felix_models import FelixPlugin, FelixRelease, FelixInstall, FelixSettings, FelixVoice  # noqa


# ============================================================================
#   SECTION 0 — ПУТИ
# ============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, 'frontend')
UPLOAD_DIR = os.environ.get('UPLOAD_DIR', os.path.join(FRONTEND_DIR, 'uploads'))
PROJECTS_PAGES_DIR = os.environ.get('PROJECTS_PAGES_DIR', os.path.join(FRONTEND_DIR, 'projects'))
CHAT_DB = os.path.join(BASE_DIR, 'chat.db')

for d in (UPLOAD_DIR, PROJECTS_PAGES_DIR):
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass


# ============================================================================
#   SECTION 1 — CHAT/MESSENGER: БАЗА ДАННЫХ
# ============================================================================
def init_chat_db():
    database_url = os.environ.get('DATABASE_URL', '')
    if database_url.startswith(('postgres://', 'postgresql://')):
        conn = sqlite3.connect()
        c = conn.cursor()
        statements = [
            "CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, username TEXT UNIQUE, display_name TEXT, status TEXT DEFAULT 'online', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",
            "CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_email TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, expires_at TIMESTAMP NOT NULL)",
            "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_email)",
            "CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, type TEXT, title TEXT)",
            "CREATE TABLE IF NOT EXISTS chat_members (chat_id TEXT, user_email TEXT, UNIQUE(chat_id, user_email))",
            "CREATE TABLE IF NOT EXISTS messages (id BIGSERIAL PRIMARY KEY, chat_id TEXT, sender_email TEXT, text TEXT, edited_at TIMESTAMP, deleted INTEGER DEFAULT 0, delivered_at TIMESTAMP, reply_to_id BIGINT, pinned_until TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, client_msg_id TEXT)",
            "CREATE TABLE IF NOT EXISTS presence (user_email TEXT PRIMARY KEY, last_seen TIMESTAMP)",
            "CREATE TABLE IF NOT EXISTS typing (chat_id TEXT, user_email TEXT, until TIMESTAMP, PRIMARY KEY (chat_id, user_email))",
            "CREATE TABLE IF NOT EXISTS read_state (chat_id TEXT, user_email TEXT, last_read_id BIGINT DEFAULT 0, PRIMARY KEY (chat_id, user_email))",
            "CREATE TABLE IF NOT EXISTS reactions (message_id BIGINT NOT NULL, user_email TEXT NOT NULL, emoji TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (message_id, user_email, emoji))",
            "CREATE TABLE IF NOT EXISTS auth_otps (email TEXT PRIMARY KEY, code_hash TEXT NOT NULL, expires_at TIMESTAMP NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
        ]
        try:
            for statement in statements:
                c.execute(statement)
            conn.commit()
        finally:
            conn.close()
        return

    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, username TEXT UNIQUE, display_name TEXT, status TEXT DEFAULT 'online', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    c.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_email TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, expires_at TIMESTAMP NOT NULL)")
    c.execute('CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_email)')
    c.execute('CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, type TEXT, title TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS chat_members (chat_id TEXT, user_email TEXT, UNIQUE(chat_id, user_email))')
    c.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT, sender_email TEXT, text TEXT, edited_at TIMESTAMP, deleted INTEGER DEFAULT 0, delivered_at TIMESTAMP, reply_to_id INTEGER, pinned_until TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, client_msg_id TEXT)")
    c.execute('CREATE TABLE IF NOT EXISTS presence (user_email TEXT PRIMARY KEY, last_seen TIMESTAMP)')
    c.execute('CREATE TABLE IF NOT EXISTS typing (chat_id TEXT, user_email TEXT, until TIMESTAMP, PRIMARY KEY (chat_id, user_email))')
    c.execute('CREATE TABLE IF NOT EXISTS read_state (chat_id TEXT, user_email TEXT, last_read_id INTEGER DEFAULT 0, PRIMARY KEY (chat_id, user_email))')
    c.execute('CREATE TABLE IF NOT EXISTS reactions (message_id INTEGER NOT NULL, user_email TEXT NOT NULL, emoji TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (message_id, user_email, emoji))')
    c.execute('CREATE TABLE IF NOT EXISTS auth_otps (email TEXT PRIMARY KEY, code_hash TEXT NOT NULL, expires_at TIMESTAMP NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)')
    conn.commit()
    conn.close()

init_chat_db()


# ============================================================================
#   SECTION 1.1 — ХЕЛПЕРЫ: users / sessions
# ============================================================================
SESSION_TTL_DAYS = 30


def _ensure_user(email: str) -> dict:
    """Возвращает {email, username, display_name}. Создаёт при необходимости."""
    if not email:
        return {"email": "", "username": "?", "display_name": "?"}
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT email, username, display_name FROM users WHERE email=?", (email,))
    row = c.fetchone()
    if row:
        conn.close()
        return {
            "email": row[0],
            "username": row[1] or (row[0].split("@")[0] if row[0] else "?"),
            "display_name": row[2] or row[1] or (row[0].split("@")[0] if row[0] else "?"),
        }

    base = (email.split("@")[0] or "user").lower()
    base = re.sub(r"[^a-z0-9_]", "_", base)[:20] or "user"
    uname = base
    i = 1
    while True:
        c.execute("SELECT 1 FROM users WHERE username=?", (uname,))
        if not c.fetchone():
            break
        uname = f"{base}{i}"
        i += 1
    try:
        c.execute("INSERT INTO users (email, username, display_name) VALUES (?, ?, ?)",
                  (email, uname, uname))
        conn.commit()
    except Exception:
        c.execute("SELECT email, username, display_name FROM users WHERE email=?", (email,))
        r2 = c.fetchone()
        conn.close()
        if r2:
            return {
                "email": r2[0],
                "username": r2[1] or (r2[0].split("@")[0] if r2[0] else "?"),
                "display_name": r2[2] or r2[1] or (r2[0].split("@")[0] if r2[0] else "?"),
            }
        return {"email": email, "username": uname, "display_name": uname}
    conn.close()
    return {"email": email, "username": uname, "display_name": uname}


def _display_for(email: str) -> str:
    """display_name, иначе username, иначе email-часть."""
    if not email:
        return "?"
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT username, display_name FROM users WHERE email=?", (email,))
    row = c.fetchone()
    conn.close()
    if not row:
        return email.split("@")[0] or email
    un, dn = row
    return dn or un or (email.split("@")[0] if email else "?")


def _issue_session(email: str) -> str:
    token = secrets.token_hex(32)
    expires = (datetime.utcnow() + timedelta(days=SESSION_TTL_DAYS)).isoformat()
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("INSERT INTO sessions (token, user_email, expires_at) VALUES (?, ?, ?)",
              (token, email, expires))
    conn.commit()
    conn.close()
    return token


def _current_user() -> str | None:
    """Достаёт email из X-Session-Token. None если токен битый/протух."""
    token = request.headers.get('X-Session-Token', '').strip()
    if not token:
        return None
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT user_email, expires_at FROM sessions WHERE token=?", (token,))
    row = c.fetchone()
    conn.close()
    if not row:
        return None
    email, exp = row
    try:
        exp_dt = exp if isinstance(exp, datetime) else datetime.fromisoformat(str(exp))
        if exp_dt < datetime.utcnow():
            return None
    except Exception:
        return None
    # дополнительно проверим, что юзер ещё существует
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT 1 FROM users WHERE email=?", (email,))
    exists = c.fetchone()
    conn.close()
    if not exists:
        return None
    return email


def require_user() -> str:
    email = _current_user()
    if not email:
        abort(401, 'Не авторизован. Войди заново.')
    return email


# ============================================================================
#   SECTION 2 — FLASK APP + ADMIN TOKEN
# ============================================================================
app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path='')
app.config.from_object(Config)
CORS(app)
db.init_app(app)

TOKEN_FILE = os.path.join(BASE_DIR, '.admin_token')

def get_admin_token():
    env_token = os.environ.get('ADMIN_TOKEN')
    if env_token:
        return env_token
    if app.config.get('APP_ENV') == 'production':
        raise RuntimeError('ADMIN_TOKEN must be configured in production')
    try:
        if os.path.exists(TOKEN_FILE):
            return open(TOKEN_FILE, 'r').read().strip()
        token = secrets.token_hex(24)
        with open(TOKEN_FILE, 'w') as f:
            f.write(token)
        return token
    except OSError:
        return secrets.token_hex(24)

ADMIN_TOKEN = get_admin_token()
app.config['ADMIN_TOKEN'] = ADMIN_TOKEN

def require_admin():
    token = request.headers.get('X-Admin-Token', '')
    if token != ADMIN_TOKEN:
        abort(403, 'Только через PyQt6-админку')


# ============================================================================
#   SECTION 3 — FELIX (Blueprint)
# ============================================================================
FELIX_UPLOAD_DIR = os.path.join(UPLOAD_DIR, 'felix')
try:
    os.makedirs(FELIX_UPLOAD_DIR, exist_ok=True)
except OSError:
    pass

init_felix(app, FELIX_UPLOAD_DIR, ADMIN_TOKEN, require_admin)
app.register_blueprint(felix_bp)
register_felix_static(app, FELIX_UPLOAD_DIR)


# ============================================================================
#   SECTION 4 — OTP AUTH
# ============================================================================
def _otp_hash(email, code):
    secret = app.config['SECRET_KEY'].encode('utf-8')
    payload = f"{email.lower()}:{code}".encode('utf-8')
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def save_otp(email, code):
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    expires = (datetime.utcnow() + timedelta(minutes=10)).isoformat()
    c.execute("""INSERT INTO auth_otps (email, code_hash, expires_at, attempts, created_at)
                 VALUES (?, ?, ?, 0, CURRENT_TIMESTAMP)
                 ON CONFLICT(email) DO UPDATE SET code_hash=excluded.code_hash,
                 expires_at=excluded.expires_at, attempts=0, created_at=CURRENT_TIMESTAMP""",
              (email.lower(), _otp_hash(email, code), expires))
    conn.commit()
    conn.close()


def get_otp(email):
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT code_hash, expires_at, attempts FROM auth_otps WHERE email=?", (email.lower(),))
    row = c.fetchone()
    conn.close()
    return row


def delete_otp(email):
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("DELETE FROM auth_otps WHERE email=?", (email.lower(),))
    conn.commit()
    conn.close()

GMAIL_USER = os.environ.get('GMAIL_USER')
GMAIL_APP_PASSWORD = os.environ.get('GMAIL_APP_PASSWORD')


@app.route('/api/auth/send-code', methods=['POST'])
def send_auth_code():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    if not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({"error": "A valid email is required"}), 400
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        return jsonify({"error": "Email authentication is temporarily unavailable"}), 503

    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT created_at FROM auth_otps WHERE email=?", (email,))
    existing = c.fetchone()
    conn.close()
    if existing:
        try:
            created = existing[0] if isinstance(existing[0], datetime) else datetime.fromisoformat(str(existing[0]))
            if datetime.utcnow() - created < timedelta(seconds=60):
                return jsonify({"error": "Please wait before requesting another code"}), 429
        except (TypeError, ValueError):
            pass

    code = ''.join(random.choices(string.digits, k=6))
    msg = MIMEMultipart('alternative')
    msg['Subject'] = "Код входа Vecosss"
    msg['From'] = GMAIL_USER
    msg['To'] = email
    text = f"Ваш код для входа в Vecosss: {code}. Код действителен 10 минут."
    html = f"""<html><body style="font-family:sans-serif;background:#0f1115;color:#e9ebef;padding:20px;">
    <div style="max-width:400px;margin:0 auto;background:#181b21;border-radius:12px;padding:30px;text-align:center;">
    <h2 style="color:#b8c6e6;">Vecosss</h2><p>Ваш код подтверждения:</p>
    <div style="font-size:32px;font-weight:bold;letter-spacing:8px;color:#fff;background:#0f1115;padding:15px;border-radius:8px;margin:20px 0;">{code}</div>
    <p style="color:#6b717c;font-size:12px;">Код действителен 10 минут.</p></div></body></html>"""
    msg.attach(MIMEText(text, 'plain'))
    msg.attach(MIMEText(html, 'html'))
    try:
        with smtplib.SMTP('smtp.gmail.com', 587, timeout=15) as server:
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.send_message(msg)
        save_otp(email, code)
        return jsonify({"status": "sent"}), 200
    except Exception:
        app.logger.exception("OTP email delivery failed")
        return jsonify({"error": "Failed to send email"}), 502


@app.route('/api/auth/verify-code', methods=['POST'])
def verify_auth_code():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    user_code = (data.get('code') or '').strip()
    if not email or not re.fullmatch(r"\d{6}", user_code):
        return jsonify({"error": "Invalid code"}), 400

    saved = get_otp(email)
    if not saved:
        return jsonify({"error": "Invalid or expired code"}), 400
    saved_hash, expires_at, attempts = saved
    try:
        expires = expires_at if isinstance(expires_at, datetime) else datetime.fromisoformat(str(expires_at))
    except (TypeError, ValueError):
        delete_otp(email)
        return jsonify({"error": "Invalid or expired code"}), 400
    if expires < datetime.utcnow() or int(attempts or 0) >= 5:
        delete_otp(email)
        return jsonify({"error": "Invalid or expired code"}), 400
    if not hmac.compare_digest(str(saved_hash), _otp_hash(email, user_code)):
        conn = sqlite3.connect(CHAT_DB)
        c = conn.cursor()
        c.execute("UPDATE auth_otps SET attempts=attempts+1 WHERE email=?", (email,))
        conn.commit(); conn.close()
        return jsonify({"error": "Invalid code"}), 400
    delete_otp(email)

    # --- создаём/достаём пользователя ---
    user = _ensure_user(email)

    # --- выдаём сессионный токен (то, что дальше шлёт клиент) ---
    session_token = _issue_session(email)

    # --- Supabase (для Android). Не блокирует мессенджер. ---
    supabase_url = os.environ.get('SUPABASE_URL')
    supabase_key = os.environ.get('SUPABASE_SERVICE_KEY')

    if not supabase_url or not supabase_key:
        print(f"✅ УСПЕХ (без Supabase): {email} → @{user['username']}")
        return jsonify({
            "status": "verified",
            "session_token": session_token,
            "username": user["username"],
            "display_name": user["display_name"],
            "access_token": "",
            "refresh_token": ""
        }), 200

    headers = {
        "apikey": supabase_key,
        "Authorization": f"Bearer {supabase_key}",
        "Content-Type": "application/json"
    }

    try:
        user_id = None
        list_url = f"{supabase_url}/auth/v1/admin/users"
        res = requests.get(list_url, headers=headers, timeout=12)
        if res.status_code == 200:
            users = res.json().get("users", [])
            user_id = next((u["id"] for u in users if u.get("email") == email), None)

        if not user_id:
            signup_url = f"{supabase_url}/auth/v1/admin/users"
            signup_data = {
                "email": email,
                "email_confirm": True,
                "password": secrets.token_urlsafe(32),
                "user_metadata": {"username": email.split('@')[0]}
            }
            res = requests.post(signup_url, json=signup_data, headers=headers, timeout=12)
            if res.status_code == 200:
                user_id = res.json().get("id")

        token_url = f"{supabase_url}/auth/v1/admin/generate_link"
        token_data = {"type": "magiclink", "email": email}
        res = requests.post(token_url, json=token_data, headers=headers, timeout=12)

        access_token = ""
        refresh_token = ""
        if res.status_code == 200:
            data2 = res.json()
            access_token = data2.get("access_token", "")
            refresh_token = data2.get("refresh_token", "")

        print(f"✅ УСПЕХ: Вход для {email} → @{user['username']}")
        return jsonify({
            "status": "verified",
            "session_token": session_token,
            "username": user["username"],
            "display_name": user["display_name"],
            "access_token": access_token,
            "refresh_token": refresh_token
        }), 200

    except Exception as e:
        print(f"❌ ОШИБКА SUPABASE: {str(e)}")
        return jsonify({
            "status": "verified",
            "session_token": session_token,
            "username": user["username"],
            "display_name": user["display_name"],
            "access_token": "",
            "refresh_token": ""
        }), 200


# ============================================================================
#   SECTION 5 — CHAT/MESSENGER API (все защищены X-Session-Token)
# ============================================================================

# ---------- 5.1 Отправка ----------
@app.route('/api/chat/send', methods=['POST'])
def chat_send():
    sender = require_user()
    data = request.json or {}
    chat_id = data.get('chat_id')
    text = data.get('text')
    reply_to_id = data.get('reply_to_id')
    client_msg_id = (data.get('client_msg_id') or '').strip() or None
    if not chat_id or not text:
        return jsonify({"error": "chat_id and text required"}), 400

    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT 1 FROM chat_members WHERE chat_id=? AND user_email=?", (chat_id, sender))
    if not c.fetchone():
        conn.close()
        return jsonify({"error": "not a member"}), 403

    c.execute('''INSERT INTO messages (chat_id, sender_email, text, delivered_at, reply_to_id, client_msg_id)
                 VALUES (?, ?, ?, CURRENT_TIMESTAMP, ?, ?)''',
              (chat_id, sender, text, reply_to_id, client_msg_id))
    new_id = c.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"status": "ok", "id": str(new_id), "client_msg_id": client_msg_id}), 200


# ---------- 5.2 Чтение сообщений / Реакции на сообщения ----------
@app.route('/api/chat/messages/<chat_id>', methods=['GET'])
def chat_messages(chat_id):
    reader = require_user()

    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT 1 FROM chat_members WHERE chat_id=? AND user_email=?", (chat_id, reader))
    if not c.fetchone():
        conn.close()
        return jsonify({"error": "not a member"}), 403

    c.execute('''SELECT id, sender_email, text, created_at, edited_at, deleted,
                        delivered_at, reply_to_id, pinned_until, client_msg_id
                 FROM messages WHERE chat_id=? ORDER BY created_at ASC''', (chat_id,))
    rows = c.fetchall()

    # отметка прочитано
    if rows:
        max_id = rows[-1][0]
        c.execute('''INSERT INTO read_state (chat_id, user_email, last_read_id)
                     VALUES (?, ?, ?)
                     ON CONFLICT(chat_id, user_email) DO UPDATE SET last_read_id=excluded.last_read_id''',
                  (chat_id, reader, max_id))
        conn.commit()

    # last_read_id собеседника
    other_last_read = 0
    c.execute("SELECT user_email FROM chat_members WHERE chat_id=? AND user_email<>?",
              (chat_id, reader))
    orow = c.fetchone()
    if orow:
        c.execute("SELECT last_read_id FROM read_state WHERE chat_id=? AND user_email=?",
                  (chat_id, orow[0]))
        rr = c.fetchone()
        other_last_read = rr[0] if rr else 0

    # имена
    senders = sorted({r[1] for r in rows if r[1]})
    names = {}
    if senders:
        q = ",".join("?" * len(senders))
        c.execute(f"SELECT email, username, display_name FROM users WHERE email IN ({q})", senders)
        for em, un, dn in c.fetchall():
            names[em] = dn or un or (em.split("@")[0] if em else "?")

    # реакции
    ids = [r[0] for r in rows]
    reactions_map = {}
    if ids:
        q = ",".join("?" * len(ids))
        c.execute(f'''SELECT message_id, emoji, COUNT(*) FROM reactions
                      WHERE message_id IN ({q}) GROUP BY message_id, emoji''', ids)
        for mid_, emoji_, cnt_ in c.fetchall():
            reactions_map.setdefault(mid_, []).append({"emoji": emoji_, "count": cnt_})

    # reply_to
    reply_ids = sorted({r[7] for r in rows if r[7]})
    replies_map = {}
    if reply_ids:
        q = ",".join("?" * len(reply_ids))
        c.execute(f"SELECT id, sender_email, text FROM messages WHERE id IN ({q})", reply_ids)
        for rid_, rsend_, rtext_ in c.fetchall():
            replies_map[rid_] = {
                "id": str(rid_),
                "sender_name": names.get(rsend_, rsend_.split("@")[0] if rsend_ else "?"),
                "text": (rtext_ or "")[:80],
            }

    conn.close()

    now = datetime.utcnow()
    out = []
    for r in rows:
        mid_int = int(r[0])
        delivered = r[6] is not None
        if not delivered:
            status = "pending"
        elif other_last_read >= mid_int:
            status = "read"
        else:
            status = "delivered"

        pinned = False
        if r[8]:
            try:
                pinned_dt = r[8] if isinstance(r[8], datetime) else datetime.fromisoformat(str(r[8]))
                pinned = pinned_dt > now
            except Exception:
                pinned = False

        out.append({
            "id": str(r[0]),
            "sender": r[1],
            "sender_name": names.get(r[1], (r[1].split("@")[0] if r[1] else "?")),
            "text": r[2],
            "time": r[3],
            "edited_at": r[4],
            "deleted": bool(r[5]),
            "status": status,
            "reply_to": replies_map.get(r[7]) if r[7] else None,
            "pinned": pinned,
            "reactions": reactions_map.get(mid_int, []),
            "client_msg_id": r[9],
        })
    return jsonify(out), 200


@app.route('/api/chat/messages/<int:mid>/react', methods=['POST'])
def react_message(mid):
    user = require_user()
    data = request.json or {}
    emoji = (data.get('emoji') or '').strip()
    if not emoji:
        return jsonify({"error": "emoji required"}), 400
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT 1 FROM reactions WHERE message_id=? AND user_email=? AND emoji=?",
              (mid, user, emoji))
    if c.fetchone():
        c.execute("DELETE FROM reactions WHERE message_id=? AND user_email=? AND emoji=?",
                  (mid, user, emoji))
        action = "removed"
    else:
        c.execute("INSERT INTO reactions (message_id, user_email, emoji) VALUES (?, ?, ?)",
                  (mid, user, emoji))
        action = "added"
    conn.commit(); conn.close()
    return jsonify({"ok": True, "action": action}), 200

# ---------- 5.3 Редактирование / удаление ----------
@app.route('/api/chat/messages/<int:mid>', methods=['PUT'])
def edit_message(mid):
    sender = require_user()
    data = request.json or {}
    text = data.get('text', '')
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("UPDATE messages SET text=?, edited_at=CURRENT_TIMESTAMP WHERE id=? AND sender_email=?",
              (text, mid, sender))
    conn.commit(); conn.close()
    return jsonify({"ok": True}), 200


@app.route('/api/chat/messages/<int:mid>', methods=['DELETE'])
def delete_message(mid):
    sender = require_user()
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("UPDATE messages SET deleted=1, text='' WHERE id=? AND sender_email=?", (mid, sender))
    conn.commit(); conn.close()
    return jsonify({"ok": True}), 200


# ---------- 5.4 Presence ----------
@app.route('/api/chat/ping', methods=['POST'])
def chat_ping():
    email = require_user()
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute('''INSERT INTO presence (user_email, last_seen) VALUES (?, CURRENT_TIMESTAMP)
                 ON CONFLICT(user_email) DO UPDATE SET last_seen=CURRENT_TIMESTAMP''', (email,))
    conn.commit(); conn.close()
    return jsonify({"ok": True}), 200


@app.route('/api/chat/presence', methods=['POST'])
def chat_presence():
    require_user()
    data = request.json or {}
    emails = data.get('emails', [])
    if not emails:
        return jsonify({})
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    q = ",".join("?" * len(emails))
    c.execute(f'''SELECT p.user_email, p.last_seen, COALESCE(u.status, 'online')
                  FROM presence p LEFT JOIN users u ON u.email = p.user_email
                  WHERE p.user_email IN ({q})''', emails)
    rows = c.fetchall(); conn.close()
    now = datetime.utcnow()
    res = {}
    for e, ls, stt in rows:
        try:
            dt = datetime.fromisoformat(ls) if isinstance(ls, str) else ls
        except Exception:
            dt = now
        sec = (now - dt).total_seconds()
        if sec > 60:
            eff = "offline"
        elif stt == "dnd":
            eff = "dnd"
        elif sec > 300:
            eff = "idle"
        else:
            eff = "online"
        res[e] = {"status": eff, "last_seen": str(ls)}
    return jsonify(res), 200


# ---------- 5.5 Typing ----------
@app.route('/api/chat/typing', methods=['POST'])
def chat_typing():
    email = require_user()
    data = request.json or {}
    chat_id = data.get('chat_id')
    if not chat_id:
        return jsonify({"error": "chat_id required"}), 400
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute('''INSERT INTO typing (chat_id, user_email, until)
                 VALUES (?, ?, datetime('now','+4 seconds'))
                 ON CONFLICT(chat_id, user_email) DO UPDATE SET until=datetime('now','+4 seconds')''',
              (chat_id, email))
    conn.commit(); conn.close()
    return jsonify({"ok": True}), 200


@app.route('/api/chat/typing/<chat_id>', methods=['GET'])
def chat_typing_get(chat_id):
    require_user()
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("SELECT user_email FROM typing WHERE chat_id=? AND until>datetime('now')", (chat_id,))
    rows = c.fetchall(); conn.close()
    return jsonify([r[0] for r in rows]), 200


# ---------- 5.6 Создание чатов ----------
@app.route('/api/chat/create-notes', methods=['POST'])
def create_notes():
    email = require_user()
    _ensure_user(email)
    chat_id = f"notes_{email}"
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO chats (id, type, title) VALUES (?, 'notes', ?)", (chat_id, email))
    c.execute("INSERT OR IGNORE INTO chat_members (chat_id, user_email) VALUES (?, ?)", (chat_id, email))
    conn.commit(); conn.close()
    return jsonify({"chat_id": chat_id}), 200


@app.route('/api/chat/create-direct', methods=['POST'])
def create_direct():
    a = require_user()
    data = request.json or {}
    b = (data.get('b') or '').strip()
    if not b or a == b:
        return jsonify({"error": "b required and must differ from a"}), 400

    _ensure_user(a)
    _ensure_user(b)

    cid = "dm_" + "__".join(sorted([a, b]))
    title = f"{_display_for(a)} ↔ {_display_for(b)}"
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO chats (id, type, title) VALUES (?, 'dm', ?)", (cid, title))
    for e in (a, b):
        c.execute("INSERT OR IGNORE INTO chat_members (chat_id, user_email) VALUES (?, ?)", (cid, e))
    conn.commit(); conn.close()
    return jsonify({"chat_id": cid}), 200


# ---------- 5.7 Список чатов ----------
@app.route('/api/chat/my-chats', methods=['POST'])
def my_chats():
    email = require_user()
    _ensure_user(email)

    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()

    def display_of(em: str) -> str:
        c.execute("SELECT username, display_name FROM users WHERE email=?", (em,))
        r = c.fetchone()
        if not r:
            return em.split("@")[0] if em else "?"
        un, dn = r
        return dn or un or (em.split("@")[0] if em else "?")

    def status_of(em: str) -> str:
        c.execute('''SELECT p.last_seen, COALESCE(u.status, 'online')
                     FROM presence p LEFT JOIN users u ON u.email = p.user_email
                     WHERE p.user_email = ?''', (em,))
        row = c.fetchone()
        if not row:
            return "offline"
        last_seen, user_status = row
        try:
            dt = datetime.fromisoformat(last_seen) if isinstance(last_seen, str) else last_seen
        except Exception:
            return "offline"
        sec = (datetime.utcnow() - dt).total_seconds()
        if sec > 60:
            return "offline"
        if user_status == "dnd":
            return "dnd"
        if sec > 300:
            return "idle"
        return "online"

    c.execute('''SELECT c.id, c.type FROM chats c
                 JOIN chat_members m ON c.id = m.chat_id
                 WHERE m.user_email = ?
                 GROUP BY c.id''', (email,))
    rows = c.fetchall()

    result = []
    for cid, ctype in rows:
        other_status = "offline"

        if ctype == "dm":
            parts = cid[3:].split("__")
            if len(parts) == 2:
                other = parts[0] if parts[1] == email else parts[1]
                title = display_of(other)
                other_status = status_of(other)
            else:
                title = cid
        elif ctype == "notes":
            title = "📝 Мои заметки"
        else:
            c.execute("SELECT title FROM chats WHERE id=?", (cid,))
            r = c.fetchone()
            title = r[0] if r else cid

        c.execute("SELECT last_read_id FROM read_state WHERE chat_id=? AND user_email=?",
                  (cid, email))
        r = c.fetchone()
        last_read = r[0] if r else 0
        c.execute("SELECT COUNT(*) FROM messages WHERE chat_id=? AND id>? AND deleted=0 AND sender_email<>?",
                  (cid, last_read, email))
        unread = c.fetchone()[0]

        result.append({
            "id": cid,
            "title": title,
            "unread": unread,
            "type": ctype,
            "other_status": other_status,
        })

    conn.close()
    return jsonify(result), 200


# ---------- 5.8 Поиск пользователей ----------
@app.route('/api/users/search', methods=['GET'])
def search_users():
    require_user()
    q = request.args.get('q', '').strip().lower()
    if not q:
        return jsonify([])
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute('''SELECT email, username, display_name FROM users
                 WHERE LOWER(username) LIKE ? OR LOWER(email) LIKE ? OR LOWER(display_name) LIKE ?
                 ORDER BY username LIMIT 20''',
              (f"%{q}%", f"%{q}%", f"%{q}%"))
    rows = c.fetchall(); conn.close()
    return jsonify([
        {"email": e, "username": u, "display_name": d or u}
        for e, u, d in rows
    ]), 200


# ---------- 5.9 Логины по email'ам (если клиенту надо) ----------
@app.route('/api/users/logins', methods=['POST'])
def users_logins():
    require_user()
    data = request.json or {}
    emails = data.get('emails', [])
    if not emails:
        return jsonify({})
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    q = ",".join("?" * len(emails))
    c.execute(f"SELECT email, username FROM users WHERE email IN ({q})", emails)
    rows = c.fetchall(); conn.close()
    return jsonify({e: u for e, u in rows}), 200


# ---------- 5.10 Обновление профиля (display_name) ----------
@app.route('/api/users/profile', methods=['PUT'])
def update_profile():
    email = require_user()
    data = request.json or {}
    display_name = (data.get('display_name') or '').strip()
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("UPDATE users SET display_name=? WHERE email=?", (display_name or None, email))
    conn.commit()
    c.execute("SELECT username, display_name FROM users WHERE email=?", (email,))
    row = c.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "user not found"}), 404
    return jsonify({
        "email": email,
        "username": row[0],
        "display_name": row[1] or row[0],
    }), 200


# ---------- 5.11 Закрепление сообщения ----------
@app.route('/api/chat/messages/<int:mid>/pin', methods=['POST'])
def pin_message(mid):
    require_user()
    data = request.json or {}
    hours = int(data.get('hours', 24))
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    if hours == 0:
        c.execute("UPDATE messages SET pinned_until=NULL WHERE id=?", (mid,))
    else:
        c.execute("UPDATE messages SET pinned_until=datetime('now', '+' || ? || ' hours') WHERE id=?",
                  (hours, mid))
    conn.commit(); conn.close()
    return jsonify({"ok": True}), 200

# ---------- 5.12 Удаление чата ----------
@app.route('/api/chat/delete-chat', methods=['POST'])
def delete_chat():
    user = require_user()
    data = request.json or {}
    chat_id = data.get('chat_id')
    if not chat_id:
        return jsonify({"error": "chat_id required"}), 400
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("DELETE FROM chat_members WHERE chat_id=? AND user_email=?", (chat_id, user))
    conn.commit(); conn.close()
    return jsonify({"ok": True}), 200

# ---------- 5.13 Статус пользователя ----------
@app.route('/api/users/status', methods=['PUT'])
def update_status():
    user = require_user()
    data = request.json or {}
    status = (data.get('status') or 'online').strip()
    if status not in ('online', 'idle', 'dnd'):
        status = 'online'
    conn = sqlite3.connect(CHAT_DB)
    c = conn.cursor()
    c.execute("UPDATE users SET status=? WHERE email=?", (status, user))
    conn.commit(); conn.close()
    return jsonify({"ok": True, "status": status}), 200

# ============================================================================
#   SECTION 6 — PROJECTS
# ============================================================================
def render_project_page(p, force=False):
    path = os.path.join(PROJECTS_PAGES_DIR, f'{p.slug}.html')
    try:
        if os.path.exists(path) and not force:
            return False
    except OSError:
        pass

    tags_list = p.tags.split(',') if p.tags else []
    tags_html = ''.join(f'<span class="project-tag">{escape(t)}</span>' for t in tags_list)
    actions = []
    if p.github: actions.append(f'<a href="{escape(p.github)}" target="_blank" class="btn">GitHub</a>')
    if p.demo: actions.append(f'<a href="{escape(p.demo)}" target="_blank" class="btn">Demo</a>')
    if p.download_url: actions.append(f'<a href="{escape(p.download_url)}" class="btn btn-download">Скачать</a>')

    image_html = f'<div class="project-image-wrap"><img class="project-image" src="{escape(p.image)}" alt="{escape(p.title)}"></div>' if p.image else ''
    readme_html = f'<div class="project-section"><div class="section-title">README</div><pre>{escape(p.readme)}</pre></div>' if p.readme else ''
    req_html = f'<div class="project-section"><div class="section-title">requirements.txt</div><pre>{escape(p.requirements)}</pre></div>' if p.requirements else ''
    if not p.image and not p.readme and not p.requirements:
        req_html = '<div class="project-section"><p class="empty">Дополнительное описание появится позже.</p></div>'

    status_class = 'done' if p.status == 'Завершён' else 'dev' if p.status == 'В разработке' else 'arch'

    html = f'''<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{escape(p.title)} — Vecosss</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/page.css">
</head>
<body>
<div class="bg"></div>
<nav class="topbar"><a href="/" class="back-btn">← На рабочий стол</a><div class="topbar-brand">Vecosss</div></nav>
<main class="container">
<div class="project-hero">
<div class="project-hero-top"><span class="project-lang" style="background:{escape(p.langColor)}">{escape(p.lang)}</span><span class="project-status {status_class}">{escape(p.status)}</span></div>
<h1 class="project-title">{escape(p.title)}</h1>
<p class="project-desc">{escape(p.description or '')}</p>
<div class="project-tags">{tags_html}</div>
<div class="project-actions">{''.join(actions)}</div>
</div>
{image_html}
{readme_html}
{req_html}
</main>
</body>
</html>'''
    try:
        with open(path, 'w', encoding='utf-8') as f: f.write(html)
        return True
    except OSError: return False


@app.route('/api/projects', methods=['GET'])
def get_projects(): return jsonify([p.to_dict() for p in Project.query.order_by(Project.id.asc()).all()])

@app.route('/api/projects/<int:pid>', methods=['GET'])
def get_project(pid):
    p = Project.query.get_or_404(pid)
    return jsonify(p.to_dict())

@app.route('/api/projects', methods=['POST'])
def create_project():
    require_admin()
    data = request.json or {}
    if not data.get('title'): return jsonify({'error': 'title обязателен'}), 400
    slug = data.get('slug') or slugify(data['title'])
    base = slug; i = 1
    while Project.query.filter_by(slug=slug).first(): slug = f'{base}-{i}'; i += 1

    p = Project(slug=slug, title=data['title'], description=data.get('description', ''), lang=data.get('lang', 'Python'), langColor=data.get('langColor', '#3b82f6'), tags=','.join(data.get('tags', [])), github=data.get('github', ''), demo=data.get('demo', ''), status=data.get('status', 'Завершён'), icon=data.get('icon', 'folder'), image=data.get('image'), readme=data.get('readme'), requirements=data.get('requirements'), files_json=json.dumps(data.get('files') or [], ensure_ascii=False), download_url=data.get('download_url'))
    db.session.add(p); db.session.commit(); render_project_page(p, force=True)
    return jsonify(p.to_dict()), 201

@app.route('/api/projects/<int:pid>', methods=['PUT'])
def update_project(pid):
    require_admin()
    p = Project.query.get_or_404(pid)
    data = request.json or {}
    force = data.get('regenerate_page', False)
    for key in ['title', 'description', 'lang', 'langColor', 'github', 'demo', 'status', 'icon', 'image', 'readme', 'requirements', 'download_url']:
        if key in data: setattr(p, key, data[key])
    if 'tags' in data: p.tags = ','.join(data['tags'])
    if 'files' in data: p.files_json = json.dumps(data['files'] or [], ensure_ascii=False)

    old_slug = p.slug
    if 'slug' in data and data['slug']:
        new_slug = slugify(data['slug'])
        if new_slug != p.slug and not Project.query.filter_by(slug=new_slug).first(): p.slug = new_slug
    db.session.commit()
    if old_slug != p.slug:
        old_path = os.path.join(PROJECTS_PAGES_DIR, f'{old_slug}.html')
        try:
            if os.path.exists(old_path): os.remove(old_path)
        except OSError: pass
    render_project_page(p, force=force or old_slug != p.slug)
    return jsonify(p.to_dict())

@app.route('/api/projects/<int:pid>', methods=['DELETE'])
def delete_project(pid):
    require_admin()
    p = Project.query.get_or_404(pid)
    page_path = os.path.join(PROJECTS_PAGES_DIR, f'{p.slug}.html')
    try:
        if os.path.exists(page_path): os.remove(page_path)
    except OSError: pass
    db.session.delete(p); db.session.commit()
    return jsonify({'ok': True})

@app.route('/api/projects/<int:pid>/regenerate', methods=['POST'])
def regenerate_page(pid):
    require_admin()
    p = Project.query.get_or_404(pid)
    created = render_project_page(p, force=True)
    return jsonify({'ok': True, 'regenerated': created})


# ============================================================================
#   SECTION 7 — ЗАГРУЗКА ФАЙЛОВ
# ============================================================================
@app.route('/api/upload', methods=['POST'])
def upload_file():
    require_admin()
    if 'file' not in request.files: return jsonify({'error': 'нет файла'}), 400
    f = request.files['file']
    if not f.filename: return jsonify({'error': 'пустое имя'}), 400
    from werkzeug.utils import secure_filename
    name = secure_filename(f.filename)
    base, ext = os.path.splitext(name)
    filename = f"{base}_{secrets.token_hex(4)}{ext}"
    try:
        save_upload(f, filename, UPLOAD_DIR)
    except Exception:
        app.logger.exception("Upload storage failed")
        return jsonify({'error': 'upload storage unavailable'}), 503
    return jsonify({'url': f'/uploads/{filename}', 'filename': filename})

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return serve_upload(filename, UPLOAD_DIR)


# ============================================================================
#   SECTION 8 — СТАТИКА
# ============================================================================
@app.route('/')
def index(): return send_from_directory(FRONTEND_DIR, 'index.html')

@app.route('/genesis')
@app.route('/genesis/')
def genesis_page():
    return send_from_directory(
        os.path.join(FRONTEND_DIR, 'genesis'),
        'index.html'
    )

@app.route('/felix')
def felix_page(): return send_from_directory(FRONTEND_DIR, 'felix.html')

@app.route('/felix/versions')
def felix_versions():
    return send_from_directory(FRONTEND_DIR, 'versions.html')

@app.route('/android')
def android_page(): return send_from_directory(FRONTEND_DIR, 'android.html')

@app.route('/project/<slug>')
def project_page(slug):
    path = os.path.join(PROJECTS_PAGES_DIR, f'{slug}.html')
    if os.path.exists(path): return send_from_directory(PROJECTS_PAGES_DIR, f'{slug}.html')
    p = Project.query.filter_by(slug=slug).first_or_404()
    render_project_page(p, force=True)
    return send_from_directory(PROJECTS_PAGES_DIR, f'{slug}.html')

@app.route('/<path:filename>')
def static_files(filename): return send_from_directory(FRONTEND_DIR, filename)


# ============================================================================
#   SECTION 9 — ОБРАБОТКА ОШИБОК
# ============================================================================
@app.errorhandler(404)
def not_found(e):
    if request.path.startswith('/api/'): return jsonify({'error': 'not found'}), 404
    try: return render_template('errors/404.html'), 404
    except Exception: return 'Not Found', 404

@app.errorhandler(403)
def forbidden(e):
    if request.path.startswith('/api/'): return jsonify({'error': 'forbidden'}), 403
    try: return render_template('errors/403.html'), 403
    except Exception: return 'Forbidden', 403

@app.errorhandler(500)
def server_error(e):
    if request.path.startswith('/api/'): return jsonify({'error': 'server error'}), 500
    try: return render_template('errors/500.html'), 500
    except Exception: return 'Server Error', 500

@app.errorhandler(Exception)
def handle_exc(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException): return e
    import traceback; traceback.print_exc()
    if request.path.startswith('/api/'): return jsonify({'error': 'server error'}), 500
    try: return render_template('errors/500.html'), 500
    except Exception: return 'Server Error', 500


# ============================================================================
#   SECTION 10 — ИНИЦИАЛИЗАЦИЯ ПРИ СТАРТЕ
# ============================================================================
def init_db():
    with app.app_context():
        db.create_all()
        for project in Project.query.all():
            render_project_page(project, force=False)


# Gunicorn imports app.py rather than executing it as __main__.
# Initialize schemas on worker startup so the first request does not hit missing tables.
init_db()

if __name__ == '__main__':
    port = int(os.environ.get('SERVER_PORT', 5000))
    print('🚀 Vecosss OS')
    app.run(host='0.0.0.0', port=port, debug=False)

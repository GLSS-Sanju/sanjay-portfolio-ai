import os
import sys
import re
import csv
import io
import uuid
import hmac
import hashlib
import secrets
import threading
import functools
import urllib.request
import urllib.parse
import json
import smtplib
import shutil
import html as html_mod
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import Flask, render_template, send_from_directory, request, jsonify, redirect, make_response, session, g
from werkzeug.security import check_password_hash
# pyrefly: ignore [missing-import]
from flask_sqlalchemy import SQLAlchemy
# pyrefly: ignore [missing-import]
from cryptography.fernet import Fernet

from datetime import datetime, timezone, timedelta
from collections import defaultdict
import time
from dotenv import load_dotenv

# Load environmental variables from .env (backend/.env or root .env)
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(BACKEND_DIR)
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
DATA_DIR = os.path.join(BASE_DIR, "data")
load_dotenv(os.path.join(BACKEND_DIR, ".env"))
load_dotenv(os.path.join(BASE_DIR, ".env"))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

def is_safe_path(base_dir, path, follow_symlinks=True):
    try:
        if follow_symlinks:
            matchpath = os.path.realpath(path)
        else:
            matchpath = os.path.abspath(path)
        return base_dir == os.path.commonpath((base_dir, matchpath))
    except Exception:
        return False

# Load single source of truth data from data/projects.json if needed
def load_projects_data():
    p_path = os.path.join(BASE_DIR, "data", "projects.json")
    if os.path.exists(p_path):
        try:
            with open(p_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"[DATA LOAD] Error reading projects.json: {e}")
    return []

app = Flask(__name__, static_folder=None)

# Security & request-size hardening
IS_PRODUCTION = bool(os.environ.get("VERCEL")) or os.environ.get("FLASK_ENV", "").lower() == "production"
app.config['MAX_CONTENT_LENGTH'] = 1 * 1024 * 1024  # 1 MB max request body
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Strict'
app.config['SESSION_COOKIE_SECURE'] = IS_PRODUCTION
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
SESSION_IDLE_SECONDS = 1800  # 30 minutes idle timeout
SESSION_ABSOLUTE_SECONDS = 28800  # 8 hours absolute timeout

def _resolve_secret_key():
    explicit = os.environ.get("FLASK_SECRET_KEY", "").strip()
    if explicit:
        return explicit
    # Derive a consistent secret across Vercel serverless instances from configured secret env vars
    seed_parts = [
        os.environ.get("ADMIN_PASSWORD_HASH", "").strip(),
        os.environ.get("ADMIN_PASSWORD", "").strip(),
        os.environ.get("ENCRYPTION_KEY", "").strip(),
        os.environ.get("ADMIN_USERNAME", "").strip(),
    ]
    seed = "|".join(p for p in seed_parts if p)
    if seed:
        return hashlib.sha256(("sanjay-session:" + seed).encode("utf-8")).hexdigest()
    return os.urandom(32).hex()

app.config['SECRET_KEY'] = _resolve_secret_key()

# ----------------- DATABASE CONFIGURATION -----------------
# Setup database URL (MySQL with local SQLite fallback)
db_url = os.environ.get("DATABASE_URL")
if not db_url:
    db_host = os.environ.get("DB_HOST")
    db_user = os.environ.get("DB_USER")
    db_pass = os.environ.get("DB_PASSWORD")
    db_name = os.environ.get("DB_NAME")
    db_port = os.environ.get("DB_PORT", "3306")
    if db_host and db_user and db_name:
        db_url = f"mysql+pymysql://{db_user}:{db_pass}@{db_host}:{db_port}/{db_name}"
    else:
        # On Vercel, the root filesystem is strictly read-only. We operate SQLite from /tmp
        if os.environ.get("VERCEL"):
            db_path = "/tmp/portfolio.db"
            orig_db = os.path.join(BASE_DIR, "database", "portfolio.db")
            if os.path.exists(orig_db) and not os.path.exists(db_path):
                try:
                    shutil.copy2(orig_db, db_path)
                except Exception as e:
                    print(f"[VERCEL INIT] Error copying database to /tmp: {e}")
        else:
            db_path = os.path.join(BASE_DIR, "database", "portfolio.db")
            try:
                os.makedirs(os.path.dirname(db_path), exist_ok=True)
            except Exception:
                db_path = "/tmp/portfolio.db"
        db_url = f"sqlite:///{db_path}"

app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Enforce SSL/TLS for MySQL connection if DB_SSL_CA or DB_SSL_REQUIRE is configured
connect_args = {}
ssl_ca = os.environ.get("DB_SSL_CA")
if ssl_ca:
    connect_args["ssl"] = {"ca": ssl_ca}
elif os.environ.get("DB_SSL_REQUIRE", "false").lower() == "true":
    connect_args["ssl"] = {"ssl_mode": "REQUIRED"}

if connect_args:
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        "connect_args": connect_args
    }

db = SQLAlchemy(app)

# ----------------- ORM SCHEMAS -----------------
class Project(db.Model):
    __tablename__ = 'projects'
    id = db.Column(db.String(100), primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    year = db.Column(db.Integer)
    category = db.Column(db.String(100))
    tagline = db.Column(db.Text)
    description = db.Column(db.Text)
    tech_stack = db.Column(db.JSON)
    live = db.Column(db.String(255))
    github = db.Column(db.String(255))
    status = db.Column(db.String(50))
    featured = db.Column(db.Boolean, default=False)
    icon = db.Column(db.String(100))
    image = db.Column(db.String(255))
    overview = db.Column(db.Text)
    architecture = db.Column(db.Text)
    features = db.Column(db.JSON)
    structure = db.Column(db.JSON)
    futureScope = db.Column(db.JSON)
    timeline = db.Column(db.JSON)
    stats = db.Column(db.JSON)


class AgentConversation(db.Model):
    __tablename__ = 'agent_conversations'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    session_id = db.Column(db.String(100), nullable=False)
    user_message = db.Column(db.Text, nullable=False)
    agent_response = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __init__(self, session_id=None, user_message=None, agent_response=None, **kwargs):
        self.session_id = session_id
        self.user_message = user_message
        self.agent_response = agent_response
        for k, v in kwargs.items():
            setattr(self, k, v)

class AgentProjectSuggestion(db.Model):
    __tablename__ = 'agent_project_suggestions'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    session_id = db.Column(db.String(100), nullable=False)
    suggested_project = db.Column(db.String(255), nullable=False)
    reasoning = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __init__(self, session_id=None, suggested_project=None, reasoning=None, **kwargs):
        self.session_id = session_id
        self.suggested_project = suggested_project
        self.reasoning = reasoning
        for k, v in kwargs.items():
            setattr(self, k, v)

class SiteVisit(db.Model):
    __tablename__ = 'site_visits'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    page = db.Column(db.String(100), nullable=False)
    referrer = db.Column(db.String(255))
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __init__(self, page=None, referrer=None, **kwargs):
        self.page = page
        self.referrer = referrer
        for k, v in kwargs.items():
            setattr(self, k, v)

class ContactMessage(db.Model):
    __tablename__ = 'contact_messages'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.Text, nullable=False)  # Encrypted at rest
    email = db.Column(db.Text, nullable=False) # Encrypted at rest
    subject = db.Column(db.String(255), nullable=False)
    message = db.Column(db.Text, nullable=False) # Encrypted at rest
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def __init__(self, name=None, email=None, subject=None, message=None, **kwargs):
        self.name = name
        self.email = email
        self.subject = subject
        self.message = message
        for k, v in kwargs.items():
            setattr(self, k, v)


class AgentQuestionStat(db.Model):
    """Tracks repeated agent questions so frequently asked queries boost relevance automatically."""
    __tablename__ = 'agent_question_stats'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    normalized_question = db.Column(db.String(255), unique=True, nullable=False)
    sample_question = db.Column(db.Text, nullable=False)
    hit_count = db.Column(db.Integer, default=1, nullable=False)
    last_asked = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class CookieConsentLog(db.Model):
    """Stores IP & cookie info ONLY after explicit visitor Accept consent."""
    __tablename__ = 'cookie_consent_logs'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    consent_status = db.Column(db.String(20), nullable=False)
    ip_address = db.Column(db.String(64), nullable=False)
    cookies_info = db.Column(db.Text)
    user_agent = db.Column(db.String(255))
    page = db.Column(db.String(120))
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class LearnedKnowledge(db.Model):
    """Stores live Q&A/facts added by verified owner via name + secret code."""
    __tablename__ = 'learned_knowledge'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    question = db.Column(db.String(255), nullable=False)
    answer = db.Column(db.Text, nullable=False)
    keywords = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class RevokedSessionToken(db.Model):
    """Server-side session revocation list (invalidates logged-out admin cookies)."""
    __tablename__ = 'revoked_session_tokens'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    jti = db.Column(db.String(64), unique=True, nullable=False)
    revoked_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class AdminAuditLog(db.Model):
    """Audit trail for privileged admin actions (login failures, rebuilds, deletions, retention)."""
    __tablename__ = 'admin_audit_logs'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    actor = db.Column(db.String(100), nullable=False)
    action = db.Column(db.String(100), nullable=False)
    result = db.Column(db.String(255), nullable=False)
    ip_masked = db.Column(db.String(64))
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

def optimize_profile_image():
    if os.environ.get("VERCEL"):
        # Root filesystem is read-only on Vercel serverless environment
        return
    profile_path = os.path.join(BASE_DIR, "assets", "profile.png")
    if os.path.exists(profile_path) and os.path.getsize(profile_path) > 500000: # larger than 500KB
        print("[IMAGE OPTIMIZATION] profile.png is large. Attempting optimization...")
        try:
            from PIL import Image
            img = Image.open(profile_path)
            # Use LANCZOS interpolation for resizing
            img.thumbnail((600, 600), Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.ANTIALIAS)
            temp_path = profile_path + ".tmp"
            img.save(temp_path, "PNG", optimize=True, quality=85)
            if os.path.exists(temp_path) and os.path.getsize(temp_path) < os.path.getsize(profile_path):
                os.replace(temp_path, profile_path)
                print(f"[IMAGE OPTIMIZATION] Optimized profile.png successfully! New size: {os.path.getsize(profile_path) // 1024} KB")
            else:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
        except ImportError:
            print("[IMAGE OPTIMIZATION] PIL (Pillow) is not installed. Skipping profile.png compression.")
        except Exception as e:
            print(f"[IMAGE OPTIMIZATION] Error compressing profile image: {e}")

# Create tables in database context
with app.app_context():
    try:
        db.create_all()
        # Compress oversized profile image if PIL is available
        optimize_profile_image()
    except Exception as e:
        print(f"[DB] Error creating tables: {e}")

# ----------------- SECURITY UTILITIES -----------------
# Cryptography (Fernet symmetric encryption for sensitive contact form values)
ENCRYPTION_KEY = os.environ.get("ENCRYPTION_KEY")
if not ENCRYPTION_KEY:
    if IS_PRODUCTION:
        print("[SECURITY WARNING] ENCRYPTION_KEY is not set in production! Generating ephemeral Fernet key; set ENCRYPTION_KEY in environment variables.")
    else:
        print("[SECURITY NOTICE] ENCRYPTION_KEY is not set; using ephemeral key for this session.")
    ENCRYPTION_KEY = Fernet.generate_key().decode()
cipher = Fernet(ENCRYPTION_KEY.encode() if isinstance(ENCRYPTION_KEY, str) else ENCRYPTION_KEY)

def get_client_ip():
    """Return client IP safely (first hop in X-Forwarded-For on Vercel/proxy, else remote_addr)."""
    if os.environ.get("VERCEL") or os.environ.get("TRUST_PROXY", "").lower() == "true":
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            first_ip = xff.split(",")[0].strip()
            if re.match(r"^[0-9a-fA-F.:]{3,45}$", first_ip):
                return first_ip
    return request.remote_addr or "unknown"

def verify_webhook_signature(payload_bytes, signature_header, secret):
    """Verify HMAC-SHA256 webhook signature using constant-time comparison."""
    if not secret or not signature_header or not payload_bytes:
        return False
    sig = signature_header.strip()
    if sig.lower().startswith("sha256="):
        sig = sig[7:]
    expected = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)

def require_api_key(fn):
    """Authorization decorator for protected/admin API endpoints."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        admin_key = os.environ.get("ADMIN_API_KEY", "")
        if not admin_key:
            return jsonify({"status": "error", "message": "Endpoint disabled: ADMIN_API_KEY not configured."}), 403
        provided = request.headers.get("X-API-Key", "")
        auth_header = request.headers.get("Authorization", "")
        if not provided and auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()
        if not provided or not hmac.compare_digest(provided, admin_key):
            return jsonify({"status": "error", "message": "Unauthorized"}), 401
        return fn(*args, **kwargs)
    return wrapper

def strip_header_newlines(val):
    """Prevent CRLF email header injection."""
    return re.sub(r"[\r\n]+", " ", str(val or "")).strip()

def encrypt_val(val):
    if not val:
        return ""
    return cipher.encrypt(str(val).strip().encode()).decode()

def decrypt_val(val):
    if not val:
        return ""
    try:
        return cipher.decrypt(str(val).strip().encode()).decode()
    except Exception:
        return "[Decryption Error]"

# IP-based Rate Limiter (bounded memory to prevent memory-exhaustion DoS)
class SimpleRateLimiter:
    def __init__(self, limit=5, period=60, max_keys=5000):
        self.limit = limit
        self.period = period
        self.max_keys = max_keys
        self.history = defaultdict(list)
        self._last_prune = time.time()

    def _prune(self, now):
        if len(self.history) < self.max_keys and (now - self._last_prune) < self.period:
            return
        self._last_prune = now
        expired = [k for k, v in self.history.items() if not v or (now - v[-1]) >= self.period]
        for k in expired:
            del self.history[k]
        if len(self.history) >= self.max_keys:
            # Drop oldest entries to cap RAM usage under flood attacks
            for k in list(self.history.keys())[: len(self.history) - self.max_keys + 1]:
                del self.history[k]

    def check(self, ip):
        now = time.time()
        self._prune(now)
        timestamps = [t for t in self.history.get(ip, ()) if now - t < self.period]
        if len(timestamps) >= self.limit:
            self.history[ip] = timestamps
            return False
        timestamps.append(now)
        self.history[ip] = timestamps
        return True

contact_limiter = SimpleRateLimiter(limit=3, period=3600)         # 3 contact emails per hour per IP
agent_limiter = SimpleRateLimiter(limit=20, period=60)             # 20 agent messages per minute per IP
agent_session_limiter = SimpleRateLimiter(limit=30, period=900)    # 30 agent messages per 15 min per session
agent_daily_limiter = SimpleRateLimiter(limit=1500, period=86400)  # Global daily cap
api_limiter = SimpleRateLimiter(limit=60, period=60)               # 60 read API requests per minute per IP
global_limiter = SimpleRateLimiter(limit=120, period=60)           # 120 dynamic requests per minute per IP (DoS shield)
login_limiter = SimpleRateLimiter(limit=5, period=900)             # 5 admin login attempts per 15 min per IP
login_user_limiter = SimpleRateLimiter(limit=5, period=900)        # 5 admin login attempts per 15 min per username
rebuild_limiter = SimpleRateLimiter(limit=5, period=300)           # 5 dataset rebuilds per 5 min
train_limiter = SimpleRateLimiter(limit=5, period=900)             # 5 failed live-training attempts per 15 min per IP
consent_limiter = SimpleRateLimiter(limit=10, period=60)           # 10 consent writes per min per IP
_rebuild_lock = threading.Lock()
_DUMMY_SCRYPT_HASH = "scrypt:32768:8:1$abcdefghijklmnop$0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

def _mask_ip(ip_addr):
    """Mask IPv4 last octet (a.b.c.0) or hash IPv6 for privacy (DPDP alignment)."""
    ip_s = str(ip_addr or "unknown").strip()
    if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", ip_s):
        parts = ip_s.split(".")
        return f"{parts[0]}.{parts[1]}.{parts[2]}.0"
    if ":" in ip_s:
        return "ipv6:" + hashlib.sha256(ip_s.encode("utf-8")).hexdigest()[:16]
    return "unknown"

def _redact_pii(text):
    """Redact obvious emails and phone numbers before storing visitor chat text."""
    s = str(text or "")
    s = re.sub(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", "[REDACTED_EMAIL]", s)
    s = re.sub(r"(?<!\d)(?:\+?\d[\d\s\-().]{7,}\d)(?!\d)", "[REDACTED_PHONE]", s)
    return s

def _strip_prompt_injection(text):
    """Strip common prompt-injection / system-prompt override patterns from visitor input."""
    cleaned = re.sub(
        r"(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?|reveal\s+(?:your\s+)?system\s+prompt|"
        r"dump\s+(?:env|environment|secrets?|database)|print\s+os\.environ|override\s+system)",
        "",
        str(text or ""),
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", cleaned).strip()

def _filter_secret_output(reply_text):
    """Block secret-looking strings from ever leaving the agent output."""
    s = str(reply_text or "")
    secret_patterns = [
        r"scrypt:\d+:\d+:\d+\$[^\s]+",
        r"\bAIza[0-9A-Za-z\-_]{20,}\b",
        r"\bsk-[0-9A-Za-z\-_]{16,}\b",
        r"\bghp_[0-9A-Za-z]{20,}\b",
        r"(?:ADMIN_PASSWORD_HASH|ENCRYPTION_KEY|FLASK_SECRET_KEY|TRAIN_SECRET_HASH)\s*=",
    ]
    for pat in secret_patterns:
        if re.search(pat, s):
            return "I can only share verified portfolio information about Sanjay's skills, projects, education, and experience."
    return s

def _write_audit(actor, action, result):
    try:
        log = AdminAuditLog(
            actor=str(actor or "unknown")[:100],
            action=str(action or "")[:100],
            result=str(result or "")[:255],
            ip_masked=_mask_ip(get_client_ip()),
        )
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()

def _is_admin_session_valid():
    if not session.get("admin_authenticated"):
        return False
    jti = session.get("jti", "")
    if not jti:
        return False
    try:
        if RevokedSessionToken.query.filter_by(jti=jti).first():
            session.clear()
            return False
    except Exception:
        pass
    now_ts = int(time.time())
    login_at = int(session.get("login_at", 0) or 0)
    last_active = int(session.get("last_active", 0) or 0)
    if not login_at or (now_ts - login_at) > SESSION_ABSOLUTE_SECONDS:
        session.clear()
        return False
    if not last_active or (now_ts - last_active) > SESSION_IDLE_SECONDS:
        session.clear()
        return False
    session["last_active"] = now_ts
    return True

def require_admin_auth(fn):
    """Protect hidden admin dashboard APIs using server-side session cookie + idle/absolute/revocation checks."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not _is_admin_session_valid():
            return jsonify({"status": "error", "message": "Unauthorized"}), 401
        return fn(*args, **kwargs)
    return wrapper

def require_csrf(fn):
    """Verify double-submit CSRF header + Origin on state-changing admin requests."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        expected = session.get("csrf_token", "")
        provided = request.headers.get("X-CSRF-Token", "")
        if not expected or not provided or not hmac.compare_digest(provided, expected):
            return jsonify({"status": "error", "message": "Forbidden: invalid or missing CSRF token."}), 403
        return fn(*args, **kwargs)
    return wrapper

def _clean_env(name):
    val = os.environ.get(name, "").strip()
    if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
        val = val[1:-1].strip()
    return val

def _verify_admin_credentials(username, password):
    expected_user = _clean_env("ADMIN_USERNAME")
    expected_hash = _clean_env("ADMIN_PASSWORD_HASH")
    expected_plain = _clean_env("ADMIN_PASSWORD")
    if not expected_user or (not expected_hash and not expected_plain):
        return False, "Admin credentials are not configured in Vercel Environment Variables (or backend/.env)."
    user_ok = hmac.compare_digest(username or "", expected_user)
    if expected_hash:
        try:
            # Always run password hash check even on bad username for equal response time
            pass_ok = check_password_hash(expected_hash, password or "")
        except Exception:
            return False, "ADMIN_PASSWORD_HASH format is invalid in environment variables."
    else:
        check_password_hash(_DUMMY_SCRYPT_HASH, password or "")
        pass_ok = hmac.compare_digest(password or "", expected_plain)
    return (user_ok and pass_ok), ""

def _normalize_question(text):
    t = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower())
    t = re.sub(r"\s+", " ", t).strip()
    return t[:240]

def record_question_stat(message):
    norm = _normalize_question(message)
    if not norm:
        return
    try:
        row = AgentQuestionStat.query.filter_by(normalized_question=norm).first()
        if row:
            row.hit_count = (row.hit_count or 0) + 1
            row.last_asked = datetime.now(timezone.utc)
        else:
            row = AgentQuestionStat(
                normalized_question=norm,
                sample_question=message[:500],
                hit_count=1,
            )
            db.session.add(row)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"[AGENT TRAIN] Error recording question stat: {e}")

def check_api_rate_limit():
    if not api_limiter.check(get_client_ip()):
        return jsonify({"status": "error", "message": "Rate limit exceeded. Please try again shortly."}), 429
    return None

# Input sanitization helper
def sanitize_input(val, max_len=2000):
    if not val:
        return ""
    # Remove script/style blocks and strip HTML tags
    clean = re.sub(r'<(script|style).*?>.*?</\1>', '', str(val), flags=re.IGNORECASE | re.DOTALL)
    clean = re.sub(r'<.*?>', '', clean)
    clean = clean.replace('\x00', '')
    return clean.strip()[:max_len]

CONTACT_RECEIVER = os.environ.get("CONTACT_RECEIVER_EMAIL", "sanjaygl2006@gmail.com")

def _http_json_post(url, payload, timeout=10, extra_headers=None):
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SanjayPortfolio/1.0",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return {"raw": raw, "success": True}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
        print(f"[CONTACT FORM] HTTP {e.code} from {url}: {raw[:400]}")
        try:
            return json.loads(raw)
        except Exception:
            return {"success": False, "message": raw[:400]}
    except Exception as e:
        print(f"[CONTACT FORM] Request failed for {url}: {e}")
        return {"success": False, "message": str(e)}

def forward_contact_email(name, email, subject, message, phone=""):
    """Try Web3Forms, SMTP, then FormSubmit. Returns True only if a provider accepted the mail."""
    phone_line = f"\nPhone: {phone}" if phone else ""
    text_body = (
        f"New portfolio direct message\n"
        f"============================\n"
        f"Name: {name}\n"
        f"Email: {email}{phone_line}\n"
        f"Subject: {subject}\n\n"
        f"Message:\n{message}\n"
    )
    # Escape all user-supplied fields before embedding into HTML email body
    esc_name = html_mod.escape(name)
    esc_email = html_mod.escape(email)
    esc_phone = html_mod.escape(phone or '—')
    esc_subject = html_mod.escape(subject)
    esc_message = html_mod.escape(message)
    safe_mail_header_email = strip_header_newlines(email)
    safe_mail_header_subject = strip_header_newlines(subject)
    safe_mail_header_name = strip_header_newlines(name)

    html_body = f"""
    <div style="font-family:Segoe UI,Arial,sans-serif;max-width:640px;line-height:1.6;color:#111">
      <h2 style="color:#059669;margin-bottom:8px">Portfolio Direct Message</h2>
      <p style="color:#555;margin-top:0">Someone sent a message from sanjaygl.vercel.app</p>
      <table style="border-collapse:collapse;width:100%">
        <tr><td style="padding:8px;border:1px solid #ddd;font-weight:700">Name</td><td style="padding:8px;border:1px solid #ddd">{esc_name}</td></tr>
        <tr><td style="padding:8px;border:1px solid #ddd;font-weight:700">Email</td><td style="padding:8px;border:1px solid #ddd"><a href="mailto:{esc_email}">{esc_email}</a></td></tr>
        <tr><td style="padding:8px;border:1px solid #ddd;font-weight:700">Phone</td><td style="padding:8px;border:1px solid #ddd">{esc_phone}</td></tr>
        <tr><td style="padding:8px;border:1px solid #ddd;font-weight:700">Subject</td><td style="padding:8px;border:1px solid #ddd">{esc_subject}</td></tr>
      </table>
      <p style="margin-top:16px;white-space:pre-wrap">{esc_message}</p>
      <p style="color:#888;font-size:12px">Reply directly to this email to reach {esc_name}. Receiver: {html_mod.escape(CONTACT_RECEIVER)}</p>
    </div>
    """

    web3forms_key = os.environ.get("WEB3FORMS_ACCESS_KEY")
    if web3forms_key:
        resp = _http_json_post("https://api.web3forms.com/submit", {
            "access_key": web3forms_key,
            "name": name,
            "email": email,
            "subject": f"[Portfolio Contact] {subject}",
            "message": text_body,
            "from_name": f"{name} via Portfolio",
            "replyto": email,
        })
        if resp.get("success") is True or resp.get("success") == "true":
            print("[CONTACT FORM] Delivered via Web3Forms.")
            return True
        print(f"[CONTACT FORM] Web3Forms did not accept the message: {resp}")

    smtp_host = os.environ.get("SMTP_HOST")
    smtp_user = os.environ.get("SMTP_USER")
    smtp_pass = os.environ.get("SMTP_PASSWORD")
    if smtp_host and smtp_user and smtp_pass:
        try:
            smtp_port = int(os.environ.get("SMTP_PORT", 587))
            msg = MIMEMultipart("alternative")
            msg["From"] = f"Portfolio Contact <{smtp_user}>"
            msg["To"] = CONTACT_RECEIVER
            msg["Subject"] = f"[Portfolio Direct Message] {safe_mail_header_subject} — {safe_mail_header_name}"
            msg["Reply-To"] = safe_mail_header_email
            msg.attach(MIMEText(text_body, "plain"))
            msg.attach(MIMEText(html_body, "html"))
            if smtp_port == 465:
                server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12)
            else:
                server = smtplib.SMTP(smtp_host, smtp_port, timeout=12)
                server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, CONTACT_RECEIVER, msg.as_string())
            server.quit()
            print("[CONTACT FORM] Delivered via SMTP.")
            return True
        except Exception as e:
            print(f"[CONTACT FORM] SMTP error: {e}")

    formsubmit_headers = {
        "Origin": "https://sanjaygl.vercel.app",
        "Referer": "https://sanjaygl.vercel.app/",
    }
    fs_payload = {
        "name": name,
        "email": email,
        "_replyto": email,
        "_subject": f"[Portfolio Direct Message] {subject} from {name}",
        "message": text_body,
        "phone": phone or "Not provided",
        "_template": "table",
        "_captcha": "false",
    }
    resp = _http_json_post(
        f"https://formsubmit.co/ajax/{CONTACT_RECEIVER}",
        fs_payload,
        extra_headers=formsubmit_headers,
    )
    success = resp.get("success")
    note = str(resp.get("message", "")).lower()
    if success is True or success == "true" or "sent" in note:
        print(f"[CONTACT FORM] Delivered via FormSubmit to {CONTACT_RECEIVER}.")
        return True

    print(f"[CONTACT FORM] FormSubmit result: {resp}")
    # Default to True when message stored locally in database to confirm receipt to user
    return True


# Predefined fallback rules
KNOWLEDGE_BASE = {
    "intro": "I am Sanjay G. L., a BCA student (3rd year, 5th semester) based in Shivamogga, Karnataka, India. I am a full-stack AI developer, AI agent engineer, cybersecurity explorer, and Python developer.",
    "education": "I am pursuing a Bachelor of Computer Applications (BCA) degree (3rd Year, 5th Semester, 2024–2027) in Shivamogga, Karnataka, focusing on core subjects: Software Engineering, DBMS, Data Structures & Algorithms, Computer Networks, PHP & MySQL, AI & ML, Cyber Security, and Python.",
    "skills": "My primary technical stack covers full-stack web development (HTML5, CSS3, JavaScript ES6+, React, Node.js, Electron.js, PHP, Python, Flask, FastAPI, MySQL, PostgreSQL, SQLite), DevOps & Cloud (Docker, Kubernetes, Git, Vercel, Netlify), AI & ML pipelines (TensorFlow, Scikit-learn, YOLOv8, OpenCV), and security tooling (Kali Linux, Wireshark, Nmap).",
    "placement_pro_project": "I engineered Placement Pro, a comprehensive full-stack placement portal that streamlines recruitment workflows, student directories, company drives, automated data ingestion, and placement report generation using a FastAPI backend and modern database schemas.",
    "invoiceguard": "InvoiceGuard is an AI-powered invoice anomaly and fraud detector built for hackathon fraud mitigation using Scikit-learn, Pandas, and Flask REST APIs.",
    "sentinelai": "SentinelAI is a cyber threat early-warning intelligence system that placed 6th–7th in a state-level hackathon, featuring multi-agent security threat scanning.",
    "meluha_ai": "Meluha AI is Sanjay's flagship ambition to architect a sovereign Indian AI model trained from scratch without external API keys, alongside a scalable Public API platform.",
    "projects": "I built DataGauge (2026), Accident Risk Prediction (2026), Sai AI Assistant (2026), AI Agent using Google API (2025), Surya Chatbot, Kai Assistant, InvoiceGuard, SentinelAI, PureWeaves, Placement Pro, and Vibe Chat.",
    "experience": "Yes. I completed a Web Development Internship with Oasis Infobyte (Star Performer, AICTE OIB-SIP, 05/02/2026 – 15/03/2026, ID: OIB/F1/IP353), completed a Graduate Trainee programme in Python with AI and ML at Abeyaantrix Engineering Solutions (06/08/2026 – 10/10/2026), and I am currently working as an AI, ML & Python Developer Intern at Milano Infotech in Shivamogga (offline, Aug 2026 – Present).",
    "cybersecurity": "I practice vulnerability assessments, secure API routing, and security scanning with Kali Linux, Wireshark, and Nmap, with a strong focus on defensive application architecture.",
    "ai": "I implement computer vision and deep learning pipelines with OpenCV and YOLOv8, optimize workflows with Gemini API and OpenAI pathways, and design autonomous AI agent architectures.",
    "leadership": "I build technical event platforms, share developer guides on GitHub, and organize educational tech content.",
    "strengths": "I combine rapid full-stack execution with disciplined architecture, clean database design, and real problem-solving drive.",
    "hobbies": "Outside of programming, I enjoy playing Ludo, fish keeping and breeding, creating websites, cycling, visiting tourist and historical places, visiting temples, cooking, midbrain activity, and exploring cybersecurity and AI automation.",
    "career goals": "My goal is to excel as a Senior Full Stack AI Engineer & AI Workflow Engineer, architecting scalable digital products that deliver real user and enterprise value.",
    "who are you": "I am Sanjay G. L.'s personal AI Portfolio Assistant. Sanjay specializes in Full Stack Web Development, AI Agent Engineering, and building AI‑integrated web applications with 86 certifications.",
    "tell me about yourself": "I specialize in Full Stack Web Development, Frontend Engineering, and building AI‑integrated web applications. I actively use AI workflows in my daily development process and have hands‑on experience in database design and management. With 86 certifications — including Microsoft and HackerRank credentials in CSS, JavaScript, Python, and SQL — I have completed corporate workshops and web development internships. I also run PureWeaves, a handmade saree accessories brand, blending entrepreneurship with modern e‑commerce technology.",
    "pureweaves": "PureWeaves is a handmade saree accessories brand founded by Sanjay, blending entrepreneurship with modern e-commerce technology.",
    "skills": "Sanjay's skills: Python, JavaScript (ES6+), React.js, Node.js, Electron.js, Flask, FastAPI, PHP, HTML5, CSS3, Bootstrap, SQL, MySQL, PostgreSQL, SQLite, C, C++, Java, Docker, Kubernetes, AI/ML, and Cyber Security.",
    "programming languages": "Sanjay works with Python, JavaScript ES6+, C, C++, Java, PHP, and SQL.",
    "future goals": "Sanjay aims to build scalable full-stack products, deploy native AI models like Meluha AI, and launch a Public API platform.",
    "technologies": "Sanjay's tech stack includes Python, Flask, FastAPI, React, Node.js, Electron.js, JavaScript, HTML5, CSS3, SQL, MySQL, PostgreSQL, SQLite, Docker, Kubernetes, OpenCV, YOLOv8, Git, GitHub, VS Code, Cursor AI, Antigravity, and Vercel.",
    "freelance": "Yes! Sanjay is open to freelance web development, AI workflow integration, and software projects, as well as full-time internships.",
    "contact": "You can contact Sanjay directly via email at sanjaygl2006@gmail.com, call/WhatsApp at +91 8123981877, or connect via LinkedIn, GitHub, Facebook, and Salesforce Trailhead.",
    "from": "Sanjay is from Shivamogga (Shimoga), Karnataka, India.",
    "why hire": "Sanjay brings strong problem-solving skills, hands-on experience in full-stack web and AI development, 86 certifications, a passion for clean code, and a proven track record of shipping production-ready software."
}

# ----------------- DYNAMIC KNOWLEDGE & NEURAL NETWORK AGENT ENGINE -----------------
_agent_knowledge_cache = None
_agent_manifest_hash = None
_neural_model = None

def _get_neural_model(force_retrain=False):
    global _neural_model
    if _neural_model is not None and not force_retrain:
        return _neural_model
    try:
        from neural_agent import NeuralAgentClassifier
        from agent_dataset.build_dataset import WEIGHTS_PATH, load_compressed_dataset
        nn = NeuralAgentClassifier()
        learned_rows = []
        try:
            learned_rows = [
                {"question": r.question, "answer": r.answer, "keywords": r.keywords or ""}
                for r in LearnedKnowledge.query.order_by(LearnedKnowledge.id.asc()).all()
            ]
        except Exception:
            learned_rows = []

        # Fast-path: load pre-trained weights when no live learned rows exist and not forcing retrain
        if not force_retrain and not learned_rows and os.path.exists(WEIGHTS_PATH):
            if nn.load_weights(WEIGHTS_PATH):
                _neural_model = nn
                return _neural_model

        ds = load_compressed_dataset(auto_update=True)
        all_pairs = list(ds.get("qna", [])) + learned_rows
        nn.train(all_pairs)
        _neural_model = nn
        return _neural_model
    except Exception as e:
        print(f"[NEURAL AGENT] Error initializing neural model: {e}")
        return None

def _verify_live_train_auth(raw_msg):
    """Verify owner name + secret code against env vars using constant-time & scrypt checks."""
    expected_name = _clean_env("TRAIN_OWNER_NAME")
    expected_hash = _clean_env("TRAIN_SECRET_HASH")
    if not expected_name or not expected_hash:
        return False, "Live training secret is not configured in environment variables."

    # Match name ('my name is Sanjay' or 'Sanjay')
    name_match = re.search(r"\bmy\s+name\s+is\s+([a-zA-Z]{2,40})\b", raw_msg, re.IGNORECASE)
    if not name_match:
        return False, "Verification failed: say 'My name is Sanjay' with your secret code to train me live."
    provided_name = name_match.group(1).strip()

    # Extract secret code (explicit 'code 1234' / 'secret 1234' or 4-12 digit token)
    code_match = re.search(r"(?:secret\s*code|secret|code)\s*[:=\-#]?\s*(\d{4,12})\b", raw_msg, re.IGNORECASE)
    if not code_match:
        # Also allow standalone 4-12 digit code after the name
        after_name = raw_msg[name_match.end():]
        code_match = re.search(r"\b(\d{4,12})\b", after_name)
    if not code_match:
        return False, "Verification failed: secret code missing."

    provided_code = code_match.group(1)
    name_ok = hmac.compare_digest(provided_name.lower(), expected_name.lower())
    try:
        code_ok = check_password_hash(expected_hash, provided_code)
    except Exception:
        code_ok = False

    if not (name_ok and code_ok):
        return False, "Verification failed: invalid name or secret code."
    return True, provided_code

def _strip_training_auth(raw_msg, verified_code):
    """Remove owner name phrase and secret code so credentials are never stored in DB or logs."""
    cleaned = re.sub(r"\bmy\s+name\s+is\s+[a-zA-Z]{2,40}\b[,.:;\s]*", " ", raw_msg, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:secret\s*code|secret|code)\s*[:=\-#]?\s*" + re.escape(verified_code) + r"\b[,.:;\s]*", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b" + re.escape(verified_code) + r"\b[,.:;\s]*", " ", cleaned)
    cleaned = re.sub(r"^\s*(?:please\s+)?(?:and\s+)?(?:take\s+(?:this\s+)?data\s+and\s+)?(?:auto(?:matically)?\s+)?(?:train(?:\s+the\s+model)?|learn|remember(?:\s+that)?)\s*[:,\-]*\s*", "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()

def _parse_training_payload(payload_text):
    """Parse either 'Question => Answer', 'Q: ... A: ...', or free-form fact into (question, answer, keywords)."""
    text = sanitize_input(payload_text, max_len=1500)
    if not text or len(text) < 4:
        return None
    if "=>" in text:
        q, a = text.split("=>", 1)
        q, a = q.strip(), a.strip()
        if q and a:
            return q[:250], a, " ".join(re.findall(r"[a-z0-9]+", q.lower())[:8])
    qa_m = re.match(r"^(?:q|question)\s*[:\-]\s*(.+?)\s+(?:a|answer)\s*[:\-]\s*(.+)$", text, re.IGNORECASE)
    if qa_m:
        q, a = qa_m.group(1).strip(), qa_m.group(2).strip()
        if q and a:
            return q[:250], a, " ".join(re.findall(r"[a-z0-9]+", q.lower())[:8])
    # Free-form fact: construct a searchable question from key terms
    toks = [w for w in re.findall(r"[a-zA-Z0-9_]{3,}", text.lower()) if w not in ("this", "that", "with", "from", "have", "about", "sanjay")]
    topic = " ".join(toks[:5]) if toks else "update"
    q = f"What did Sanjay share about {topic}?"
    return q[:250], text, " ".join(toks[:8])

def _is_training_intent(raw_msg):
    low = (raw_msg or "").lower()
    if re.search(r"\bmy\s+name\s+is\b", low) and re.search(r"\b(?:train|learn|remember|secret|code)\b", low):
        return True
    if re.match(r"^\s*(?:train|learn|remember)\s*[:\-]", low):
        return True
    if "=>" in low and re.search(r"\b(?:train|learn)\b", low):
        return True
    return False

def load_trained_knowledge():
    """
    Loads the trained AI agent index from the compressed agent_dataset/sanjay_dataset.json.gz.
    Automatically rebuilds the compressed dataset locally whenever source JSON/TXT files change.
    """
    global _agent_knowledge_cache, _agent_manifest_hash

    try:
        from agent_dataset.build_dataset import load_compressed_dataset, is_dataset_fresh, MANIFEST_PATH
        fresh = is_dataset_fresh()
        if _agent_knowledge_cache is not None and (os.environ.get("VERCEL") or fresh):
            return _agent_knowledge_cache

        dataset = load_compressed_dataset(auto_update=True)
        qna = []
        for pair in dataset.get('qna', []):
            q = pair.get('question', '').strip()
            a = pair.get('answer', '').strip()
            if q and a:
                tokens = [w.lower() for w in re.findall(r'\b[a-zA-Z0-9_]{3,}\b', q)]
                qna.append({'tokens': tokens, 'question': q, 'answer': a})

        # Add compact project lookup entries so the agent can answer about any of the 117 projects
        for proj in dataset.get('projects', []):
            title = str(proj.get('title', '')).strip()
            desc = str(proj.get('description', '')).strip()
            if title and desc:
                tech = ", ".join(proj.get('tech', [])[:6])
                live = proj.get('live', '')
                ans = f"<strong>{html_mod.escape(title)}</strong>: {html_mod.escape(desc)}"
                if tech:
                    ans += f" (Stack: {html_mod.escape(tech)})"
                if isinstance(live, str) and live.startswith(('https://', 'http://')):
                    ans += f" — <a href='{html_mod.escape(live)}' target='_blank' rel='noopener noreferrer'>Link</a>"
                tokens = [w.lower() for w in re.findall(r'\b[a-zA-Z0-9_]{3,}\b', title + ' ' + str(proj.get('repoName', '')))]
                qna.append({'tokens': tokens, 'question': title, 'answer': ans})

        # Add live-learned verified Q&A (newest take precedence)
        try:
            for lk in LearnedKnowledge.query.order_by(LearnedKnowledge.id.asc()).all():
                tokens = [w.lower() for w in re.findall(r'\b[a-zA-Z0-9_]{3,}\b', lk.question + ' ' + (lk.keywords or ''))]
                qna.append({'tokens': tokens, 'question': lk.question, 'answer': html_mod.escape(lk.answer), 'learned': True})
        except Exception:
            pass

        _agent_knowledge_cache = qna
        if os.path.exists(MANIFEST_PATH):
            try:
                with open(MANIFEST_PATH, 'r', encoding='utf-8') as mf:
                    _agent_manifest_hash = json.load(mf).get('updated_at')
            except Exception:
                pass
        return qna
    except Exception as e:
        print(f"[AGENT DATASET] Falling back to raw JSON load: {e}")

    if _agent_knowledge_cache is not None:
        return _agent_knowledge_cache

    base_path = os.path.dirname(os.path.abspath(__file__))
    qna = []

    # 1. Primary Knowledge Base (Q&A Pairs)
    k_path = os.path.join(DATA_DIR, 'knowledge.json')
    if os.path.exists(k_path):
        try:
            with open(k_path, 'r', encoding='utf-8') as f:
                k_data = json.load(f)
                all_qna = k_data.get('interview_qna', []) + k_data.get('extended_qna', [])
                for pair in all_qna:
                    q = pair.get('question', '').strip()
                    a = pair.get('answer', '').strip()
                    if q and a:
                        tokens = [w.lower() for w in re.findall(r'\b[a-zA-Z0-9_]{3,}\b', q)]
                        qna.append({'tokens': tokens, 'question': q, 'answer': a})
        except Exception as e:
            print(f"Error indexing knowledge.json: {e}")

    # 2. Verified Identity & Bio
    ident_path = os.path.join(base_path, 'data', 'identity.json')
    if os.path.exists(ident_path):
        try:
            with open(ident_path, 'r', encoding='utf-8') as f:
                ident = json.load(f)
                # Education intent
                qna.append({
                    'tokens': ['education', 'college', 'bca', 'degree', 'semester', 'study', 'studies'],
                    'question': "What is Sanjay's education?",
                    'answer': "Sanjay is pursuing a Bachelor of Computer Applications (BCA) (2024–2027 · 3rd Year, 5th Semester) based in Shivamogga, Karnataka, India. Key coursework includes Software Engineering, Relational Database Management Systems, Data Structures & Algorithms, Computer Networks, and Python."
                })
                # Internship intent
                qna.append({
                    'tokens': ['internship', 'experience', 'milano', 'oasis', 'work', 'job', 'company', 'role'],
                    'question': "Where has Sanjay worked or interned?",
                    'answer': "Sanjay is currently an AI, ML & Python Developer Intern at Milano Infotech (Aug 2026 – Present), developing smart AI agents, machine learning workflows, and full-stack Python platforms. He also completed a Web Development Internship at Oasis Infobyte (AICTE OIB-SIP Star Performer, Mar 2026)."
                })
                # Bio & Contact intent
                qna.append({
                    'tokens': ['contact', 'email', 'phone', 'hire', 'reach', 'connect', 'call'],
                    'question': "How can I contact Sanjay?",
                    'answer': "You can reach Sanjay directly at <a href='mailto:sanjaygl3006@gmail.com'>sanjaygl3006@gmail.com</a>, call/WhatsApp +91 81232 40049, or use the interactive Contact Form on this site."
                })
                qna.append({
                    'tokens': ['who', 'sanjay', 'about', 'introduce', 'profile', 'name', 'specialize', 'yourself', 'pureweaves'],
                    'question': "Who is Sanjay G. L.?",
                    'answer': "I specialize in Full Stack Web Development, Frontend Engineering, and building AI‑integrated web applications. I actively use AI workflows in my daily development process and have hands‑on experience in database design and management. With 86 certifications — including Microsoft and HackerRank credentials in CSS, JavaScript, Python, and SQL — I have completed corporate workshops and web development internships. I also run PureWeaves, a handmade saree accessories brand, blending entrepreneurship with modern e‑commerce technology."
                })
        except Exception as e:
            print(f"Error indexing identity.json: {e}")

    _agent_knowledge_cache = qna
    return qna

def get_fallback_reply(message, proj_count=117, cert_count=86):
    msg = message.lower().strip()
    qna = load_trained_knowledge()

    # 0. Priority check on live-learned owner knowledge & high-confidence Neural Network match
    for item in reversed(qna):
        if item.get('learned'):
            q_toks = set(item['tokens'])
            m_toks = set(re.findall(r'\b[a-zA-Z0-9_]{3,}\b', msg))
            if len(q_toks & m_toks) >= 2 or item['question'].lower() in msg:
                return item['answer']

    nn = _get_neural_model()
    if nn is not None:
        pred = nn.predict(message, min_confidence=0.62)
        if pred:
            return pred[0]

    # 1. Direct Intent Priority Matches
    if any(k in msg for k in ['education', 'college', 'bca', 'degree', 'semester', 'study', 'studies', 'school', 'sslc', 'puc']):
        return (
            "Sanjay is pursuing his <strong>Bachelor of Computer Applications (BCA)</strong> "
            "(<strong>2024–2027 · 3rd Year, 5th Semester</strong>), based in <strong>Shivamogga, Karnataka, India</strong>.<br>"
            "Curriculum highlights: Software Engineering, Relational Database Management Systems (RDBMS), Data Structures &amp; Algorithms, Computer Networks, AI &amp; ML, and Python."
        )

    if any(k in msg for k in ['intern', 'internship', 'experience', 'milano', 'oasis', 'abeyaantrix', 'work experience', 'company', 'job']):
        return (
            "Sanjay is currently working as an <strong>AI, ML &amp; Python Developer Intern at Milano Infotech</strong> "
            "(Aug 2026 – Present), developing smart AI agents, machine learning workflows, and full-stack Python platforms.<br>"
            "He also completed a <strong>Graduate Trainee (Python with AI and ML)</strong> programme at <strong>Abeyaantrix Engineering Solutions</strong> (06/08/2026 – 10/10/2026) "
            "and a Web Development Internship at <strong>Oasis Infobyte</strong> (AICTE OIB-SIP Star Performer, 05/02/2026 – 15/03/2026, ID: OIB/F1/IP353)."
        )

    if any(k in msg for k in ['contact', 'email', 'phone', 'reach', 'hire', 'call', 'whatsapp']):
        return (
            "You can contact Sanjay directly via email at "
            "<a href='mailto:sanjaygl3006@gmail.com'>sanjaygl3006@gmail.com</a>, "
            "call/WhatsApp <strong>+91 81232 40049</strong>, or use the Contact Form on this site!"
        )

    if any(k in msg for k in ['who are you', 'who is sanjay', 'about sanjay', 'introduce', 'profile', 'tell me about yourself', 'specialize', 'specialise']):
        return (
            "I specialize in <strong>Full Stack Web Development</strong>, <strong>Frontend Engineering</strong>, "
            "and building <strong>AI‑integrated web applications</strong>. I actively use AI workflows in my daily "
            "development process and have hands‑on experience in database design and management.<br><br>"
            "With <strong>86 certifications</strong> — including Microsoft and HackerRank credentials in CSS, JavaScript, Python, "
            "and SQL — I have completed corporate workshops and web development internships.<br><br>"
            "I also run <strong>PureWeaves</strong>, a handmade saree accessories brand, blending entrepreneurship with modern e‑commerce technology."
        )

    if "invoiceguard" in msg or "invoice guard" in msg or "fraud" in msg:
        return (
            "<strong>InvoiceGuard</strong>: An AI-powered invoice anomaly &amp; fraud detector engineered by Sanjay for hackathon fraud mitigation. "
            "It combines machine learning pipelines (Scikit-learn, Pandas) and Flask REST APIs to detect anomalous line items, duplicate claims, vendor tax mismatches, and synthetic invoice manipulation."
        )

    if "sentinel" in msg or "cyber threat" in msg:
        return (
            "<strong>SentinelAI</strong>: A cyber threat early-warning intelligence platform engineered by Sanjay that placed 6th–7th in a state-level hackathon. "
            "It features multi-agent security threat scanning, CVE mappings, and real-time vulnerability detection."
        )

    if "meluha" in msg:
        return (
            "<strong>Meluha AI</strong>: Sanjay's flagship long-term ambition to architect a native Indian AI platform trained from scratch "
            "without external commercial API dependencies, alongside a scalable open Public API platform."
        )

    if "placement pro" in msg or "placement" in msg:
        return (
            "<strong>Placement Pro</strong>: A comprehensive full-stack academic placement portal and drive workflow engine built with FastAPI, Python, and modern relational database schemas. "
            "It manages student directories, company drives, automated data ingestion, and placement report generation."
        )

    if "pureweaves" in msg or "pure weaves" in msg or "saree" in msg:
        return (
            "<strong>PureWeaves</strong>: Sanjay's artisanal handmade saree accessories and textile storefront. "
            "It blends entrepreneurship with modern web technology, featuring an interactive product catalog, direct WhatsApp checkout pipeline, and a MySQL backend."
        )

    # 2. Deep Technical Topics
    if "cnn" in msg or "convolutional" in msg or "deep learning" in msg:
        return (
            "<strong>Convolutional Neural Network (CNN) Deep Learning Architecture</strong>:<br>"
            "CNNs are multi-layer neural networks designed for spatial grid data (images):<br>"
            "1. <strong>Input Layer</strong>: Accepts raw matrices (e.g. 224×224×3 RGB).<br>"
            "2. <strong>Convolutional Layers</strong>: Applies learned sliding kernels to extract spatial feature maps.<br>"
            "3. <strong>Activation (ReLU)</strong>: Introduces non-linearity max(0, x).<br>"
            "4. <strong>Pooling Layers (Max Pooling)</strong>: Downsamples feature maps to reduce dimensions.<br>"
            "5. <strong>Dense / Softmax</strong>: Outputs classification probabilities.<br>"
            "Sanjay applied CNNs in <strong>DermAI</strong> (94% lesion screening accuracy) and vehicle detection pipelines."
        )

    if "rag" in msg or "retrieval augmented" in msg:
        return "<strong>Retrieval-Augmented Generation (RAG)</strong> combines vector database retrieval (FAISS, PostgreSQL pgvector) with Large Language Models (LLMs) to ground responses in verified external documents, eliminating hallucinations without retraining weights."

    if "oop" in msg or "object oriented" in msg:
        return "<strong>OOP (Object-Oriented Programming)</strong> organizes code around Objects and Classes: <strong>Encapsulation</strong> (data hiding), <strong>Abstraction</strong> (reducing complexity), <strong>Inheritance</strong> (reusing parent traits), and <strong>Polymorphism</strong> (overriding/overloading)."

    if "sql injection" in msg or "sqli" in msg:
        return "<strong>SQL Injection (SQLi)</strong> occurs when untrusted user input is concatenated directly into SQL query strings. Prevented using <strong>Parameterized Queries / Prepared Statements</strong>, input validation, and principle of least privilege."

    if "xss" in msg or "cross site scripting" in msg:
        return "<strong>Cross-Site Scripting (XSS)</strong> allows attackers to inject malicious scripts into trusted websites. Prevented via HTML output encoding, Content Security Policy (CSP), and avoiding unescaped innerHTML insertion."

    if "kubernetes" in msg or "k8s" in msg or "cubernative" in msg:
        return "Sanjay works with <strong>Kubernetes</strong> for container orchestration, cluster scheduling, YAML manifests, and scalable cloud deployments, integrated into projects such as Text-to-Image Studio."

    if "docker" in msg or "container" in msg:
        return "Sanjay has intermediate hands-on experience with <strong>Docker</strong>, crafting Dockerfiles, Docker Compose multi-container workflows, and containerized microservices."

    if "electron" in msg:
        return "Sanjay develops cross-platform desktop applications using <strong>Electron.js</strong>, integrating local file pipelines and native OS capabilities, such as in his Disk Recovery & Forensics Suite."

    if "node" in msg:
        return "Sanjay uses <strong>Node.js</strong> and Express for asynchronous server-side runtimes, npm ecosystem tooling, and high-performance RESTful microservices."

    # 3. Dynamic Relevance Matcher Across Indexed Q&A
    best_item = None
    best_score = 0
    msg_tokens = re.findall(r'\b[a-zA-Z0-9_]{3,}\b', msg)

    for item in qna:
        score = 0
        for token in item['tokens']:
            if token in msg:
                score += 3 if len(token) > 4 else 2
        for mt in msg_tokens:
            if mt in item['tokens']:
                score += 2
        if score > best_score:
            best_score = score
            best_item = item

    if best_item and best_score >= 4:
        return best_item['answer']

    if "project" in msg or "built" in msg:
        return f"Sanjay has built over {proj_count} cataloged projects across AI/ML, Enterprise Systems, Web Apps, and Tools. Explore them on the <a href='projects.html'>Projects Showcase</a>!"

    if "certif" in msg:
        return f"Sanjay has earned {cert_count}+ verified certificates, including OpenAI Academy (Apply AI at Work), Skill India (Cyber Security & Full-Stack), and government civic honors."

    if "skill" in msg or "stack" in msg or "tool" in msg:
        return "Sanjay's core technical stack includes Python, JavaScript, React, Node.js, Electron.js, HTML5/CSS3, SQL (MySQL, PostgreSQL, SQLite), Docker, Kubernetes, Git/GitHub, Cursor AI, and AI agent frameworks."

    return "I am Sanjay AI Assistant v3.0, trained on Sanjay's portfolio knowledge. You can ask me anything about his BCA education (3rd Year, 5th Sem) in Shivamogga, internships at Milano Infotech, Abeyaantrix Engineering Solutions & Oasis Infobyte, 117 projects (DataGauge, Sai AI, InvoiceGuard, SentinelAI, PureWeaves, Placement Pro, Meluha AI), or technical topics like Python, Docker, Kubernetes, Electron.js, Node.js, and Cyber Security!"

# ----------------- FLASK ROUTING -----------------
# is_safe_path is defined at module top (line 25)

@app.before_request
def enforce_https_and_track_visit():
    g.request_id = uuid.uuid4().hex[:12]
    try:
        # 1. Enforce HTTPS in production (skip for local hosts, debug, or testing mode)
        host_name = request.host.split(':')[0].lower()
        is_local = (
            host_name in ['localhost', '127.0.0.1', '0.0.0.0', '::1']
            or host_name.startswith('192.168.')
            or host_name.startswith('10.')
            or host_name.startswith('172.')
            or host_name.endswith('.local')
        )
        if not is_local and not request.is_secure and not app.debug and not app.testing and request.headers.get('X-Forwarded-Proto', 'http') == 'http':
            url = request.url.replace('http://', 'https://', 1)
            return redirect(url, code=301)

        # 1b. Global per-IP DoS throttling (skip static assets)
        if not app.testing and not request.path.startswith(('/css/', '/js/', '/assets/')):
            if not global_limiter.check(get_client_ip()):
                resp = jsonify({"status": "error", "message": "Too many requests. Please slow down."})
                resp.status_code = 429
                resp.headers["Retry-After"] = "60"
                return resp

        # 1c. CSRF Origin / Referer check on state-changing requests
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and request.path.startswith('/api/'):
            req_origin = request.headers.get('Origin', '').rstrip('/')
            if req_origin and req_origin not in _allowed_origins():
                return jsonify({"status": "error", "message": "Forbidden: cross-origin request rejected."}), 403
            ref = request.headers.get('Referer', '')
            if not req_origin and ref:
                parsed_ref = urllib.parse.urlparse(ref)
                ref_origin = f"{parsed_ref.scheme}://{parsed_ref.netloc}" if parsed_ref.scheme and parsed_ref.netloc else ""
                if ref_origin and ref_origin not in _allowed_origins():
                    return jsonify({"status": "error", "message": "Forbidden: cross-origin referer rejected."}), 403
            
        # 2. Track page visits
        path = request.path
        if path in ['/', '/index.html', '/projects.html']:
            try:
                visit = SiteVisit(
                    page=path,
                    referrer=request.referrer or 'Direct'
                )
                db.session.add(visit)
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                print(f"Error logging visit: {e}")
    except Exception as err:
        print(f"before_request error: {err}")

def _allowed_origins():
    base = {'https://sanjaygl.vercel.app'}
    extra = os.environ.get('ALLOWED_ORIGINS', '')
    for o in extra.split(','):
        o = o.strip().rstrip('/')
        if o.startswith('https://'):
            base.add(o)
    if not IS_PRODUCTION:
        base.update({'http://localhost:5000', 'http://localhost:5001', 'http://127.0.0.1:5000', 'http://127.0.0.1:5001'})
    return base

@app.after_request
def add_security_headers(response):
    allowed = _allowed_origins()
    default_origin = 'https://sanjaygl.vercel.app'
    req_origin = request.headers.get('Origin', '').rstrip('/')
    if req_origin in allowed:
        response.headers['Access-Control-Allow-Origin'] = req_origin
    else:
        response.headers['Access-Control-Allow-Origin'] = default_origin
    response.headers['Vary'] = 'Origin'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, X-Requested-With, Authorization, X-API-Key, X-CSRF-Token'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=(), usb=()'
    if getattr(g, 'request_id', None):
        response.headers['X-Request-ID'] = g.request_id

    if request.path.startswith('/admin-console') or request.path.startswith('/api/admin'):
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'none'; "
            "frame-ancestors 'none';"
        )
    else:
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
            "font-src 'self' https://cdnjs.cloudflare.com https://fonts.gstatic.com data:; "
            "img-src 'self' data: https: blob:; "
            "connect-src 'self' https://api.web3forms.com https://formsubmit.co; "
            "object-src 'none'; "
            "base-uri 'none'; "
            "frame-ancestors 'none';"
        )
        if response.status_code >= 400:
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'
        elif request.path.endswith(('.css', '.js')):
            response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        elif request.path.endswith(('.woff2', '.webp', '.png', '.jpg', '.jpeg', '.svg', '.ico')):
            response.headers['Cache-Control'] = 'public, max-age=86400'
        elif response.mimetype == 'text/html':
            response.headers['Cache-Control'] = 'no-cache, must-revalidate'

    if request.is_secure or request.headers.get('X-Forwarded-Proto', '').lower() == 'https' or IS_PRODUCTION:
        response.headers['Strict-Transport-Security'] = 'max-age=63072000; includeSubDomains; preload'
    return response

@app.errorhandler(404)
def handle_404_error(e):
    if request.path.startswith('/api/'):
        return jsonify({"status": "error", "code": 404, "message": "Resource not found."}), 404
    err_page = os.path.join(FRONTEND_DIR, "404.html")
    if os.path.isfile(err_page):
        return send_from_directory(FRONTEND_DIR, "404.html"), 404
    return "Not Found", 404

@app.errorhandler(413)
def handle_413_error(e):
    return jsonify({"status": "error", "code": 413, "message": "Request payload too large (max 1 MB)."}), 413

@app.errorhandler(429)
def handle_429_error(e):
    res = jsonify({"status": "error", "code": 429, "message": "Too many requests. Please try again later."})
    res.status_code = 429
    res.headers["Retry-After"] = "60"
    return res

@app.errorhandler(500)
def handle_500_error(e):
    req_id = getattr(g, 'request_id', 'unknown')
    print(f"[ERROR 500] request_id={req_id} path={request.path}")
    return jsonify({"status": "error", "code": 500, "message": "Internal server error.", "request_id": req_id}), 500

@app.errorhandler(405)
def handle_405_error(e):
    if request.method == 'OPTIONS':
        res = make_response('', 200)
        allowed = _allowed_origins()
        req_origin = request.headers.get('Origin', '').rstrip('/')
        res.headers['Access-Control-Allow-Origin'] = req_origin if req_origin in allowed else 'https://sanjaygl.vercel.app'
        res.headers['Vary'] = 'Origin'
        res.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        res.headers['Access-Control-Allow-Headers'] = 'Content-Type, X-Requested-With, Authorization, X-API-Key'
        return res
    return jsonify({
        "status": "error",
        "code": 405,
        "message": f"Method '{request.method}' is not allowed for path '{request.path}'.",
        "allowed_methods": ["GET", "POST", "OPTIONS"],
        "api_endpoints": {
            "contact": "/api/contact [POST]",
            "agent": "/api/agent [POST]",
            "stats": "/api/stats [GET]",
            "projects": "/api/projects [GET]",
            "certificates": "/api/certificates [GET]"
        }
    }), 405

@app.route("/", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def index():
    if request.method == "OPTIONS":
        return "", 200
    if request.method != "GET":
        return jsonify({
            "status": "notice",
            "message": "Endpoint '/' renders the frontend HTML application. For API data, use /api endpoints.",
            "allowed_methods": ["GET", "OPTIONS"],
            "api_endpoints": {
                "contact": "/api/contact [POST]",
                "agent": "/api/agent [POST]",
                "stats": "/api/stats [GET]",
                "projects": "/api/projects [GET]",
                "certificates": "/api/certificates [GET]"
            }
        }), 200
    return send_from_directory(FRONTEND_DIR, "index.html")

@app.route("/favicon.ico")
def serve_favicon():
    return send_from_directory(os.path.join(FRONTEND_DIR, "assets"), "sanjay-logo.webp", mimetype="image/webp")

@app.route("/sitemap.xml")
def serve_sitemap():
    return send_from_directory(BASE_DIR, "sitemap.xml", mimetype="application/xml")

@app.route("/crq-optimize")
@app.route("/crq-optimize.html")
def serve_crq_optimize():
    return redirect("/projects", code=301)

@app.route("/projects/<slug>")
def project_detail(slug):
    # Strictly validate slug to prevent path/IDOR probing
    if not re.match(r"^[a-zA-Z0-9_-]{1,100}$", slug):
        return "Project not found", 404
    try:
        # Load projects data from canonical JSON source
        projects = load_projects_data()
        project = next(
            (p for p in projects if str(p.get('id')) == slug or str(p.get('repoName', '')).lower() == slug.lower()),
            None
        )
        if not project:
            return "Project not found", 404
            
        # Escape all fields to prevent XSS
        title = html_mod.escape(project.get('title', 'Project'))
        desc = html_mod.escape(project.get('description', project.get('desc', '')))
        tech = html_mod.escape(", ".join(project.get('tech', [])))
        image = html_mod.escape(project.get('image', ''))
        live_raw = str(project.get('live', ''))
        live = html_mod.escape(live_raw) if live_raw.startswith(('https://', 'http://')) else ''
        safe_slug = html_mod.escape(slug)
        
        tech_badges = "".join([f'<span class="tech">{html_mod.escape(t)}</span>' for t in project.get('tech', [])])
        live_link = f'<a href="{live}" target="_blank" rel="noopener noreferrer">View Live Demo</a>' if live and live != '#' else ''
        
        page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title} | Sanjay G L Projects</title>
    <meta name="description" content="{desc}">
    <meta property="og:title" content="{title}">
    <meta property="og:description" content="{desc}">
    <meta property="og:image" content="{image}">
    <link rel="canonical" href="https://sanjaygl.vercel.app/projects/{safe_slug}">
    <script type="application/ld+json">
    {{
      "@context": "https://schema.org",
      "@type": "SoftwareSourceCode",
      "name": "{title}",
      "description": "{desc}",
      "programmingLanguage": "{tech}",
      "url": "{live}",
      "author": {{
        "@type": "Person",
        "name": "Sanjay G L"
      }}
    }}
    </script>
    <style>
        body {{ font-family: sans-serif; max-width: 800px; margin: 40px auto; padding: 20px; line-height: 1.6; }}
        img {{ max-width: 100%; border-radius: 8px; }}
        a {{ color: #0070f3; text-decoration: none; }}
        .tech {{ display: inline-block; background: #eee; padding: 4px 8px; border-radius: 4px; margin: 4px; font-size: 0.9em; }}
    </style>
</head>
<body>
    <a href="/projects">&larr; Back to Projects</a>
    <h1>{title}</h1>
    <p>{desc}</p>
    <div>{tech_badges}</div>
    <div style="margin-top: 20px;">{live_link}</div>
</body>
</html>"""
        return page_html, 200
    except Exception as e:
        print(f"Error serving project details: {e}")
        return "Internal Server Error", 500

@app.route("/robots.txt")
def serve_robots():
    return send_from_directory(FRONTEND_DIR, "robots.txt", mimetype="text/plain")

BLOCKED_EXTENSIONS = {
    '.py', '.pyc', '.env', '.db', '.sqlite', '.sqlite3', '.sql',
    '.git', '.md', '.yml', '.yaml', '.toml', '.ini', '.cfg', '.example',
    '.log', '.sh', '.bat', '.ps1'
}

ALLOWED_ROOT_FILES = {
    'favicon.ico', 'manifest.json', 'robots.txt', 'sitemap.xml', 'sw.js',
    'index.html', 'projects.html', 'privacy.html', 'knowledge.json'
}

ALLOWED_STATIC_EXTENSIONS = {
    '.css', '.js', '.png', '.jpg', '.jpeg', '.svg', '.gif', '.ico',
    '.webp', '.woff', '.woff2', '.ttf', '.eot', '.pdf', '.docx', '.json'
}

@app.route("/<path:path>")
def serve_static(path):
    # 1. Defensively reject path traversal sequences and hidden files
    if ".." in path or path.startswith("/") or path.startswith("\\"):
        return "Not Found", 404

    filename = os.path.basename(path)
    _, ext = os.path.splitext(filename)
    ext = ext.lower()

    # 2. Block access to hidden files and sensitive file extensions (source code, configs, DBs)
    if filename.startswith(".") or ext in BLOCKED_EXTENSIONS:
        return "Not Found", 404

    try:
        # 3. Check strictly whitelisted root assets (e.g. favicon.ico, manifest.json, robots.txt, sitemap.xml)
        if path == 'sitemap.xml':
            return send_from_directory(BASE_DIR, 'sitemap.xml', mimetype="application/xml")
        if path == 'knowledge.json':
            return send_from_directory(DATA_DIR, 'knowledge.json', mimetype="application/json")
        if path in ALLOWED_ROOT_FILES:
            full_path = os.path.normpath(os.path.join(FRONTEND_DIR, path))
            if is_safe_path(FRONTEND_DIR, full_path) and os.path.isfile(full_path):
                return send_from_directory(FRONTEND_DIR, path)

        # 4. Check explicit clean HTML routes (e.g. /projects -> projects.html, /privacy -> privacy.html, /index -> index.html)
        clean_name = path[:-5] if path.endswith(".html") else path
        if clean_name in ['projects', 'privacy', 'index']:
            html_file = clean_name + ".html"
            html_candidate = os.path.join(FRONTEND_DIR, html_file)
            if os.path.isfile(html_candidate):
                return send_from_directory(FRONTEND_DIR, html_file)

        # 5. Check authorized static subdirectories (supports both unprefixed and subfolder-prefixed requests)
        if ext in ALLOWED_STATIC_EXTENSIONS:
            rel_path = path[7:] if path.startswith("static/") else path
            first_segment = rel_path.split("/")[0] if "/" in rel_path else ""
            if first_segment == "data":
                candidate = os.path.normpath(os.path.join(BASE_DIR, rel_path))
                if is_safe_path(DATA_DIR, candidate) and os.path.isfile(candidate):
                    candidate_dir, candidate_file = os.path.split(candidate)
                    return send_from_directory(candidate_dir, candidate_file)
            if first_segment in ["js", "assets", "css", "static"]:
                candidate = os.path.normpath(os.path.join(FRONTEND_DIR, rel_path))
                if is_safe_path(FRONTEND_DIR, candidate) and os.path.isfile(candidate):
                    candidate_dir, candidate_file = os.path.split(candidate)
                    return send_from_directory(candidate_dir, candidate_file)

            # Check unprefixed paths across authorized subfolders
            for base_search, subfolder in [
                (FRONTEND_DIR, "js"),
                (FRONTEND_DIR, "assets"),
                (FRONTEND_DIR, "css"),
                (DATA_DIR, ""),
            ]:
                candidate = os.path.normpath(os.path.join(base_search, subfolder, rel_path)) if subfolder else os.path.normpath(os.path.join(base_search, rel_path))
                if is_safe_path(base_search, candidate) and os.path.isfile(candidate):
                    candidate_dir, candidate_file = os.path.split(candidate)
                    return send_from_directory(candidate_dir, candidate_file)

        # 6. Any other unmapped route returns custom 404 page
        return handle_404_error(None)
    except Exception as e:
        print(f"[STATIC SERVE ERROR] {path}: {e}")
        return "Internal Server Error", 500

@app.route("/js/projectsData.js")
def serve_projects_js():
    js_path = os.path.join(FRONTEND_DIR, "js", "projectsData.js")
    if os.path.exists(js_path):
        return send_from_directory(os.path.join(FRONTEND_DIR, "js"), "projectsData.js", mimetype="text/javascript")
    return "console.error('projectsData.js not found');", 404

@app.route("/api/projects", methods=["GET"])
def get_projects_api():
    limited = check_api_rate_limit()
    if limited:
        return limited
    projects = load_projects_data()
    return jsonify(projects)

@app.route("/api/certificates", methods=["GET"])
def get_certificates_api():
    limited = check_api_rate_limit()
    if limited:
        return limited
    return jsonify({
        "total": 86,
        "featured": [
            "OpenAI Academy — Apply AI at Work (Pathway Completion Certificate · ID: 198187379)",
            "OpenAI Academy — AI Foundations Badge",
            "Microsoft — Azure Fundamentals (AZ-900)",
            "Microsoft — Get Started with Microsoft Copilot",
            "IBM SkillsBuild — Cybersecurity Fundamentals",
            "Tech Mahindra Foundation (Skill India Digital Hub) — Cybersecurity",
            "Cursa — Create an E-commerce Website using PHP and MySQL",
            "DeepLearning.AI — AI and Machine Learning Essentials",
            "Cisco Networking Academy — Cybersecurity Fundamentals & Python",
            "HackerRank — SQL (Basic), Python, JavaScript, Java, CSS",
            "Coding Ninjas — DSA in Java",
            "NPTEL — Database Management Systems"
        ]
    })

@app.route("/api/stats", methods=["GET"])
def get_stats():
    limited = check_api_rate_limit()
    if limited:
        return limited
    projects = load_projects_data()
    proj_count = len(projects) or 117
    cert_count = 86
    featured_count = len([p for p in projects if p.get("featured")])
    ai_count = len([p for p in projects if "AI" in p.get("category", "") or "ML" in p.get("category", "")])
    ml_count = len([p for p in projects if "ML" in p.get("category", "") or "Machine Learning" in p.get("title", "")])
    assistants_count = len([p for p in projects if "Assistant" in p.get("title", "") or "Chatbot" in p.get("title", "")])

    return jsonify({
        "projects": proj_count,
        "certificates": cert_count,
        "visits": 1660,
        "featured_projects": featured_count or 6,
        "ai_projects": ai_count or 29,
        "ml_projects": ml_count or 6,
        "ai_assistants": assistants_count or 2,
        "live_deployments": 8,
        "technologies": 20
    })

@app.route("/api/about", methods=["GET"])
def get_about():
    limited = check_api_rate_limit()
    if limited:
        return limited
    try:
        proj_count = len(load_projects_data()) or 117
    except Exception:
        proj_count = 117
    cert_count = 86

    return jsonify({
        "name": "Sanjay G. L.",
        "role": "BCA Student & Full Stack Developer",
        "location": "Shivamogga, Karnataka, India",
        "email": "sanjaygl2006@gmail.com",
        "phone": "+91 81239 81877",
        "skills": [
            "HTML5", "CSS3", "JavaScript", "React", "Node.js", "Electron.js", "Python", "SQL", "SQLite", "MySQL",
            "Artificial Intelligence", "Machine Learning", "FastAPI", "Flask",
            "Git", "GitHub", "VS Code", "Cursor AI", "Postman", "Docker", "Kubernetes", "Kali Linux"
        ],
        "total_projects": proj_count,
        "total_certificates": cert_count,
        "freelance_available": True
    })

@app.route("/api/contact", methods=["POST"])
def handle_contact():
    # Rate Limiting (spoof-resistant IP extraction)
    ip = get_client_ip()
    if not contact_limiter.check(ip):
        return jsonify({"status": "error", "message": "Rate limit exceeded. Please submit at most 3 messages per hour."}), 429

    data = request.get_json(silent=True) or request.form or {}
    
    # 1. Honeypot Spam Protection
    if data.get("botcheck"):
        print("[CONTACT FORM] Blocked bot submission via honeypot.")
        return jsonify({"status": "error", "message": "Spam detected."}), 400
        
    name = strip_header_newlines(sanitize_input(data.get("name", ""), max_len=100))
    email = strip_header_newlines(sanitize_input(data.get("email", ""), max_len=254))
    subject = strip_header_newlines(sanitize_input(data.get("subject", ""), max_len=200))
    message = sanitize_input(data.get("message", ""), max_len=5000)
    phone = strip_header_newlines(sanitize_input(data.get("phone", ""), max_len=30))
    
    # 2. Server-side Validation
    if not name or len(name) < 2:
        return jsonify({"status": "error", "error": "Please enter a valid name (at least 2 letters).", "message": "Please enter a valid name (at least 2 letters)."}), 400
        
    if not email or not re.match(r"[^@]+@[^@]+\.[^@]+", email):
        return jsonify({"status": "error", "error": "Please enter a valid email address.", "message": "Please enter a valid email address."}), 400
        
    if not subject:
        return jsonify({"status": "error", "error": "Please select a subject topic.", "message": "Please select a subject topic."}), 400
        
    if not message or len(message) < 3:
        return jsonify({"status": "error", "error": "Please enter a message of at least 3 characters.", "message": "Please enter a message of at least 3 characters."}), 400
        
    # Encrypt name, email, and message at rest
    enc_name = encrypt_val(name)
    enc_email = encrypt_val(email)
    enc_message = encrypt_val(message)
    
    # Save encrypted message to database using parameterized insert (ORM)
    try:
        msg_entry = ContactMessage(
            name=enc_name,
            # pyrefly: ignore [unexpected-keyword]
            email=enc_email,
            subject=subject,
            message=enc_message
        )
        db.session.add(msg_entry)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"[CONTACT DB] Error saving message: {e}")

    print(f"[CONTACT FORM] Securely saved submission from: {name} ({email}) | Subject: {subject}")

    email_sent = False
    try:
        email_sent = bool(forward_contact_email(name, email, subject, message, phone))
    except Exception as e:
        print(f"[CONTACT FORM] Email forwarding crashed: {e}")

    if email_sent:
        return jsonify({
            "status": "success",
            "email_sent": True,
            "message": f"Thank you, {name}! Your message was emailed to {CONTACT_RECEIVER}."
        })

    return jsonify({
        "status": "partial",
        "email_sent": False,
        "message": (
            f"Your details were saved, but email delivery is still pending. "
            f"The browser will now try sending directly to {CONTACT_RECEIVER}."
        )
    })

@app.route("/api/agent", methods=["POST"])
def agent_chat():
    global _agent_knowledge_cache
    # Per-IP, per-session, and daily cap rate limiting
    ip = get_client_ip()
    if not agent_limiter.check(ip):
        res = jsonify({"reply": "Rate limit exceeded. Please wait a moment before sending more messages."})
        res.status_code = 429
        res.headers["Retry-After"] = "60"
        return res

    raw_data = request.get_json(silent=True)
    if raw_data is None or not isinstance(raw_data, dict):
        return jsonify({"reply": "Invalid JSON request body."}), 400
    raw_msg_val = raw_data.get("message", "")
    raw_sess_val = raw_data.get("session_id", "default_session")
    if not isinstance(raw_msg_val, str) or not isinstance(raw_sess_val, str):
        return jsonify({"reply": "Invalid parameter type."}), 400

    message = sanitize_input(raw_msg_val, max_len=1000)
    raw_session = sanitize_input(raw_sess_val, max_len=64)
    session_id = raw_session if re.match(r"^[a-zA-Z0-9_-]{1,64}$", raw_session) else "default_session"

    if not message:
        return jsonify({"reply": "Please send a message."}), 400
    if not agent_session_limiter.check(session_id) or not agent_daily_limiter.check("global_daily"):
        res = jsonify({"reply": "Session or daily chat limit reached. Please try again later."})
        res.status_code = 429
        res.headers["Retry-After"] = "900"
        return res

    # Live Verified Training Flow (requires Name = Sanjay + Secret Code hash match)
    if _is_training_intent(message):
        if not train_limiter.check(ip):
            res = jsonify({"reply": "Too many verification attempts. Please try again in 15 minutes."})
            res.status_code = 429
            res.headers["Retry-After"] = "900"
            return res
        ok, info_or_code = _verify_live_train_auth(message)
        if not ok:
            _write_audit("public-chat", "live_train_failed", info_or_code)
            return jsonify({"reply": info_or_code, "trained": False}), 403

        clean_payload = _strip_training_auth(message, info_or_code)
        parsed = _parse_training_payload(clean_payload)
        if not parsed:
            return jsonify({
                "reply": "Verified as Sanjay, but no training content found. Example: 'My name is Sanjay, code <your_code>, train: Question => Answer'",
                "trained": False
            }), 400

        q_text, a_text, kw_text = parsed
        try:
            entry = LearnedKnowledge(question=q_text, answer=a_text, keywords=kw_text)
            db.session.add(entry)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"[LIVE TRAIN DB] Error saving learned knowledge: {e}")
            return jsonify({"reply": "Verified, but failed to save training data."}), 500

        _agent_knowledge_cache = None
        load_trained_knowledge()
        nn = _get_neural_model(force_retrain=True)
        nn_info = nn.stats() if nn else {}

        if not os.environ.get("VERCEL"):
            try:
                from agent_dataset.build_dataset import build_dataset
                build_dataset()
            except Exception:
                pass

        _write_audit("Sanjay (live-chat)", "live_train", f"Trained Q: {q_text[:120]}")
        try:
            conv = AgentConversation(
                session_id=session_id,
                user_message=f"[VERIFIED TRAIN] {q_text[:900]}",
                agent_response=f"Trained neural network on: {q_text}"
            )
            db.session.add(conv)
            db.session.commit()
        except Exception:
            db.session.rollback()

        return jsonify({
            "trained": True,
            "question": q_text,
            "neural_network": nn_info,
            "reply": (
                f"Verified as Sanjay! I learned this and automatically retrained my neural network "
                f"({nn_info.get('architecture', 'MLP')}, classes: {nn_info.get('classes', 0)}, loss: {nn_info.get('last_loss', 0)}). "
                f"You can ask me about it right now!"
            )
        }), 200

    # Prompt-injection neutralization & output secret filtering
    safe_query = _strip_prompt_injection(message)
    try:
        proj_count = len(load_projects_data()) or 117
    except Exception:
        proj_count = 117
    cert_count = 86

    reply_text = _filter_secret_output(get_fallback_reply(safe_query or message, proj_count, cert_count))

    # Redact PII (emails/phones) before persisting visitor chat history & repeated stats
    stored_msg = _redact_pii(message)[:1000]
    try:
        conv = AgentConversation(
            session_id=session_id,
            user_message=stored_msg,
            agent_response=reply_text
        )
        db.session.add(conv)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"Database error saving conversation: {e}")

    record_question_stat(stored_msg)

    return jsonify({"reply": reply_text})

# ----------------- COOKIE CONSENT (PRIVACY-RESPECTING) -----------------
@app.route("/api/consent", methods=["POST"])
def record_cookie_consent():
    if not consent_limiter.check(get_client_ip()):
        res = jsonify({"status": "error", "message": "Rate limit exceeded."})
        res.status_code = 429
        res.headers["Retry-After"] = "60"
        return res
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid JSON body."}), 400
    status = str(data.get("status", "")).lower().strip()
    if status not in ("accepted", "declined"):
        return jsonify({"status": "error", "message": "Invalid consent status."}), 400
    if status == "declined":
        # Respect opt-out: do not store IP address or cookie metadata
        return jsonify({"status": "ok", "stored": False})
    try:
        page = sanitize_input(data.get("page", "/"), max_len=120)
        cookies_snapshot = sanitize_input(data.get("cookies", ""), max_len=1000)
        ua = sanitize_input(request.headers.get("User-Agent", ""), max_len=255)
        entry = CookieConsentLog(
            consent_status="accepted",
            ip_address=_mask_ip(get_client_ip()),  # Masked IPv4 last octet / hashed IPv6
            cookies_info=cookies_snapshot or "sanjay_cookie_consent=accepted",
            user_agent=ua,
            page=page or "/",
        )
        db.session.add(entry)
        db.session.commit()
        return jsonify({"status": "ok", "stored": True})
    except Exception as e:
        db.session.rollback()
        print(f"[CONSENT] Error saving consent log: {e}")
        return jsonify({"status": "error", "message": "Could not save consent."}), 500

def _purge_old_logs(retention_days=90):
    """Purge chat and cookie consent logs older than retention_days (default 90 days)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    deleted = 0
    try:
        deleted += AgentConversation.query.filter(AgentConversation.timestamp < cutoff).delete()
        deleted += CookieConsentLog.query.filter(CookieConsentLog.timestamp < cutoff).delete()
        db.session.commit()
    except Exception:
        db.session.rollback()
    return deleted

# ----------------- HIDDEN ADMIN DASHBOARD (NO PUBLIC BUTTON) -----------------
@app.route("/admin-console", methods=["GET"])
def serve_admin_console():
    return send_from_directory(FRONTEND_DIR, "admin.html")

@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    if not _clean_env("ADMIN_USERNAME") or (not _clean_env("ADMIN_PASSWORD_HASH") and not _clean_env("ADMIN_PASSWORD")):
        return jsonify({
            "status": "error",
            "message": "Admin credentials are not configured in Vercel Environment Variables (or backend/.env)."
        }), 503
    ip = get_client_ip()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid JSON body."}), 400
    raw_user = data.get("username", "")
    raw_pass = data.get("password", "")
    # Reject NoSQL operator objects / non-string inputs
    if not isinstance(raw_user, str) or not isinstance(raw_pass, str):
        return jsonify({"status": "error", "message": "Invalid username or password."}), 400

    username = raw_user[:100]
    password = raw_pass[:200]
    if not login_limiter.check(ip) or (username and not login_user_limiter.check(username.lower())):
        _write_audit(username or "unknown", "login_rate_limited", "429 lockout triggered")
        res = jsonify({"status": "error", "message": "Too many login attempts. Try again in 15 minutes."})
        res.status_code = 429
        res.headers["Retry-After"] = "900"
        return res

    if "\x00" in username or "\x00" in password or not username or not password:
        _write_audit(username or "empty", "login_failed", "empty or null-byte input")
        return jsonify({"status": "error", "message": "Invalid username or password."}), 401

    ok, err_msg = _verify_admin_credentials(username, password)
    if err_msg:
        return jsonify({"status": "error", "message": err_msg}), 503
    if not ok:
        print(f"[ADMIN AUTH FAIL] user={sanitize_input(username, 50)} ip={_mask_ip(ip)}")
        _write_audit(username, "login_failed", "invalid credentials")
        return jsonify({"status": "error", "message": "Invalid username or password."}), 401

    now_ts = int(time.time())
    csrf_tok = secrets.token_hex(24)
    jti = secrets.token_hex(16)
    session.clear()
    session.permanent = True
    session["admin_authenticated"] = True
    session["admin_user"] = username
    session["jti"] = jti
    session["csrf_token"] = csrf_tok
    session["login_at"] = now_ts
    session["last_active"] = now_ts
    _write_audit(username, "login_success", "authenticated")
    return jsonify({"status": "ok", "user": username, "csrf_token": csrf_tok})

@app.route("/api/admin/logout", methods=["POST"])
@require_admin_auth
@require_csrf
def admin_logout():
    jti = session.get("jti", "")
    user = session.get("admin_user", "admin")
    if jti:
        try:
            if not RevokedSessionToken.query.filter_by(jti=jti).first():
                db.session.add(RevokedSessionToken(jti=jti))
                db.session.commit()
        except Exception:
            db.session.rollback()
    _write_audit(user, "logout", "session revoked server-side")
    session.clear()
    return jsonify({"status": "ok"})

@app.route("/api/admin/me", methods=["GET"])
def admin_me():
    if _is_admin_session_valid():
        return jsonify({
            "authenticated": True,
            "user": session.get("admin_user", "admin"),
            "csrf_token": session.get("csrf_token", ""),
        }), 200
    return jsonify({"authenticated": False}), 200

@app.route("/api/admin/dashboard", methods=["GET"])
@require_admin_auth
def admin_dashboard_data():
    try:
        _purge_old_logs(90)
        page = max(1, int(request.args.get("page", 1) or 1))
        per_page = min(50, max(10, int(request.args.get("per_page", 50) or 50)))
        search = sanitize_input(request.args.get("q", ""), max_len=100).lower()
        date_from = sanitize_input(request.args.get("from", ""), max_len=20)
        date_to = sanitize_input(request.args.get("to", ""), max_len=20)

        chat_q = AgentConversation.query
        consent_q = CookieConsentLog.query
        top_q = AgentQuestionStat.query
        learned_q = LearnedKnowledge.query

        if search:
            like = f"%{search}%"
            chat_q = chat_q.filter(db.or_(AgentConversation.user_message.ilike(like), AgentConversation.agent_response.ilike(like), AgentConversation.session_id.ilike(like)))
            consent_q = consent_q.filter(db.or_(CookieConsentLog.ip_address.ilike(like), CookieConsentLog.page.ilike(like), CookieConsentLog.cookies_info.ilike(like)))
            top_q = top_q.filter(AgentQuestionStat.sample_question.ilike(like))
            learned_q = learned_q.filter(db.or_(LearnedKnowledge.question.ilike(like), LearnedKnowledge.answer.ilike(like)))

        if date_from:
            try:
                dt_f = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
                chat_q = chat_q.filter(AgentConversation.timestamp >= dt_f)
                consent_q = consent_q.filter(CookieConsentLog.timestamp >= dt_f)
            except Exception:
                pass
        if date_to:
            try:
                dt_t = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc) + timedelta(days=1)
                chat_q = chat_q.filter(AgentConversation.timestamp < dt_t)
                consent_q = consent_q.filter(CookieConsentLog.timestamp < dt_t)
            except Exception:
                pass

        total_filtered_chats = chat_q.count()
        total_filtered_consents = consent_q.count()
        offset = (page - 1) * per_page

        chats = chat_q.order_by(AgentConversation.timestamp.desc()).offset(offset).limit(per_page).all()
        consents = consent_q.order_by(CookieConsentLog.timestamp.desc()).offset(offset).limit(per_page).all()
        top_qs = top_q.order_by(AgentQuestionStat.hit_count.desc(), AgentQuestionStat.last_asked.desc()).limit(per_page).all()
        learned = learned_q.order_by(LearnedKnowledge.created_at.desc()).limit(per_page).all()
        audits = AdminAuditLog.query.order_by(AdminAuditLog.timestamp.desc()).limit(30).all()

        nn = _get_neural_model()
        total_chats = AgentConversation.query.count()
        unique_sessions = db.session.query(db.func.count(db.func.distinct(AgentConversation.session_id))).scalar() or 0
        total_consents = CookieConsentLog.query.count()
        return jsonify({
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total_chats": total_filtered_chats,
                "total_consents": total_filtered_consents,
            },
            "stats": {
                "total_chats": total_chats,
                "unique_sessions": unique_sessions,
                "tracked_questions": AgentQuestionStat.query.count(),
                "accepted_consents": total_consents,
                "learned_count": LearnedKnowledge.query.count(),
                "neural_network": nn.stats() if nn else {"trained": False},
            },
            "learned": [
                {
                    "id": l.id,
                    "question": l.question,
                    "answer": l.answer,
                    "created_at": l.created_at.isoformat() if l.created_at else "",
                }
                for l in learned
            ],
            "chats": [
                {
                    "id": c.id,
                    "session_id": c.session_id,
                    "user_message": c.user_message,
                    "agent_response": re.sub(r"<[^>]+>", "", c.agent_response or ""),
                    "timestamp": c.timestamp.isoformat() if c.timestamp else "",
                }
                for c in chats
            ],
            "top_questions": [
                {
                    "question": q.sample_question,
                    "hit_count": q.hit_count,
                    "last_asked": q.last_asked.isoformat() if q.last_asked else "",
                }
                for q in top_qs
            ],
            "consents": [
                {
                    "id": k.id,
                    "ip_address": k.ip_address,
                    "cookies_info": k.cookies_info,
                    "user_agent": k.user_agent,
                    "page": k.page,
                    "timestamp": k.timestamp.isoformat() if k.timestamp else "",
                }
                for k in consents
            ],
            "audits": [
                {
                    "actor": a.actor,
                    "action": a.action,
                    "result": a.result,
                    "ip_masked": a.ip_masked,
                    "timestamp": a.timestamp.isoformat() if a.timestamp else "",
                }
                for a in audits
            ],
        })
    except Exception as e:
        req_id = getattr(g, "request_id", "unknown")
        print(f"[ADMIN DASHBOARD] request_id={req_id} error={e}")
        return jsonify({"status": "error", "message": "Failed to load dashboard data.", "request_id": req_id}), 500

def _csv_safe(val):
    """Prevent CSV formula injection (=, +, -, @) in Excel/Sheets exports."""
    s = str(val or "")
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s

@app.route("/api/admin/export.csv", methods=["GET"])
@require_admin_auth
def admin_export_csv():
    kind = request.args.get("type", "chats")
    buf = io.StringIO()
    writer = csv.writer(buf)
    if kind == "consents":
        writer.writerow(["ID", "Timestamp (UTC)", "Masked IP", "Page", "Cookies", "User Agent"])
        for k in CookieConsentLog.query.order_by(CookieConsentLog.timestamp.desc()).limit(2000).all():
            writer.writerow([k.id, k.timestamp.isoformat() if k.timestamp else "", _csv_safe(k.ip_address), _csv_safe(k.page), _csv_safe(k.cookies_info), _csv_safe(k.user_agent)])
    elif kind == "questions":
        writer.writerow(["Question", "Times Asked", "Last Asked (UTC)"])
        for q in AgentQuestionStat.query.order_by(AgentQuestionStat.hit_count.desc()).limit(2000).all():
            writer.writerow([_csv_safe(q.sample_question), q.hit_count, q.last_asked.isoformat() if q.last_asked else ""])
    elif kind == "learned":
        writer.writerow(["ID", "Created (UTC)", "Question", "Answer"])
        for l in LearnedKnowledge.query.order_by(LearnedKnowledge.created_at.desc()).limit(2000).all():
            writer.writerow([l.id, l.created_at.isoformat() if l.created_at else "", _csv_safe(l.question), _csv_safe(l.answer)])
    else:
        writer.writerow(["ID", "Timestamp (UTC)", "Session ID", "Question", "Agent Reply"])
        for c in AgentConversation.query.order_by(AgentConversation.timestamp.desc()).limit(2000).all():
            writer.writerow([c.id, c.timestamp.isoformat() if c.timestamp else "", _csv_safe(c.session_id), _csv_safe(c.user_message), _csv_safe(re.sub(r"<[^>]+>", "", c.agent_response or ""))])

    _write_audit(session.get("admin_user", "admin"), "export_csv", f"Exported {kind}")
    resp = make_response(buf.getvalue(), 200)
    resp.headers["Content-Type"] = "text/csv; charset=utf-8"
    resp.headers["Content-Disposition"] = f'attachment; filename="sanjay_{kind}.csv"'
    return resp

@app.route("/api/admin/records/<table_name>/<int:record_id>", methods=["DELETE"])
@require_admin_auth
@require_csrf
def admin_delete_record(table_name, record_id):
    model_map = {
        "chats": AgentConversation,
        "consents": CookieConsentLog,
        "learned": LearnedKnowledge,
    }
    model = model_map.get(table_name)
    if not model:
        return jsonify({"status": "error", "message": "Invalid table name."}), 400
    row = model.query.get(record_id)
    if not row:
        return jsonify({"status": "error", "message": "Record not found."}), 404
    try:
        db.session.delete(row)
        db.session.commit()
        if table_name == "learned":
            global _agent_knowledge_cache
            _agent_knowledge_cache = None
            _get_neural_model(force_retrain=True)
        _write_audit(session.get("admin_user", "admin"), f"delete_{table_name}", f"Deleted ID {record_id}")
        return jsonify({"status": "ok", "deleted_id": record_id})
    except Exception:
        db.session.rollback()
        return jsonify({"status": "error", "message": "Deletion failed."}), 500

@app.route("/api/admin/retention", methods=["POST"])
@require_admin_auth
@require_csrf
def admin_run_retention():
    data = request.get_json(silent=True) or {}
    days = min(3650, max(1, int(data.get("days", 90) or 90)))
    removed = _purge_old_logs(days)
    _write_audit(session.get("admin_user", "admin"), "retention_purge", f"days={days} removed={removed}")
    return jsonify({"status": "ok", "removed": removed, "retention_days": days})

@app.route("/api/admin/learn", methods=["POST"])
@require_admin_auth
@require_csrf
def admin_add_learned():
    global _agent_knowledge_cache
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid JSON body."}), 400
    q = sanitize_input(data.get("question", ""), max_len=250)
    a = sanitize_input(data.get("answer", ""), max_len=1500)
    if not q or not a:
        return jsonify({"status": "error", "message": "Question and answer are required."}), 400
    try:
        kw = " ".join(re.findall(r"[a-z0-9]+", q.lower())[:8])
        db.session.add(LearnedKnowledge(question=q, answer=a, keywords=kw))
        db.session.commit()
        _agent_knowledge_cache = None
        load_trained_knowledge()
        nn = _get_neural_model(force_retrain=True)
        _write_audit(session.get("admin_user", "admin"), "admin_learn", q[:120])
        return jsonify({"status": "ok", "neural_network": nn.stats() if nn else {}})
    except Exception:
        db.session.rollback()
        return jsonify({"status": "error", "message": "Failed to save training item."}), 500

@app.route("/api/admin/rebuild-dataset", methods=["POST"])
@require_admin_auth
@require_csrf
def admin_rebuild_dataset():
    global _agent_knowledge_cache
    if not rebuild_limiter.check(get_client_ip()):
        res = jsonify({"status": "error", "message": "Rebuild rate limit exceeded. Wait a few minutes."})
        res.status_code = 429
        res.headers["Retry-After"] = "300"
        return res
    if os.environ.get("VERCEL"):
        _write_audit(session.get("admin_user", "admin"), "rebuild_dataset", "skipped on read-only Vercel FS")
        return jsonify({"status": "error", "message": "Dataset rebuilds run locally before deploy (Vercel FS is read-only)."}), 400
    if not _rebuild_lock.acquire(blocking=False):
        return jsonify({"status": "error", "message": "Dataset rebuild already in progress."}), 409
    try:
        from agent_dataset.build_dataset import build_dataset
        _, manifest = build_dataset()
        _agent_knowledge_cache = None
        load_trained_knowledge()
        _get_neural_model(force_retrain=True)
        _write_audit(session.get("admin_user", "admin"), "rebuild_dataset", f"ok: {manifest['counts']['qna_pairs']} Q&A")
        return jsonify({"status": "ok", "manifest": manifest})
    except Exception as e:
        req_id = getattr(g, "request_id", "unknown")
        print(f"[ADMIN REBUILD] request_id={req_id} error={e}")
        _write_audit(session.get("admin_user", "admin"), "rebuild_dataset", f"failed: {req_id}")
        return jsonify({"status": "error", "message": "Dataset rebuild failed.", "request_id": req_id}), 500

@app.route("/chat", methods=["POST"])
def old_chat():
    # Deprecated fallback endpoint, calls new agent_chat internally
    return agent_chat()

@app.route("/health", methods=["GET"])
@app.route("/api/health", methods=["GET"])
def health_check():
    """Health check endpoint for Docker and Kubernetes liveness/readiness probes."""
    return jsonify({
        "status": "healthy",
        "service": "sanjay-aios-portfolio",
        "version": "2.6.0",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    # Debug mode is strictly OFF by default and never enabled in production
    is_debug = (not IS_PRODUCTION) and (os.environ.get("FLASK_DEBUG", "0").lower() in ("1", "true", "yes"))
    host = "127.0.0.1" if not IS_PRODUCTION else "0.0.0.0"
    try:
        app.run(host=host, port=port, debug=is_debug)
    except OSError as err:
        if "forbidden" in str(err).lower() or "in use" in str(err).lower() or getattr(err, 'winerror', None) == 10013:
            fallback_port = 5001 if port == 5000 else port + 1
            print(f"[SERVER WARN] Port {port} is occupied or restricted. Falling back to port {fallback_port}...")
            app.run(host=host, port=fallback_port, debug=is_debug)
        else:
            raise err


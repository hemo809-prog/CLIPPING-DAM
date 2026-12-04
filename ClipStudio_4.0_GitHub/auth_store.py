"""Authentication storage for ClipStudio.

When DATABASE_URL is configured, accounts are stored in PostgreSQL (Neon).
Without it, local JSON storage remains available for development.
Sessions intentionally remain in memory and are invalidated on restart.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AUTH_DIR = Path(os.environ.get("CLIP_AUTH_DIR", str(ROOT / "auth_data"))).resolve()
AUTH_DIR.mkdir(parents=True, exist_ok=True)
USERS_FILE = AUTH_DIR / "users.json"
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
LOCK = threading.RLock()
SESSIONS = {}
SESSION_TTL = 60 * 60 * 24 * 14
N = 2 ** 14
R = 8
P = 1
SALT_BYTES = 16
KEY_BYTES = 32
_DB_READY = False


def _connect():
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("Falta psycopg. Instala las dependencias del proyecto.") from exc
    try:
        return psycopg.connect(DATABASE_URL, connect_timeout=10)
    except Exception as exc:
        raise RuntimeError("No se pudo conectar con la base de datos de cuentas.") from exc


def _ensure_database():
    global _DB_READY
    if _DB_READY:
        return
    with LOCK:
        if _DB_READY:
            return
        with _connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS clip_users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at BIGINT NOT NULL
                )
            """)
            # Import existing local accounts once, without overwriting database users.
            try:
                legacy = json.loads(USERS_FILE.read_text(encoding="utf-8"))
            except FileNotFoundError:
                legacy = {}
            except (ValueError, OSError):
                raise RuntimeError("No se pudo leer users.json para migrar las cuentas.")
            if isinstance(legacy, dict):
                for username, record in legacy.items():
                    if not isinstance(record, dict):
                        continue
                    required = ("id", "salt", "password_hash", "created_at")
                    if all(key in record for key in required):
                        conn.execute(
                            """INSERT INTO clip_users (id, username, salt, password_hash, created_at)
                               VALUES (%s, %s, %s, %s, %s) ON CONFLICT (username) DO NOTHING""",
                            (str(record["id"]), str(username), str(record["salt"]),
                             str(record["password_hash"]), int(record["created_at"])),
                        )
        _DB_READY = True


def _read_users():
    try:
        data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (ValueError, OSError):
        raise RuntimeError("No se pudo leer users.json; se detiene el acceso por seguridad.")


def _write_users(users):
    temp = USERS_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    temp.replace(USERS_FILE)


def _password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(SALT_BYTES)
    key = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=KEY_BYTES)
    return salt.hex(), key.hex()


def register(username, password, invite_code):
    username = str(username or "").strip().lower()
    password = str(password or "")
    if not re.fullmatch(r"[a-z0-9_.-]{3,32}", username):
        raise ValueError("El usuario debe tener entre 3 y 32 caracteres: letras, números, punto, guion o guion bajo.")
    if len(password) < 12 or len(password) > 256:
        raise ValueError("La contraseña debe tener entre 12 y 256 caracteres.")

    with LOCK:
        if DATABASE_URL:
            _ensure_database()
            with _connect() as conn:
                # Serialize registrations so only the first account bypasses the invite code.
                conn.execute("SELECT pg_advisory_xact_lock(734829104)")
                exists = conn.execute(
                    "SELECT 1 FROM clip_users WHERE username = %s", (username,)
                ).fetchone()
                if exists:
                    raise ValueError("Ese nombre de usuario ya existe.")
                count = conn.execute("SELECT COUNT(*) FROM clip_users").fetchone()[0]
                if count:
                    expected = os.environ.get("CLIP_REGISTRATION_CODE", "")
                    if not expected:
                        raise ValueError("El registro está cerrado. El administrador debe configurar CLIP_REGISTRATION_CODE.")
                    if not hmac.compare_digest(str(invite_code or ""), expected):
                        raise ValueError("Código de invitación incorrecto.")
                salt, digest = _password_hash(password)
                user_id = secrets.token_hex(16)
                conn.execute(
                    """INSERT INTO clip_users (id, username, salt, password_hash, created_at)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (user_id, username, salt, digest, int(time.time())),
                )
                return {"id": user_id, "username": username}

        users = _read_users()
        if username in users:
            raise ValueError("Ese nombre de usuario ya existe.")
        if users:
            expected = os.environ.get("CLIP_REGISTRATION_CODE", "")
            if not expected:
                raise ValueError("El registro está cerrado. El administrador debe configurar CLIP_REGISTRATION_CODE.")
            if not hmac.compare_digest(str(invite_code or ""), expected):
                raise ValueError("Código de invitación incorrecto.")
        salt, digest = _password_hash(password)
        users[username] = {"id": secrets.token_hex(16), "username": username,
                           "salt": salt, "password_hash": digest,
                           "created_at": int(time.time())}
        _write_users(users)
        return {"id": users[username]["id"], "username": username}


def login(username, password):
    username = str(username or "").strip().lower()
    with LOCK:
        if DATABASE_URL:
            _ensure_database()
            with _connect() as conn:
                record = conn.execute(
                    "SELECT id, username, salt, password_hash FROM clip_users WHERE username = %s",
                    (username,),
                ).fetchone()
            if not record:
                _password_hash(str(password or ""), b"\\0" * SALT_BYTES)
                return None
            try:
                _, digest = _password_hash(str(password or ""), bytes.fromhex(record[2]))
            except (ValueError, TypeError):
                return None
            if not hmac.compare_digest(digest, record[3]):
                return None
            return {"id": record[0], "username": record[1]}

        record = _read_users().get(username)
        if not record:
            _password_hash(str(password or ""), b"\\0" * SALT_BYTES)
            return None
        try:
            _, digest = _password_hash(str(password or ""), bytes.fromhex(record["salt"]))
        except (ValueError, TypeError, KeyError):
            return None
        if not hmac.compare_digest(digest, record.get("password_hash", "")):
            return None
        return {"id": record["id"], "username": record["username"]}


def create_session(user):
    token = secrets.token_urlsafe(32)
    with LOCK:
        SESSIONS[token] = {"user": user, "expires": time.time() + SESSION_TTL}
    return token


def get_session(token):
    if not token:
        return None
    with LOCK:
        session = SESSIONS.get(token)
        if not session:
            return None
        if session["expires"] < time.time():
            SESSIONS.pop(token, None)
            return None
        session["expires"] = time.time() + SESSION_TTL
        return dict(session["user"])


def delete_session(token):
    with LOCK:
        SESSIONS.pop(token, None)

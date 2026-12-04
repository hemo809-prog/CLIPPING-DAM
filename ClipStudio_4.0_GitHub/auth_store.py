"""Small standard-library authentication store for ClipStudio multi-user mode."""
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
AUTH_DIR = Path(os.environ.get("CLIP_AUTH_DIR", str(ROOT / "auth_data"))).resolve()\nAUTH_DIR.mkdir(parents=True, exist_ok=True)\nUSERS_FILE = AUTH_DIR / "users.json"
LOCK = threading.RLock()
SESSIONS = {}
SESSION_TTL = 60 * 60 * 24 * 14
N = 2 ** 14
R = 8
P = 1
SALT_BYTES = 16
KEY_BYTES = 32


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
        record = _read_users().get(username)
        if not record:
            # Keep a similar cost for unknown usernames.
            _password_hash(str(password or ""), b"\0" * SALT_BYTES)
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

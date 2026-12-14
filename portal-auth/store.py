"""
Benutzerspeicher fuer portal-auth (gemeinsam genutzt von main.py und manage.py).

Datei: $DATA_DIR/users.json
{"users": {"dennis": {"salt": "...", "hash": "...", "version": 1, "created": "2026-12-14"}}}

- Passwoerter: PBKDF2-SHA256, 200.000 Iterationen, eigenes Salt pro Benutzer.
- "version" wird bei Passwortwechsel/Reset erhoeht -> alle Sessions des Benutzers werden ungueltig.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from typing import Dict, Optional

DATA_DIR = os.environ.get("DATA_DIR", "/data")
USERS_FILE = os.path.join(DATA_DIR, "users.json")
USERNAME_RE = re.compile(r"^[a-z0-9._-]{2,32}$")
MIN_PASSWORD_LEN = 8
PBKDF2_ITERATIONS = 200_000

_lock = threading.Lock()
_cache: Dict = {"mtime": None, "users": {}}


def normalize_username(name: str) -> str:
    return (name or "").strip().lower()


def validate_username(name: str) -> Optional[str]:
    if not USERNAME_RE.fullmatch(name):
        return "Benutzername: 2-32 Zeichen, nur a-z, 0-9, Punkt, Minus, Unterstrich."
    return None


def validate_password(pw: str) -> Optional[str]:
    if len(pw or "") < MIN_PASSWORD_LEN:
        return f"Passwort muss mindestens {MIN_PASSWORD_LEN} Zeichen lang sein."
    return None


def hash_password(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), PBKDF2_ITERATIONS).hex()


def load_users() -> Dict[str, Dict]:
    """Liefert alle Benutzer; liest die Datei nur neu, wenn sie sich geaendert hat (z.B. durch manage.py)."""
    with _lock:
        try:
            mtime = os.stat(USERS_FILE).st_mtime
        except FileNotFoundError:
            _cache.update(mtime=None, users={})
            return {}
        if mtime != _cache["mtime"]:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                _cache.update(mtime=mtime, users=json.load(f).get("users", {}))
        return _cache["users"]


def _save_users(users: Dict[str, Dict]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = USERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"users": users}, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, USERS_FILE)


def _modify(fn) -> None:
    users = dict(load_users())
    fn(users)
    with _lock:
        _save_users(users)
        _cache["mtime"] = None  # beim naechsten Zugriff neu laden


def set_password(name: str, pw: str, create: bool = False) -> None:
    def apply(users: Dict[str, Dict]) -> None:
        old = users.get(name)
        if old is None and not create:
            raise KeyError(name)
        if old is not None and create:
            raise ValueError(f"Benutzer '{name}' existiert bereits.")
        salt = secrets.token_hex(16)
        users[name] = {
            "salt": salt,
            "hash": hash_password(pw, salt),
            "version": (old["version"] + 1) if old else 1,
            "created": old["created"] if old else time.strftime("%Y-%m-%d"),
        }
    _modify(apply)


def delete_user(name: str) -> None:
    def apply(users: Dict[str, Dict]) -> None:
        if name not in users:
            raise KeyError(name)
        del users[name]
    _modify(apply)


def bump_version(name: str) -> None:
    """Meldet einen Benutzer auf allen Geraeten ab, ohne das Passwort zu aendern."""
    def apply(users: Dict[str, Dict]) -> None:
        if name not in users:
            raise KeyError(name)
        users[name] = {**users[name], "version": users[name]["version"] + 1}
    _modify(apply)


_DUMMY_SALT = secrets.token_hex(16)
_DUMMY_HASH = hash_password(secrets.token_hex(16), _DUMMY_SALT)


def verify_password(name: str, pw: str) -> bool:
    user = load_users().get(name)
    if user is None:
        # Gleiche Rechenzeit wie bei existierendem Benutzer (keine Benutzer-Enumeration ueber Timing)
        hmac.compare_digest(hash_password(pw, _DUMMY_SALT), _DUMMY_HASH)
        return False
    return hmac.compare_digest(hash_password(pw, user["salt"]), user["hash"])

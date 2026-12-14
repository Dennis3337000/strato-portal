"""
Portal-Auth: serverseitige PIN-Pruefung fuer das Strato-Portal.

- POST /auth/login       {"pin": "1234"}  -> setzt HttpOnly-Session-Cookie
- GET  /auth/check       -> 204 (gueltig) / 401 (ungueltig); wird von Nginx per auth_request genutzt
- POST /auth/logout      -> loescht Cookie
- POST /auth/change-pin  {"old_pin": "...", "new_pin": "..."} -> aendert PIN, alle Sessions werden ungueltig

Session-Token: "<ablauf>.<pin_version>.<hmac>" signiert mit PORTAL_SECRET (stateless, uebersteht Neustarts).
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from typing import Dict, List, Optional

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

COOKIE_NAME = "portal_session"
SESSION_DAYS = 30
SECRET = os.environ.get("PORTAL_SECRET", "")
INITIAL_PIN = os.environ.get("PORTAL_PIN", "")
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
DATA_DIR = os.environ.get("DATA_DIR", "/data")
PIN_FILE = os.path.join(DATA_DIR, "pin.json")

# Brute-Force-Schutz
MAX_FAILS_PER_IP = 5          # pro Fenster und IP
MAX_FAILS_GLOBAL = 30         # pro Fenster ueber alle IPs
FAIL_WINDOW_SECONDS = 15 * 60

if len(SECRET) < 32:
    raise SystemExit("PORTAL_SECRET fehlt oder ist zu kurz (min. 32 Zeichen). Siehe portal.env.")

app = FastAPI(title="Portal-Auth", docs_url=None, redoc_url=None, openapi_url=None)
_lock = threading.Lock()
_fails: Dict[str, List[float]] = {}


def _hash_pin(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex()


def _load_pin_state() -> Dict:
    with _lock:
        if os.path.exists(PIN_FILE):
            with open(PIN_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        if not re.fullmatch(r"\d{4}", INITIAL_PIN):
            raise SystemExit("PORTAL_PIN fehlt oder ist nicht 4-stellig. Siehe portal.env.")
        state = _new_pin_state(INITIAL_PIN, version=1)
        _write_pin_state(state)
        return state


def _new_pin_state(pin: str, version: int) -> Dict:
    salt = secrets.token_hex(16)
    return {"salt": salt, "hash": _hash_pin(pin, salt), "version": version}


def _write_pin_state(state: Dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = PIN_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, PIN_FILE)


PIN_STATE = _load_pin_state()


def _pin_ok(pin: str) -> bool:
    return hmac.compare_digest(_hash_pin(pin, PIN_STATE["salt"]), PIN_STATE["hash"])


def _sign(payload: str) -> str:
    return hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()


def _make_token() -> str:
    payload = f"{int(time.time()) + SESSION_DAYS * 86400}.{PIN_STATE['version']}"
    return f"{payload}.{_sign(payload)}"


def _token_valid(token: Optional[str]) -> bool:
    if not token:
        return False
    parts = token.split(".")
    if len(parts) != 3:
        return False
    exp, ver, sig = parts
    if not hmac.compare_digest(_sign(f"{exp}.{ver}"), sig):
        return False
    try:
        return int(exp) > time.time() and int(ver) == PIN_STATE["version"]
    except ValueError:
        return False


def _client_ip(request: Request) -> str:
    return request.headers.get("X-Real-IP") or (request.client.host if request.client else "unknown")


def _is_blocked(ip: str) -> bool:
    now = time.time()
    with _lock:
        for key in list(_fails):
            _fails[key] = [t for t in _fails[key] if now - t < FAIL_WINDOW_SECONDS]
            if not _fails[key]:
                del _fails[key]
        total = sum(len(v) for v in _fails.values())
        return len(_fails.get(ip, [])) >= MAX_FAILS_PER_IP or total >= MAX_FAILS_GLOBAL


def _register_fail(ip: str) -> None:
    with _lock:
        _fails.setdefault(ip, []).append(time.time())


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_DAYS * 86400, path="/",
        httponly=True, samesite="lax", secure=COOKIE_SECURE,
    )


@app.post("/auth/login")
async def login(request: Request):
    ip = _client_ip(request)
    if _is_blocked(ip):
        return JSONResponse({"success": False, "error": "Zu viele Fehlversuche. Bitte spaeter erneut versuchen."}, status_code=429)
    try:
        pin = str((await request.json()).get("pin", ""))
    except Exception:
        pin = ""
    if not _pin_ok(pin):
        _register_fail(ip)
        return JSONResponse({"success": False, "error": "Falscher Code"}, status_code=401)
    response = JSONResponse({"success": True})
    _set_cookie(response, _make_token())
    return response


@app.get("/auth/check")
def check(request: Request):
    if _token_valid(request.cookies.get(COOKIE_NAME)):
        return Response(status_code=204)
    return Response(status_code=401)


@app.post("/auth/logout")
def logout():
    response = JSONResponse({"success": True})
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


@app.post("/auth/change-pin")
async def change_pin(request: Request):
    global PIN_STATE
    if not _token_valid(request.cookies.get(COOKIE_NAME)):
        return JSONResponse({"success": False, "error": "Nicht angemeldet"}, status_code=401)
    ip = _client_ip(request)
    if _is_blocked(ip):
        return JSONResponse({"success": False, "error": "Zu viele Fehlversuche."}, status_code=429)
    body = await request.json()
    old_pin, new_pin = str(body.get("old_pin", "")), str(body.get("new_pin", ""))
    if not _pin_ok(old_pin):
        _register_fail(ip)
        return JSONResponse({"success": False, "error": "Falscher aktueller PIN"}, status_code=401)
    if not re.fullmatch(r"\d{4}", new_pin):
        return JSONResponse({"success": False, "error": "Der PIN muss aus genau 4 Ziffern bestehen."}, status_code=400)
    new_state = _new_pin_state(new_pin, version=PIN_STATE["version"] + 1)
    with _lock:
        _write_pin_state(new_state)
        PIN_STATE = new_state
    # Alle anderen Sessions sind durch die neue Version ungueltig, aktuelle Session neu ausstellen
    response = JSONResponse({"success": True})
    _set_cookie(response, _make_token())
    return response

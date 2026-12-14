"""
Portal-Auth: Benutzer-Login fuer das Strato-Portal.

Konten werden ausschliesslich vom Admin per CLI angelegt (manage.py), keine Selbstregistrierung.

- POST /auth/login            {"username": "...", "password": "..."} -> setzt HttpOnly-Session-Cookie
- GET  /auth/check            204 + Header X-Portal-User / 401  (Nginx auth_request)
- GET  /auth/me               {"username": "..."}
- POST /auth/logout           loescht Cookie
- POST /auth/change-password  {"old_password": "...", "new_password": "..."}

Session-Token: "<benutzer_b64>.<ablauf>.<version>.<hmac>" signiert mit PORTAL_SECRET.
Ungueltig, wenn Benutzer geloescht oder Passwort geaendert/zurueckgesetzt wurde (version).
"""
import base64
import hashlib
import hmac
import os
import threading
import time
from typing import Dict, List, Optional

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

import store

COOKIE_NAME = "portal_session"
SESSION_DAYS = 30
SECRET = os.environ.get("PORTAL_SECRET", "")
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"

# Brute-Force-Schutz (pro IP und pro Benutzername)
MAX_FAILS_PER_IP = 10
MAX_FAILS_PER_USER = 10
FAIL_WINDOW_SECONDS = 15 * 60

if len(SECRET) < 32:
    raise SystemExit("PORTAL_SECRET fehlt oder ist zu kurz (min. 32 Zeichen). Siehe portal.env.")

app = FastAPI(title="Portal-Auth", docs_url=None, redoc_url=None, openapi_url=None)
_lock = threading.Lock()
_fails: Dict[str, List[float]] = {}


# ---------------- Session-Token ----------------

def _b64e(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def _b64d(s: str) -> str:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode()


def _sign(payload: str) -> str:
    return hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_token(username: str) -> str:
    version = store.load_users()[username]["version"]
    payload = f"{_b64e(username)}.{int(time.time()) + SESSION_DAYS * 86400}.{version}"
    return f"{payload}.{_sign(payload)}"


def user_from_token(token: Optional[str]) -> Optional[str]:
    if not token or token.count(".") != 3:
        return None
    payload, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(_sign(payload), sig):
        return None
    try:
        user_b64, exp, ver = payload.split(".")
        username = _b64d(user_b64)
        if int(exp) < time.time():
            return None
        user = store.load_users().get(username)
        if user is None or int(ver) != user["version"]:
            return None
        return username
    except (ValueError, UnicodeDecodeError):
        return None


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_DAYS * 86400, path="/",
        httponly=True, samesite="lax", secure=COOKIE_SECURE,
    )


# ---------------- Brute-Force-Schutz ----------------

def _client_ip(request: Request) -> str:
    return request.headers.get("X-Real-IP") or (request.client.host if request.client else "unknown")


def _prune(now: float) -> None:
    for key in list(_fails):
        _fails[key] = [t for t in _fails[key] if now - t < FAIL_WINDOW_SECONDS]
        if not _fails[key]:
            del _fails[key]


def _is_blocked(ip: str, username: str) -> bool:
    with _lock:
        _prune(time.time())
        return (len(_fails.get("ip:" + ip, [])) >= MAX_FAILS_PER_IP
                or len(_fails.get("user:" + username, [])) >= MAX_FAILS_PER_USER)


def _register_fail(ip: str, username: str) -> None:
    now = time.time()
    with _lock:
        _fails.setdefault("ip:" + ip, []).append(now)
        if username:
            _fails.setdefault("user:" + username, []).append(now)


async def _json(request: Request) -> Dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


# ---------------- Endpunkte ----------------

@app.post("/auth/login")
async def login(request: Request):
    body = await _json(request)
    username = store.normalize_username(str(body.get("username", "")))
    password = str(body.get("password", ""))
    ip = _client_ip(request)
    if _is_blocked(ip, username):
        return JSONResponse({"success": False, "error": "Zu viele Fehlversuche. Bitte in 15 Minuten erneut versuchen."}, status_code=429)
    # PBKDF2 (200.000 Runden) im Threadpool, sonst blockiert jeder Login kurz alle anderen Anfragen (auch /auth/check)
    if not await run_in_threadpool(store.verify_password, username, password):
        _register_fail(ip, username)
        return JSONResponse({"success": False, "error": "Benutzername oder Passwort falsch."}, status_code=401)
    response = JSONResponse({"success": True, "username": username})
    _set_cookie(response, make_token(username))
    return response


@app.get("/auth/check")
def check(request: Request):
    username = user_from_token(request.cookies.get(COOKIE_NAME))
    if username:
        return Response(status_code=204, headers={"X-Portal-User": username})
    return Response(status_code=401)


@app.get("/auth/me")
def me(request: Request):
    username = user_from_token(request.cookies.get(COOKIE_NAME))
    if not username:
        return JSONResponse({"authenticated": False}, status_code=401)
    return {"authenticated": True, "username": username}


@app.post("/auth/logout")
def logout():
    response = JSONResponse({"success": True})
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


@app.post("/auth/change-password")
async def change_password(request: Request):
    username = user_from_token(request.cookies.get(COOKIE_NAME))
    if not username:
        return JSONResponse({"success": False, "error": "Nicht angemeldet."}, status_code=401)
    ip = _client_ip(request)
    if _is_blocked(ip, username):
        return JSONResponse({"success": False, "error": "Zu viele Fehlversuche."}, status_code=429)
    body = await _json(request)
    old_pw, new_pw = str(body.get("old_password", "")), str(body.get("new_password", ""))
    if not await run_in_threadpool(store.verify_password, username, old_pw):
        _register_fail(ip, username)
        return JSONResponse({"success": False, "error": "Aktuelles Passwort falsch."}, status_code=401)
    err = store.validate_password(new_pw)
    if err:
        return JSONResponse({"success": False, "error": err}, status_code=400)
    await run_in_threadpool(store.set_password, username, new_pw)
    # Andere Geraete werden abgemeldet (neue Version), aktuelle Session neu ausstellen
    response = JSONResponse({"success": True})
    _set_cookie(response, make_token(username))
    return response

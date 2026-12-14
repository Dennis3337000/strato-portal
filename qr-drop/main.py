import os
import re
import time
import json
import secrets
import threading
from typing import Dict, Any
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, BackgroundTasks
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="QR-Drop - Private Highspeed QuickShare", docs_url=None, redoc_url=None, openapi_url=None)

DATA_DIR = os.getenv("DATA_DIR", "/app/uploads" if os.path.exists("/app") else os.path.join(os.path.dirname(__file__), "uploads"))
FILES_DIR = os.path.join(DATA_DIR, "files")
META_FILE = os.path.join(DATA_DIR, "meta.json")

os.makedirs(FILES_DIR, exist_ok=True)
# Haelt Lesen-Aendern-Schreiben von meta.json atomar (sonst gehen bei parallelen Uploads Eintraege verloren)
FILE_LOCK = threading.RLock()

# Download-Links sind OEFFENTLICH (ohne Portal-Login) -> Token muss unratbar sein (128 Bit).
# Alte 8-stellige Tokens bleiben gueltig, bis sie ablaufen.
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
EXT_RE = re.compile(r"^\.[A-Za-z0-9]{1,10}$")
TTL_MAP = {"1h": 3600, "6h": 21600, "24h": 86400, "3d": 259200, "7d": 604800}


def load_meta() -> Dict[str, Dict[str, Any]]:
    with FILE_LOCK:
        if not os.path.exists(META_FILE):
            return {}
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}


def save_meta(data: Dict[str, Dict[str, Any]]):
    with FILE_LOCK:
        tmp = f"{META_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, META_FILE)


def _remove_file(saved_name: str) -> None:
    if not saved_name:
        return
    try:
        os.remove(os.path.join(FILES_DIR, saved_name))
    except FileNotFoundError:
        pass
    except Exception:
        pass


def purge_expired_files():
    """Loescht abgelaufene Dateien und verwaiste Dateien ohne Metadaten-Eintrag."""
    now = time.time()
    with FILE_LOCK:
        meta = load_meta()
        changed = False
        for token, item in list(meta.items()):
            expires_at = item.get("expires_at", 0)
            if expires_at and now > expires_at:
                _remove_file(item.get("saved_name", ""))
                meta.pop(token, None)
                changed = True
        if changed:
            save_meta(meta)

        # Verwaiste Dateien (z.B. abgebrochene Uploads) nach 1 Stunde entfernen
        known = {item.get("saved_name") for item in meta.values()}
        for name in os.listdir(FILES_DIR):
            path = os.path.join(FILES_DIR, name)
            if name not in known and os.path.isfile(path) and now - os.path.getmtime(path) > 3600:
                _remove_file(name)


def background_cleanup_loop():
    while True:
        try:
            purge_expired_files()
        except Exception:
            pass
        time.sleep(300)  # alle 5 Minuten pruefen


threading.Thread(target=background_cleanup_loop, daemon=True).start()


def format_size(bytes_num: float) -> str:
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_num < 1024.0:
            return f"{bytes_num:.1f} {unit}"
        bytes_num /= 1024.0
    return f"{bytes_num:.1f} TB"


def _get_item(token: str) -> Dict[str, Any]:
    if not TOKEN_RE.fullmatch(token):
        raise HTTPException(status_code=404, detail="Datei nicht gefunden oder bereits abgelaufen.")
    item = load_meta().get(token)
    if not item or (item.get("expires_at") and time.time() > item["expires_at"]):
        raise HTTPException(status_code=404, detail="Datei nicht gefunden oder bereits abgelaufen.")
    return item


@app.post("/api/upload")
async def upload_file(
    file: UploadFile = File(...),
    expiry: str = Form("24h"),
    burn_after_read: str = Form("false")
):
    token = secrets.token_urlsafe(16)
    ext = os.path.splitext(file.filename or "")[1]
    saved_name = f"{token}{ext if EXT_RE.fullmatch(ext) else ''}"
    target_path = os.path.join(FILES_DIR, saved_name)

    # Datei streamend speichern (schont Arbeitsspeicher), Plattenzugriffe im Threadpool
    size = 0
    buffer = await run_in_threadpool(open, target_path, "wb")
    try:
        while chunk := await file.read(1024 * 1024):  # 1MB Chunks
            size += len(chunk)
            await run_in_threadpool(buffer.write, chunk)
    except Exception:
        buffer.close()
        _remove_file(saved_name)
        raise
    buffer.close()

    now = time.time()
    expires_at = int(now + TTL_MAP.get(expiry, 86400))
    is_burn = (burn_after_read.lower() == "true")

    with FILE_LOCK:
        meta = load_meta()
        meta[token] = {
            "original_name": file.filename or "file",
            "saved_name": saved_name,
            "size": size,
            "size_formatted": format_size(size),
            "content_type": file.content_type or "application/octet-stream",
            "uploaded_at": int(now),
            "expires_at": expires_at,
            "burn_after_read": is_burn,
            "downloads_count": 0
        }
        save_meta(meta)

    return {
        "success": True,
        "token": token,
        "filename": file.filename,
        "size": format_size(size),
        "expires_at": expires_at,
        "burn_after_read": is_burn
    }


@app.get("/api/file/{token}")
def get_file_info(token: str):
    item = _get_item(token)
    return {
        "success": True,
        "token": token,
        "filename": item["original_name"],
        "size": item["size_formatted"],
        "content_type": item["content_type"],
        "uploaded_at": item["uploaded_at"],
        "expires_at": item["expires_at"],
        "burn_after_read": item.get("burn_after_read", False),
        "downloads_count": item.get("downloads_count", 0)
    }


@app.get("/api/download/{token}")
def download_file(token: str, background_tasks: BackgroundTasks):
    with FILE_LOCK:
        item = _get_item(token)
        meta = load_meta()
        file_path = os.path.join(FILES_DIR, item["saved_name"])
        if not os.path.exists(file_path):
            meta.pop(token, None)
            save_meta(meta)
            raise HTTPException(status_code=404, detail="Datei existiert nicht mehr.")

        is_burn = item.get("burn_after_read", False)
        if is_burn:
            # Sofort aus den Metadaten entfernen -> ein zweiter Abruf ist nicht mehr moeglich.
            # Die Datei selbst wird erst nach dem Senden geloescht (laufender Download bleibt intakt).
            meta.pop(token, None)
            background_tasks.add_task(_remove_file, item["saved_name"])
        else:
            meta[token]["downloads_count"] = item.get("downloads_count", 0) + 1
        save_meta(meta)

    return FileResponse(
        file_path,
        filename=item["original_name"],
        media_type=item["content_type"]
    )


STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def serve_index():
    index_file = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"status": "QR-Drop API online"}


@app.get("/d/{token}")
def serve_download_page(token: str):
    dl_file = os.path.join(STATIC_DIR, "download.html")
    if os.path.exists(dl_file):
        return FileResponse(dl_file)
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))

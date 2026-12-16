import os
import time
import json
import hmac
import hashlib
import urllib.parse
from typing import Dict, Any, List, Optional
import requests

SPOT_TESTNET_BASE_URL = "https://testnet.binance.vision"
SPOT_MAINNET_BASE_URL = "https://api.binance.com"
FUTURES_TESTNET_BASE_URL = "https://testnet.binancefuture.com"
FUTURES_MAINNET_BASE_URL = "https://fapi.binance.com"

def _data_cfg_path() -> str:
    """Pfad der persistenten Bot-Config (Docker-Volume). Hier landen auch die im Dashboard gespeicherten API-Keys."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "bot_config.json")


def _usable(value: Any) -> str:
    """Echten Wert zurueckgeben; leere Werte und Platzhalter (DEIN_...) gelten als nicht gesetzt."""
    v = str(value or "").strip()
    return "" if not v or v.upper().startswith("DEIN_") else v


def get_trading_mode() -> str:
    """Ermittelt den aktuellen Handelsmodus (SPOT oder FUTURES)."""
    cfg_path = _data_cfg_path()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                mode = str(data.get("trading_mode", "SPOT")).upper()
                if mode in ["SPOT", "FUTURES"]:
                    return mode
        except Exception:
            pass
    return os.environ.get("TRADING_MODE", "SPOT").upper()

def get_env_config() -> Dict[str, str]:
    """Liest Umgebungsvariablen aus .env, .env.example, data/ oder Binance.txt ein."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(current_dir, ".env"),
        os.path.join(current_dir, "..", ".env"),
        os.path.join(current_dir, "data", ".env"),
        os.path.join(current_dir, ".env.example"),
        os.path.join(current_dir, "..", ".env.example"),
    ]
    env_vars = {}
    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            clean_k = k.strip()
                            clean_v = v.strip().strip('"').strip("'")
                            if clean_k not in env_vars or (env_vars[clean_k].startswith("DEIN_") and not clean_v.startswith("DEIN_")):
                                env_vars[clean_k] = clean_v
            except Exception:
                pass

    # Echte Umgebungsvariablen (Docker env_file) haben Vorrang vor Dateien.
    # Im Container liegt backend/.env nicht mehr im Image (.dockerignore).
    for k, v in os.environ.items():
        if k.startswith(("BINANCE_", "AUTH_", "TELEGRAM_")) and v.strip() and not v.strip().startswith("DEIN_"):
            env_vars[k] = v.strip()

    # Fallback: Binance.txt pruefen falls in .env keine Keys stehen
    txt_candidates = [
        os.path.join(current_dir, "..", "Binance.txt"),
        os.path.join(current_dir, "Binance.txt"),
        os.path.join(current_dir, "data", "Binance.txt")
    ]
    for txt_path in txt_candidates:
        if os.path.exists(txt_path):
            try:
                with open(txt_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("Public:"):
                            pub = line.split(":", 1)[1].strip()
                            if pub and not env_vars.get("BINANCE_TESTNET_API_KEY"):
                                env_vars["BINANCE_TESTNET_API_KEY"] = pub
                            if pub and not env_vars.get("BINANCE_API_KEY"):
                                env_vars["BINANCE_API_KEY"] = pub
                        elif line.startswith("SecretKey:"):
                            sec = line.split(":", 1)[1].strip()
                            if sec and not env_vars.get("BINANCE_TESTNET_API_SECRET"):
                                env_vars["BINANCE_TESTNET_API_SECRET"] = sec
                            if sec and not env_vars.get("BINANCE_API_SECRET"):
                                env_vars["BINANCE_API_SECRET"] = sec
            except Exception:
                pass

    return env_vars

def is_testnet_mode() -> bool:
    """Prueft ob der Bot im Testnet-Modus laeuft."""
    # Erst bot_config.json pruefen falls dort hinterlegt
    cfg_path = _data_cfg_path()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if "is_testnet" in data:
                    return bool(data["is_testnet"])
        except Exception:
            pass
    cfg = get_env_config()
    val = str(os.environ.get("BINANCE_USE_TESTNET", cfg.get("BINANCE_USE_TESTNET", "true"))).lower()
    return val in ["true", "1", "yes"]

def get_base_url() -> str:
    """Liefert die passende Binance Basis-URL (Spot vs. Futures / Testnet vs. Echtgeld)."""
    mode = get_trading_mode()
    testnet = is_testnet_mode()
    if mode == "SPOT":
        return SPOT_TESTNET_BASE_URL if testnet else SPOT_MAINNET_BASE_URL
    else:
        return FUTURES_TESTNET_BASE_URL if testnet else FUTURES_MAINNET_BASE_URL

def get_api_credentials() -> Dict[str, Any]:
    """Gibt API Key und Secret passend zum Modus (Testnet vs. Echtgeld) zurueck.

    Es wird immer ein vollstaendiges Paar gewaehlt (nie Key aus einer und Secret aus einer anderen Quelle).
    Reihenfolge: Umgebungsvariablen (Docker env_file) -> .env-Dateien -> im Dashboard gespeicherte Keys
    (data/bot_config.json). Platzhalter wie DEIN_API_KEY_HIER_EINTRAGEN zaehlen als nicht gesetzt und
    blockieren die gespeicherten Keys nicht mehr.
    """
    cfg = get_env_config()
    testnet = is_testnet_mode()
    key_name, secret_name = (("BINANCE_TESTNET_API_KEY", "BINANCE_TESTNET_API_SECRET") if testnet
                             else ("BINANCE_API_KEY", "BINANCE_API_SECRET"))

    saved: Dict[str, Any] = {}
    data_cfg_path = _data_cfg_path()
    if os.path.exists(data_cfg_path):
        try:
            with open(data_cfg_path, "r", encoding="utf-8") as f:
                saved = json.load(f)
        except Exception:
            saved = {}
    saved_key_name, saved_secret_name = (("binance_testnet_api_key", "binance_testnet_api_secret") if testnet
                                         else ("binance_api_key", "binance_api_secret"))

    candidates = [
        (os.environ.get(key_name), os.environ.get(secret_name)),
        (cfg.get(key_name), cfg.get(secret_name)),
        (saved.get(saved_key_name), saved.get(saved_secret_name)),
    ]
    api_key, api_secret = "", ""
    for key, secret in candidates:
        if _usable(key) and _usable(secret):
            api_key, api_secret = _usable(key), _usable(secret)
            break

    return {
        "api_key": api_key,
        "api_secret": api_secret,
        "is_testnet": testnet,
        "is_configured": bool(api_key and api_secret)
    }

def save_api_credentials(api_key: str, api_secret: str, is_testnet: bool = True, trading_mode: str = "SPOT") -> Dict[str, Any]:
    """Speichert neue API-Zugangsdaten dauerhaft in data/bot_config.json."""
    data_cfg_path = _data_cfg_path()
    os.makedirs(os.path.dirname(data_cfg_path), exist_ok=True)
    cfg = {}
    if os.path.exists(data_cfg_path):
        try:
            with open(data_cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}

    clean_key = api_key.strip()
    clean_secret = api_secret.strip()
    mode = trading_mode.strip().upper()
    if mode not in ["SPOT", "FUTURES"]:
        mode = "SPOT"

    cfg["trading_mode"] = mode
    cfg["is_testnet"] = is_testnet

    if is_testnet:
        cfg["binance_testnet_api_key"] = clean_key
        cfg["binance_testnet_api_secret"] = clean_secret
        os.environ["BINANCE_USE_TESTNET"] = "true"
        os.environ["BINANCE_TESTNET_API_KEY"] = clean_key
        os.environ["BINANCE_TESTNET_API_SECRET"] = clean_secret
    else:
        cfg["binance_api_key"] = clean_key
        cfg["binance_api_secret"] = clean_secret
        os.environ["BINANCE_USE_TESTNET"] = "false"
        os.environ["BINANCE_API_KEY"] = clean_key
        os.environ["BINANCE_API_SECRET"] = clean_secret

    os.environ["TRADING_MODE"] = mode

    with open(data_cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

    invalidate_balance_cache()
    return get_api_credentials()

def get_masked_api_credentials() -> Dict[str, Any]:
    """Liefert den Sicherheits-Status ohne Herausgabe des Secret-Keys."""
    creds = get_api_credentials()
    key = creds.get("api_key", "")
    masked = f"{key[:6]}...{key[-4:]}" if len(key) >= 10 else ("Konfiguriert" if key else "Nicht hinterlegt")
    return {
        "is_configured": creds.get("is_configured", False),
        "is_testnet": creds.get("is_testnet", True),
        "trading_mode": get_trading_mode(),
        "masked_key": masked
    }

def format_order_quantity(symbol: str, raw_qty: float) -> float:
    """Rundet die Ordermenge exakt gemaess verifizierter Binance Lot-Size-Spezifikation."""
    sym = symbol.upper().strip()
    if not sym.endswith("USDT") and not sym.endswith("BUSD"):
        sym = f"{sym}USDT"

    if sym == "BTCUSDT":
        return round(raw_qty, 4)
    elif sym in ["ETHUSDT", "BNBUSDT", "SOLUSDT"]:
        return round(raw_qty, 3)
    elif sym in ["LINKUSDT", "AVAXUSDT"]:
        return round(raw_qty, 2)
    elif sym in ["SUIUSDT", "NEARUSDT", "ADAUSDT", "XRPUSDT"]:
        return round(raw_qty, 1)
    elif sym in ["DOGEUSDT", "PEPEUSDT"]:
        return float(int(raw_qty))
    else:
        return round(raw_qty, 2)

def sign_params(params: Dict[str, Any], secret: str) -> Dict[str, Any]:
    """Signiert Parameter mit HMAC-SHA256 gemaess Binance API Spezifikation."""
    signed_params = dict(params)
    signed_params["recvWindow"] = 60000
    signed_params["timestamp"] = int(time.time() * 1000)
    query_string = urllib.parse.urlencode(signed_params)
    signature = hmac.new(
        secret.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    signed_params["signature"] = signature
    return signed_params

def binance_signed_request(
    method: str,
    endpoint: str,
    params: Optional[Dict[str, Any]] = None,
    proxies: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    """Fuehrt einen signierten Request gegen die Binance API aus."""
    creds = get_api_credentials()
    mode = get_trading_mode()
    base_name = f"{'Testnet' if creds.get('is_testnet') else 'Echtgeld'} ({mode})"

    if not creds["is_configured"]:
        return {
            "success": False,
            "error": f"Binance {base_name} API Key oder Secret fehlt. Bitte in backend/.env eintragen."
        }

    api_key = creds["api_key"]
    api_secret = creds["api_secret"]

    headers = {
        "X-MBX-APIKEY": api_key,
        "User-Agent": "CryptoAnalyzer-Agent/1.0"
    }

    url = f"{get_base_url()}{endpoint}"
    req_params = sign_params(params or {}, api_secret)

    try:
        if method.upper() == "GET":
            res = requests.get(url, headers=headers, params=req_params, proxies=proxies, timeout=10)
        elif method.upper() == "POST":
            res = requests.post(url, headers=headers, params=req_params, proxies=proxies, timeout=10)
        elif method.upper() == "DELETE":
            res = requests.delete(url, headers=headers, params=req_params, proxies=proxies, timeout=10)
        else:
            return {"success": False, "error": f"Nicht unterstuetzte HTTP-Methode: {method}"}

        data = res.json()
        if res.status_code >= 400:
            err_msg = data.get("msg", str(data))
            return {"success": False, "error": f"Binance {base_name} Fehler ({res.status_code}): {err_msg}"}

        return {"success": True, "data": data}
    except Exception as e:
        return {"success": False, "error": f"Netzwerkfehler zu Binance ({base_name}): {str(e)}"}

BALANCE_CACHE = {
    "timestamp": 0,
    "data": None
}

def invalidate_balance_cache():
    BALANCE_CACHE["timestamp"] = 0
    BALANCE_CACHE["data"] = None

def get_account_balance(proxies: Optional[Dict[str, str]] = None, force_refresh: bool = False) -> Dict[str, Any]:
    """Ruft Kontostand und freie Mittel ab (mit 4s Cache fuer blitzschnelle Ladezeiten)."""
    now = time.time()
    if not force_refresh and BALANCE_CACHE["data"] and (now - BALANCE_CACHE["timestamp"] < 4.0):
        return BALANCE_CACHE["data"]

    mode = get_trading_mode()
    if mode == "SPOT":
        endpoint = "/api/v3/account"
    else:
        endpoint = "/fapi/v2/balance"

    res = binance_signed_request("GET", endpoint, proxies=proxies)
    if not res.get("success"):
        if BALANCE_CACHE["data"]:
            return BALANCE_CACHE["data"]
        return res

    data = res.get("data", {})
    active_balances = []
    usdt_free = 0.0

    if mode == "SPOT":
        raw_balances = data.get("balances", [])
        for b in raw_balances:
            free = float(b.get("free", 0))
            locked = float(b.get("locked", 0))
            total = free + locked
            asset = b.get("asset", "")
            if total > 0.0000001:
                active_balances.append({
                    "asset": asset,
                    "free": free,
                    "locked": locked,
                    "total": total
                })
                if asset == "USDT":
                    usdt_free = free
    else:
        raw_balances = data if isinstance(data, list) else data.get("balances", [])
        for b in raw_balances:
            free = float(b.get("availableBalance", b.get("free", 0)))
            total = float(b.get("balance", b.get("total", 0)))
            locked = total - free if total >= free else 0.0
            asset = b.get("asset", "")
            if total > 0.0000001:
                active_balances.append({
                    "asset": asset,
                    "free": free,
                    "locked": locked,
                    "total": total
                })
                if asset == "USDT":
                    usdt_free = free

    result = {
        "success": True,
        "can_trade": True,
        "usdt_free": usdt_free,
        "balances": active_balances,
        "account_type": mode
    }
    BALANCE_CACHE["timestamp"] = now
    BALANCE_CACHE["data"] = result
    return result

def set_leverage(symbol: str, leverage: int, proxies: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Stellt den Hebel im Futures-Modus ein."""
    if get_trading_mode() != "FUTURES":
        return {"success": True, "message": "Im Spot-Modus ist kein Hebel erforderlich."}
    sym = symbol.upper().strip()
    if not sym.endswith("USDT") and not sym.endswith("BUSD"):
        sym += "USDT"
    params = {"symbol": sym, "leverage": leverage}
    return binance_signed_request("POST", "/fapi/v1/leverage", params=params, proxies=proxies)

def set_margin_type(symbol: str, margin_type: str = "ISOLATED", proxies: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Stellt den Margin-Typ im Futures-Modus ein."""
    if get_trading_mode() != "FUTURES":
        return {"success": True, "message": "Im Spot-Modus ist kein Margin-Typ erforderlich."}
    sym = symbol.upper().strip()
    if not sym.endswith("USDT") and not sym.endswith("BUSD"):
        sym += "USDT"
    params = {"symbol": sym, "marginType": margin_type}
    return binance_signed_request("POST", "/fapi/v1/marginType", params=params, proxies=proxies)

def create_order(
    symbol: str,
    side: str,
    order_type: str = "MARKET",
    quantity: Optional[float] = None,
    quote_order_qty: Optional[float] = None,
    price: Optional[float] = None,
    reduce_only: bool = False,
    proxies: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    """Erstellt eine Kauf- oder Verkaufsorder im Spot- oder Futures-Modus."""
    invalidate_balance_cache()
    sym = symbol.upper().strip()
    if not sym.endswith("USDT") and not sym.endswith("BUSD"):
        sym = f"{sym}USDT"

    mode = get_trading_mode()

    if mode == "SPOT":
        endpoint = "/api/v3/order"
        params: Dict[str, Any] = {
            "symbol": sym,
            "side": side.upper(),
            "type": order_type.upper()
        }
        if order_type.upper() == "MARKET":
            if side.upper() == "BUY" and quote_order_qty and quote_order_qty > 0:
                params["quoteOrderQty"] = round(quote_order_qty, 2)
            elif quantity and quantity > 0:
                params["quantity"] = format_order_quantity(sym, quantity)
            elif quote_order_qty and quote_order_qty > 0:
                params["quoteOrderQty"] = round(quote_order_qty, 2)
            else:
                return {"success": False, "error": "Fuer Spot MARKET Orders ist quantity oder quote_order_qty erforderlich."}
        elif order_type.upper() == "LIMIT":
            if not price or price <= 0:
                return {"success": False, "error": "Fuer LIMIT Orders ist ein gueltiger Preis erforderlich."}
            if not quantity or quantity <= 0:
                return {"success": False, "error": "Fuer LIMIT Orders muss eine Menge angegeben werden."}
            params["price"] = price
            params["quantity"] = format_order_quantity(sym, quantity)
            params["timeInForce"] = "GTC"
    else:
        endpoint = "/fapi/v1/order"
        params = {
            "symbol": sym,
            "side": side.upper(),
            "type": order_type.upper()
        }
        if reduce_only:
            params["reduceOnly"] = "true"

        if order_type.upper() == "MARKET":
            if quantity and quantity > 0:
                params["quantity"] = format_order_quantity(sym, quantity)
            else:
                return {"success": False, "error": "Fuer Futures MARKET Orders ist quantity zwingend."}
        elif order_type.upper() == "LIMIT":
            if not price or price <= 0:
                return {"success": False, "error": "Fuer LIMIT Orders ist ein gueltiger Preis erforderlich."}
            if not quantity or quantity <= 0:
                return {"success": False, "error": "Fuer LIMIT Orders muss eine Menge angegeben werden."}
            params["price"] = price
            params["quantity"] = format_order_quantity(sym, quantity)
            params["timeInForce"] = "GTC"

    res = binance_signed_request("POST", endpoint, params=params, proxies=proxies)
    return res

def get_open_orders(symbol: Optional[str] = None, proxies: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Ruft aktive offene Orders ab."""
    mode = get_trading_mode()
    endpoint = "/api/v3/openOrders" if mode == "SPOT" else "/fapi/v1/openOrders"
    params = {}
    if symbol:
        sym = symbol.upper().strip()
        if not sym.endswith("USDT") and not sym.endswith("BUSD"):
            sym = f"{sym}USDT"
        params["symbol"] = sym

    return binance_signed_request("GET", endpoint, params=params, proxies=proxies)

def cancel_order(symbol: str, order_id: int, proxies: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Storniert eine offene Order."""
    mode = get_trading_mode()
    endpoint = "/api/v3/order" if mode == "SPOT" else "/fapi/v1/order"
    sym = symbol.upper().strip()
    if not sym.endswith("USDT") and not sym.endswith("BUSD"):
        sym = f"{sym}USDT"

    params = {
        "symbol": sym,
        "orderId": order_id
    }
    return binance_signed_request("DELETE", endpoint, params=params, proxies=proxies)

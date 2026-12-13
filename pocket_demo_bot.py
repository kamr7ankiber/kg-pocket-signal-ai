"""USDCAD OTC monitor. OTCFeed oxunur; hesaba qoşulmur və əməliyyat açmır."""
import threading
from datetime import datetime, timezone
from main import ASSETS, analyse, find_po_symbol, get_symbols

_lock = threading.RLock()
_stop = threading.Event()
_thread = None
_state = {"running": False, "connected": False, "assets": {
    key: {"label": label, "symbol": None, "price": None, "signal": "WAIT", "details": "Gözlənilir", "updated": None}
    for key, label in ASSETS.items()}, "message": "Monitor başladılmayıb"}

def get_status():
    with _lock:
        return {"running": _state["running"], "connected": _state["connected"],
                "assets": {k: dict(v) for k, v in _state["assets"].items()}, "message": _state["message"]}

def _run():
    try:
        symbols = get_symbols()
        resolved = {key: find_po_symbol(symbols, key) for key in ASSETS}
        with _lock:
            for key, symbol in resolved.items(): _state["assets"][key]["symbol"] = symbol
            _state["connected"] = True
            _state["message"] = "OTCFeed bağlantısı quruldu. USD/CAD OTC analiz edilir."
        while not _stop.is_set():
            for key, symbol in resolved.items():
                if _stop.is_set(): break
                try:
                    result, error = analyse(symbol)
                    now = datetime.now(timezone.utc).isoformat()
                    with _lock:
                        row = _state["assets"][key]
                        row["updated"] = now
                        if error:
                            row["signal"] = "WAIT"; row["details"] = error
                        elif result:
                            row["signal"], row["details"] = result[0] or "WAIT", result[1]
                            for line in result[1].splitlines():
                                if "Son bağlanmış qiymət:" in line:
                                    row["price"] = line.split("Son bağlanmış qiymət:", 1)[1].strip(); break
                        _state["message"] = row["label"] + ": analiz yeniləndi."
                except Exception as exc:
                    with _lock:
                        _state["assets"][key]["signal"] = "WAIT"
                        _state["assets"][key]["details"] = f"Məlumat xətası: {type(exc).__name__}: {exc}"
                        _state["message"] = "OTCFeed məlumatı alınmadı; WAIT."
            _stop.wait(15)
    except Exception as exc:
        with _lock: _state["message"] = f"Monitor xətası: {type(exc).__name__}: {exc}"
    finally:
        with _lock: _state["running"] = False; _state["connected"] = False

def start_bot():
    global _thread
    with _lock:
        if _state["running"]: return {"ok": True, "message": "Monitor artıq işləyir.", "state": get_status()}
        _stop.clear()
        for row in _state["assets"].values(): row.update({"price": None, "signal": "WAIT", "details": "Analiz gözlənilir", "updated": None})
        _state.update({"running": True, "connected": False, "message": "OTCFeed bağlantısı qurulur..."})
        _thread = threading.Thread(target=_run, name="otcfeed-signals", daemon=True); _thread.start()
        return {"ok": True, "message": "Siqnal monitoru başladılır.", "state": get_status()}

def stop_bot():
    if not get_status()["running"]: return {"ok": True, "message": "Monitor işləmir.", "state": get_status()}
    _stop.set()
    with _lock: _state["message"] = "Dayandırma əmri göndərildi..."
    return {"ok": True, "message": "Dayandırma əmri göndərildi.", "state": get_status()}

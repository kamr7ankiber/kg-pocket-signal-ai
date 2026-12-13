"""Pocket Option OTC demo-only bot.

The SSID is read from PO_DEMO_SSID and is never stored in source control.
Trading is blocked unless the library confirms the session is a demo account.
"""
import asyncio
import csv
import inspect
import os
import threading
import time
from datetime import datetime, timezone

ASSET = "USDCAD_otc"
HOLD_SECONDS = 10
STAKE = 1.0
MAX_TRADES = 300
LOG_PATH = os.getenv("PO_RESULTS_PATH", "otc_results.csv")

_lock = threading.RLock()
_stop_event = threading.Event()
_thread = None
_state = {
    "running": False, "connected": False, "demo_verified": False,
    "asset": ASSET, "balance": None, "payout": None, "price": None,
    "signal": "WAIT", "trades": 0, "wins": 0, "losses": 0, "draws": 0,
    "profit": 0.0, "win_rate": None, "last_result": "Hələ əməliyyat yoxdur",
    "message": "Bot başladılmayıb", "updated": None
}


async def maybe_await(value):
    return await value if inspect.isawaitable(value) else value


def close_of(candle):
    if isinstance(candle, dict):
        value = candle.get("close", candle.get("price"))
    else:
        value = getattr(candle, "close", getattr(candle, "price", None))
    if value is None:
        raise ValueError("Şamda close/price yoxdur")
    return float(value)


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    result = values[0]
    for value in values[1:]:
        result = value * alpha + result * (1 - alpha)
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [b - a for a, b in zip(values[-period-1:-1], values[-period:])]
    gains = sum(x for x in changes if x > 0) / period
    losses = -sum(x for x in changes if x < 0) / period
    if losses == 0:
        return 100.0 if gains else 50.0
    return 100.0 - 100.0 / (1.0 + gains / losses)


def signal(prices):
    if len(prices) < 30:
        return None
    values = list(prices)
    fast, slow, momentum = ema(values[-5:], 5), ema(values[-20:], 20), rsi(values)
    if fast is None or slow is None or momentum is None:
        return None
    if fast > slow and momentum < 70:
        return "UP"
    if fast < slow and momentum > 30:
        return "DOWN"
    return None


def _snapshot():
    with _lock:
        total = _state["wins"] + _state["losses"]
        _state["win_rate"] = round(_state["wins"] / total * 100, 1) if total else None
        return dict(_state)


def get_status():
    return _snapshot()


def _write_result(writer, handle, direction, result, profit):
    with _lock:
        _state["trades"] += 1
        if result == "win":
            _state["wins"] += 1
        elif result == "loss":
            _state["losses"] += 1
        else:
            _state["draws"] += 1
        _state["profit"] += profit
        _state["last_result"] = f"{result.upper()} · {direction} · {profit:+.2f}"
        _state["updated"] = datetime.now(timezone.utc).isoformat()
        total = _state["wins"] + _state["losses"]
        _state["win_rate"] = round(_state["wins"] / total * 100, 1) if total else None
        balance = _state["balance"]
    writer.writerow([datetime.now(timezone.utc).isoformat(), ASSET, direction, result, f"{profit:.2f}", balance])
    handle.flush()


async def _trade(client, direction, writer, handle):
    with _lock:
        _state["signal"] = direction
        _state["message"] = f"{direction} demo əməliyyatı açılır"
    try:
        if direction == "UP":
            trade_id, _deal = await client.buy(ASSET, STAKE, HOLD_SECONDS)
        else:
            trade_id, _deal = await client.sell(ASSET, STAKE, HOLD_SECONDS)
        result_obj = await client.check_win(trade_id, timeout_seconds=HOLD_SECONDS + 45)
        if isinstance(result_obj, dict):
            result = str(result_obj.get("result", "")).lower()
            profit = float(result_obj.get("profit", 0) or 0)
        else:
            result = str(getattr(result_obj, "result", result_obj)).lower()
            profit = float(getattr(result_obj, "profit", 0) or 0)
        if result not in ("win", "loss", "draw"):
            result = "win" if profit > 0 else "loss" if profit < 0 else "draw"
        _write_result(writer, handle, direction, result, profit)
        with _lock:
            _state["message"] = "Demo əməliyyatı tamamlandı"
    except Exception as exc:
        with _lock:
            _state["message"] = f"Əməliyyat xətası: {type(exc).__name__}: {exc}"
    finally:
        with _lock:
            _state["signal"] = "WAIT"


async def _run():
    ssid = os.getenv("PO_DEMO_SSID", "").strip()
    if not ssid:
        raise RuntimeError("PO_DEMO_SSID Railway dəyişəni əlavə edilməyib.")
    from BinaryOptionsToolsV2.pocketoption import PocketOptionAsync

    client = PocketOptionAsync(ssid=ssid)
    handle = None
    try:
        await asyncio.sleep(5)
        await maybe_await(client.wait_for_assets())
        demo_flag = await maybe_await(client.is_demo())
        if demo_flag is not True:
            raise RuntimeError("Demo hesab təsdiqlənmədi. Təhlükəsizlik üçün bot dayandırıldı.")
        with _lock:
            _state["demo_verified"] = True
            _state["connected"] = True
            _state["balance"] = await maybe_await(client.balance())
            _state["message"] = "Demo hesab təsdiqləndi; bazar axını gözlənilir."
        try:
            payout = await maybe_await(client.payout(ASSET))
            with _lock:
                _state["payout"] = payout
        except Exception:
            pass

        file_exists = os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 0
        handle = open(LOG_PATH, "a", newline="", encoding="utf-8")
        writer = csv.writer(handle)
        if not file_exists:
            writer.writerow(["time_utc", "asset", "direction", "result", "profit", "demo_balance"])

        prices = []
        stream = await maybe_await(client.subscribe_symbol(ASSET))
        async for candle in stream:
            if _stop_event.is_set():
                break
            try:
                price = close_of(candle)
            except Exception:
                continue
            prices.append(price)
            if len(prices) > 60:
                prices.pop(0)
            with _lock:
                _state["price"] = price
                _state["updated"] = datetime.now(timezone.utc).isoformat()
            if _snapshot()["trades"] >= MAX_TRADES:
                with _lock:
                    _state["message"] = f"{MAX_TRADES} əməliyyat limiti tamamlandı."
                break
            direction = signal(prices)
            if direction and not _stop_event.is_set():
                await _trade(client, direction, writer, handle)
                try:
                    with _lock:
                        _state["balance"] = await maybe_await(client.balance())
                except Exception:
                    pass
        with _lock:
            if _state["trades"] >= MAX_TRADES:
                _state["message"] = "300 əməliyyat limiti tamamlandı."
            elif _stop_event.is_set():
                _state["message"] = "Bot istifadəçi tərəfindən dayandırıldı."
    finally:
        if handle:
            handle.close()
        try:
            await maybe_await(client.shutdown())
        except Exception:
            pass


def _worker():
    try:
        asyncio.run(_run())
    except Exception as exc:
        with _lock:
            _state["message"] = f"Bot dayandı: {type(exc).__name__}: {exc}"
    finally:
        with _lock:
            _state["running"] = False
            _state["connected"] = False
            _state["signal"] = "WAIT"
            _state["updated"] = datetime.now(timezone.utc).isoformat()


def start_bot():
    global _thread
    with _lock:
        if _state["running"]:
            return {"ok": True, "message": "Bot artıq işləyir.", "state": dict(_state)}
        if not os.getenv("PO_DEMO_SSID", "").strip():
            return {"ok": False, "error": "Railway Variables bölməsində PO_DEMO_SSID əlavə edilməyib."}
        _stop_event.clear()
        _state.update({
            "running": True, "connected": False, "demo_verified": False,
            "message": "Pocket Option bağlantısı qurulur..."
        })
        _thread = threading.Thread(target=_worker, name="pocket-option-demo", daemon=True)
        _thread.start()
        return {"ok": True, "message": "Demo bot başladılır.", "state": dict(_state)}


def stop_bot():
    if not _snapshot()["running"]:
        return {"ok": True, "message": "Bot hazırda işləmir.", "state": get_status()}
    _stop_event.set()
    with _lock:
        _state["message"] = "Dayandırma əmri göndərildi; açıq əməliyyatın nəticəsi gözlənilir."
    return {"ok": True, "message": "Dayandırma əmri göndərildi.", "state": get_status()}

"""10 saniyəlik BTC/USDT paper-trading paneli.
Yalnız virtual nəticələr üçündür; real əməliyyat açmır.
"""
import csv
import json
import os
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime, timezone

SYMBOL = "BTCUSDT"
PAYOUT = 0.85
STAKE = 1.0
HOLD_SECONDS = 10
PRICE_URL = "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT"
LOCK = threading.Lock()
PRICES = deque(maxlen=60)
STATE = {"wins": 0, "losses": 0, "ties": 0, "balance": 0.0, "trade": None, "last": "Hələ nəticə yoxdur", "updated": None}
LOG_PATH = os.getenv("PAPER_LOG_PATH", "panel_results.csv")


def get_price():
    request = urllib.request.Request(PRICE_URL, headers={"User-Agent": "KG-Paper-Signal-Panel/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        data = json.loads(response.read().decode("utf-8"))
    price = float(data["price"])
    if price <= 0:
        raise ValueError("Binance etibarsız qiymət qaytardı")
    return price


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    value = sum(values[:period]) / period
    for item in values[period:]:
        value = alpha * item + (1 - alpha) * value
    return value


def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain else 50.0
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def make_signal():
    if len(PRICES) < 30:
        return None, 0, None
    values = list(PRICES)
    fast = ema(values[-20:], 5)
    slow = ema(values[-30:], 20)
    momentum = rsi(values, 14)
    if fast is None or slow is None or momentum is None or slow == 0:
        return None, 0, momentum
    strength = min(100, int(abs(fast - slow) / slow * 200000))
    if fast > slow and momentum < 70:
        return "UP", strength, momentum
    if fast < slow and momentum > 30:
        return "DOWN", strength, momentum
    return None, strength, momentum


def append_result(trade, exit_price, result, balance):
    exists = os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 0
    with open(LOG_PATH, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if not exists:
            writer.writerow(["time_utc", "symbol", "direction", "entry", "exit", "result", "virtual_balance"])
        writer.writerow([
            datetime.now(timezone.utc).isoformat(), SYMBOL, trade["direction"],
            f'{trade["entry"]:.8f}', f"{exit_price:.8f}", result, f"{balance:.2f}"
        ])


def update_panel():
    price = get_price()
    now = time.time()
    with LOCK:
        PRICES.append(price)
        direction, strength, momentum = make_signal()
        trade = STATE["trade"]
        if trade and now >= trade["expires_at"]:
            if price == trade["entry"]:
                result = "TIE"
                STATE["ties"] += 1
            elif (trade["direction"] == "UP") == (price > trade["entry"]):
                result = "WIN"
                STATE["wins"] += 1
                STATE["balance"] += STAKE * PAYOUT
            else:
                result = "LOSS"
                STATE["losses"] += 1
                STATE["balance"] -= STAKE
            append_result(trade, price, result, STATE["balance"])
            STATE["last"] = f"{result} · {trade['direction']} · giriş {trade['entry']:.2f} → çıxış {price:.2f}"
            STATE["trade"] = None
        if STATE["trade"] is None and direction and strength >= 15:
            STATE["trade"] = {"direction": direction, "entry": price, "expires_at": now + HOLD_SECONDS}
        active = STATE["trade"]
        remaining = max(0, int(active["expires_at"] - now + 0.999)) if active else 0
        total = STATE["wins"] + STATE["losses"]
        win_rate = round(STATE["wins"] / total * 100, 1) if total else None
        return {
            "ok": True, "symbol": SYMBOL, "price": price, "direction": direction or "WAIT",
            "strength": strength, "rsi": round(momentum, 1) if momentum is not None else None,
            "trade": ({"direction": active["direction"], "entry": active["entry"], "remaining": remaining} if active else None),
            "wins": STATE["wins"], "losses": STATE["losses"], "ties": STATE["ties"],
            "total": total + STATE["ties"], "win_rate": win_rate,
            "balance": round(STATE["balance"], 2), "last": STATE["last"],
            "updated": datetime.now(timezone.utc).isoformat(),
            "note": "Paper trading · real pul yoxdur · 10 saniyəlik nəticə · siqnal gücü ehtimal faizi deyil"
        }

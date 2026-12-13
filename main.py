import os
import json
import logging
import urllib.parse
import urllib.request
from datetime import datetime, timezone

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)

OTCFEED_KEY = os.getenv("OTCFEED_API_KEY")
BASE_URL = "https://otcfeed.com"

ASSETS = {
    "USDCAD_otc": "USD/CAD OTC",
}


def api_get(path, params=None):
    query = urllib.parse.urlencode(params or {})
    url = f"{BASE_URL}{path}" + (f"?{query}" if query else "")
    headers = {"Accept": "application/json", "User-Agent": "KG-Pocket-Signal-AI/3.0"}
    if OTCFEED_KEY:
        headers["Authorization"] = f"Bearer {OTCFEED_KEY}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=18) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if isinstance(payload, dict) and payload.get("ok") is False:
        raise RuntimeError(payload.get("error", "OTCFeed sorğunu qəbul etmədi"))
    return payload


def get_symbols():
    data = api_get("/v1/symbols")
    return data.get("symbols", []) if isinstance(data, dict) else []


def find_po_symbol(symbols, wanted):
    matches = []
    for item in symbols:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol", "")).strip()
        broker = str(item.get("broker", "")).lower().replace("_", "").replace(" ", "")
        is_po = broker in ("pocketoption", "pocketoptionotc", "po") or symbol.lower().startswith("po.")
        if is_po and symbol.lower().endswith(wanted.lower()):
            matches.append(symbol)
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise RuntimeError(f"Pocket Option kataloqunda {wanted} tapılmadı.")
    raise RuntimeError(f"{wanted} üçün bir neçə Pocket Option simvolu tapıldı.")


def candle_timestamp(value):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1 - alpha) * result
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(v, 0.0) for v in changes]
    losses = [max(-v, 0.0) for v in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain else 50.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def macd(values):
    if len(values) < 40:
        return None, None
    line = []
    for i in range(26, len(values) + 1):
        window = values[:i]
        line.append(ema(window, 12) - ema(window, 26))
    signal = ema(line, 9)
    return (line[-1], line[-1] - signal) if signal is not None else (None, None)


def true_ranges(candles):
    result = []
    for i, c in enumerate(candles):
        high, low = float(c["high"]), float(c["low"])
        prev_close = float(candles[i - 1]["close"]) if i else float(c["close"])
        result.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    return result


def atr(candles, period=14):
    values = true_ranges(candles)
    if len(values) < period:
        return None
    value = sum(values[:period]) / period
    for item in values[period:]:
        value = (value * (period - 1) + item) / period
    return value


def adx(candles, period=14):
    if len(candles) < period * 2 + 1:
        return None
    trs, plus_dm, minus_dm = [], [], []
    for i in range(1, len(candles)):
        cur, prev = candles[i], candles[i - 1]
        up = float(cur["high"]) - float(prev["high"])
        down = float(prev["low"]) - float(cur["low"])
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        trs.append(max(
            float(cur["high"]) - float(cur["low"]),
            abs(float(cur["high"]) - float(prev["close"])),
            abs(float(cur["low"]) - float(prev["close"])),
        ))
    dx = []
    for end in range(period, len(trs) + 1):
        tr_sum = sum(trs[end - period:end])
        if tr_sum <= 0:
            dx.append(0.0)
            continue
        pdi = 100 * sum(plus_dm[end - period:end]) / tr_sum
        mdi = 100 * sum(minus_dm[end - period:end]) / tr_sum
        denom = pdi + mdi
        dx.append(100 * abs(pdi - mdi) / denom if denom else 0.0)
    return sum(dx[-period:]) / min(period, len(dx)) if dx else None


def bollinger(values, period=20, deviations=2):
    if len(values) < period:
        return None
    window = values[-period:]
    mean = sum(window) / period
    variance = sum((x - mean) ** 2 for x in window) / period
    sd = variance ** 0.5
    return mean, mean + deviations * sd, mean - deviations * sd


def stochastic(candles, period=14):
    if len(candles) < period:
        return None
    window = candles[-period:]
    high = max(float(c["high"]) for c in window)
    low = min(float(c["low"]) for c in window)
    close = float(candles[-1]["close"])
    return 50.0 if high == low else 100 * (close - low) / (high - low)


def aggregate_candles(candles, minutes=5):
    """Build closed higher-timeframe candles from contiguous closed 1m candles."""
    buckets = {}
    span = minutes * 60
    for c in candles:
        ts = candle_timestamp(c["time"])
        key = ts - (ts % span)
        buckets.setdefault(key, []).append(c)
    result = []
    for key in sorted(buckets):
        group = sorted(buckets[key], key=lambda x: candle_timestamp(x["time"]))
        if len(group) != minutes:
            continue
        times = [candle_timestamp(x["time"]) for x in group]
        if times[-1] - times[0] != (minutes - 1) * 60:
            continue
        result.append({
            "time": key, "open": float(group[0]["open"]),
            "high": max(float(x["high"]) for x in group),
            "low": min(float(x["low"]) for x in group),
            "close": float(group[-1]["close"]),
        })
    return result


def analyse(symbol):
    """EMA(5)/EMA(20) + RSI(14) siqnalı; yalnız tamamlanmış 1m OTC şamları."""
    data = api_get("/v1/candles", {"symbol": symbol, "tf": "1m", "limit": 120})
    raw = data.get("candles", []) if isinstance(data, dict) else []
    closed = [
        c for c in raw if isinstance(c, dict)
        and c.get("complete") is True
        and all(c.get(k) is not None for k in ("time", "open", "high", "low", "close"))
    ]
    try:
        closed.sort(key=lambda c: candle_timestamp(c["time"]))
    except (ValueError, TypeError, OverflowError) as exc:
        return None, f"Şam vaxtı formatı xətası: {exc}"
    if len(closed) < 25:
        return None, f"İsinmə üçün ən azı 25 tamamlanmış şam lazımdır; mövcud: {len(closed)}."
    timestamps = [candle_timestamp(c["time"]) for c in closed]
    if len(timestamps) != len(set(timestamps)):
        return None, "Təkrarlanan şam vaxtı aşkarlandı; siqnal bloklandı."
    for candle in closed:
        o, h, l, cl = (float(candle[k]) for k in ("open", "high", "low", "close"))
        if min(o, h, l, cl) <= 0 or h < max(o, cl) or l > min(o, cl) or h < l:
            return None, "Qiymət şamında uyğunsuz OHLC məlumatı var."
    closes = [float(c["close"]) for c in closed]
    fast, slow, strength = ema(closes, 5), ema(closes, 20), rsi(closes, 14)
    if fast is None or slow is None or strength is None:
        return None, "EMA/RSI hesablanması üçün məlumat kifayət etmir."

    direction = None
    if fast > slow and strength < 70:
        direction = "BUY"
    elif fast < slow and strength > 30:
        direction = "SELL"

    price = closes[-1]
    candle_time = datetime.fromtimestamp(timestamps[-1], timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    direction_label = "YUXARI (CALL)" if direction == "BUY" else "AŞAĞI (PUT)" if direction == "SELL" else "GÖZLƏ (WAIT)"
    details = (
        f"🎯 KG POCKET SIGNAL AI — USD/CAD OTC\\n"
        f"━━━━━━━━━━━━━━━━\\n"
        f"💱 Aktiv: {symbol}\\n"
        f"⏱ Analiz şamı: 1 dəqiqə (M1)\\n"
        f"💵 Son bağlanmış qiymət: {price:.6g}\\n"
        f"📢 Siqnal: {direction_label}\\n"
        f"📈 EMA 5: {fast:.6g} | EMA 20: {slow:.6g}\\n"
        f"📊 RSI (14): {strength:.1f}\\n"
        f"🕒 Son şam: {candle_time}\\n"
        f"📡 Mənbə: OTCFeed — tamamlanmış OTC şamları\\n"
        f"━━━━━━━━━━━━━━━━\\n"
        f"Rejim: manual | Hesaba qoşulmur | Əməliyyat açmır\\n"
        f"Qeyd: Siqnal texniki göstəricidir, qazanc zəmanəti və uğur faizi deyil."
    )
    return (direction, details), None

def main():
    from dashboard import start_dashboard
    start_dashboard()


if __name__ == "__main__":
    main()

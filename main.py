import os
import json
import logging
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timezone

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)

OTCFEED_KEY = os.getenv("OTCFEED_API_KEY")
BASE_URL = "https://otcfeed.com"

ASSETS = {
    "EURUSD_otc": "EUR/USD OTC",
    "GBPUSD_otc": "GBP/USD OTC",
    "USDJPY_otc": "USD/JPY OTC",
}


def api_get(path, params=None):
    query = urllib.parse.urlencode(params or {})
    url = f"{BASE_URL}{path}" + (f"?{query}" if query else "")
    headers = {"Accept": "application/json", "User-Agent": "KG-Pocket-Signal-AI/2.0"}
    if OTCFEED_KEY:
        headers["Authorization"] = f"Bearer {OTCFEED_KEY}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=15) as response:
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
        # OTCFeed Pocket Option simvollarını po. prefiksi ilə də göstərə bilər.
        is_pocket_option = (
            broker in ("pocketoption", "pocketoptionotc", "po")
            or symbol.lower().startswith("po.")
        )
        if is_pocket_option and symbol.lower().endswith(wanted.lower()):
            matches.append(symbol)
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise RuntimeError(
            f"Pocket Option kataloqunda {wanted} tapılmadı. "
            "Simvol broker prefiksi ilə yoxlanıldı."
        )
    raise RuntimeError(f"{wanted} üçün bir neçə Pocket Option simvolu tapıldı")


def candle_timestamp(value):
    """Unix saniyəsini və ISO vaxtını təhlükəsiz şəkildə saniyəyə çevirir."""
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return int(parsed.timestamp())
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"Şam vaxtı tanınmır: {value!r}")


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1 - alpha) * result
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    recent = changes[-period:]
    gain = sum(max(x, 0) for x in recent) / period
    loss = sum(max(-x, 0) for x in recent) / period
    if loss == 0:
        return 100.0
    if gain == 0:
        return 0.0
    return 100 - (100 / (1 + gain / loss))


def macd(values):
    if len(values) < 35:
        return None, None
    macd_values = []
    for i in range(26, len(values) + 1):
        window = values[:i]
        macd_values.append(ema(window, 12) - ema(window, 26))
    signal = ema(macd_values, 9)
    if signal is None:
        return None, None
    return macd_values[-1], macd_values[-1] - signal


def analyse(symbol):
    data = api_get("/v1/candles", {"symbol": symbol, "tf": "1m", "limit": 100})
    candles = data.get("candles", []) if isinstance(data, dict) else []
    closed = [
        c for c in candles
        if isinstance(c, dict) and c.get("complete") is True
        and all(c.get(k) is not None for k in ("time", "open", "high", "low", "close"))
    ]
    try:
        closed.sort(key=lambda c: candle_timestamp(c["time"]))
    except ValueError as exc:
        return None, f"OTCFeed vaxt formatı xətası: {exc}"
    if len(closed) < 40:
        return None, f"Tamamlanmış şam sayı azdır: {len(closed)}"
    recent = closed[-10:]
    if any(candle_timestamp(recent[i]["time"]) - candle_timestamp(recent[i - 1]["time"]) != 60 for i in range(1, len(recent))):
        return None, "Son şamlarda məlumat boşluğu var; gözləmək lazımdır."

    closes = [float(c["close"]) for c in closed]
    fast, slow = ema(closes, 9), ema(closes, 21)
    strength = rsi(closes, 14)
    macd_line, macd_hist = macd(closes)
    if None in (fast, slow, strength, macd_line, macd_hist):
        return None, "İndikatorları hesablamaq üçün məlumat çatmır."

    last = closed[-1]
    candle_open, candle_close = float(last["open"]), float(last["close"])
    candle_high, candle_low = float(last["high"]), float(last["low"])
    candle_range = max(candle_high - candle_low, 1e-12)
    body_ratio = abs(candle_close - candle_open) / candle_range
    momentum_up = closes[-1] > closes[-2] > closes[-3]
    momentum_down = closes[-1] < closes[-2] < closes[-3]

    buy = sell = 0
    reasons_buy, reasons_sell = [], []
    if fast > slow:
        buy += 25
        reasons_buy.append("EMA trendi yuxarı")
    elif fast < slow:
        sell += 25
        reasons_sell.append("EMA trendi aşağı")
    if macd_hist > 0 and macd_line > 0:
        buy += 20
        reasons_buy.append("MACD müsbət")
    elif macd_hist < 0 and macd_line < 0:
        sell += 20
        reasons_sell.append("MACD mənfi")
    if 50 <= strength <= 68:
        buy += 15
        reasons_buy.append("RSI alış zonasında")
    elif 32 <= strength <= 50:
        sell += 15
        reasons_sell.append("RSI satış zonasında")
    if momentum_up:
        buy += 15
        reasons_buy.append("3 şamlıq yüksəliş")
    elif momentum_down:
        sell += 15
        reasons_sell.append("3 şamlıq eniş")
    if candle_close > candle_open and body_ratio >= 0.35:
        buy += 15
        reasons_buy.append("Təsdiqləyici yaşıl şam")
    elif candle_close < candle_open and body_ratio >= 0.35:
        sell += 15
        reasons_sell.append("Təsdiqləyici qırmızı şam")

    ranges = [float(c["high"]) - float(c["low"]) for c in closed[-21:-1]]
    avg_range = sum(ranges) / len(ranges) if ranges else 0
    if avg_range > 0 and candle_range > avg_range * 2.5:
        return None, "Son şam həddən artıq dəyişkəndir; GÖZLƏ."

    payout = data.get("payout", {}) if isinstance(data, dict) else {}
    payout_value = payout.get("value") if isinstance(payout, dict) else None
    if isinstance(payout, dict) and payout.get("active") is False:
        return None, "Aktiv hazırda ticarət üçün bağlı görünür."

    direction = None
    score = max(buy, sell)
    if buy >= 75 and buy - sell >= 15:
        direction, reasons = "BUY", reasons_buy
    elif sell >= 75 and sell - buy >= 15:
        direction, reasons = "SELL", reasons_sell
    else:
        reasons = []

    details = (
        f"Analiz balı: {score}/90 (qazanc ehtimalı deyil)\n"
        f"RSI: {strength:.1f} | EMA9: {'yuxarı' if fast > slow else 'aşağı' if fast < slow else 'bərabər'} EMA21\n"
        f"MACD histogramı: {macd_hist:.6g}\n"
        f"Təsdiqlər: {', '.join(reasons) if reasons else 'kifayət deyil'}"
    )
    if payout_value is not None:
        details += f"\nPayout: {payout_value}%"
    details += "\nMənbə: OTCFeed / Pocket Option | Şam: 1m"
    return (direction, details), None


def main():
    # Yalnız veb paneli başladılır; Telegram botu işə salınmır.
    from dashboard import start_dashboard
    start_dashboard()


if __name__ == "__main__":
    main()

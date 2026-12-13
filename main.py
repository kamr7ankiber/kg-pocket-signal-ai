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
    "EURUSD_otc": "EUR/USD OTC",
    "GBPUSD_otc": "GBP/USD OTC",
    "USDJPY_otc": "USD/JPY OTC",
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
    data = api_get("/v1/candles", {"symbol": symbol, "tf": "1m", "limit": 240})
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
    if len(closed) < 100:
        return None, f"Keyfiyyətli analiz üçün 100 tamamlanmış şam lazımdır; mövcud: {len(closed)}."
    recent = closed[-20:]
    if any(candle_timestamp(recent[i]["time"]) - candle_timestamp(recent[i - 1]["time"]) != 60 for i in range(1, len(recent))):
        return None, "Son 20 şamda zaman boşluğu var; siqnal bloklandı."

    # Duplicate timestamps and invalid OHLC data are rejected before indicators.
    times = [candle_timestamp(c["time"]) for c in closed]
    if len(times) != len(set(times)):
        return None, "Təkrarlanan şam vaxtı aşkarlandı; məlumat yoxlanmalıdır."
    for c in closed:
        o, h, l, cl = (float(c[k]) for k in ("open", "high", "low", "close"))
        if min(o, h, l, cl) <= 0 or h < max(o, cl) or l > min(o, cl) or h < l:
            return None, "Qiymət şamında uyğunsuz OHLC məlumatı var."

    closes = [float(c["close"]) for c in closed]
    last = closed[-1]
    price = closes[-1]
    e9, e21, e50 = ema(closes, 9), ema(closes, 21), ema(closes, 50)
    strength, macd_line, macd_hist = rsi(closes), *macd(closes)
    bands, stoch, volatility, trend_strength = bollinger(closes), stochastic(closed), atr(closed), adx(closed)
    five = aggregate_candles(closed)
    five_closes = [c["close"] for c in five]
    if len(five_closes) < 25:
        return None, "5 dəqiqəlik trend təsdiqi üçün yetərli ardıcıl şam yoxdur."
    e5_fast, e5_slow = ema(five_closes, 9), ema(five_closes, 21)
    fifteen = aggregate_candles(closed, 15)
    fifteen_closes = [c["close"] for c in fifteen]
    e15_fast, e15_slow = ema(fifteen_closes, 5), ema(fifteen_closes, 9)
    if any(v is None for v in (e9, e21, e50, strength, macd_line, macd_hist, bands, stoch, volatility, trend_strength, e5_fast, e5_slow, e15_fast, e15_slow)):
        return None, "İndikatorlar üçün məlumat kifayət etmir."

    buy = sell = 0
    buy_reasons, sell_reasons = [], []
    def add(condition, points, side, reason):
        nonlocal buy, sell
        if condition:
            if side == "BUY":
                buy += points
                buy_reasons.append(reason)
            else:
                sell += points
                sell_reasons.append(reason)

    add(e9 > e21 > e50, 15, "BUY", "1m EMA trendi yuxarı")
    add(e9 < e21 < e50, 15, "SELL", "1m EMA trendi aşağı")
    add(e5_fast > e5_slow, 20, "BUY", "5m trend təsdiqi yuxarı")
    add(e5_fast < e5_slow, 20, "SELL", "5m trend təsdiqi aşağı")
    add(macd_line > 0 and macd_hist > 0, 15, "BUY", "MACD müsbət")
    add(macd_line < 0 and macd_hist < 0, 15, "SELL", "MACD mənfi")
    add(52 <= strength <= 68, 10, "BUY", "RSI alış istiqamətini təsdiqləyir")
    add(32 <= strength <= 48, 10, "SELL", "RSI satış istiqamətini təsdiqləyir")
    add(stoch > 55 and stoch < 85, 10, "BUY", "Stochastic yüksəliş zonasında")
    add(stoch < 45 and stoch > 15, 10, "SELL", "Stochastic eniş zonasında")
    add(price > bands[0], 5, "BUY", "Qiymət Bollinger orta xəttindən yuxarı")
    add(price < bands[0], 5, "SELL", "Qiymət Bollinger orta xəttindən aşağı")

    candle_range = max(float(last["high"]) - float(last["low"]), 1e-12)
    body = abs(price - float(last["open"]))
    body_ratio = body / candle_range
    momentum_up = closes[-1] > closes[-2] > closes[-3]
    momentum_down = closes[-1] < closes[-2] < closes[-3]
    add(price > float(last["open"]) and body_ratio >= 0.5 and momentum_up, 10, "BUY", "Güclü yaşıl şam və momentum")
    add(price < float(last["open"]) and body_ratio >= 0.5 and momentum_down, 10, "SELL", "Güclü qırmızı şam və momentum")

    # RSI extremes are reversal evidence only when price rejects a band and MACD confirms.
    upper_rejection = float(last["high"]) >= bands[1] and price < float(last["open"])
    lower_rejection = float(last["low"]) <= bands[2] and price > float(last["open"])
    add(strength >= 75 and upper_rejection and macd_hist < 0, 10, "SELL", "RSI yüksək + Bollinger yuxarı zolaqdan rədd + MACD mənfi")
    add(strength <= 25 and lower_rejection and macd_hist > 0, 10, "BUY", "RSI aşağı + Bollinger aşağı zolaqdan sıçrayış + MACD müsbət")

    # Avoid flat, overextended, or unusually volatile conditions.
    if trend_strength < 16:
        return None, f"Trend zəifdir (ADX {trend_strength:.1f}); GÖZLƏ."
    avg_range = sum(true_ranges(closed[-21:-1])) / 20
    if avg_range and candle_range > avg_range * 2.2:
        return None, "Son şamda kəskin sıçrayış var; GÖZLƏ."
    if volatility / price > 0.003:
        return None, "Volatillik normadan yüksəkdir; GÖZLƏ."
    if (strength >= 75 and buy > sell) or (strength <= 25 and sell > buy):
        return None, f"RSI həddindən artıq zonadadır ({strength:.1f}); gecikmiş giriş bloklandı."

    # Three confirmation groups vote independently: trend, momentum, oscillator.
    buy_votes = sum([e9 > e21 > e50 and e5_fast > e5_slow and e15_fast > e15_slow,
                     macd_line > 0 and macd_hist > 0 and momentum_up,
                     52 <= strength <= 68 and 55 < stoch < 85])
    sell_votes = sum([e9 < e21 < e50 and e5_fast < e5_slow and e15_fast < e15_slow,
                      macd_line < 0 and macd_hist < 0 and momentum_down,
                      32 <= strength <= 48 and 15 < stoch < 45])
    direction, reasons = None, []
    score = max(buy, sell)
    if buy >= 65 and buy - sell >= 20 and buy_votes >= 2 and stoch < 85:
        direction, reasons = "BUY", buy_reasons
    elif sell >= 65 and sell - buy >= 20 and sell_votes >= 2 and stoch > 15:
        direction, reasons = "SELL", sell_reasons

    payout = data.get("payout", {}) if isinstance(data, dict) else {}
    payout_value = payout.get("value") if isinstance(payout, dict) else None
    if isinstance(payout, dict) and payout.get("active") is False:
        return None, "Aktiv hazırda ticarət üçün bağlı görünür."

    direction_label = "AŞAĞI (PUT)" if direction == "SELL" else "YUXARI (CALL)" if direction == "BUY" else "GÖZLƏ (WAIT)"
    strength_label = "ÇOX GÜCLÜ" if score >= 75 else "ORTA" if score >= 55 else "ZƏİF"
    rsi_label = "AŞIRI ALIŞ" if strength >= 70 else "AŞIRI SATIŞ" if strength <= 30 else "NEYTRAL"
    macd_label = "MƏNFİ İMPULS" if macd_line < 0 and macd_hist < 0 else "MÜSBƏT İMPULS" if macd_line > 0 and macd_hist > 0 else "QARIŞIQ"
    bb_label = "YUXARI ZOLAQDA" if price >= bands[1] else "AŞAĞI ZOLAQDA" if price <= bands[2] else "ORTA ZONADA"
    trend5 = "YUXARI" if e5_fast > e5_slow else "AŞAĞI" if e5_fast < e5_slow else "NEYTRAL"
    trend15 = "YUXARI" if e15_fast > e15_slow else "AŞAĞI" if e15_fast < e15_slow else "NEYTRAL"
    volume_values = [float(x.get("volume")) for x in closed[-21:] if x.get("volume") is not None]
    volume_line = "Həcm: mənbədə məlumat yoxdur"
    if len(volume_values) >= 6:
        avg_volume = sum(volume_values[:-1]) / len(volume_values[:-1])
        current_volume = volume_values[-1]
        volume_line = f"Həcm: {current_volume:.2f} | Orta: {avg_volume:.2f} | {'YÜKSƏK' if avg_volume and current_volume > avg_volume * 1.2 else 'NORMAL/AŞAĞI'}"
    details = (
        f"🎯 KG POCKET SIGNAL AI — YENİ ANALİZ\\n"
        f"━━━━━━━━━━━━━━━━\\n"
        f"💱 Cütlük: {symbol}\\n"
        f"⏱ Müddət: M1\\n"
        f"💵 Cari qiymət: {price:.6g}\\n"
        f"📢 İstiqamət: {direction_label}\\n"
        f"🔥 Analiz gücü: {score}/95 — {strength_label} (faiz/proqnoz deyil)\\n"
        f"📡 Mənbə: OTCFeed · OHLC texniki analiz\\n"
        f"━━━━━━━━━━━━━━━━\\n"
        f"📊 Texniki icmal:\\n"
        f"• Multi-Timeframe: 1m {'YUXARI' if e9 > e21 else 'AŞAĞI' if e9 < e21 else 'NEYTRAL'} | 5m {trend5} | 15m {trend15}\\n"
        f"• RSI (14): {strength:.1f} ({rsi_label})\\n"
        f"• MACD: {macd_label} | Histogram: {macd_hist:.6g}\\n"
        f"• Bollinger Bands: {bb_label} | Üst: {bands[1]:.6g} | Alt: {bands[2]:.6g}\\n"
        f"• Stochastic: {stoch:.1f} | ADX: {trend_strength:.1f} | ATR: {volatility:.6g}\\n"
        f"• {volume_line}\\n"
        f"• Səsvermə: BUY {buy_votes}/3 | SELL {sell_votes}/3 (2/3 tələb olunur)\\n"
        f"━━━━━━━━━━━━━━━━\\n"
        f"📊 Analiz səbəbi: {', '.join(reasons) if reasons else 'Təsdiqlər kifayət deyil; WAIT.'}\\n"
        f"⚠️ Qeyd: Analiz balı qazanma ehtimalı deyil. Manual qərar və demo sınağı tövsiyə olunur."
    )
    if payout_value is not None:
        details += f"\n💰 Payout: {payout_value}%"
    details += "\nRejim: manual | Şamlar: tamamlanmış 1m məlumatı"
    return (direction, details), None


def main():
    from dashboard import start_dashboard
    start_dashboard()


if __name__ == "__main__":
    main()

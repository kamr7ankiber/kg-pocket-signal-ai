import os
import json
import logging
import urllib.parse
import urllib.request
import urllib.error

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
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
    headers = {"Accept": "application/json", "User-Agent": "KG-Pocket-Signal-AI/1.0"}
    if OTCFEED_KEY:
        headers["Authorization"] = f"Bearer {OTCFEED_KEY}"

    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if isinstance(payload, dict) and payload.get("ok") is False:
        raise RuntimeError(payload.get("error", "OTCFeed API sorğunu qəbul etmədi"))
    return payload


def get_pocket_option_symbol(wanted):
    data = api_get("/v1/symbols")
    symbols = data.get("symbols", []) if isinstance(data, dict) else []

    matches = []
    for item in symbols:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol", ""))
        broker = str(item.get("broker", "")).lower().replace("_", "").replace(" ", "")
        if broker == "pocketoption" and (
            symbol == wanted or symbol.endswith(wanted)
        ):
            matches.append(symbol)

    if not matches:
        raise RuntimeError(
            f"Pocket Option üçün {wanted} simvolu OTCFeed kataloqunda tapılmadı."
        )
    if len(matches) > 1:
        exact = [s for s in matches if s == wanted]
        if len(exact) == 1:
            return exact[0]
        raise RuntimeError(f"{wanted} üçün birdən çox uyğun simvol tapıldı: {matches}")
    return matches[0]


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    value = sum(values[:period]) / period
    for price in values[period:]:
        value = alpha * price + (1 - alpha) * value
    return value


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    recent = changes[-period:]
    gains = [max(change, 0) for change in recent]
    losses = [max(-change, 0) for change in recent]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    if avg_gain == 0:
        return 0.0
    relative_strength = avg_gain / avg_loss
    return 100 - (100 / (1 + relative_strength))


def analyse(wanted_symbol):
    symbol = get_pocket_option_symbol(wanted_symbol)
    data = api_get(
        "/v1/candles",
        {"symbol": symbol, "tf": "1m", "limit": 80},
    )

    candles = data.get("candles", []) if isinstance(data, dict) else []
    if len(candles) < 30:
        return None, f"Kifayət qədər şam yoxdur: {len(candles)}"

    # Yalnız tamamlanmış şamları istifadə et; yarımçıq və boş dəqiqələri keç.
    closed = [
        candle for candle in candles
        if candle.get("complete") is True and candle.get("close") is not None
    ]
    if len(closed) < 25:
        return None, "25 tamamlanmış 1 dəqiqəlik şam yoxdur."

    closes = [float(candle["close"]) for candle in closed]
    fast = ema(closes, 9)
    slow = ema(closes, 21)
    strength = rsi(closes, 14)

    if fast is None or slow is None or strength is None:
        return None, "İndikatorları hesablamaq mümkün olmadı."

    direction = None
    if fast > slow and 50 <= strength <= 68 and closes[-1] > closes[-2]:
        direction = "BUY"
    elif fast < slow and 32 <= strength <= 50 and closes[-1] < closes[-2]:
        direction = "SELL"

    relation = ">" if fast > slow else "<" if fast < slow else "="
    details = (
        f"RSI: {strength:.1f} | EMA9 {relation} EMA21\n"
        f"Mənbə: OTCFeed / Pocket Option | Şam: 1m"
    )
    return (direction, details), None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 KG POCKET SIGNAL AI\n\n"
        "Mənbə: OTCFeed / Pocket Option\n"
        "Müddət: 1 dəqiqə | Rejim: Manual\n\n"
        "/signals - 3 aktivin analizi\n"
        "/status - Botun vəziyyəti"
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not OTCFEED_KEY:
        message = "⚠️ OTCFEED_API_KEY Railway Variables bölməsində tapılmadı."
    else:
        message = "🟢 OTCFEED_API_KEY dəyişəni mövcuddur."
    await update.message.reply_text(
        message + "\nMəlumat mənbəyi: OTCFeed / Pocket Option"
    )


async def signals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not OTCFEED_KEY:
        await update.message.reply_text(
            "⚠️ Railway Variables bölməsində OTCFEED_API_KEY dəyişənini yoxla."
        )
        return

    await update.message.reply_text("🔎 Pocket Option OTC aktivlərini yoxlayıram...")
    results = []

    for wanted, name in ASSETS.items():
        try:
            result, warning = analyse(wanted)
            if warning:
                results.append((name, None, warning))
            else:
                direction, details = result
                results.append((name, direction, details))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:180]
            results.append((name, None, f"OTCFeed HTTP {exc.code}: {body}"))
        except Exception as exc:
            logging.exception("Analysis failed for %s", wanted)
            results.append((name, None, f"Məlumat alınmadı: {type(exc).__name__}: {exc}"))

    lines = [
        "📊 KG POCKET SIGNAL AI",
        "Pocket Option OTC | 1 dəqiqə | Manual",
        "",
    ]
    found = 0

    for name, direction, details in results:
        if direction == "BUY":
            lines.extend([f"🟢 {name}: BUY", details, ""])
            found += 1
        elif direction == "SELL":
            lines.extend([f"🔴 {name}: SELL", details, ""])
            found += 1
        else:
            lines.extend([f"⚪ {name}: GÖZLƏ", details, ""])

    if found == 0:
        lines.append("Hazırda qaydalara uyğun siqnal yoxdur.")

    lines.append(
        "Qeyd: Bu texniki filtrdir, qazanc ehtimalı və ya zəmanət deyil. "
        "Əvvəl demo hesabda sına."
    )
    await update.message.reply_text("\n".join(lines))


def main():
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN yoxdur")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("signals", signals))
    app.run_polling()


if __name__ == "__main__":
    main()

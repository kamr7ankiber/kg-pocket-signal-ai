    # Ehtiyat üçün son, hələ formalaşa bilən şam hesablamadan çıxarılır.
    closed = candles[:-1]
    closes = [float(c["close"]) for c in closed if c.get("close") is not None]
    if len(closes) < 25:
        return None, "Bağlanmış şam sayı kifayət deyil."

    fast = ema(closes, 9)
    slow = ema(closes, 21)
    strength = rsi(closes, 14)
    if fast is None or slow is None or strength is None:
        return None, "İndikatorlar hesablana bilmədi."

    direction = None
    if fast > slow and 50 <= strength <= 68 and closes[-1] > closes[-2]:
        direction = "BUY"
    elif fast < slow and 32 <= strength <= 50 and closes[-1] < closes[-2]:
        direction = "SELL"

    relation = ">" if fast > slow else "<" if fast < slow else "="
    details = f"RSI: {strength:.1f} | EMA9 {relation} EMA21"
    return (direction, details), None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 KG POCKET SIGNAL AI\n\n"
        "Bazar: Pocket Option OTC\nMüddət: 1 dəqiqə\nRejim: Manual\n\n"
        "/signals - 3 aktivin analizi\n/status - Botun vəziyyəti"
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if OTC_KEY:
        msg = "🟢 Bot işləyir. OTCHARTS_API_KEY mövcuddur."
    else:
        msg = "⚠️ OTCHARTS_API_KEY Railway Variables bölməsində tapılmadı."
    await update.message.reply_text(msg + "\nOTC | 1 dəqiqə | Manual")

async def signals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not OTC_KEY:
        await update.message.reply_text(
            "⚠️ API açarı tapılmadı. Railway Variables bölməsində "
            "OTCHARTS_API_KEY dəyişənini yoxla."
        )
        return

    await update.message.reply_text("🔎 Üç OTC aktivini yoxlayıram...")
    results = []
    for symbol, name in ASSETS.items():
        try:
            result, warning = analyse(symbol)
            if warning:
                results.append((name, None, warning))
            else:
                direction, details = result
                results.append((name, direction, details))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:200]
            results.append((name, None, f"API HTTP {exc.code}: {body}"))
        except Exception as exc:
            logging.exception("Analysis failed for %s", symbol)
            results.append((name, None, f"Məlumat alınmadı: {type(exc).__name__}"))

    lines = [
        "📊 KG POCKET SIGNAL AI",
        "Pocket Option OTC | 1 dəqiqə | Manual",
        ""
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


import os
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 KG POCKET SIGNAL AI\n\n"
        "Bot aktivdir!\n"
        "Bazar: OTC\n"
        "Müddət: 1 dəqiqə\n"
        "Rejim: Manual\n\n"
        "/signals - Siqnal vəziyyəti\n"
        "/status - Botun vəziyyəti"
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🟢 Bot işləyir.\n"
        "OTC | 1 dəqiqə | Manual\n"
        "Canlı OTC məlumat mənbəyi hələ qoşulmayıb."
    )

async def signals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📊 Hazırda təsdiqlənmiş OTC qiymət mənbəyi yoxdur. "
        "Saxta BUY/SELL siqnalları göstərilmir."
    )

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

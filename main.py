import telebot
from datetime import datetime
from collections import defaultdict
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

from config import TELEGRAM_BOT_TOKEN, SHEET_URL, TZ

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)

# e.g. "15 Dec 2026, 11:41 PM" - use datetime.now(TZ).strftime(TIME_FORMAT) when saving
TIME_FORMAT = "%-d %b %Y, %-I:%M %p"

# add your handlers above this line
if __name__ == "__main__":
    print("Bot is running. Press Ctrl+C to stop.")
    bot.infinity_polling()

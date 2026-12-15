import telebot
from datetime import datetime
from collections import defaultdict
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

from config import TELEGRAM_BOT_TOKEN, SHEET_URL, TZ

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)

# e.g. "15 dec 2026, 11:41 pm"
time_format = "%-d %b %Y, %-I:%M %p"

# telegram bot polling
if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling()

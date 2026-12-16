import telebot
from datetime import datetime
from collections import defaultdict
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

from config import TELEGRAM_BOT_TOKEN, SHEET_URL, TZ

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)

# e.g. "15 dec 2026, 11:41 pm"
time_format = "%-d %b %Y, %-I:%M %p"

# /start function
@bot.message_handler(commands=["start"])
def send_welcome(message):
    bot.reply_to(message, "Hello!")

# /add <amount> <category> <description> function
@bot.message_handler(commands=["add"])
def add_expense(message):
    parts = message.text.split(maxsplit=3)
    if len(parts) != 4:
        bot.reply_to(message, "Usage: /add <amount> <category> <description>")
        return

    try:
        amount = float(parts[1])
        category = parts[2]
        description = parts[3]
        timestamp = datetime.now().strftime(time_format)
        
        #include google sheets expense update function here
        
        bot.reply_to(message, 
                    f"Added expense: {amount} in category '{category}' with description '{description}' at {timestamp}.")

    except ValueError:
        bot.reply_to(message, "Invalid amount, please enter a numeric value.")



# echo all messages back to the user
@bot.message_handler(func=lambda message: True)
def error_message(message):
    bot.reply_to(message, "Select a valid command.")

# telegram bot polling
if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling()
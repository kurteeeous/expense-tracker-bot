import telebot
import math
from datetime import datetime
from collections import defaultdict
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from config import TELEGRAM_BOT_TOKEN, SHEET_URL, TZ, OWNER_ID
from sheets import sheets_add_expense, sheets_remove_expense, sheets_view_expenses, sheets_view_summary

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)
# e.g. "15 dec 2026, 11:41 pm"
time_format = "%-d %b %Y, %-I:%M %p"

# parses amount
def parse_amount(text):
    try:
        amount = round(float(text), 2)
    except ValueError:
        return None
    if not math.isfinite(amount) or amount <= 0:
        return None
    return amount

# ignore everyone except the owner
# must stay the first handler: only the first matching handler runs
@bot.message_handler(func=lambda message: message.from_user.id != OWNER_ID)
def ignore_strangers(message):
    pass

# /start function
@bot.message_handler(commands=["start"])
def send_welcome(message):
    bot.reply_to(message, "Hello!")

# /add <amount> <category> <description>
@bot.message_handler(commands=["add"])
def add_expense(message):
    parts = message.text.split(maxsplit=3)
    if len(parts) != 4:
        bot.reply_to(message, "Usage: /add <amount> <category> <description>")
        return

    amount = parse_amount(parts[1])
    if amount is None:
        bot.reply_to(message, "Invalid amount, please enter a positive numeric value.")
        return

    category = parts[2]
    description = parts[3]
    timestamp = datetime.now().strftime(time_format)
    sheets_add_expense(amount, category, description)
    bot.reply_to(message, 
                f"Added expense: {amount:.2f} in category '{category}' with description '{description}' at {timestamp}.")

# remove most recent expense
@bot.message_handler(commands=["remove"])
def remove_expense(message):
    removed = sheets_remove_expense()
    if removed is None:
        bot.reply_to(message, "No expenses to remove.")
    else:
        user_update = f"Removed {removed[0]}, {removed[1]}, {removed[2]}"
        bot.reply_to(message, user_update)

# view all expenses
@bot.message_handler(commands=['view'])
def view_expenses(message):
    expenses = sheets_view_expenses()

    if not expenses:
        bot.reply_to(message, "❌ No expenses recorded yet!")
        return
    
    # calculate total and format response
    total = sum(exp['AMOUNT'] for exp in expenses)
    lines = [f"{exp['DESCRIPTION']}: ${exp['AMOUNT']:.2f}" for exp in expenses]
    lines.insert(0, f"💸 Total Expenses: ${total:.2f}\n")

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("View Expenses", url=SHEET_URL))

    bot.reply_to(message, "\n".join(lines), reply_markup=markup)

# view summary of all expenses by category
@bot.message_handler(commands=['summary'])
def view_summary(message):
    totals = sheets_view_summary()

    if not totals:
        bot.reply_to(message, "No expenses recorded yet.")
        return
    
    text = "Here's your expense summary:\n\n"
    for category, total in totals.items():
        text += f"{category}: ${total:.2f}\n"

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("View Expenses", url=SHEET_URL))
    bot.reply_to(message, text, reply_markup=markup)


# list all available commands
@bot.message_handler(commands=['help'])
def show_help(message):
    bot.reply_to(message, 
        "Available commands:\n"
        "/start - Start the bot\n"
        "/add <amount> <category> <item> - Add expense\n"
        "/remove - Remove most recent expense\n"
        "/view - View your expenses\n"
        "/summary - View summary of expenses\n"
        "/help - Show commands"
    )

# echo all messages back to the user
@bot.message_handler(func=lambda message: True)
def error_message(message):
    bot.reply_to(message, "Please select a valid command.")

# telegram bot polling
if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling()
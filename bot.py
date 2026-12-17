import telebot
import math
from datetime import datetime
from collections import defaultdict
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ForceReply
from config import TELEGRAM_BOT_TOKEN, SHEET_URL, TZ, OWNER_ID
from sheets import sheets_add_expense, sheets_remove_expense, sheets_view_expenses, sheets_view_summary, capitalise

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)
# e.g. "15 dec 2026, 11:41 pm"
time_format = "%-d %b %Y, %-I:%M %p"

# one-word key (used in /remove and button data) -> name saved in the sheet
CATEGORIES = {
    "food": "Food & drinks",
    "transport": "Transportation",
    "selfcare": "Self-care/personal",
    "misc": "Miscellaneous",
}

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
    bot.reply_to(message, "Expense tracker ready. Send /help to see the commands.")

# /add: pick a category from the buttons, then reply "<amount> <description>"
@bot.message_handler(commands=["add"])
def add_expense(message):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(*[
        InlineKeyboardButton(name, callback_data=f"add:{key}")
        for key, name in CATEGORIES.items()
    ])
    bot.reply_to(message, "Pick a category:", reply_markup=markup)

# category button tapped: ask for the amount and description
@bot.callback_query_handler(func=lambda call: call.data.startswith("add:"))
def pick_category(call):
    # callback queries skip the message guard, so check the owner here too
    if call.from_user.id != OWNER_ID:
        bot.answer_callback_query(call.id)
        return

    category = CATEGORIES.get(call.data.split(":", 1)[1])
    if category is None:
        bot.answer_callback_query(call.id, "Unknown category.")
        return

    bot.answer_callback_query(call.id)
    chat_id = call.message.chat.id
    # drop the buttons so the same picker can't be tapped twice
    bot.edit_message_text(f"Category: {category}", chat_id, call.message.message_id)
    ask_for_amount(chat_id, category, f"{category}: reply with <amount> <description>, e.g. 20 macdonalds")

def ask_for_amount(chat_id, category, prompt):
    # only one pending /add at a time
    bot.clear_step_handler_by_chat_id(chat_id)
    sent = bot.send_message(chat_id, prompt, reply_markup=ForceReply())
    bot.register_next_step_handler(sent, save_expense, category)

# reply to the prompt: save it, or ask again if it's malformed
def save_expense(message, category):
    text = message.text or ""

    # another command instead of a reply: drop this /add and run that command
    if text.startswith("/"):
        bot.process_new_messages([message])
        return

    parts = text.split(maxsplit=1)
    amount = parse_amount(parts[0]) if parts else None
    if len(parts) != 2 or amount is None:
        ask_for_amount(message.chat.id, category,
            "Please use the format <amount> <description>, e.g. 20 macdonalds. "
            "The amount must be a positive number.")
        return

    description = capitalise(parts[1].strip())
    sheets_add_expense(amount, category, description)
    bot.reply_to(message, f"Added ${amount:.2f} to {category}: {description}")

# /remove <amount> <category key> <description>
@bot.message_handler(commands=["remove"])
def remove_expense(message):
    usage = (
        "Usage: /remove <amount> <category> <description>\n"
        f"Categories: {', '.join(CATEGORIES)}\n"
        "Example: /remove 20 food macdonalds"
    )
    parts = message.text.split(maxsplit=3)
    if len(parts) != 4:
        bot.reply_to(message, usage)
        return

    amount = parse_amount(parts[1])
    category = CATEGORIES.get(parts[2].lower())
    if amount is None or category is None:
        bot.reply_to(message, usage)
        return

    description = parts[3].strip()
    matches = sheets_remove_expense(amount, category, description)
    label = f"${amount:.2f} from {category}: {capitalise(description)}"
    if matches == 0:
        bot.reply_to(message, f"No expense found matching {label}.")
    elif matches > 1:
        bot.reply_to(message, f"Found {matches} expenses matching {label}, so none were removed.")
    else:
        bot.reply_to(message, f"Removed {label}")

# view all expenses
@bot.message_handler(commands=['view'])
def view_expenses(message):
    expenses = sheets_view_expenses()

    if not expenses:
        bot.reply_to(message, "No expenses yet.")
        return

    # calculate total and format response
    total = sum(exp['AMOUNT'] for exp in expenses)
    lines = [f"{exp['ITEM']}: ${exp['AMOUNT']:.2f}" for exp in expenses]
    lines.insert(0, f"Total: ${total:.2f}\n")

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("Open sheet", url=SHEET_URL))

    bot.reply_to(message, "\n".join(lines), reply_markup=markup)

# view summary of all expenses by category
@bot.message_handler(commands=['summary'])
def view_summary(message):
    totals = sheets_view_summary()

    if not totals:
        bot.reply_to(message, "No expenses yet.")
        return

    text = "Spending by category:\n\n"
    for category, total in totals.items():
        text += f"{category}: ${total:.2f}\n"

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("Open sheet", url=SHEET_URL))
    bot.reply_to(message, text, reply_markup=markup)


# list all available commands
@bot.message_handler(commands=['help'])
def show_help(message):
    bot.reply_to(message,
        "Commands:\n"
        "/add - Pick a category, then reply <amount> <description>\n"
        "/remove <amount> <category> <description> - Remove that expense\n"
        f"   Categories: {', '.join(CATEGORIES)}\n"
        "/view - List all expenses\n"
        "/summary - Totals by category\n"
        "/help - Show this list"
    )

# echo all messages back to the user
@bot.message_handler(func=lambda message: True)
def error_message(message):
    bot.reply_to(message, "Unknown command. Send /help to see the commands.")

# telegram bot polling
if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling()

import telebot
import math
from datetime import datetime
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ForceReply, BotCommand
from config import TELEGRAM_BOT_TOKEN, SHEET_URL, OWNER_ID, TZ
from charts import spending_chart
from sheets import (
    sheets_add_expense, sheets_remove_expense, sheets_view_expenses, sheets_view_summary,
    sheets_last_expense, sheets_delete_expense, sheets_month_spending,
    sheets_get_budgets, sheets_set_budget, capitalise,
)

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)
# e.g. "15 Dec 2026, 11:41 PM"
time_format = "%-d %b %Y, %-I:%M %p"

# one-word key (used in /remove, /budget and button data) -> name saved in the sheet
CATEGORIES = {
    "food": "Food & drinks",
    "transport": "Transportation",
    "selfcare": "Self-care/personal",
    "misc": "Miscellaneous",
}

def _letters(text):
    return "".join(ch for ch in text.lower() if ch.isalnum())

# a typed category -> its sheet name, or None. Accepts the key ("transport"),
# the full name ("transportation", "self-care/personal") or the start of either,
# as long as it's at least 3 letters and points to only one category ("trans", "self")
def find_category(word):
    typed = _letters(word)
    if len(typed) < 3:
        return CATEGORIES.get(typed)
    matches = {
        name for key, name in CATEGORIES.items()
        if key.startswith(typed) or _letters(name).startswith(typed)
    }
    return matches.pop() if len(matches) == 1 else None

def unknown_category(word):
    return f"I don't know the category \"{word}\". Use one of: {', '.join(CATEGORIES)}"

# expenses waiting for a category button, keyed by (chat id, picker message id)
# kept in memory only: after a restart, old buttons say "expired"
QUICK_ADDS = {}
# expenses waiting for the /undo confirm button, keyed the same way
UNDOS = {}

# parses amount
def parse_amount(text):
    try:
        amount = round(float(text), 2)
    except ValueError:
        return None
    if not math.isfinite(amount) or amount <= 0:
        return None
    return amount

# "<amount> <description>" -> (amount, description), or None if it isn't that
def parse_expense(text):
    parts = text.split(maxsplit=1)
    if len(parts) != 2:
        return None
    amount = parse_amount(parts[0])
    if amount is None:
        return None
    return amount, capitalise(parts[1].strip())

# callback queries skip the message guard, so every button handler checks this
def is_owner_call(call):
    if call.from_user.id != OWNER_ID:
        bot.answer_callback_query(call.id)
        return False
    return True

# a button whose pending entry is gone (bot restarted, or tapped twice): say so
# and drop the buttons, without overwriting the message text
def expired(call, text="This has expired. Send it again."):
    bot.answer_callback_query(call.id, text)
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)

def category_buttons(prefix, cancel=False):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(*[
        InlineKeyboardButton(name, callback_data=f"{prefix}:{key}")
        for key, name in CATEGORIES.items()
    ])
    if cancel:
        markup.add(InlineKeyboardButton("Cancel", callback_data=f"{prefix}:cancel"))
    return markup

def format_time(timestamp):
    try:
        return datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S").strftime(time_format)
    except ValueError:
        return timestamp or "no date"

# one expense on one line, e.g. "$5.00 Food & drinks: Coffee (17 Dec 2026, 5:16 PM)"
def describe(exp):
    return f"${exp['AMOUNT']:.2f} {exp['CATEGORY']}: {exp['ITEM']} ({format_time(exp['TIMESTAMP'])})"

# e.g. "Food & drinks: $240.00 of $300.00 this month (80%)", plus a warning near or over
def budget_line(category, spent, budget):
    line = f"{category}: ${spent:.2f} of ${budget:.2f} this month ({spent / budget:.0%})"
    if spent > budget:
        line += f"\n⚠️ Over budget by ${spent - budget:.2f}"
    elif spent >= 0.8 * budget:
        line += f"\n${budget - spent:.2f} left"
    return line

# every budget's line for this month, or "" if none are set
# first: a category to put at the top (the one just added to)
# budgets: pass them in if already read, to skip reading the sheet again
def budgets_text(first=None, budgets=None):
    if budgets is None:
        budgets = sheets_get_budgets()
    if not budgets:
        return ""
    spending = sheets_month_spending()
    order = sorted(budgets, key=lambda category: category != first)  # stable: keeps sheet order otherwise
    return "\n\n".join(budget_line(c, spending.get(c, 0.0), budgets[c]) for c in order)

# save an expense and return the confirmation text, followed by all budgets if any
def record_expense(amount, category, description):
    sheets_add_expense(amount, category, description)
    text = f"Added ${amount:.2f} to {category}: {description}"
    budgets = budgets_text(first=category)
    return text + "\n\n" + budgets if budgets else text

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
    bot.reply_to(message, "Pick a category:", reply_markup=category_buttons("add"))

# category button tapped: ask for the amount and description
@bot.callback_query_handler(func=lambda call: call.data.startswith("add:"))
def pick_category(call):
    if not is_owner_call(call):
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

    parsed = parse_expense(text)
    if parsed is None:
        ask_for_amount(message.chat.id, category,
            "Please use the format <amount> <description>, e.g. 20 macdonalds. "
            "The amount must be a positive number.")
        return

    amount, description = parsed
    bot.reply_to(message, record_expense(amount, category, description))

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
    category = find_category(parts[2])
    if category is None:
        bot.reply_to(message, unknown_category(parts[2]) + "\n\n" + usage)
        return
    if amount is None:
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

# /undo: show the newest expense and delete it once confirmed
@bot.message_handler(commands=["undo"])
def undo(message):
    last = sheets_last_expense()
    if last is None:
        bot.reply_to(message, "Nothing to undo.")
        return

    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton("Delete", callback_data="undo:yes"),
        InlineKeyboardButton("Keep", callback_data="undo:no"),
    )
    sent = bot.reply_to(message, f"Delete the last expense?\n{describe(last)}", reply_markup=markup)
    UNDOS[(sent.chat.id, sent.message_id)] = last

@bot.callback_query_handler(func=lambda call: call.data.startswith("undo:"))
def confirm_undo(call):
    if not is_owner_call(call):
        return

    chat_id, message_id = call.message.chat.id, call.message.message_id
    pending = UNDOS.pop((chat_id, message_id), None)
    if pending is None:
        expired(call, "This has expired. Send /undo again.")
        return

    bot.answer_callback_query(call.id)
    if call.data == "undo:no":
        text = f"Kept {describe(pending)}"
    elif sheets_delete_expense(pending):
        text = f"Deleted {describe(pending)}"
    else:
        text = "The sheet changed since then, so nothing was deleted. Send /undo again."
    bot.edit_message_text(text, chat_id, message_id)

# category key -> monthly budget, for the categories in CATEGORIES that have one
# (a budget row typed by hand under another name has no buttons)
def budgeted_keys(budgets):
    by_name = {name.lower(): amount for name, amount in budgets.items()}
    return {key: by_name[name.lower()] for key, name in CATEGORIES.items() if name.lower() in by_name}

# the /budget buttons: Set only while some category has no budget,
# Edit and Remove only once one has
def budget_menu(budgets):
    have = budgeted_keys(budgets)
    markup = InlineKeyboardMarkup(row_width=1)
    if len(have) < len(CATEGORIES):
        markup.add(InlineKeyboardButton("Set budget", callback_data="budget:set"))
    if have:
        markup.add(
            InlineKeyboardButton("Edit budget", callback_data="budget:edit"),
            InlineKeyboardButton("Remove budget", callback_data="budget:remove"),
        )
    return markup

# /budget's message: this month's spending against each budget, with the buttons
def budget_overview():
    budgets = sheets_get_budgets()
    return budgets_text(budgets=budgets) or "No budgets set yet.", budget_menu(budgets)

# what each button asks, and what to say when it has nothing to list
BUDGET_ACTIONS = {
    "set": ("Pick a category to set a budget for:", "Every category has a budget. Use Edit budget."),
    "edit": ("Pick a budget to change:", "No budgets set yet."),
    "remove": ("Pick a budget to remove:", "No budgets set yet."),
}

# /budget: show budgets with Set/Edit/Remove buttons, or set/remove one by typing
@bot.message_handler(commands=["budget"])
def budget(message):
    usage = (
        "Usage:\n"
        "/budget - This month's spending, with buttons to set, edit or remove a budget\n"
        "/budget <category> <amount> - Set a monthly budget\n"
        "/budget <category> off - Remove it\n"
        f"Categories: {', '.join(CATEGORIES)}\n"
        "Example: /budget food 300"
    )
    parts = message.text.split()

    if len(parts) == 1:
        text, markup = budget_overview()
        bot.reply_to(message, text, reply_markup=markup)
        return

    if len(parts) != 3:
        bot.reply_to(message, usage)
        return

    category = find_category(parts[1])
    if category is None:
        bot.reply_to(message, unknown_category(parts[1]) + "\n\n" + usage)
        return

    if parts[2].lower() == "off":
        sheets_set_budget(category, None)
        bot.reply_to(message, f"Removed the budget for {category}.")
        return

    amount = parse_amount(parts[2])
    if amount is None:
        bot.reply_to(message, usage)
        return

    save_budget(message, category, amount)

def save_budget(message, category, amount):
    sheets_set_budget(category, amount)
    spent = sheets_month_spending().get(category, 0.0)
    bot.reply_to(message,
        f"Budget for {category} set to ${amount:.2f} a month.\n\n" + budget_line(category, spent, amount))

# a /budget button: budget:<action> lists the categories, budget:<action>:<key> acts on one,
# budget:back returns to the overview. Everything is in the button data, so these never expire
@bot.callback_query_handler(func=lambda call: call.data.startswith("budget:"))
def budget_button(call):
    if not is_owner_call(call):
        return

    parts = call.data.split(":")
    action = parts[1]
    chat_id, message_id = call.message.chat.id, call.message.message_id

    if action == "back":
        bot.answer_callback_query(call.id)
        text, markup = budget_overview()
        bot.edit_message_text(text, chat_id, message_id, reply_markup=markup)
        return

    if action not in BUDGET_ACTIONS or (len(parts) == 3 and parts[2] not in CATEGORIES):
        bot.answer_callback_query(call.id, "Unknown option.")
        return

    have = budgeted_keys(sheets_get_budgets())

    # first tap: list the categories this button applies to
    if len(parts) == 2:
        prompt, nothing = BUDGET_ACTIONS[action]
        if action == "set":
            buttons = [(key, CATEGORIES[key]) for key in CATEGORIES if key not in have]
        else:
            buttons = [(key, f"{CATEGORIES[key]} (${amount:.2f})") for key, amount in have.items()]
        if not buttons:
            bot.answer_callback_query(call.id, nothing)
            return

        bot.answer_callback_query(call.id)
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(*[InlineKeyboardButton(label, callback_data=f"budget:{action}:{key}") for key, label in buttons])
        markup.add(InlineKeyboardButton("« Back", callback_data="budget:back"))
        bot.edit_message_text(prompt, chat_id, message_id, reply_markup=markup)
        return

    # second tap: a category was picked
    key = parts[2]
    category = CATEGORIES[key]
    bot.answer_callback_query(call.id)

    if action == "remove":
        if key in have:
            sheets_set_budget(category, None)
            done = f"Removed the budget for {category}."
        else:
            done = f"{category} has no budget."
        text, markup = budget_overview()
        bot.edit_message_text(done + "\n\n" + text, chat_id, message_id, reply_markup=markup)
        return

    if key in have:
        bot.edit_message_text(f"Changing the budget for {category}", chat_id, message_id)
        prompt = f"{category} is ${have[key]:.2f} a month. Reply with the new amount, e.g. 300"
    else:
        bot.edit_message_text(f"Setting a budget for {category}", chat_id, message_id)
        prompt = f"Reply with the monthly budget for {category}, e.g. 300"
    ask_for_budget(chat_id, category, prompt)

def ask_for_budget(chat_id, category, prompt):
    # only one pending reply at a time (this also drops a pending /add)
    bot.clear_step_handler_by_chat_id(chat_id)
    sent = bot.send_message(chat_id, prompt, reply_markup=ForceReply())
    bot.register_next_step_handler(sent, budget_reply, category)

# reply to the budget prompt: save it, or ask again if it isn't a positive number
def budget_reply(message, category):
    text = (message.text or "").strip()

    # another command instead of a reply: drop this and run that command
    if text.startswith("/"):
        bot.process_new_messages([message])
        return

    amount = parse_amount(text.removeprefix("$"))
    if amount is None:
        ask_for_budget(message.chat.id, category,
            f"The budget must be a positive number, e.g. 300. Reply with the monthly budget for {category}")
        return

    save_budget(message, category, amount)

# /view lists only the newest entries: Telegram caps a message at 4096 characters
VIEW_LIMIT = 10
# long descriptions are cut so VIEW_LIMIT lines always fit in one message
DESCRIPTION_MAX = 60

def shorten(text, limit=DESCRIPTION_MAX):
    return text if len(text) <= limit else text[:limit - 1] + "…"

# tells the user which sheet rows were left out because they aren't valid expenses
def skipped_note(skipped):
    if not skipped:
        return ""
    shown = ", ".join(map(str, skipped[:10]))
    more = f" and {len(skipped) - 10} more" if len(skipped) > 10 else ""
    rows = "row" if len(skipped) == 1 else "rows"
    return f"\n\nSkipped sheet {rows} {shown}{more}: the amount isn't a number."

# view the most recent expenses, with the total of all of them
@bot.message_handler(commands=['view'])
def view_expenses(message):
    expenses, skipped = sheets_view_expenses()

    if not expenses:
        bot.reply_to(message, "No expenses yet." + skipped_note(skipped))
        return

    total = sum(exp['AMOUNT'] for exp in expenses)
    recent = expenses[-VIEW_LIMIT:]
    lines = [f"Total: ${total:.2f} across {len(expenses)} expenses\n"]
    if len(expenses) > VIEW_LIMIT:
        lines.append(f"Latest {VIEW_LIMIT}:")
    lines += [f"{shorten(exp['ITEM'] or '(no description)')}: ${exp['AMOUNT']:.2f}" for exp in recent]

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("Open sheet", url=SHEET_URL))

    bot.reply_to(message, "\n".join(lines) + skipped_note(skipped), reply_markup=markup)

# view summary of all expenses by category
@bot.message_handler(commands=['summary'])
def view_summary(message):
    totals, skipped = sheets_view_summary()

    if not totals:
        bot.reply_to(message, "No expenses yet." + skipped_note(skipped))
        return

    text = "Spending by category:\n\n"
    for category, total in totals.items():
        text += f"{shorten(category or '(no category)')}: ${total:.2f}\n"
    text = text.rstrip() + skipped_note(skipped)

    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton("📊 View chart", callback_data="chart"),
        InlineKeyboardButton("Open sheet", url=SHEET_URL),
    )
    bot.reply_to(message, text, reply_markup=markup)

# the /summary chart button: draw the chart from the sheet as it is now and send it as a photo
# (the button holds no data, so it keeps working after a restart)
@bot.callback_query_handler(func=lambda call: call.data == "chart")
def send_chart(call):
    if not is_owner_call(call):
        return

    chat_id = call.message.chat.id
    bot.send_chat_action(chat_id, "upload_photo")  # "sending photo..." while it's drawn
    expenses, _ = sheets_view_expenses()
    chart = spending_chart(expenses, list(CATEGORIES.values()), datetime.now(TZ))
    if chart is None:
        bot.answer_callback_query(call.id, "No expenses to chart yet.")
        return

    bot.answer_callback_query(call.id)
    bot.send_photo(chat_id, chart, caption="Tap the chart to open it full screen.")


# list all available commands
@bot.message_handler(commands=['help'])
def show_help(message):
    bot.reply_to(message,
        "Quick add: send <amount> <description>, e.g. 12.50 lunch, then pick a category\n\n"
        "Commands:\n"
        "/add - Pick a category, then reply <amount> <description>\n"
        "/undo - Delete the last expense (asks first)\n"
        "/remove <amount> <category> <description> - Remove that expense\n"
        "/view - Total and the latest expenses\n"
        "/summary - Totals by category, with a chart button\n"
        "/budget - Monthly budgets, with buttons to set, edit or remove one\n"
        f"   Categories: {', '.join(CATEGORIES)}\n"
        "/help - Show this list"
    )

# quick add: any other text that reads "<amount> <description>" gets the category buttons
# must stay the last message handler, so commands are matched first
@bot.message_handler(func=lambda message: True)
def quick_add(message):
    parsed = parse_expense(message.text or "")
    if parsed is None:
        bot.reply_to(message,
            "Unknown command. Send /help to see the commands, "
            "or log an expense like: 12.50 lunch")
        return

    amount, description = parsed
    sent = bot.reply_to(message, f"${amount:.2f} {description}: pick a category",
                        reply_markup=category_buttons("quick", cancel=True))
    QUICK_ADDS[(sent.chat.id, sent.message_id)] = parsed

@bot.callback_query_handler(func=lambda call: call.data.startswith("quick:"))
def quick_pick(call):
    if not is_owner_call(call):
        return

    key = call.data.split(":", 1)[1]
    if key != "cancel" and key not in CATEGORIES:
        bot.answer_callback_query(call.id, "Unknown category.")
        return

    chat_id, message_id = call.message.chat.id, call.message.message_id
    # pop first, so a double tap can't save the expense twice
    pending = QUICK_ADDS.pop((chat_id, message_id), None)
    if pending is None:
        expired(call)
        return

    bot.answer_callback_query(call.id)
    amount, description = pending
    if key == "cancel":
        text = f"Cancelled ${amount:.2f} {description}"
    else:
        text = record_expense(amount, CATEGORIES[key], description)
    bot.edit_message_text(text, chat_id, message_id)

# the menu Telegram shows when you type "/": keep in step with /help
MENU_COMMANDS = [
    BotCommand("add", "Pick a category, then reply <amount> <description>"),
    BotCommand("undo", "Delete the last expense (asks first)"),
    BotCommand("remove", "Remove an expense: /remove 20 food macdonalds"),
    BotCommand("view", "Total and the latest expenses"),
    BotCommand("summary", "Totals by category, with a chart"),
    BotCommand("budget", "Monthly budgets: set, edit or remove one"),
    BotCommand("help", "Show all commands"),
]

# telegram bot polling
if __name__ == "__main__":
    bot.set_my_commands(MENU_COMMANDS)
    print("Bot is running...")
    bot.infinity_polling()

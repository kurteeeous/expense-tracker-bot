# SmartSpendee - Expense Tracker Bot

A personal Telegram bot that logs your spending to a Google Sheet. Send it a message like `12.50 lunch`, tap a category, and the expense is saved as a new row. You can view recent expenses, see totals by category with a chart, and set monthly budgets per category, all from Telegram. The sheet stays yours to open and edit directly.

The bot only answers one Telegram account (yours), so each person runs their own copy.

## What you need

- Python 3.9 or newer
- A Telegram account
- A Google account (for the sheet and a service account)

## Setup

### 1. Create the Telegram bot

1. In Telegram, message [@BotFather](https://t.me/BotFather), send `/newbot` and follow the prompts.
2. Copy the **bot token** it gives you.
3. Find your **Telegram user ID**, for example by messaging [@userinfobot](https://t.me/userinfobot).

### 2. Set up Google Sheets access

1. In the [Google Cloud Console](https://console.cloud.google.com/), create a project and enable the **Google Sheets API** and **Google Drive API**.
2. Create a **service account**, add a JSON key to it, and download the key as `service_account.json` into the project folder.
3. Create a Google Sheet with a tab named `Expenses`, and put this header in row 1:

   | Amount | Category | Description | Timestamp |
   |--------|----------|-------------|-----------|

4. Share the sheet with the service account's email (the `client_email` in `service_account.json`) as an **Editor**.
5. Copy the **sheet ID** from its URL: `https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit`.

A `Budgets` tab is created automatically the first time you use `/budget`.

### 3. Configure

Create a `.env` file in the project folder:

```env
TELEGRAM_BOT_TOKEN=123456:ABC...
SHEET_ID=your-sheet-id
OWNER_ID=123456789

# optional
TIMEZONE=Asia/Singapore          # timestamps and "this month"; default UTC
WORKSHEET_NAME=Expenses          # default Expenses
BUDGET_WORKSHEET_NAME=Budgets    # default Budgets
SERVICE_ACCOUNT_FILE=service_account.json
```

`.env` and `service_account.json` are in `.gitignore`. Never commit them.

### 4. Run it

```bash
python3 -m venv venv
```

```bash
source venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
python bot.py
```

Then message your bot `/start` in Telegram. The bot uses long polling, so it needs no public URL or open port, only to stay running.

## Hosting

To keep it running all the time, run `python bot.py` on any always-on machine: a small VM (such as a Google Cloud e2-micro) or a platform like Railway.

On a platform where you can't upload files, set the variables from `.env` in its dashboard, and instead of `service_account.json`, set `GOOGLE_SERVICE_ACCOUNT_JSON` to the file's entire contents. It takes priority over the file.

## Using the bot

| Command | What it does |
|---------|--------------|
| `12.50 lunch` | Quick add: send an amount and description, then pick a category |
| `/add` | Pick a category first, then reply with `<amount> <description>` |
| `/undo` | Delete the last expense (asks first) |
| `/remove <amount> <category> <description>` | Remove a specific expense |
| `/view` | Total and the latest expenses |
| `/summary` | Totals by category, with a chart button |
| `/budget` | Set, edit or remove monthly budgets |
| `/help` | Show all commands |

Categories are `food`, `transport`, `selfcare` and `misc`. To change them, edit `CATEGORIES` at the top of `bot.py`.

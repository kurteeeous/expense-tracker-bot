import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

# load .env
load_dotenv()


def _required(name):
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"Missing {name} in .env")
    return value


TELEGRAM_BOT_TOKEN = _required("TELEGRAM_BOT_TOKEN")
SHEET_ID = _required("SHEET_ID")
# your Telegram user ID: the bot ignores everyone else
OWNER_ID = int(_required("OWNER_ID"))

# optional, with defaults
WORKSHEET_NAME = os.getenv("WORKSHEET_NAME", "Expenses")
# tab for /budget, created on first use: category | monthly budget
BUDGET_WORKSHEET_NAME = os.getenv("BUDGET_WORKSHEET_NAME", "Budgets")
SERVICE_ACCOUNT_FILE = os.getenv("SERVICE_ACCOUNT_FILE", "service_account.json")
# on a host like Railway: paste the whole service_account.json here instead; wins over the file
SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
TZ = ZoneInfo(os.getenv("TIMEZONE", "UTC"))

SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}"

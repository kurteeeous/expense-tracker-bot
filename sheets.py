import json
import math
from datetime import datetime
from collections import defaultdict

import gspread
from gspread.utils import ValueRenderOption

from config import SERVICE_ACCOUNT_FILE, SERVICE_ACCOUNT_JSON, SHEET_ID, WORKSHEET_NAME, BUDGET_WORKSHEET_NAME, TZ

# initialize client once: the env variable (hosting) if set, else the local file
if SERVICE_ACCOUNT_JSON:
    try:
        credentials = json.loads(SERVICE_ACCOUNT_JSON)
    except json.JSONDecodeError:
        raise SystemExit("GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON: paste the whole service_account.json")
    client = gspread.service_account_from_dict(credentials)
else:
    client = gspread.service_account(filename=SERVICE_ACCOUNT_FILE)
spreadsheet = client.open_by_key(SHEET_ID)
sheet = spreadsheet.worksheet(WORKSHEET_NAME)

# upper-case the first letter only, leave the rest as typed ("kFC run" -> "KFC run")
def capitalise(text):
    return text[:1].upper() + text[1:]

def sheets_add_expense(amount, category, description):
    # TIMEZONE from .env, not the server's clock (cloud hosts usually run on UTC)
    timestamp = datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
    row = [amount, capitalise(category), capitalise(description), timestamp]
    sheet.append_row(row)

# delete the one row matching amount, category and description (case ignored)
# returns how many rows matched: the row is deleted only when that is exactly 1
def sheets_remove_expense(amount, category, description):
    all_values = sheet.get_all_values()
    matches = []
    for row_number, row in enumerate(all_values[1:], start=2):  # row 1 is the header
        try:
            row_amount = round(float(row[0]), 2)
        except (ValueError, IndexError):
            continue
        if (row_amount == amount
                and row[1].strip().lower() == category.lower()
                and row[2].strip().lower() == description.strip().lower()):
            matches.append(row_number)

    if len(matches) == 1:
        # rows below move up, so no gap is left and their order is kept
        sheet.delete_rows(matches[0])
    return len(matches)

# columns, as written by sheets_add_expense: amount, category, description, timestamp
# returns (expenses, skipped): skipped holds the sheet row numbers of rows that
# aren't valid expenses (blank amount, "$20" typed by hand, ...), so one bad
# row can't break /view or /summary
def _read_expenses():
    # unformatted: amounts come back as numbers even if the column is formatted
    # as currency, so a "$20.00" display doesn't make a good row look bad
    all_values = sheet.get_all_values(value_render_option=ValueRenderOption.unformatted)
    expenses, skipped = [], []
    for row_number, row in enumerate(all_values[1:], start=2):  # row 1 is the header
        row = [str(cell).strip() for cell in row] + [""] * 4  # pad short rows
        if not any(row):
            continue  # fully blank row: nothing to report
        try:
            amount = float(row[0])
        except ValueError:
            skipped.append(row_number)
            continue
        if not math.isfinite(amount):
            skipped.append(row_number)
            continue
        expenses.append({
            'ROW': row_number,
            'AMOUNT': amount,
            'CATEGORY': row[1],
            'ITEM': row[2],
            'TIMESTAMP': row[3],
        })
    return expenses, skipped

# all valid expenses, oldest first, and the row numbers that were skipped
def sheets_view_expenses():
    return _read_expenses()

# total per category, and the row numbers that were skipped
def sheets_view_summary():
    expenses, skipped = _read_expenses()
    category_total = defaultdict(float)
    for exp in expenses:
        category_total[exp['CATEGORY']] += exp['AMOUNT']
    return category_total, skipped

# the newest valid expense (the lowest one in the sheet), or None
def sheets_last_expense():
    expenses, _ = _read_expenses()
    return expenses[-1] if expenses else None

# delete the expense /undo showed, but only if that row still holds it:
# if the sheet was edited in between, nothing is deleted and False is returned
def sheets_delete_expense(expected):
    expenses, _ = _read_expenses()
    for exp in expenses:
        if exp == expected:
            sheet.delete_rows(exp['ROW'])
            return True
    return False

# total per category for the current calendar month (in TIMEZONE)
def sheets_month_spending():
    expenses, _ = _read_expenses()
    month = datetime.now(TZ).strftime("%Y-%m")  # timestamps start "YYYY-MM-DD"
    totals = defaultdict(float)
    for exp in expenses:
        if exp['TIMESTAMP'].startswith(month):
            totals[exp['CATEGORY']] += exp['AMOUNT']
    return totals

# --- budgets: a second tab with columns category | monthly budget ---

_budget_sheet = None

# the Budgets tab; with create=True it's made (with a header row) if missing,
# otherwise None is returned, so reading budgets never adds a tab
def _budgets(create=False):
    global _budget_sheet
    if _budget_sheet is None:
        try:
            _budget_sheet = spreadsheet.worksheet(BUDGET_WORKSHEET_NAME)
        except gspread.WorksheetNotFound:
            if not create:
                return None
            _budget_sheet = spreadsheet.add_worksheet(BUDGET_WORKSHEET_NAME, rows=20, cols=2)
            _budget_sheet.append_row(["Category", "Monthly budget"])
    return _budget_sheet

# rows of the Budgets tab as (row number, category, budget), skipping bad rows
def _budget_rows():
    tab = _budgets()
    if tab is None:
        return []
    values = tab.get_all_values(value_render_option=ValueRenderOption.unformatted)
    rows = []
    for row_number, row in enumerate(values[1:], start=2):
        row = [str(cell).strip() for cell in row] + ["", ""]
        try:
            budget = float(row[1])
        except ValueError:
            continue
        if row[0] and math.isfinite(budget) and budget > 0:
            rows.append((row_number, row[0], budget))
    return rows

# {category: monthly budget}
def sheets_get_budgets():
    return {category: budget for _, category, budget in _budget_rows()}

# set a category's monthly budget; None removes it
def sheets_set_budget(category, budget):
    for row_number, row_category, _ in _budget_rows():
        if row_category.lower() == category.lower():
            if budget is None:
                _budgets().delete_rows(row_number)
            else:
                _budgets().update_cell(row_number, 2, budget)
            return
    if budget is not None:
        _budgets(create=True).append_row([category, budget])
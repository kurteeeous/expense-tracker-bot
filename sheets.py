from datetime import datetime
from collections import defaultdict

import gspread

from config import SERVICE_ACCOUNT_FILE, SHEET_ID, WORKSHEET_NAME

# initialize client once
client = gspread.service_account(filename=SERVICE_ACCOUNT_FILE)
sheet = client.open_by_key(SHEET_ID).worksheet(WORKSHEET_NAME)

# upper-case the first letter only, leave the rest as typed ("kFC run" -> "KFC run")
def capitalise(text):
    return text[:1].upper() + text[1:]

def sheets_add_expense(amount, category, description):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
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
# [1:] skips the header row

# view all expenses
def sheets_view_expenses():
    records = sheet.get_all_values()[1:]
    return [
        {
            'ITEM': row[2],
            'AMOUNT': float(row[0]),
            'TIMESTAMP': row[3]
        }
        for row in records
    ]

def sheets_view_summary():
    records = sheet.get_all_values()[1:]
    category_total = defaultdict(float)

    for record in records:
        category = record[1]
        amount = float(record[0])
        category_total[category] += amount

    return category_total
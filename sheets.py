from datetime import datetime
from collections import defaultdict

import gspread

from config import SERVICE_ACCOUNT_FILE, SHEET_ID, WORKSHEET_NAME

# initialize client once
client = gspread.service_account(filename=SERVICE_ACCOUNT_FILE)
sheet = client.open_by_key(SHEET_ID).worksheet(WORKSHEET_NAME)

def sheets_add_expense(amount, category, description):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row = [amount, category, description, timestamp]
    sheet.append_row(row)

def sheets_remove_expense():
    all_values = sheet.get_all_values()
    if len(all_values) <= 1:
        return None
    last_row = all_values[-1]
    sheet.delete_rows(len(all_values))
    return last_row

# columns, as written by sheets_add_expense: amount, category, description, timestamp
# [1:] skips the header row

# view all expenses
def sheets_view_expenses():
    records = sheet.get_all_values()[1:]
    return [
        {
            'DESCRIPTION': row[2],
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
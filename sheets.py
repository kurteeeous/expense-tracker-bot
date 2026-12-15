from datetime import datetime
from collections import defaultdict

import gspread

from config import SERVICE_ACCOUNT_FILE, SHEET_ID, WORKSHEET_NAME

# initialize client once
client = gspread.service_account(filename=SERVICE_ACCOUNT_FILE)
sheet = client.open_by_key(SHEET_ID).worksheet(WORKSHEET_NAME)

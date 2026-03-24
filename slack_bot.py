#!/usr/bin/env python3
"""
Slack Bot — Personalized Survey Messages
=========================================
Reads an Excel file with two columns:
  Column A: email address
  Column B: number to substitute for XX in the message

Sends a personalized Slack DM to each user, replacing XX with their number.

SETUP:
  1. pip install -r requirements.txt
  2. Create a Slack app at https://api.slack.com/apps
     - Add User Token Scopes: users:read, users:read.email, chat:write, im:write
     - Install the app to your workspace
     - Copy the User OAuth Token (xoxp-...)
  3. Copy .env.example to .env and set SLACK_USER_TOKEN and EXCEL_FILE

USAGE:
  python slack_bot.py                    # uses EXCEL_FILE from .env
  python slack_bot.py data.xlsx          # pass Excel file as argument
  python slack_bot.py data.xlsx --dry-run  # preview messages without sending
"""

import os
import sys
import time
import argparse

from dotenv import load_dotenv
load_dotenv()

import openpyxl
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

# ===========================================================
# CONFIGURATION
# ===========================================================
SLACK_USER_TOKEN = os.environ.get("SLACK_USER_TOKEN", "")

MESSAGE_TEMPLATE = (
    "Buenas tardes! Por favor, recuerda rellenar lo que podrías conseguir de SeSo "
    "en el survey link de smartsheet. Necesitamos estos datos y para saber tu capacidad "
    "de SeSo para poder cubrir la necesidad de demanda correctamente. "
    "¿Podrías conseguir {xx} SeSo?"
)


# ===========================================================
# EXCEL READING
# ===========================================================
def read_excel(path):
    """
    Reads the Excel file and returns a list of (email, value) tuples.
    Expects column A = email, column B = XX value.
    Skips rows where either cell is empty.
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active

    rows = []
    for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if len(row) < 2:
            continue
        email = str(row[0]).strip() if row[0] is not None else ""
        value = str(row[1]).strip() if row[1] is not None else ""
        if not email or not value or email.lower() == "email":
            continue  # skip empty rows and header row
        rows.append((email, value))

    wb.close()
    return rows


# ===========================================================
# SLACK OPERATIONS
# ===========================================================
def lookup_user_by_email(client, email):
    """Returns the Slack user ID for a given email, or None if not found."""
    try:
        result = client.users_lookupByEmail(email=email)
        return result["user"]["id"]
    except SlackApiError as e:
        if e.response["error"] == "users_not_found":
            print(f"  [!] User not found in Slack: {email}")
        else:
            print(f"  [!] Slack error looking up {email}: {e.response['error']}")
        return None


def open_dm_channel(client, user_id):
    """Opens (or retrieves) a DM channel with a user and returns the channel ID."""
    result = client.conversations_open(users=user_id)
    return result["channel"]["id"]


def send_message(client, channel_id, text):
    """Sends a message to the given channel/DM."""
    client.chat_postMessage(channel=channel_id, text=text)


# ===========================================================
# MAIN
# ===========================================================
def run(excel_path, dry_run=False):
    if not SLACK_USER_TOKEN:
        print("ERROR: SLACK_USER_TOKEN is not set. Add it to your .env file.")
        sys.exit(1)

    if not os.path.exists(excel_path):
        print(f"ERROR: Excel file not found: {excel_path}")
        sys.exit(1)

    print(f"\nReading Excel file: {excel_path}")
    rows = read_excel(excel_path)
    print(f"Found {len(rows)} recipients.\n")

    if dry_run:
        print("DRY RUN — messages that would be sent:\n")
        for email, value in rows:
            msg = MESSAGE_TEMPLATE.format(xx=value)
            print(f"  To: {email}")
            print(f"  Message: {msg}\n")
        return

    client = WebClient(token=SLACK_USER_TOKEN)

    sent = 0
    failed = 0

    for email, value in rows:
        print(f"  Sending to {email} (XX={value})...", end=" ")
        user_id = lookup_user_by_email(client, email)
        if not user_id:
            failed += 1
            continue

        try:
            channel_id = open_dm_channel(client, user_id)
            msg = MESSAGE_TEMPLATE.format(xx=value)
            send_message(client, channel_id, msg)
            print("sent")
            sent += 1
        except SlackApiError as e:
            print(f"FAILED ({e.response['error']})")
            failed += 1

        time.sleep(1)  # stay within Slack rate limits (1 msg/sec is safe)

    print(f"\nDone. Sent: {sent}  |  Failed: {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Send personalized Slack DMs from an Excel file")
    parser.add_argument(
        "excel_file",
        nargs="?",
        default=os.environ.get("EXCEL_FILE", "data.xlsx"),
        help="Path to the Excel file (default: EXCEL_FILE env var or data.xlsx)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview messages without sending anything",
    )
    args = parser.parse_args()
    run(args.excel_file, dry_run=args.dry_run)

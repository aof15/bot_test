#!/usr/bin/env python3
"""
One-time setup: Creates the Google Sheet and saves the SPREADSHEET_ID to .env
Run this once with your OAuth token (from credentials/token.json) to create the sheet.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv, set_key
load_dotenv()

from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

TOKEN_FILE = os.path.join(os.path.dirname(__file__), "..", "credentials", "token.json")
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
ENV_FILE = os.path.join(os.path.dirname(__file__), "..", ".env")


def main():
    if not os.path.exists(TOKEN_FILE):
        print("❌ No token.json found. Run python setup.py first.")
        sys.exit(1)

    creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())

    sheets = build("sheets", "v4", credentials=creds)

    body = {
        "properties": {"title": "Precios Gasolina España 🇪🇸 — Tracker Automático"},
        "sheets": [
            {"properties": {"title": "Dashboard", "index": 0}},
            {"properties": {"title": "Resumen Diario", "index": 1}},
            {"properties": {"title": "Histórico", "index": 2}},
        ],
    }
    result = sheets.spreadsheets().create(body=body).execute()
    sid = result["spreadsheetId"]
    url = f"https://docs.google.com/spreadsheets/d/{sid}"

    # Save to .env
    if not os.path.exists(ENV_FILE):
        open(ENV_FILE, "w").close()
    set_key(ENV_FILE, "SPREADSHEET_ID", sid)

    print(f"\n✅ Spreadsheet created!")
    print(f"📊 URL: {url}")
    print(f"✅ SPREADSHEET_ID saved to .env")
    print(f"\nNext step: run  python gas_tracker/gas_tracker.py")


if __name__ == "__main__":
    main()

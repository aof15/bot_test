#!/usr/bin/env python3
"""
Spain Gas Price Tracker
=======================
Fetches daily fuel prices from Spain's official API (MINCOTUR) for all
19 autonomous communities and writes them to a Google Sheet.

Usage:
  python gas_tracker/gas_tracker.py

Environment variables required:
  SPREADSHEET_ID       - Google Sheet ID (created on first run if empty)
  GOOGLE_CREDENTIALS   - Service account JSON (as a string), OR
                         place service_account.json in gas_tracker/credentials/
"""

import json
import os
import sys
import time
from datetime import datetime, timezone

import requests
from googleapiclient.discovery import build
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

# ── Config ─────────────────────────────────────────────────────────────────

API_BASE = "https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes"

COMUNIDADES = [
    ("01", "Andalucía"),
    ("02", "Aragón"),
    ("03", "Asturias"),
    ("04", "Baleares"),
    ("05", "Canarias"),
    ("06", "Cantabria"),
    ("07", "Castilla-La Mancha"),
    ("08", "Castilla y León"),
    ("09", "Cataluña"),
    ("10", "Extremadura"),
    ("11", "Galicia"),
    ("12", "La Rioja"),
    ("13", "Madrid"),
    ("14", "Murcia"),
    ("15", "Navarra"),
    ("16", "País Vasco"),
    ("17", "C. Valenciana"),
    ("18", "Ceuta"),
    ("19", "Melilla"),
]

FUEL_FIELDS = {
    "G95 (€/L)":       "Precio Gasolina 95 E5",
    "G98 (€/L)":       "Precio Gasolina 98 E5",
    "Diésel (€/L)":    "Precio Gasoleo A",
    "Diésel+ (€/L)":   "Precio Gasoleo Premium",
    "GLP (€/L)":       "Precio Gases licuados del petróleo",
}

SHEET_HEADERS = ["Fecha", "Comunidad Autónoma"] + list(FUEL_FIELDS.keys()) + ["N.º Estaciones"]
CREDENTIALS_FILE = os.path.join(os.path.dirname(__file__), "credentials", "service_account.json")
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


# ── Google Auth ─────────────────────────────────────────────────────────────

def get_sheets_service():
    creds = None

    # Option 1: Service account JSON from env var (for GitHub Actions)
    sa_json = os.environ.get("GOOGLE_CREDENTIALS")
    if sa_json:
        info = json.loads(sa_json)
        creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)

    # Option 2: Service account JSON file
    elif os.path.exists(CREDENTIALS_FILE):
        creds = service_account.Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)

    else:
        print("❌ No Google credentials found.")
        print("   Set GOOGLE_CREDENTIALS env var or place service_account.json in gas_tracker/credentials/")
        sys.exit(1)

    return build("sheets", "v4", credentials=creds)


# ── API ─────────────────────────────────────────────────────────────────────

def fetch_stations(comunidad_id: str) -> list:
    url = f"{API_BASE}/EstacionesTerrestres/FiltroCCAA/{comunidad_id}/"
    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        return resp.json().get("ListaEESSPrecio", [])
    except Exception as e:
        print(f"  ⚠️  Error fetching CCAA {comunidad_id}: {e}")
        return []


def calc_avg(stations: list, field: str) -> str | None:
    prices = []
    for s in stations:
        raw = s.get(field, "").replace(",", ".")
        try:
            val = float(raw)
            if val > 0:
                prices.append(val)
        except ValueError:
            pass
    if not prices:
        return None
    return f"{sum(prices) / len(prices):.4f}"


# ── Sheets Helpers ──────────────────────────────────────────────────────────

def get_or_create_spreadsheet(sheets_svc, spreadsheet_id: str | None) -> str:
    if spreadsheet_id:
        return spreadsheet_id

    body = {
        "properties": {"title": "Precios Gasolina España 🇪🇸 — Tracker Automático"},
        "sheets": [
            {"properties": {"title": "Dashboard"}},
            {"properties": {"title": "Resumen Diario"}},
            {"properties": {"title": "Histórico"}},
        ],
    }
    result = sheets_svc.spreadsheets().create(body=body).execute()
    sid = result["spreadsheetId"]
    print(f"✅ Created spreadsheet: https://docs.google.com/spreadsheets/d/{sid}")
    return sid


def ensure_headers(sheets_svc, sid: str, sheet_name: str, headers: list):
    result = sheets_svc.spreadsheets().values().get(
        spreadsheetId=sid, range=f"{sheet_name}!A1:Z1"
    ).execute()
    existing = result.get("values", [[]])[0]
    if existing != headers:
        sheets_svc.spreadsheets().values().update(
            spreadsheetId=sid,
            range=f"{sheet_name}!A1",
            valueInputOption="RAW",
            body={"values": [headers]},
        ).execute()


def append_rows(sheets_svc, sid: str, sheet_name: str, rows: list):
    sheets_svc.spreadsheets().values().append(
        spreadsheetId=sid,
        range=f"{sheet_name}!A:Z",
        valueInputOption="RAW",
        insertDataOption="INSERT_ROWS",
        body={"values": rows},
    ).execute()


def update_dashboard(sheets_svc, sid: str, rows: list, today: str):
    """Overwrite the Dashboard sheet with today's latest data."""
    headers = SHEET_HEADERS
    title_row = [["Precios de Combustible en España — Datos Oficiales MINCOTUR"]]
    date_row = [[f"Última actualización: {today}"]]
    data = [headers] + rows

    sheets_svc.spreadsheets().values().clear(
        spreadsheetId=sid, range="Dashboard!A:Z"
    ).execute()
    sheets_svc.spreadsheets().values().update(
        spreadsheetId=sid,
        range="Dashboard!A1",
        valueInputOption="RAW",
        body={"values": title_row + date_row + [[]] + data},
    ).execute()


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    from dotenv import load_dotenv
    load_dotenv()

    spreadsheet_id = os.environ.get("SPREADSHEET_ID", "").strip() or None
    today = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")

    print(f"\n{'='*55}")
    print(f"  Spain Gas Price Tracker  —  {today}")
    print(f"{'='*55}\n")

    sheets_svc = get_sheets_service()
    spreadsheet_id = get_or_create_spreadsheet(sheets_svc, spreadsheet_id)

    # Ensure sheets have headers
    ensure_headers(sheets_svc, spreadsheet_id, "Resumen Diario", SHEET_HEADERS)
    ensure_headers(sheets_svc, spreadsheet_id, "Histórico", SHEET_HEADERS)

    rows = []
    for ccaa_id, ccaa_name in COMUNIDADES:
        print(f"  Fetching {ccaa_name}...", end=" ", flush=True)
        stations = fetch_stations(ccaa_id)
        if not stations:
            print("no data")
            continue

        row = [today, ccaa_name]
        for label, field in FUEL_FIELDS.items():
            row.append(calc_avg(stations, field) or "")
        row.append(len(stations))
        rows.append(row)
        print(f"✓  ({len(stations)} estaciones)  G95={row[2]}")
        time.sleep(0.3)

    if not rows:
        print("\n❌ No data fetched. API may be temporarily unavailable.")
        sys.exit(1)

    append_rows(sheets_svc, spreadsheet_id, "Resumen Diario", rows)
    append_rows(sheets_svc, spreadsheet_id, "Histórico", rows)
    update_dashboard(sheets_svc, spreadsheet_id, rows, today)

    url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"
    print(f"\n✅ Updated {len(rows)} regions successfully!")
    print(f"📊 Spreadsheet: {url}\n")

    # Write spreadsheet ID to file so GitHub Actions can save it as output
    with open("spreadsheet_id.txt", "w") as f:
        f.write(spreadsheet_id)


if __name__ == "__main__":
    main()

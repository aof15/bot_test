#!/usr/bin/env python3
"""
Agente de Búsqueda de Talleres de Furgonetas en España
=======================================================
Este agente:
  1. Busca talleres de furgonetas en toda España usando Google Maps
  2. Guarda los talleres en un Google Sheet con sus datos de contacto
  3. Envía un email personalizado a cada taller (en español) preguntando:
       - Tarifas diarias de reparación
       - Lista de espera
       - Tipo de reparaciones (carrocería, mecánica o ambas)
  4. Cuando un taller responde, extrae la información y actualiza la hoja

USO LOCAL (menú interactivo):
  python agent.py

USO EN SERVIDOR (sin interacción, para cron/cloud):
  python agent.py search    -- Busca talleres y los añade a la hoja
  python agent.py email     -- Envía emails a todos los talleres con email
  python agent.py monitor   -- Comprueba respuestas y actualiza la hoja
  python agent.py all       -- Ejecuta los 3 pasos seguidos

REQUISITOS PREVIOS:
  1. Ejecuta: pip install -r requirements.txt
  2. Ejecuta: python setup.py   (para autenticación Google, solo una vez)
  3. Copia .env.example a .env y rellena los valores
"""

import os
import sys
import json
import base64
import time
import re
import logging
import argparse
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

import anthropic
import googlemaps
import requests
from bs4 import BeautifulSoup
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# ===========================================================
# CONFIGURATION
# ===========================================================
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
SPREADSHEET_ID = os.environ.get("SPREADSHEET_ID", "")
YOUR_NAME = os.environ.get("YOUR_NAME", "")
YOUR_EMAIL = os.environ.get("YOUR_EMAIL", "")

CREDENTIALS_FILE = "credentials/credentials.json"
TOKEN_FILE = "credentials/token.json"

GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]

# Spanish cities to search in (major cities across all regions)
SPAIN_CITIES = [
    "Madrid", "Barcelona", "Valencia", "Sevilla", "Zaragoza",
    "Málaga", "Murcia", "Palma de Mallorca", "Las Palmas de Gran Canaria",
    "Bilbao", "Alicante", "Córdoba", "Valladolid", "Vigo", "Gijón",
    "Granada", "Vitoria-Gasteiz", "Elche", "Oviedo", "Badalona",
    "Cartagena", "Terrassa", "Jerez de la Frontera", "Sabadell",
    "Móstoles", "Santa Cruz de Tenerife", "Alcalá de Henares",
    "Pamplona", "Fuenlabrada", "Almería", "Leganés", "San Sebastián",
    "Burgos", "Santander", "Castellón de la Plana", "Albacete",
    "Logroño", "Salamanca", "Huelva", "Badajoz",
]

# Search terms to use in Google Maps
SEARCH_KEYWORDS = [
    "taller furgonetas",
    "taller reparación furgonetas reparto",
    "taller vehículos industriales",
]

# ===========================================================
# GOOGLE SHEETS COLUMN MAP (1-indexed, A=1, B=2, ...)
# ===========================================================
COL_NAME = 1          # A - Nombre del Taller
COL_CITY = 2          # B - Ciudad
COL_ADDRESS = 3       # C - Dirección
COL_PHONE = 4         # D - Teléfono
COL_EMAIL = 5         # E - Email
COL_WEBSITE = 6       # F - Website
COL_EMAIL_SENT = 7    # G - Email Enviado (Sí/No)
COL_DATE_SENT = 8     # H - Fecha Envío
COL_THREAD_ID = 9     # I - Thread ID (interno, para rastrear respuestas)
COL_REPLY_RECEIVED = 10  # J - Respuesta Recibida (Sí/No)
COL_DAILY_RATE = 11   # K - Tarifa Diaria
COL_WAITLIST = 12     # L - Lista de Espera
COL_REPAIR_TYPE = 13  # M - Tipo de Reparación
COL_NOTES = 14        # N - Notas

SHEET_HEADERS = [
    "Nombre del Taller", "Ciudad", "Dirección", "Teléfono", "Email",
    "Website", "Email Enviado", "Fecha Envío", "Thread ID",
    "Respuesta Recibida", "Tarifa Diaria", "Lista de Espera",
    "Tipo de Reparación", "Notas"
]


# ===========================================================
# GOOGLE AUTHENTICATION
# ===========================================================
def get_google_services():
    """
    Authenticates with Google and returns Gmail and Sheets service objects.
    On first run, opens a browser window for authorization.
    """
    creds = None

    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, GOOGLE_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("  🔄 Renovando token de Google...")
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                print(f"\n❌ No se encontró: {CREDENTIALS_FILE}")
                print("   Ejecuta primero: python setup.py")
                sys.exit(1)
            print("  🌐 Abriendo navegador para autenticación Google...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, GOOGLE_SCOPES)
            creds = flow.run_local_server(port=0)

        os.makedirs("credentials", exist_ok=True)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    gmail = build("gmail", "v1", credentials=creds)
    sheets = build("sheets", "v4", credentials=creds)
    return gmail, sheets


# ===========================================================
# GOOGLE MAPS — WORKSHOP SEARCH
# ===========================================================
def search_workshops_in_city(gmaps, city, keyword):
    """
    Uses Google Maps Places API to find van workshops in a given city.
    Returns a list of workshop dicts with name, address, phone, website.
    """
    workshops = []
    try:
        results = gmaps.places(
            query=f"{keyword} {city} España",
            language="es",
        )
        while True:
            for place in results.get("results", []):
                place_id = place.get("place_id")
                if not place_id:
                    continue
                # Fetch detailed info (name, address, phone, website)
                details = gmaps.place(
                    place_id=place_id,
                    fields=[
                        "name", "formatted_address",
                        "formatted_phone_number", "website",
                        "international_phone_number",
                    ],
                    language="es",
                )
                r = details.get("result", {})
                workshops.append({
                    "name": r.get("name", place.get("name", "")),
                    "city": city,
                    "address": r.get("formatted_address", ""),
                    "phone": r.get("formatted_phone_number") or r.get("international_phone_number", ""),
                    "email": "",       # Google Maps rarely has emails; we scrape from website
                    "website": r.get("website", ""),
                })
                time.sleep(0.15)  # Be polite to the API

            next_token = results.get("next_page_token")
            if not next_token:
                break
            time.sleep(2)  # Google requires a short wait before using next_page_token
            results = gmaps.places(page_token=next_token)

    except Exception as e:
        print(f"    ⚠️  Error al buscar en {city} ({keyword}): {e}")

    return workshops


def extract_email_from_website(url):
    """
    Tries to find a contact email on a workshop's website.
    Checks mailto: links first (most reliable), then scans page text.
    """
    if not url:
        return ""
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; VanWorkshopResearch/1.0)"}
        resp = requests.get(url, headers=headers, timeout=10, allow_redirects=True)
        if resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.text, "html.parser")

        # Priority 1: mailto: links are the most reliable
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if href.startswith("mailto:"):
                email = href.replace("mailto:", "").split("?")[0].strip().lower()
                if "@" in email and is_valid_contact_email(email):
                    return email

        # Priority 2: scan visible text for email patterns
        text = soup.get_text(separator=" ")
        found = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", text)
        for email in found:
            email = email.lower()
            if is_valid_contact_email(email):
                return email

    except Exception:
        pass
    return ""


def is_valid_contact_email(email):
    """Filters out non-contact emails like noreply@, example@, etc."""
    blocked = ["noreply", "no-reply", "donotreply", "example", "@w3.", "sentry",
               "jquery", "schema.org", "@2x", ".png", ".jpg", ".gif"]
    return not any(b in email.lower() for b in blocked)


# ===========================================================
# GOOGLE SHEETS OPERATIONS
# ===========================================================
def ensure_sheet_headers(sheets, spreadsheet_id):
    """Creates the header row in the sheet if it doesn't exist yet."""
    result = sheets.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range="Sheet1!A1:N1"
    ).execute()

    existing = result.get("values", [])
    if not existing or existing[0] != SHEET_HEADERS:
        sheets.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range="Sheet1!A1:N1",
            valueInputOption="RAW",
            body={"values": [SHEET_HEADERS]}
        ).execute()
        print("  ✅ Encabezados creados en la hoja")


def get_all_rows(sheets, spreadsheet_id):
    """Returns all data rows from the sheet (excludes header row)."""
    result = sheets.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range="Sheet1!A2:N1000"
    ).execute()
    return result.get("values", [])


def add_workshop_row(sheets, spreadsheet_id, workshop):
    """Appends a new workshop as a row at the bottom of the sheet."""
    row = [
        workshop.get("name", ""),
        workshop.get("city", ""),
        workshop.get("address", ""),
        workshop.get("phone", ""),
        workshop.get("email", ""),
        workshop.get("website", ""),
        "No", "", "", "No", "", "", "", ""   # Tracking columns start empty
    ]
    sheets.spreadsheets().values().append(
        spreadsheetId=spreadsheet_id,
        range="Sheet1!A:N",
        valueInputOption="RAW",
        insertDataOption="INSERT_ROWS",
        body={"values": [row]}
    ).execute()


def update_cell(sheets, spreadsheet_id, row_number, col_index, value):
    """
    Updates a single cell.
    row_number: 2 = first data row (row 1 is header).
    col_index: 1=A, 2=B, ... 14=N
    """
    col_letter = chr(64 + col_index)
    sheets.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=f"Sheet1!{col_letter}{row_number}",
        valueInputOption="RAW",
        body={"values": [[value]]}
    ).execute()


def update_row_fields(sheets, spreadsheet_id, row_number, field_dict):
    """Updates multiple cells in a row. field_dict: {col_index: value}"""
    for col_index, value in field_dict.items():
        update_cell(sheets, spreadsheet_id, row_number, col_index, value)


def workshop_exists(existing_rows, name, city):
    """Checks if a workshop is already in the sheet to avoid duplicates."""
    for row in existing_rows:
        if len(row) >= 2:
            if row[0].strip().lower() == name.strip().lower() and \
               row[1].strip().lower() == city.strip().lower():
                return True
    return False


def get_row_value(row, col_index):
    """Safely get a value from a row list (col_index is 1-based)."""
    idx = col_index - 1
    return row[idx] if idx < len(row) else ""


# ===========================================================
# EMAIL — SEND
# ===========================================================
def compose_email_body(workshop_name, claude_client):
    """
    Uses Claude to write a personalized, professional email in Spanish
    to a van workshop asking about their rates, waitlist, and services.
    """
    response = claude_client.messages.create(
        model="claude-opus-4-6",
        max_tokens=800,
        messages=[{
            "role": "user",
            "content": (
                f'Escribe un email profesional y cordial en español para el taller "{workshop_name}". '
                f'El email debe solicitar la siguiente información:\n'
                f'1. Sus tarifas diarias de reparación para furgonetas de reparto\n'
                f'2. Si actualmente tienen lista de espera y cuál es el tiempo de espera aproximado\n'
                f'3. Qué tipo de reparaciones realizan: carrocería, mecánica, o ambas\n\n'
                f'El tono debe ser educado y directo. Firma el email como "{YOUR_NAME}".\n'
                f'Devuelve SOLO el cuerpo del email (sin asunto, sin explicaciones).'
            )
        }]
    )
    return response.content[0].text


def send_gmail(gmail, to_email, workshop_name, body_text):
    """
    Sends an email via Gmail API and returns the Gmail thread ID
    (used later to detect replies).
    """
    msg = MIMEMultipart()
    msg["to"] = to_email
    msg["from"] = YOUR_EMAIL
    msg["subject"] = f"Consulta sobre tarifas y servicios para furgonetas — {workshop_name}"
    msg.attach(MIMEText(body_text, "plain", "utf-8"))

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    sent = gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
    return sent.get("threadId", "")


# ===========================================================
# EMAIL — READ REPLIES
# ===========================================================
def get_reply_text(gmail, thread_id):
    """
    Checks if a Gmail thread has a reply (more than 1 message).
    Returns the body text of the last message, or None if no reply yet.
    """
    try:
        thread = gmail.users().threads().get(userId="me", id=thread_id).execute()
        messages = thread.get("messages", [])
        if len(messages) <= 1:
            return None  # No reply yet
        last_msg = messages[-1]
        return extract_body_from_payload(last_msg.get("payload", {}))
    except Exception as e:
        print(f"    ⚠️  Error al comprobar thread {thread_id}: {e}")
        return None


def extract_body_from_payload(payload):
    """Recursively extracts plain text from a Gmail message payload."""
    mime_type = payload.get("mimeType", "")
    if mime_type == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
    for part in payload.get("parts", []):
        result = extract_body_from_payload(part)
        if result:
            return result
    return ""


def parse_reply_with_claude(reply_text, workshop_name, claude_client):
    """
    Uses Claude to extract structured info from a workshop's reply email.
    Returns a dict with: tarifa_diaria, lista_de_espera, tipo_reparacion, notas.
    """
    response = claude_client.messages.create(
        model="claude-opus-4-6",
        max_tokens=600,
        messages=[{
            "role": "user",
            "content": (
                f'Este es el texto de la respuesta del taller "{workshop_name}" '
                f'a mi consulta sobre tarifas, lista de espera y tipo de reparaciones.\n\n'
                f'RESPUESTA:\n{reply_text[:3000]}\n\n'
                f'Extrae la información y devuelve SOLO un JSON válido con estos campos:\n'
                f'{{\n'
                f'  "tarifa_diaria": "la tarifa o rango de tarifas mencionadas, o \\"No especificada\\"",\n'
                f'  "lista_de_espera": "información sobre la espera, o \\"No especificada\\"",\n'
                f'  "tipo_reparacion": "una de: Carrocería / Mecánica / Ambas / No especificado",\n'
                f'  "notas": "cualquier otra info relevante (máximo 150 caracteres)"\n'
                f'}}'
            )
        }]
    )
    text = response.content[0].text.strip()
    # Strip markdown code fences if Claude adds them
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {
            "tarifa_diaria": "Error al procesar",
            "lista_de_espera": "Error al procesar",
            "tipo_reparacion": "No especificado",
            "notas": reply_text[:150],
        }


# ===========================================================
# AGENT STEPS
# ===========================================================
def step_1_search_workshops(sheets, gmaps):
    """
    Step 1: Search Google Maps for van workshops across Spain
    and add new ones to the Google Sheet.
    """
    print("\n" + "=" * 55)
    print("  PASO 1: Buscando talleres de furgonetas en España")
    print("=" * 55)
    print("Esto puede tardar 10-20 minutos (muchas ciudades).\n")

    ensure_sheet_headers(sheets, SPREADSHEET_ID)
    existing_rows = get_all_rows(sheets, SPREADSHEET_ID)

    added = 0
    seen = set()  # (name.lower, city.lower) to avoid duplicates across keywords

    for city in SPAIN_CITIES:
        print(f"\n📍 {city}")
        for keyword in SEARCH_KEYWORDS:
            found = search_workshops_in_city(gmaps, city, keyword)
            for w in found:
                key = (w["name"].strip().lower(), city.strip().lower())
                if key in seen:
                    continue
                if workshop_exists(existing_rows, w["name"], city):
                    seen.add(key)
                    continue
                seen.add(key)

                # Try to find email from the workshop's website
                if not w["email"] and w["website"]:
                    print(f"  🔎 Buscando email en web: {w['name']}...")
                    w["email"] = extract_email_from_website(w["website"])

                add_workshop_row(sheets, SPREADSHEET_ID, w)
                existing_rows.append([
                    w["name"], w["city"], w["address"],
                    w["phone"], w["email"], w["website"]
                ])
                added += 1
                email_display = w["email"] if w["email"] else "sin email"
                print(f"  ✅ {w['name']} — {email_display}")

    print(f"\n✅ Búsqueda completada. {added} talleres nuevos añadidos a la hoja.")
    print(f"📊 Ver hoja: https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}")


def step_2_send_emails(gmail, sheets, claude_client):
    """
    Step 2: Send a personalized email (in Spanish) to every workshop
    in the sheet that has an email address and hasn't been contacted yet.
    """
    print("\n" + "=" * 55)
    print("  PASO 2: Enviando emails a los talleres")
    print("=" * 55)

    rows = get_all_rows(sheets, SPREADSHEET_ID)
    sent_count = 0
    skipped_no_email = 0
    skipped_already_sent = 0

    for i, row in enumerate(rows):
        row_number = i + 2  # +2 because row 1 is headers

        name = get_row_value(row, COL_NAME)
        email = get_row_value(row, COL_EMAIL)
        already_sent = get_row_value(row, COL_EMAIL_SENT)

        if not name:
            continue

        if already_sent == "Sí":
            skipped_already_sent += 1
            continue

        if not email:
            print(f"  ⏭️  Sin email: {name}")
            skipped_no_email += 1
            continue

        try:
            print(f"  📤 Enviando a {name} ({email})...")
            body = compose_email_body(name, claude_client)
            thread_id = send_gmail(gmail, email, name, body)

            update_row_fields(sheets, SPREADSHEET_ID, row_number, {
                COL_EMAIL_SENT: "Sí",
                COL_DATE_SENT: datetime.now().strftime("%d/%m/%Y %H:%M"),
                COL_THREAD_ID: thread_id,
            })
            sent_count += 1
            time.sleep(2)  # Avoid hitting Gmail rate limits

        except Exception as e:
            print(f"  ❌ Error al enviar a {name}: {e}")

    print(f"\n✅ Emails enviados: {sent_count}")
    print(f"   Omitidos (ya enviados): {skipped_already_sent}")
    print(f"   Omitidos (sin email):   {skipped_no_email}")


def step_3_monitor_replies(gmail, sheets, claude_client):
    """
    Step 3: Check every sent email thread for replies.
    When a reply is found, Claude extracts the info and updates the sheet.
    """
    print("\n" + "=" * 55)
    print("  PASO 3: Comprobando respuestas de talleres")
    print("=" * 55)

    rows = get_all_rows(sheets, SPREADSHEET_ID)
    new_replies = 0

    for i, row in enumerate(rows):
        row_number = i + 2

        name = get_row_value(row, COL_NAME)
        thread_id = get_row_value(row, COL_THREAD_ID)
        reply_received = get_row_value(row, COL_REPLY_RECEIVED)

        if not thread_id or reply_received == "Sí":
            continue

        print(f"  🔍 {name}...", end=" ", flush=True)
        reply_text = get_reply_text(gmail, thread_id)

        if reply_text:
            print("📩 Respuesta recibida! Procesando...")
            parsed = parse_reply_with_claude(reply_text, name, claude_client)
            update_row_fields(sheets, SPREADSHEET_ID, row_number, {
                COL_REPLY_RECEIVED: "Sí",
                COL_DAILY_RATE: parsed.get("tarifa_diaria", ""),
                COL_WAITLIST: parsed.get("lista_de_espera", ""),
                COL_REPAIR_TYPE: parsed.get("tipo_reparacion", ""),
                COL_NOTES: parsed.get("notas", ""),
            })
            new_replies += 1
            print(f"    💰 Tarifa: {parsed.get('tarifa_diaria')}")
            print(f"    ⏳ Espera: {parsed.get('lista_de_espera')}")
            print(f"    🔧 Tipo:   {parsed.get('tipo_reparacion')}")
        else:
            print("sin respuesta aún")

    if new_replies == 0:
        print("\n  No hay nuevas respuestas todavía.")
    else:
        print(f"\n✅ {new_replies} nuevas respuestas procesadas y guardadas en la hoja.")

    print(f"\n📊 Ver hoja: https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}")


# ===========================================================
# LOGGING — writes to console AND to logs/agent.log on server
# ===========================================================
def setup_logging():
    """Set up logging so output goes to both console and a log file."""
    os.makedirs("logs", exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("logs/agent.log", encoding="utf-8"),
        ],
    )


# ===========================================================
# CONFIG CHECK
# ===========================================================
def check_config():
    """Validates that all required environment variables are set."""
    missing = []
    if not ANTHROPIC_API_KEY:
        missing.append("ANTHROPIC_API_KEY")
    if not GOOGLE_MAPS_API_KEY:
        missing.append("GOOGLE_MAPS_API_KEY")
    if not SPREADSHEET_ID:
        missing.append("SPREADSHEET_ID")
    if not YOUR_EMAIL:
        missing.append("YOUR_EMAIL")
    if not YOUR_NAME:
        missing.append("YOUR_NAME")

    if missing:
        print("\n❌ Faltan variables en el archivo .env:")
        for v in missing:
            print(f"   - {v}")
        print("\nCopia el archivo .env.example a .env y rellena los valores.")
        sys.exit(1)


def init_clients():
    """Initialize and return all API clients."""
    claude_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    gmaps_client = googlemaps.Client(key=GOOGLE_MAPS_API_KEY)
    gmail_service, sheets_service = get_google_services()
    return claude_client, gmaps_client, gmail_service, sheets_service


def run_step(step, claude_client, gmaps_client, gmail_service, sheets_service):
    """Run a specific step by name."""
    if step == "search":
        step_1_search_workshops(sheets_service, gmaps_client)
    elif step == "email":
        step_2_send_emails(gmail_service, sheets_service, claude_client)
    elif step == "monitor":
        step_3_monitor_replies(gmail_service, sheets_service, claude_client)
    elif step == "all":
        step_1_search_workshops(sheets_service, gmaps_client)
        step_2_send_emails(gmail_service, sheets_service, claude_client)
        step_3_monitor_replies(gmail_service, sheets_service, claude_client)


# ===========================================================
# ENTRY POINT
# ===========================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Agente de talleres de furgonetas en España"
    )
    parser.add_argument(
        "step",
        nargs="?",
        choices=["search", "email", "monitor", "all"],
        help=(
            "Paso a ejecutar: search (buscar talleres), email (enviar emails), "
            "monitor (comprobar respuestas), all (todo). "
            "Si se omite, se muestra el menú interactivo."
        ),
    )
    args = parser.parse_args()

    setup_logging()
    check_config()

    print()
    print("=" * 55)
    print("  🚐 AGENTE DE TALLERES DE FURGONETAS — ESPAÑA")
    print("=" * 55)

    print("\n  Conectando con Google y Anthropic...")
    try:
        claude_client, gmaps_client, gmail_service, sheets_service = init_clients()
        print("  ✅ Conexiones establecidas")
    except Exception as e:
        print(f"\n❌ Error al conectar: {e}")
        sys.exit(1)

    if args.step:
        # ── SERVER / HEADLESS MODE ──────────────────────────
        # Called with a step argument: python agent.py monitor
        # This is used by cron jobs and cloud schedulers.
        print(f"\n  Modo servidor — ejecutando: {args.step}\n")
        run_step(args.step, claude_client, gmaps_client, gmail_service, sheets_service)
    else:
        # ── INTERACTIVE MENU (local use) ────────────────────
        print()
        print("  ¿Qué quieres hacer?\n")
        print("  1. Buscar talleres y añadirlos a la hoja         (Paso 1)")
        print("  2. Enviar emails a los talleres encontrados      (Paso 2)")
        print("  3. Comprobar respuestas y actualizar la hoja     (Paso 3)")
        print("  4. Hacer todo de golpe                    (Pasos 1 + 2 + 3)")
        print("  5. Salir")
        print()

        choice = input("  Elige una opción (1-5): ").strip()
        step_map = {"1": "search", "2": "email", "3": "monitor", "4": "all"}

        if choice == "5":
            print("\n  ¡Hasta luego!")
            sys.exit(0)
        elif choice in step_map:
            run_step(step_map[choice], claude_client, gmaps_client, gmail_service, sheets_service)
        else:
            print("\n  Opción no válida. Ejecuta el script de nuevo.")
            sys.exit(1)

    print()
    print("  ✅ ¡Listo! Revisa tu Google Sheet para ver los resultados.")
    print(f"  📊 Hoja: https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}")
    print()

#!/usr/bin/env python3
"""
CONFIGURACIÓN INICIAL - Ejecuta este script UNA SOLA VEZ antes de usar agent.py

Este script te guía para autenticar tu cuenta de Google.
Necesitarás un archivo "credentials.json" descargado de Google Cloud Console.

Pasos previos:
  1. Ve a https://console.cloud.google.com/
  2. Crea un proyecto nuevo (o usa uno existente)
  3. Activa las APIs:
       - Gmail API
       - Google Sheets API
       - Places API (para Google Maps)
  4. Ve a "Credenciales" > "Crear credencial" > "ID de cliente OAuth 2.0"
  5. Tipo de aplicación: "Aplicación de escritorio"
  6. Descarga el JSON y guárdalo como: credentials/credentials.json
  7. Ejecuta este script: python setup.py
"""

import os
import sys

CREDENTIALS_FILE = "credentials/credentials.json"
TOKEN_FILE = "credentials/token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]


def main():
    print("=" * 60)
    print("  CONFIGURACIÓN INICIAL - AGENTE DE TALLERES DE FURGONETAS")
    print("=" * 60)
    print()

    # Check for required packages
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("❌ Faltan paquetes. Ejecuta primero:")
        print("   pip install -r requirements.txt")
        sys.exit(1)

    # Check credentials file
    if not os.path.exists(CREDENTIALS_FILE):
        print(f"❌ No se encontró: {CREDENTIALS_FILE}")
        print()
        print("Pasos para obtener el archivo credentials.json:")
        print()
        print("  1. Abre: https://console.cloud.google.com/")
        print("  2. Crea un proyecto nuevo")
        print("  3. Menú izquierdo > 'APIs y servicios' > 'Biblioteca'")
        print("     Activa estas APIs (búscalas una por una):")
        print("       - Gmail API")
        print("       - Google Sheets API")
        print("       - Places API")
        print()
        print("  4. Menú izquierdo > 'APIs y servicios' > 'Credenciales'")
        print("  5. Botón 'Crear credenciales' > 'ID de cliente de OAuth 2.0'")
        print("  6. Tipo de aplicación: 'Aplicación de escritorio'")
        print("  7. Haz clic en 'Crear' y luego en el botón de descarga (↓)")
        print("  8. Renombra el archivo descargado a 'credentials.json'")
        print(f"  9. Muévelo a la carpeta: credentials/")
        print()
        print("  Luego vuelve a ejecutar: python setup.py")
        sys.exit(1)

    print("✅ Archivo credentials.json encontrado")
    print()
    print("Se abrirá una ventana del navegador para que inicies sesión")
    print("con tu cuenta de Google y concedas permisos al agente.")
    print()
    input("Pulsa ENTER para continuar...")
    print()

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
    creds = flow.run_local_server(port=0)

    os.makedirs("credentials", exist_ok=True)
    with open(TOKEN_FILE, "w") as f:
        f.write(creds.to_json())

    print()
    print("✅ ¡Autenticación completada con éxito!")
    print(f"✅ Token guardado en: {TOKEN_FILE}")
    print()
    print("Ahora configura el archivo .env (copia .env.example a .env")
    print("y rellena todos los valores), luego ejecuta: python agent.py")


if __name__ == "__main__":
    main()

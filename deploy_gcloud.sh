#!/bin/bash
# =============================================================
# deploy_gcloud.sh — Despliega el agente en Google Cloud
# =============================================================
#
# REQUISITOS ANTES DE EJECUTAR ESTE SCRIPT:
#   1. Tener Google Cloud CLI instalado:
#        https://cloud.google.com/sdk/docs/install
#   2. Haber ejecutado: gcloud auth login
#   3. Haber completado la configuración local:
#        python setup.py    (genera credentials/token.json)
#        cp .env.example .env   (y rellenado los valores)
#
# USO:
#   chmod +x deploy_gcloud.sh
#   ./deploy_gcloud.sh
#
# QUÉ HACE ESTE SCRIPT:
#   1. Crea una máquina virtual gratuita (e2-micro) en Google Cloud
#   2. Sube todos los archivos del proyecto a la VM
#   3. Instala Python y las dependencias
#   4. Configura un cron job para que el agente compruebe
#      respuestas cada hora automáticamente
# =============================================================

set -e  # Stop on any error

# ── CONFIGURACIÓN ─────────────────────────────────────────
PROJECT_ID=$(gcloud config get-value project 2>/dev/null)
VM_NAME="van-workshop-agent"
ZONE="europe-west1-b"        # Belgium (close to Spain, low latency)
MACHINE_TYPE="e2-micro"      # Always free tier (within quota)
REMOTE_DIR="/home/agent/van-agent"
# ──────────────────────────────────────────────────────────

echo ""
echo "============================================================"
echo "  DESPLIEGUE DEL AGENTE EN GOOGLE CLOUD"
echo "============================================================"
echo ""

# Check gcloud is installed
if ! command -v gcloud &> /dev/null; then
    echo "❌ Google Cloud CLI no está instalado."
    echo "   Instálalo en: https://cloud.google.com/sdk/docs/install"
    exit 1
fi

# Check project is set
if [ -z "$PROJECT_ID" ]; then
    echo "❌ No tienes un proyecto de Google Cloud configurado."
    echo "   Ejecuta: gcloud config set project TU_PROJECT_ID"
    exit 1
fi
echo "✅ Proyecto: $PROJECT_ID"

# Check required local files exist
if [ ! -f ".env" ]; then
    echo "❌ Falta el archivo .env. Copia .env.example a .env y rellénalo."
    exit 1
fi
if [ ! -f "credentials/token.json" ]; then
    echo "❌ Falta credentials/token.json"
    echo "   Ejecuta primero: python setup.py"
    exit 1
fi
if [ ! -f "credentials/credentials.json" ]; then
    echo "❌ Falta credentials/credentials.json"
    echo "   Ejecuta primero: python setup.py"
    exit 1
fi
echo "✅ Archivos locales encontrados"

# ── STEP 1: Create the VM ─────────────────────────────────
echo ""
echo "📦 Creando máquina virtual (puede tardar 1-2 minutos)..."

# Check if VM already exists
if gcloud compute instances describe "$VM_NAME" --zone="$ZONE" &>/dev/null; then
    echo "  ℹ️  La VM '$VM_NAME' ya existe. Usando la existente."
else
    gcloud compute instances create "$VM_NAME" \
        --zone="$ZONE" \
        --machine-type="$MACHINE_TYPE" \
        --image-family="debian-12" \
        --image-project="debian-cloud" \
        --boot-disk-size="10GB" \
        --tags="van-agent" \
        --metadata="startup-script=apt-get update -y && apt-get install -y python3 python3-pip"

    echo "  ✅ VM creada: $VM_NAME ($ZONE)"
    echo "  ⏳ Esperando que la VM arranque..."
    sleep 30
fi

# ── STEP 2: Upload project files ─────────────────────────
echo ""
echo "📤 Subiendo archivos del proyecto a la VM..."

# Create remote directory
gcloud compute ssh "$VM_NAME" --zone="$ZONE" \
    --command="mkdir -p $REMOTE_DIR/credentials $REMOTE_DIR/logs"

# Upload project files (exclude __pycache__, venv, etc.)
gcloud compute scp \
    agent.py setup.py requirements.txt .env \
    "$VM_NAME:$REMOTE_DIR/" \
    --zone="$ZONE"

# Upload Google credentials (needed for authentication)
gcloud compute scp \
    credentials/credentials.json \
    credentials/token.json \
    "$VM_NAME:$REMOTE_DIR/credentials/" \
    --zone="$ZONE"

echo "  ✅ Archivos subidos"

# ── STEP 3: Install Python dependencies ──────────────────
echo ""
echo "🐍 Instalando dependencias de Python en la VM..."

gcloud compute ssh "$VM_NAME" --zone="$ZONE" --command="
    cd $REMOTE_DIR
    pip3 install --quiet -r requirements.txt
    echo 'Dependencies installed'
"
echo "  ✅ Dependencias instaladas"

# ── STEP 4: Run initial search + email (one time) ────────
echo ""
echo "🔍 Ejecutando búsqueda inicial de talleres..."
echo "   (Esto puede tardar 15-20 minutos)"

gcloud compute ssh "$VM_NAME" --zone="$ZONE" --command="
    cd $REMOTE_DIR
    python3 agent.py search >> logs/agent.log 2>&1
    echo 'Search done'
"
echo "  ✅ Búsqueda completada. Talleres añadidos a tu Google Sheet."

echo ""
echo "📧 Enviando emails a los talleres encontrados..."

gcloud compute ssh "$VM_NAME" --zone="$ZONE" --command="
    cd $REMOTE_DIR
    python3 agent.py email >> logs/agent.log 2>&1
    echo 'Emails sent'
"
echo "  ✅ Emails enviados."

# ── STEP 5: Set up cron job for automatic monitoring ─────
echo ""
echo "⏰ Configurando monitoreo automático (cada hora)..."

gcloud compute ssh "$VM_NAME" --zone="$ZONE" --command="
    # Add cron job: check for replies every hour
    (crontab -l 2>/dev/null; echo '0 * * * * cd $REMOTE_DIR && python3 agent.py monitor >> logs/monitor.log 2>&1') | sort -u | crontab -
    echo 'Cron job set'
"
echo "  ✅ El agente comprobará respuestas automáticamente cada hora."

# ── DONE ─────────────────────────────────────────────────
echo ""
echo "============================================================"
echo "  ✅ DESPLIEGUE COMPLETADO"
echo "============================================================"
echo ""
echo "  Tu agente está corriendo en Google Cloud."
echo "  Comprueba los resultados en tu Google Sheet."
echo ""
echo "  Comandos útiles:"
echo ""
echo "  Ver logs en tiempo real:"
echo "    gcloud compute ssh $VM_NAME --zone=$ZONE \\"
echo "      --command='tail -f $REMOTE_DIR/logs/monitor.log'"
echo ""
echo "  Ejecutar monitoreo manualmente ahora:"
echo "    gcloud compute ssh $VM_NAME --zone=$ZONE \\"
echo "      --command='cd $REMOTE_DIR && python3 agent.py monitor'"
echo ""
echo "  Subir archivos actualizados después de cambios:"
echo "    ./deploy_gcloud.sh"
echo ""
echo "  Apagar la VM (para ahorrar recursos si no la usas):"
echo "    gcloud compute instances stop $VM_NAME --zone=$ZONE"
echo ""
echo "  Encender la VM de nuevo:"
echo "    gcloud compute instances start $VM_NAME --zone=$ZONE"
echo ""

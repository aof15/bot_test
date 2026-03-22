#!/bin/bash
# =============================================================
# deploy_aws.sh — Despliega el agente en Amazon AWS (alternativa)
# =============================================================
#
# REQUISITOS ANTES DE EJECUTAR ESTE SCRIPT:
#   1. Tener AWS CLI instalado: https://aws.amazon.com/cli/
#   2. Haber ejecutado: aws configure  (con tus credenciales AWS)
#   3. Haber completado la configuración local:
#        python setup.py
#        cp .env.example .env  (y rellenado los valores)
#   4. Tener una clave SSH de AWS creada en la región eu-south-1
#      y el archivo .pem guardado localmente.
#
# USO:
#   chmod +x deploy_aws.sh
#   ./deploy_aws.sh NOMBRE_DE_TU_CLAVE_SSH ruta/a/tu-clave.pem
#
# EJEMPLO:
#   ./deploy_aws.sh mi-clave ~/.ssh/mi-clave.pem
#
# El tier gratuito de AWS (t2.micro) dura 12 meses desde que
# creas la cuenta. Después cuesta ~$8-10/mes si la dejas corriendo.
# =============================================================

set -e

KEY_NAME="${1:-}"
KEY_FILE="${2:-}"

echo ""
echo "============================================================"
echo "  DESPLIEGUE DEL AGENTE EN AWS EC2"
echo "============================================================"
echo ""

# Validate arguments
if [ -z "$KEY_NAME" ] || [ -z "$KEY_FILE" ]; then
    echo "USO: ./deploy_aws.sh NOMBRE_CLAVE RUTA_CLAVE_PEM"
    echo ""
    echo "Ejemplo: ./deploy_aws.sh mi-clave ~/.ssh/mi-clave.pem"
    echo ""
    echo "Para crear una clave SSH en AWS:"
    echo "  1. Ve a AWS Console > EC2 > Key Pairs > Create key pair"
    echo "  2. Descarga el archivo .pem y guárdalo en ~/.ssh/"
    echo "  3. Ejecuta: chmod 400 ~/.ssh/tu-clave.pem"
    exit 1
fi

if [ ! -f "$KEY_FILE" ]; then
    echo "❌ No se encontró el archivo de clave: $KEY_FILE"
    exit 1
fi
if [ ! -f ".env" ]; then
    echo "❌ Falta el archivo .env"
    exit 1
fi
if [ ! -f "credentials/token.json" ]; then
    echo "❌ Falta credentials/token.json. Ejecuta primero: python setup.py"
    exit 1
fi

REGION="eu-south-1"    # Milan (closest AWS region to Spain)
AMI_ID="ami-0c02fb55956c7d316"  # Amazon Linux 2 (free tier eligible)
INSTANCE_TYPE="t2.micro"

# ── STEP 1: Create EC2 instance ───────────────────────────
echo "📦 Creando instancia EC2..."

INSTANCE_ID=$(aws ec2 run-instances \
    --region "$REGION" \
    --image-id "$AMI_ID" \
    --instance-type "$INSTANCE_TYPE" \
    --key-name "$KEY_NAME" \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=van-workshop-agent}]" \
    --query 'Instances[0].InstanceId' \
    --output text)

echo "  Instance ID: $INSTANCE_ID"
echo "  ⏳ Esperando que la instancia arranque..."
aws ec2 wait instance-running --instance-ids "$INSTANCE_ID" --region "$REGION"

PUBLIC_IP=$(aws ec2 describe-instances \
    --instance-ids "$INSTANCE_ID" \
    --region "$REGION" \
    --query 'Reservations[0].Instances[0].PublicIpAddress' \
    --output text)

echo "  ✅ Instancia en marcha — IP pública: $PUBLIC_IP"
echo "  ⏳ Esperando 30 segundos para que SSH esté listo..."
sleep 30

SSH="ssh -i $KEY_FILE -o StrictHostKeyChecking=no ec2-user@$PUBLIC_IP"
SCP="scp -i $KEY_FILE -o StrictHostKeyChecking=no"

# ── STEP 2: Upload files ──────────────────────────────────
echo ""
echo "📤 Subiendo archivos..."

$SSH "mkdir -p ~/van-agent/credentials ~/van-agent/logs"
$SCP agent.py setup.py requirements.txt .env "ec2-user@$PUBLIC_IP:~/van-agent/"
$SCP credentials/credentials.json credentials/token.json \
    "ec2-user@$PUBLIC_IP:~/van-agent/credentials/"

echo "  ✅ Archivos subidos"

# ── STEP 3: Install dependencies ─────────────────────────
echo ""
echo "🐍 Instalando dependencias..."

$SSH "cd ~/van-agent && sudo yum install -y python3 pip3 && pip3 install --quiet -r requirements.txt"
echo "  ✅ Dependencias instaladas"

# ── STEP 4: Run initial search + email ───────────────────
echo ""
echo "🔍 Ejecutando búsqueda inicial (15-20 minutos)..."
$SSH "cd ~/van-agent && python3 agent.py search >> logs/agent.log 2>&1"
echo "  ✅ Búsqueda completada"

echo ""
echo "📧 Enviando emails..."
$SSH "cd ~/van-agent && python3 agent.py email >> logs/agent.log 2>&1"
echo "  ✅ Emails enviados"

# ── STEP 5: Set up cron ───────────────────────────────────
echo ""
echo "⏰ Configurando monitoreo automático (cada hora)..."
$SSH "(crontab -l 2>/dev/null; echo '0 * * * * cd ~/van-agent && python3 agent.py monitor >> logs/monitor.log 2>&1') | sort -u | crontab -"
echo "  ✅ Monitoreo automático configurado"

# ── DONE ─────────────────────────────────────────────────
echo ""
echo "============================================================"
echo "  ✅ DESPLIEGUE EN AWS COMPLETADO"
echo "============================================================"
echo ""
echo "  IP del servidor: $PUBLIC_IP"
echo ""
echo "  Ver logs en tiempo real:"
echo "    ssh -i $KEY_FILE ec2-user@$PUBLIC_IP \\"
echo "      'tail -f ~/van-agent/logs/monitor.log'"
echo ""
echo "  Ejecutar monitoreo manualmente:"
echo "    ssh -i $KEY_FILE ec2-user@$PUBLIC_IP \\"
echo "      'cd ~/van-agent && python3 agent.py monitor'"
echo ""
echo "  ⚠️  Recuerda: el tier gratuito de AWS dura 12 meses."
echo "     Después para la instancia para no incurrir en costes:"
echo "     aws ec2 stop-instances --instance-ids $INSTANCE_ID --region $REGION"
echo ""

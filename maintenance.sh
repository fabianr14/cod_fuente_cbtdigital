#!/bin/bash

# Frena si algo crítico falla
set -e

FECHA=$(date +%F_%H-%M)
BACKUP_DIR="./backups"
mkdir -p $BACKUP_DIR

echo "--------------------------------------------"
echo " 🛡️ INICIANDO MANTENIMIENTO ($FECHA)"
echo "--------------------------------------------"

# 1. Cargar variables de entorno del archivo .env de forma segura
if [ -f .env ]; then
    set -a
    source .env
    set +a
else
    echo "❌ Error: Archivo .env no encontrado."
    exit 1
fi

# 2. Realizar Backup de la Base de Datos
echo "[1/3] Generando copia de seguridad de la base de datos..."
if sudo docker-compose -f docker-compose.prod.yml exec -T db pg_dump -U $POSTGRES_USER $POSTGRES_DB > $BACKUP_DIR/cbt_prod_$FECHA.sql; then
    echo " ✅ Backup guardado en: $BACKUP_DIR/cbt_prod_$FECHA.sql"
else
    echo " ❌ ERROR CRÍTICO: No se pudo generar el backup de seguridad. Abortando mantenimiento por seguridad."
    exit 1
fi

# 3. Ejecutar Actualización del Sistema
echo "[2/3] Ejecutando actualización de código y servicios..."
./update.sh

# 4. Limpieza y Optimización
echo "[3/3] Optimizando espacio en disco..."
sudo docker system prune -f --volumes

echo "--------------------------------------------"
echo " ✨ MANTENIMIENTO FINALIZADO CON ÉXITO"
echo "--------------------------------------------"

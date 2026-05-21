#!/bin/bash

# Terminar la ejecución inmediatamente si algún comando retorna un código de salida diferente de cero.
set -e

# Configuración de colores
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # Sin color

echo -e "${YELLOW}============================================${NC}"
echo -e " 🔄 INICIANDO ACTUALIZACIÓN DEL SISTEMA"
echo -e "${YELLOW}============================================${NC}"

# 1. Autodetección de comando Docker Compose
if command -v docker-compose &> /dev/null; then
    DOCKER_CMD="sudo docker-compose"
elif docker compose version &> /dev/null; then
    DOCKER_CMD="sudo docker compose"
else
    echo -e "${RED}❌ Error: Docker Compose no está instalado en este sistema.${NC}"
    exit 1
fi

# 2. Reconstrucción y despliegue del contenedor
echo -e "${YELLOW}[1/3] Actualizando contenedor web (${DOCKER_CMD})...${NC}"
$DOCKER_CMD -f docker-compose.prod.yml up -d --build --no-deps web

# 3. Recolección de Archivos Estáticos
echo -e "${YELLOW}[2/3] Actualizando archivos estáticos (imágenes/estilos)...${NC}"
$DOCKER_CMD -f docker-compose.prod.yml exec -T web python manage.py collectstatic --noinput --clear

# 4. Aplicar Migraciones de Base de Datos
echo -e "${YELLOW}[3/3] Aplicando migraciones pendientes...${NC}"
$DOCKER_CMD -f docker-compose.prod.yml exec -T web python manage.py migrate

echo -e "${GREEN}============================================${NC}"
echo -e " ✅ SISTEMA ACTUALIZADO CORRECTAMENTE"
echo -e "    Contenedor web y base de datos al día."
echo -e "${GREEN}============================================${NC}"
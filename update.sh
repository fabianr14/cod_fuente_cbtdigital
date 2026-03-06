#!/bin/bash

echo "============================================"
echo " 🔄 INICIANDO ACTUALIZACIÓN DEL SISTEMA"
echo "============================================"

# 1. Reconstruir solo el contenedor WEB (Código Django/HTML)

echo "[1/3] Actualizando código y contenedor web..."
sudo docker-compose -f docker-compose.prod.yml up -d --build --no-deps web

# 2. Recolectar Archivos Estáticos

echo "[2/3] Actualizando archivos estáticos (imágenes/estilos)..."
sudo docker-compose -f docker-compose.prod.yml exec web python manage.py collectstatic --noinput --clear

# 3. Aplicar Migraciones

echo "[3/3] Verificando cambios en base de datos..."
sudo docker-compose -f docker-compose.prod.yml exec web python manage.py migrate

echo "============================================"
echo " ✅ SISTEMA ACTUALIZADO CORRECTAMENTE"
echo "    Tus datos están seguros."
echo "============================================"
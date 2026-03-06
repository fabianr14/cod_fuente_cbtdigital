#!/bin/sh



# 1. Esperar a que la Base de Datos responda

echo "Esperando a PostgreSQL..."

while ! nc -z db 5432; do

  sleep 0.1

done

echo "PostgreSQL iniciado."



# 2. Aplicar cambios en la base de datos

echo "Aplicando migraciones..."

python manage.py migrate



# 3. Iniciar el servidor web 

echo "Iniciando Gunicorn..."

exec gunicorn --bind 0.0.0.0:8000 config.wsgi:application --workers 3 --timeout 120

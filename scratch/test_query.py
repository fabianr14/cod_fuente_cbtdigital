import os
import sys
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
sys.path.append('/app')
django.setup()

from core.models import Turno, Establecimiento, AgendaDiaria
from django.db.models import Subquery, OuterRef
import datetime

fecha_filtro = datetime.date(2026, 5, 21)

latest_turno_id = Turno.objects.filter(
    establecimiento=OuterRef('establecimiento'),
    agenda__fecha=fecha_filtro
).order_by('-id').values('id')[:1]

turnos = Turno.objects.filter(
    id=Subquery(latest_turno_id)
).select_related(
    'establecimiento', 'agenda', 'inspector'
).order_by('hora_estimada')

print("ALL TURNOS FOR TODAY:")
for t in Turno.objects.filter(agenda__fecha=fecha_filtro):
    print(f"Turno ID: {t.id}, Local: {t.establecimiento.nombre_comercial}, Estado: {t.estado}, Agenda: {t.agenda.id}")

print("\nFILTERED QUERYSET:")
for t in turnos:
    print(f"Turno ID: {t.id}, Local: {t.establecimiento.nombre_comercial}, Estado: {t.estado}")

print("\nSQL QUERY:")
print(turnos.query)

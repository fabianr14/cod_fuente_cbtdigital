import os
import sys
import django
import datetime

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
sys.path.append('/app')
django.setup()

from core.models import Turno, Establecimiento, AgendaDiaria
from django.contrib.auth.models import User

def seed():
    # 1. Obtener la fecha de simulación
    fecha_filtro = datetime.date(2026, 6, 23)
    print(f"Iniciando simulación para la fecha: {fecha_filtro}")

    # Limpiar turnos existentes creados por previas simulaciones para evitar duplicados infinitos
    # Mantener el turno legacy 19952
    Turno.objects.filter(agenda__fecha=fecha_filtro).exclude(id=19952).delete()
    print("Turnos previos de simulación limpiados.")

    # 2. Obtener agendas de hoy
    agenda_tulcan = AgendaDiaria.objects.filter(fecha=fecha_filtro, parroquia_destino='TULCAN').first()
    if not agenda_tulcan:
        agenda_tulcan = AgendaDiaria.objects.create(fecha=fecha_filtro, parroquia_destino='TULCAN')
    
    agenda_gonzalez = AgendaDiaria.objects.filter(fecha=fecha_filtro, parroquia_destino='GONZALEZ_SUAREZ').first()
    if not agenda_gonzalez:
        agenda_gonzalez = AgendaDiaria.objects.create(fecha=fecha_filtro, parroquia_destino='GONZALEZ_SUAREZ')

    # 3. Obtener inspectores staff
    inspectores = list(User.objects.filter(is_staff=True, is_active=True).order_by('id'))
    if len(inspectores) < 3:
        print("Error: No hay suficientes inspectores staff para la simulación.")
        return

    # Asignar inspectores para la simulación
    lider_1 = User.objects.filter(username='insp_sim_1').first() or inspectores[0]
    lider_2 = User.objects.filter(username='insp_sim_2').first() or inspectores[1]
    apoyo_1 = User.objects.filter(username='insp_sim_3').first() or inspectores[2]
    apoyo_2 = User.objects.filter(username='insp_sim_4').first() or (inspectores[3] if len(inspectores) > 3 else inspectores[0])

    # 4. Obtener establecimientos
    est_tulcan = list(Establecimiento.objects.filter(parroquia='TULCAN', ubicacion__isnull=False)[:8])
    est_gonzalez = list(Establecimiento.objects.filter(parroquia='GONZALEZ_SUAREZ', ubicacion__isnull=False)[:8])

    print(f"Establecimientos en Tulcán encontrados: {len(est_tulcan)}")
    print(f"Establecimientos en González Suárez encontrados: {len(est_gonzalez)}")

    # Estados de prueba
    # 2 PENDIENTE (unassigned)
    # 3 CONFIRMADO (assigned)
    # 1 TERMINADO (completed)
    # 1 REPROBADO (failed)
    # 1 NO_REALIZADA (missed)
    estados_bloques = [
        ('PENDIENTE', 'MANANA', None, []),
        ('PENDIENTE', 'TARDE', None, []),
        ('CONFIRMADO', 'MANANA', lider_1, [apoyo_1]),
        ('CONFIRMADO', 'MANANA', lider_2, [apoyo_2]),
        ('CONFIRMADO', 'TARDE', lider_1, [apoyo_2]),
        ('TERMINADO', 'MANANA', lider_2, []),
        ('REPROBADO', 'TARDE', lider_1, [apoyo_1]),
        ('NO_REALIZADA', 'TARDE', lider_2, []),
    ]

    # Crear turnos en Tulcán
    for idx, est in enumerate(est_tulcan):
        if idx >= len(estados_bloques):
            break
        estado, bloque, lider, apoyos = estados_bloques[idx]
        t = Turno.objects.create(
            agenda=agenda_tulcan,
            establecimiento=est,
            bloque=bloque,
            estado='CONFIRMADO',
            inspector=lider or inspectores[0],
            telefono_contacto=est.propietario.perfil.telefono if hasattr(est.propietario, 'perfil') and est.propietario.perfil.telefono else '0999999999',
            referencia_ubicacion="Referencia simulación Tulcán",
            numero_formulario=f"F-TUL-{idx:04d}",
            hora_estimada=datetime.time(9 + idx, 0)
        )
        if apoyos:
            t.asistentes.set(apoyos)
        
        if estado != 'CONFIRMADO':
            t._bypass_state_transitions = True
            t.estado = estado
            if estado == 'PENDIENTE':
                t.inspector = None
                t.asistentes.clear()
            t.save()
            
        print(f"Turno Tulcán creado: ID={t.id}, Local={est.nombre_comercial}, Estado={estado}, Bloque={bloque}, Lider={t.inspector}")

    # Crear turnos en González Suárez
    for idx, est in enumerate(est_gonzalez):
        if idx >= len(estados_bloques):
            break
        estado, bloque, lider, apoyos = estados_bloques[idx]
        t = Turno.objects.create(
            agenda=agenda_gonzalez,
            establecimiento=est,
            bloque=bloque,
            estado='CONFIRMADO',
            inspector=lider or inspectores[0],
            telefono_contacto=est.propietario.perfil.telefono if hasattr(est.propietario, 'perfil') and est.propietario.perfil.telefono else '0999999999',
            referencia_ubicacion="Referencia simulación G. Suárez",
            numero_formulario=f"F-GON-{idx:04d}",
            hora_estimada=datetime.time(9 + idx, 0)
        )
        if apoyos:
            t.asistentes.set(apoyos)
            
        if estado != 'CONFIRMADO':
            t._bypass_state_transitions = True
            t.estado = estado
            if estado == 'PENDIENTE':
                t.inspector = None
                t.asistentes.clear()
            t.save()
            
        print(f"Turno G. Suárez creado: ID={t.id}, Local={est.nombre_comercial}, Estado={estado}, Bloque={bloque}, Lider={t.inspector}")

    print("Simulación sembrada exitosamente!")

seed()

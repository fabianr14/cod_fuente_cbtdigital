import os
import sys
import django
import random
from datetime import date, datetime, timedelta
from django.utils import timezone

# Configurar PYTHONPATH y Django
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.contrib.auth.models import User
from django.contrib.auth.hashers import make_password
from django.contrib.gis.geos import Point
from core.models import (
    Turno, Establecimiento, AgendaDiaria, TipoEstablecimiento,
    EventoInspeccion, PerfilUsuario, OPCIONES_PARROQUIA
)

def run_simulation():
    print("======================================================================")
    print("🚀 INICIANDO SIMULACRO GIGANTE DE STRESS-TESTING Y USO DE 3 AÑOS (CBT)")
    print("======================================================================")
    
    start_time = datetime.now()

    # 1. PREPARACIÓN DE CONSTANTES Y CATÁLOGOS
    print("\n[1/6] Configurando catálogos y actores principales...")
    
    # Crear tipos de establecimientos si no existen
    tipos_nombres = ["COMERCIO MINORISTA", "RESTAURANTE / CAFETERÍA", "HOTEL / HOSPEDAJE", 
                     "TALLER / MECÁNICA", "OFICINA COMERCIAL", "BODEGA / ALMACÉN"]
    tipos_objs = []
    for t_name in tipos_nombres:
        t_obj, _ = TipoEstablecimiento.objects.get_or_create(nombre=t_name)
        tipos_objs.append(t_obj)

    # Crear inspectores del simulacro
    print("Creando inspectores de simulación...")
    inspectores = []
    for i in range(1, 6):
        insp, _ = User.objects.get_or_create(
            username=f"insp_simulado_{i}",
            defaults={
                "first_name": f"Inspector {i}",
                "last_name": "Bombero CBT",
                "is_staff": True,
                "email": f"inspector{i}@bomberostulcan.gob.ec"
            }
        )
        inspectores.append(insp)
    
    # Generar hash de contraseña simulada único para ahorrar tiempo
    print("Precalculando hash de contraseña para velocidad...")
    hashed_pwd = make_password("clave_simulada_123")

    # 2. GENERACIÓN MASIVA DE 5,000 CIUDADANOS
    print("\n[2/6] Generando 5,000 ciudadanos y sus perfiles de RUC (bulk)...")
    
    users_to_create = []
    # Evitar colisión de nombres buscando si ya existen
    existing_usernames = set(User.objects.values_list('username', flat=True))
    
    for i in range(1, 5001):
        username = f"0409{i:06d}"
        if username in existing_usernames:
            continue
        users_to_create.append(
            User(
                username=username,
                first_name=f"Contribuyente {i}",
                last_name=f"Tulcanense Apellido",
                email=f"usuario_{i}@cbt_simulacion.com",
                password=hashed_pwd,
                is_staff=False
            )
        )
    
    if users_to_create:
        print(f"Insertando en lote {len(users_to_create)} usuarios...")
        User.objects.bulk_create(users_to_create, batch_size=1000)
    
    # Recuperar los usuarios recién creados para enlazarlos
    print("Recuperando usuarios y creando perfiles de RUC...")
    simulated_users = list(User.objects.filter(username__startswith="0409").order_by('id'))
    
    existing_rucs = set(PerfilUsuario.objects.values_list('ruc', flat=True))
    profiles_to_create = []
    for u in simulated_users:
        ruc = f"{u.username}001"
        if ruc in existing_rucs:
            continue
        profiles_to_create.append(
            PerfilUsuario(
                user=u,
                ruc=ruc,
                telefono=f"09876{random.randint(10000, 99999)}"
            )
        )
    
    if profiles_to_create:
        PerfilUsuario.objects.bulk_create(profiles_to_create, batch_size=1000)
    
    print(f"✅ {len(simulated_users)} Ciudadanos y Perfiles listos en base de datos.")

    # 3. GENERACIÓN MASIVA DE ESTABLECIMIENTOS (~6,250 LOCALES)
    print("\n[3/6] Generando locales comerciales con coordenadas reales de Tulcán...")
    
    parroquias_keys = [k for k, _ in OPCIONES_PARROQUIA]
    
    locales_to_create = []
    local_counter = 1
    
    # Distribución: 80% tiene 1 local, 15% tiene 2, 5% tiene 3
    for u in simulated_users:
        rand = random.random()
        if rand < 0.80:
            num_locales = 1
        elif rand < 0.95:
            num_locales = 2
        else:
            num_locales = 3
            
        for _ in range(num_locales):
            tipo = random.choice(tipos_objs)
            parroquia = random.choice(parroquias_keys)
            
            # Coordenadas realistas dentro de la jurisdicción del Cantón Tulcán
            # Bounding Box: Lat [0.72, 1.15], Lon [-78.40, -77.60]
            lat = round(random.uniform(0.72, 1.15), 7)
            lon = round(random.uniform(-78.40, -77.60), 7)
            
            locales_to_create.append(
                Establecimiento(
                    propietario=u,
                    nombre_comercial=f"LOCAL SIMULADO {local_counter} - {tipo.nombre}",
                    razon_social=f"RAZON SOCIAL CBT SIM {local_counter} S.A.",
                    tipo=tipo,
                    parroquia=parroquia,
                    direccion=f"AV. VEINTIMILLA Y CALLE SIMULADA #{local_counter}",
                    ubicacion=Point(lon, lat, srid=4326),
                    ubicacion_verificada=True
                )
            )
            local_counter += 1
            
    print(f"Insertando en lote {len(locales_to_create)} establecimientos comerciales...")
    Establecimiento.objects.bulk_create(locales_to_create, batch_size=1000)
    
    # Recuperar todos los establecimientos simulados para el historial
    locales_simulados = list(Establecimiento.objects.filter(nombre_comercial__startswith="LOCAL SIMULADO").order_by('id'))
    print(f"✅ {len(locales_simulados)} Locales comerciales creados con georreferenciación verificada.")

    # 4. GENERACIÓN DE AGENDAS DIARIAS (PLANIFICACIÓN DE 3 AÑOS)
    print("\n[4/6] Planificando agendas diarias para los años 2023, 2024 y 2025...")
    
    years = [2023, 2024, 2025]
    dates_by_year = {y: [] for y in years}
    
    # Generar 60 fechas de inspección aleatorias (días laborables) por cada año
    for y in years:
        start_date = date(y, 1, 15)
        current = start_date
        while len(dates_by_year[y]) < 60:
            if current.weekday() < 5:  # Lunes a Viernes
                dates_by_year[y].append(current)
            current += timedelta(days=random.randint(2, 6))

    agendas_to_create = []
    agendas_existentes = set(AgendaDiaria.objects.values_list('fecha', 'parroquia_destino'))
    
    for y in years:
        for dt in dates_by_year[y]:
            for pq in parroquias_keys:
                if (dt, pq) in agendas_existentes:
                    continue
                agendas_to_create.append(
                    AgendaDiaria(
                        fecha=dt,
                        parroquia_destino=pq,
                        cupos_habilitados=True,
                        capacidad_manana=25,
                        capacidad_tarde=25
                    )
                )
                
    if agendas_to_create:
        print(f"Insertando {len(agendas_to_create)} agendas de planificación...")
        AgendaDiaria.objects.bulk_create(agendas_to_create, batch_size=1000)
        
    # Obtener todas las agendas cargadas indexadas por (año, parroquia) para reparto rápido
    print("Recuperando y mapeando agendas para asignación rápida...")
    todas_agendas = list(AgendaDiaria.objects.filter(fecha__year__in=years))
    agendas_map = {y: {pq: [] for pq in parroquias_keys} for y in years}
    for ag in todas_agendas:
        ag_year = ag.fecha.year
        ag_pq = ag.parroquia_destino
        agendas_map[ag_year][ag_pq].append(ag)
        
    print("✅ Planificación de agendas completada.")

    # 5. BITÁCORAS DE INSPECCIONES HISTÓRICAS (~18,750 INSPECCIONES)
    print("\n[5/6] Generando historial de 3 años de turnos de inspección...")
    
    turnos_to_create = []
    
    # Resultados realistas del flujo histórico de inspección:
    # 75% Terminado (Aprobado), 15% Reprobado, 7% No Realizada (Cerrado), 3% Cancelado
    resultados_choices = ["TERMINADO"] * 75 + ["REPROBADO"] * 15 + ["NO_REALIZADA"] * 7 + ["CANCELADO"] * 3
    bloques_choices = ["MANANA", "TARDE"]
    
    for idx, local in enumerate(locales_simulados, start=1):
        # Cada establecimiento comercial es auditado una vez al año (2023, 2024, 2025)
        for y in years:
            pq_agendas = agendas_map[y][local.parroquia]
            if not pq_agendas:
                continue
            
            agenda = random.choice(pq_agendas)
            inspector = random.choice(inspectores)
            bloque = random.choice(bloques_choices)
            estado = random.choice(resultados_choices)
            
            # Horas simuladas del suceso
            fecha_ref = datetime.combine(agenda.fecha, datetime.min.time())
            fecha_inicio = fecha_ref + timedelta(hours=random.choice([9, 10, 11, 14, 15]))
            fecha_final = fecha_inicio + timedelta(minutes=random.randint(25, 50))
            
            # Datos del informe
            obs_tec = ""
            num_form = None
            motivo_canc = None
            obs_legacy = ""
            
            if estado == "TERMINADO":
                obs_tec = "Se verifica cumplimiento total de señalética, extintor vigente recargado y luces de emergencia funcionales."
                num_form = f"CBT-FORM-{y}-{idx:05d}"
            elif estado == "REPROBADO":
                obs_tec = "DEFICIENCIAS TÉCNICAS. Extintor caducado, cables eléctricos expuestos sin canalizar en pasillo y falta de señalética de evacuación."
                num_form = f"CBT-REPROB-{y}-{idx:05d}"
            elif estado == "NO_REALIZADA":
                obs_legacy = "Establecimiento cerrado tras visita presencial del inspector y 3 intentos de contacto telefónico."
            elif estado == "CANCELADO":
                motivo_canc = "Usuario cancela cita por cierre temporal del establecimiento comercial."
                
            turnos_to_create.append(
                Turno(
                    agenda=agenda,
                    establecimiento=local,
                    inspector=inspector,
                    bloque=bloque,
                    estado=estado,
                    telefono_contacto=f"0998{random.randint(100000, 999999)}",
                    referencia_ubicacion=f"Junto al local simulado #{idx}",
                    numero_formulario=num_form,
                    observaciones_tecnicas=obs_tec,
                    observaciones=obs_legacy,
                    motivo_cancelacion=motivo_canc,
                    fecha_inicio_inspeccion=timezone.make_aware(fecha_inicio) if estado in ["TERMINADO", "REPROBADO"] else None,
                    fecha_finalizacion=timezone.make_aware(fecha_final) if estado != "CONFIRMADO" else None
                )
            )

    print(f"Insertando en lote {len(turnos_to_create)} turnos históricos de inspección...")
    Turno.objects.bulk_create(turnos_to_create, batch_size=1000)
    
    # Recuperar turnos recién guardados para adjuntar telemetría offline
    print("Recuperando turnos y enlazando telemetría de tracking histórico...")
    turnos_guardados = list(Turno.objects.filter(establecimiento__nombre_comercial__startswith="LOCAL SIMULADO").order_by('id'))
    
    # 6. SIMULACIÓN DE TELEMETRÍA (EVENTOS DE TRACKING EN VIVO, ~37,000 EVENTOS)
    print("\n[6/6] Generando bitácora de telemetría de campo (PWA) de los inspectores...")
    
    eventos_to_create = []
    for t in turnos_guardados:
        if t.estado in ["TERMINADO", "REPROBADO"]:
            # Coordenadas del local más una pequeña variación GPS al marcar arribo
            var_lat = float(t.establecimiento.ubicacion.y) + random.uniform(-0.0001, 0.0001)
            var_lon = float(t.establecimiento.ubicacion.x) + random.uniform(-0.0001, 0.0001)
            
            # Evento 1: Despacho (Inspector inicia la ruta)
            eventos_to_create.append(
                EventoInspeccion(
                    turno=t,
                    inspector=t.inspector,
                    tipo_evento="DESPACHO",
                    fecha_evento=t.fecha_inicio_inspeccion - timedelta(minutes=random.randint(10, 20)),
                    latitud=t.establecimiento.ubicacion.y,
                    longitud=t.establecimiento.ubicacion.x,
                    metadata={"bateria": f"{random.randint(85, 98)}%", "offline": False}
                )
            )
            
            # Evento 2: Inicio (Inspector entra a local y abre planilla técnica)
            eventos_to_create.append(
                EventoInspeccion(
                    turno=t,
                    inspector=t.inspector,
                    tipo_evento="INICIO",
                    fecha_evento=t.fecha_inicio_inspeccion,
                    latitud=var_lat,
                    longitud=var_lon,
                    metadata={"bateria": f"{random.randint(70, 84)}%"}
                )
            )
            
    if eventos_to_create:
        print(f"Insertando en lote {len(eventos_to_create)} eventos de tracking...")
        EventoInspeccion.objects.bulk_create(eventos_to_create, batch_size=1000)

    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds()

    print("\n======================================================================")
    print("🎯 ¡SIMULACRO HISTÓRICO DE 3 AÑOS CONCLUIDO CON ÉXITO!")
    print("======================================================================")
    print(f"⏱️ Tiempo total de inserción  : {duration:.2f} segundos.")
    print(f"👥 Nuevos Ciudadanos Creados : 5,000")
    print(f"🏢 Nuevos Locales Comerciales: {len(locales_simulados)}")
    print(f"🗓️ Planificación de Agendas  : {len(agendas_to_create)}")
    print(f"📋 Turnos Históricos Creados : {len(turnos_to_create)}")
    print(f"🛰️ Eventos GPS Registrados   : {len(eventos_to_create)}")
    print("======================================================================\n")

if __name__ == '__main__':
    run_simulation()

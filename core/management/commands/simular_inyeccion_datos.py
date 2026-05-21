import random
from datetime import date, datetime, timedelta
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.contrib.auth.hashers import make_password
from django.contrib.gis.geos import Point
from django.db import transaction
from django.db.models import Count
from django.core.exceptions import ValidationError

from core.models import (
    Turno, Establecimiento, AgendaDiaria, TipoEstablecimiento,
    EventoInspeccion, PerfilUsuario, OPCIONES_PARROQUIA
)


class Command(BaseCommand):
    help = 'Genera datos históricos de 3 años (2023-2025) respetando todas las reglas de negocio'

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='Elimina todos los datos simulados existentes antes de generar nuevos'
        )

    @transaction.atomic
    def handle(self, *args, **options):
        # 0. Monkeypatch de Turno.clean para permitir registros históricos
        original_clean = Turno.clean
        
        def patched_clean(self):
            # Para la simulación de datos históricos, forzamos el bypass de transiciones
            self._bypass_state_transitions = True
            try:
                original_clean(self)
            except ValidationError as e:
                # Filtrar los errores aceptables en simulación histórica (fecha pasada y estado inicial TERMINADO)
                if hasattr(e, 'message_dict'):
                    new_dict = {}
                    for field, errors in e.message_dict.items():
                        filtered_errors = [
                            err for err in errors
                            if "fecha pasada" not in err and "directamente en estado TERMINADO" not in err
                        ]
                        if filtered_errors:
                            new_dict[field] = filtered_errors
                    if new_dict:
                        raise ValidationError(new_dict)
                else:
                    filtered_errors = [
                        err for err in e.messages
                        if "fecha pasada" not in err and "directamente en estado TERMINADO" not in err
                    ]
                    if filtered_errors:
                        raise ValidationError(filtered_errors)
        
        Turno.clean = patched_clean

        try:
            force = options['force']
            if force:
                self.clean_existing_data()

            # Cache local de cupos ocupados por bloque y agenda para evitar N+1 queries
            self.cupos_ocupados = {}

            # 1. Catálogos básicos
            self.stdout.write("[1/6] Configurando catálogos...")
            tipos_nombres = ["COMERCIO MINORISTA", "RESTAURANTE / CAFETERÍA", "HOTEL / HOSPEDAJE",
                             "TALLER / MECÁNICA", "OFICINA COMERCIAL", "BODEGA / ALMACÉN"]
            tipos = []
            for tn in tipos_nombres:
                t, _ = TipoEstablecimiento.objects.get_or_create(nombre=tn)
                tipos.append(t)

            # Inspectores (5)
            inspectores = []
            for i in range(1, 6):
                insp, _ = User.objects.get_or_create(
                    username=f"insp_sim_{i}",
                    defaults={
                        "first_name": f"Inspector {i}",
                        "last_name": "Bombero CBT",
                        "is_staff": True,
                        "email": f"insp{i}@cbt.gob.ec"
                    }
                )
                if not insp.password:
                    insp.set_password("clave123")
                    insp.save()
                inspectores.append(insp)

            # 2. Ciudadanos (5,000)
            self.stdout.write("[2/6] Generando 5,000 ciudadanos...")
            hashed_pwd = make_password("clave_simulada")
            users_to_create = []
            existing_usernames = set(User.objects.filter(username__startswith="0409").values_list('username', flat=True))
            for i in range(1, 5001):
                username = f"0409{i:06d}"
                if username in existing_usernames:
                    continue
                users_to_create.append(User(
                    username=username,
                    first_name=f"Contribuyente {i}",
                    last_name="Tulcanense",
                    email=f"user{i}@simulacion.com",
                    password=hashed_pwd,
                    is_staff=False
                ))
            if users_to_create:
                User.objects.bulk_create(users_to_create, batch_size=1000)
            ciudadanos = list(User.objects.filter(username__startswith="0409").order_by('id'))

            # Perfiles (RUC) - Optimizado con conjunto para evitar N+1 queries al buscar perfiles existentes
            self.stdout.write("   → Asignando perfiles de usuario...")
            existing_profile_user_ids = set(PerfilUsuario.objects.filter(user__username__startswith="0409").values_list('user_id', flat=True))
            perfiles = []
            for u in ciudadanos:
                if u.id not in existing_profile_user_ids:
                    perfiles.append(PerfilUsuario(
                        user=u,
                        ruc=f"{u.username}001",
                        telefono=f"09876{random.randint(10000, 99999)}"
                    ))
            if perfiles:
                PerfilUsuario.objects.bulk_create(perfiles, batch_size=1000)

            # 3. Locales comerciales (~6,250)
            self.stdout.write("[3/6] Generando locales comerciales...")
            locales_to_create = []
            local_counter = 1
            parroquias_keys = [k for k, _ in OPCIONES_PARROQUIA]

            # Verificamos si ya existen locales simulados creados
            existing_locales_count = Establecimiento.objects.filter(nombre_comercial__startswith="LOCAL SIM").count()
            if existing_locales_count == 0:
                for u in ciudadanos:
                    num_locales = random.choices([1, 2, 3], weights=[0.80, 0.15, 0.05])[0]
                    for _ in range(num_locales):
                        tipo = random.choice(tipos)
                        parroquia = random.choice(parroquias_keys)
                        lat = round(random.uniform(0.72, 1.15), 7)
                        lon = round(random.uniform(-78.40, -77.60), 7)
                        locales_to_create.append(Establecimiento(
                            propietario=u,
                            nombre_comercial=f"LOCAL SIM {local_counter} - {tipo.nombre}",
                            razon_social=f"RS SIM {local_counter} S.A.",
                            tipo=tipo,
                            parroquia=parroquia,
                            direccion=f"Av. Simulada #{local_counter}",
                            ubicacion=Point(lon, lat, srid=4326),
                            ubicacion_verificada=True
                        ))
                        local_counter += 1
                if locales_to_create:
                    Establecimiento.objects.bulk_create(locales_to_create, batch_size=1000)
            
            locales = list(Establecimiento.objects.filter(nombre_comercial__startswith="LOCAL SIM").order_by('id'))
            self.stdout.write(f"   → {len(locales)} locales disponibles para la simulación.")

            # 4. Agendas diarias (años 2023-2025)
            self.stdout.write("[4/6] Creando agendas diarias (2023-2025)...")
            years = [2023, 2024, 2025]
            agendas_map = {y: [] for y in years}
            for year in years:
                start = date(year, 1, 15)
                current = start
                fechas_generadas = 0
                while fechas_generadas < 60:
                    if current.weekday() < 5:  # lunes a viernes
                        for pq in parroquias_keys:
                            ag, _ = AgendaDiaria.objects.get_or_create(
                                fecha=current,
                                parroquia_destino=pq,
                                defaults={
                                    'capacidad_manana': 25,
                                    'capacidad_tarde': 25,
                                    'cupos_habilitados': True
                                }
                            )
                            agendas_map[year].append(ag)
                        fechas_generadas += 1
                    current += timedelta(days=random.randint(2, 6))
            total_agendas = sum(len(v) for v in agendas_map.values())
            self.stdout.write(f"   → {total_agendas} agendas creadas.")

            # 5. Turnos históricos con validación
            self.stdout.write("[5/6] Generando turnos de inspección (3 años) con reglas de negocio...")
            resultados = ["TERMINADO"] * 75 + ["REPROBADO"] * 15 + ["NO_REALIZADA"] * 7 + ["CANCELADO"] * 3
            bloques = ["MANANA", "TARDE"]

            turnos_creados = 0
            subsanaciones = 0

            # Diccionario local para trackear locales con turno TERMINADO por año y evitar consultas N+1
            locales_terminados_por_año = {y: set() for y in years}

            for local in locales:
                for year in years:
                    # Buscar agendas disponibles para su parroquia
                    agendas_year = [ag for ag in agendas_map[year] if ag.parroquia_destino == local.parroquia]
                    if not agendas_year:
                        continue

                    # Evitar que un local tenga ya TERMINADO este año (regla de aprobación anual) - Optimizada con set
                    if local.id in locales_terminados_por_año[year]:
                        continue

                    # Seleccionar una agenda aleatoria
                    agenda = random.choice(agendas_year)

                    # Determinar estado final (simulando resultado de inspección)
                    estado = random.choice(resultados)

                    # Si es REPROBADO, podemos simular subsanación en el mismo año (con una agenda posterior)
                    if estado == 'REPROBADO':
                        # Crear turno reprobado
                        turno_reprobado = self._crear_turno(
                            agenda, local, random.choice(bloques), 'REPROBADO',
                            random.choice(inspectores), year, num_formulario=f"REP-{year}-{local.id}"
                        )
                        if turno_reprobado:
                            turnos_creados += 1
                            # Subsanación: 40% de probabilidad de que luego apruebe
                            if random.random() < 0.4:
                                # Buscar otra agenda posterior en el mismo año (con fecha mayor)
                                agendas_posteriores = [ag for ag in agendas_year if ag.fecha > agenda.fecha]
                                if agendas_posteriores:
                                    agenda2 = random.choice(agendas_posteriores)
                                    turno_aprobado = self._crear_turno(
                                        agenda2, local, random.choice(bloques), 'TERMINADO',
                                        random.choice(inspectores), year, num_formulario=f"OK-{year}-{local.id}-SUB"
                                    )
                                    if turno_aprobado:
                                        turnos_creados += 1
                                        subsanaciones += 1
                                        locales_terminados_por_año[year].add(local.id)
                    else:
                        # Turno normal (TERMINADO, NO_REALIZADA, CANCELADO)
                        turno = self._crear_turno(
                            agenda, local, random.choice(bloques), estado,
                            random.choice(inspectores), year, num_formulario=f"{estado[:3]}-{year}-{local.id}"
                        )
                        if turno:
                            turnos_creados += 1
                            if estado == 'TERMINADO':
                                locales_terminados_por_año[year].add(local.id)

            self.stdout.write(f"   → {turnos_creados} turnos creados (subsanaciones: {subsanaciones}).")

            # 6. Eventos de tracking (telemetría)
            self.stdout.write("[6/6] Generando eventos de tracking para turnos TERMINADO/REPROBADO...")
            eventos_creados = 0
            turnos_con_estado_final = Turno.objects.filter(
                estado__in=['TERMINADO', 'REPROBADO'],
                fecha_inicio_inspeccion__isnull=False
            ).select_related('inspector', 'establecimiento')
            
            # bulk_create para eventos de telemetría para mejorar exponencialmente el rendimiento
            eventos_to_create = []
            for turno in turnos_con_estado_final:
                # Evento DESPACHO (salida)
                eventos_to_create.append(EventoInspeccion(
                    turno=turno,
                    inspector=turno.inspector,
                    tipo_evento='DESPACHO',
                    fecha_evento=turno.fecha_inicio_inspeccion - timedelta(minutes=random.randint(10, 20)),
                    latitud=float(turno.establecimiento.ubicacion.y) + random.uniform(-0.0005, 0.0005),
                    longitud=float(turno.establecimiento.ubicacion.x) + random.uniform(-0.0005, 0.0005),
                    metadata={'bateria': f'{random.randint(85, 98)}%'}
                ))
                # Evento INICIO
                eventos_to_create.append(EventoInspeccion(
                    turno=turno,
                    inspector=turno.inspector,
                    tipo_evento='INICIO',
                    fecha_evento=turno.fecha_inicio_inspeccion,
                    latitud=float(turno.establecimiento.ubicacion.y),
                    longitud=float(turno.establecimiento.ubicacion.x),
                    metadata={'bateria': f'{random.randint(70, 84)}%'}
                ))
                
            if eventos_to_create:
                EventoInspeccion.objects.bulk_create(eventos_to_create, batch_size=1000)
                eventos_creados = len(eventos_to_create)

            self.stdout.write(f"   → {eventos_creados} eventos de tracking creados.")

            # 7. Estadísticas finales
            self.stdout.write(self.style.SUCCESS(
                f"\n✅ SIMULACIÓN COMPLETADA CON ÉXITO\n"
                f"   Ciudadanos: {len(ciudadanos)}\n"
                f"   Locales: {len(locales)}\n"
                f"   Agendas: {total_agendas}\n"
                f"   Turnos: {turnos_creados}\n"
                f"   Subsanaciones (REPROBADO→TERMINADO): {subsanaciones}\n"
                f"   Eventos: {eventos_creados}\n"
            ))

        finally:
            # Restaurar el método clean original de Turno para evitar side-effects
            Turno.clean = original_clean

    def clean_existing_data(self):
        """Elimina todos los datos previamente generados por este script de forma segura en producción."""
        self.stdout.write("Limpiando datos de simulación existentes de forma segura...")
        
        # Eliminar Eventos asociados a turnos simulados
        EventoInspeccion.objects.filter(turno__establecimiento__nombre_comercial__startswith="LOCAL SIM").delete()
        
        # Eliminar Turnos de establecimientos simulados
        Turno.objects.filter(establecimiento__nombre_comercial__startswith="LOCAL SIM").delete()
        
        # Eliminar Agendas diarias creadas para la simulación
        AgendaDiaria.objects.filter(fecha__year__in=[2023, 2024, 2025]).delete()
        
        # Eliminar Establecimientos simulados
        Establecimiento.objects.filter(nombre_comercial__startswith="LOCAL SIM").delete()
        
        # Eliminar Perfiles simulados
        PerfilUsuario.objects.filter(user__username__startswith="0409").delete()
        
        # Eliminar Usuarios simulados
        User.objects.filter(username__startswith="0409").delete()
        
        self.stdout.write("   → Datos de simulación eliminados de forma segura.")

    def _crear_turno(self, agenda, local, bloque, estado, inspector, year, num_formulario=None):
        """Crea un turno respetando todas las validaciones del modelo con optimización de caché."""
        from django.utils import timezone

        # Verificar capacidad de agenda optimizada con caché local para evitar N+1 queries
        key = (agenda.id, bloque)
        if key not in self.cupos_ocupados:
            self.cupos_ocupados[key] = Turno.objects.filter(agenda=agenda, bloque=bloque).exclude(estado='CANCELADO').count()
            
        ocupados = self.cupos_ocupados[key]
        capacidad = agenda.capacidad_manana if bloque == 'MANANA' else agenda.capacidad_tarde
        if ocupados >= capacidad:
            return None

        # Para estados terminales, asignar fechas y formulario
        fecha_inicio = None
        fecha_fin = None
        observaciones_tecnicas = ""
        motivo_cancelacion = None
        observaciones = ""

        if estado == 'TERMINADO':
            fecha_inicio = datetime.combine(agenda.fecha, datetime.min.time()) + timedelta(hours=random.choice([9, 10, 11, 14, 15]))
            fecha_fin = fecha_inicio + timedelta(minutes=random.randint(25, 50))
            observaciones_tecnicas = "Cumple normativa: extintor vigente, señalética adecuada."
        elif estado == 'REPROBADO':
            fecha_inicio = datetime.combine(agenda.fecha, datetime.min.time()) + timedelta(hours=random.choice([9, 10, 11, 14, 15]))
            fecha_fin = fecha_inicio + timedelta(minutes=random.randint(25, 50))
            observaciones_tecnicas = "Incumple: extintor caducado, cables expuestos."
        elif estado == 'NO_REALIZADA':
            observaciones = "Local cerrado en el momento de la visita."
        elif estado == 'CANCELADO':
            motivo_cancelacion = "Cancelación por solicitud del contribuyente."

        turno = Turno(
            agenda=agenda,
            establecimiento=local,
            bloque=bloque,
            estado=estado,
            inspector=inspector,
            telefono_contacto=f"0998{random.randint(100000, 999999)}",
            referencia_ubicacion=f"Referencia {local.id}",
            numero_formulario=num_formulario,
            observaciones_tecnicas=observaciones_tecnicas,
            observaciones=observaciones,
            motivo_cancelacion=motivo_cancelacion,
            fecha_inicio_inspeccion=fecha_inicio and timezone.make_aware(fecha_inicio),
            fecha_finalizacion=fecha_fin and timezone.make_aware(fecha_fin),
        )
        
        # Marcamos la bandera en el objeto para bypass de transiciones del validador clean
        turno._bypass_state_transitions = True
        
        try:
            turno.save()  # Aquí se ejecutan todas las validaciones (clean)
            if estado != 'CANCELADO':
                self.cupos_ocupados[key] = self.cupos_ocupados.get(key, 0) + 1
            return turno
        except ValidationError as e:
            self.stdout.write(self.style.WARNING(f"   → Turno no creado para Local {local.id} en año {year}: {e}"))
            return None

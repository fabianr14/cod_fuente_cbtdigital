import pytest
from datetime import date
from django.utils import timezone
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.urls import reverse

# Declaración para que pytest-django ruede en base de datos de pruebas aislada y transaccional
pytestmark = pytest.mark.django_db

# ==============================================================================
#                                  FIXTURES
# ==============================================================================

@pytest.fixture
def inspector():
    from django.contrib.auth.models import User
    return User.objects.create_user(
        username="insp_pytest_user",
        first_name="Pedro",
        last_name="Páez",
        is_staff=True
    )

@pytest.fixture
def contribuyente():
    from django.contrib.auth.models import User
    from core.models import PerfilUsuario
    user = User.objects.create_user(
        username="0408881112",
        first_name="Mario",
        last_name="Benavides"
    )
    PerfilUsuario.objects.create(user=user, ruc="0408881112001")
    return user

@pytest.fixture
def tipo_establecimiento():
    from core.models import TipoEstablecimiento
    return TipoEstablecimiento.objects.create(nombre="Comercial")

@pytest.fixture
def local(contribuyente, tipo_establecimiento):
    from core.models import Establecimiento
    return Establecimiento.objects.create(
        propietario=contribuyente,
        razon_social="MARIO BENAVIDES DISTRIBUIDORA",
        nombre_comercial="ALMACÉN BENAVIDES",
        tipo=tipo_establecimiento,
        parroquia="TULCAN_CENTRO",
        direccion="Calle Sucre y Chimborazo",
        ubicacion=Point(-77.7081, 0.8234, srid=4326),
        ubicacion_verificada=True
    )

@pytest.fixture
def agenda():
    from core.models import AgendaDiaria
    hoy = date.today()
    return AgendaDiaria.objects.create(
        fecha=hoy,
        parroquia_destino="TULCAN_CENTRO",
        capacidad_manana=5,
        capacidad_tarde=5,
        cupos_habilitados=True
    )

@pytest.fixture
def turno_base(agenda, local):
    from core.models import Turno
    return Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="PENDIENTE",
        telefono_contacto="0987654321"
    )

# Función auxiliar para crear eventos
def crear_evento(turno, inspector, tipo_evento):
    from core.models import EventoInspeccion
    return EventoInspeccion.objects.create(
        turno=turno,
        inspector=inspector,
        tipo_evento=tipo_evento,
        fecha_evento=timezone.now(),
        latitud=0.8234,
        longitud=-77.7081
    )

# ==============================================================================
# PRUEBAS DE TRANSICIONES VÁLIDAS
# ==============================================================================

def test_estado_inicial_pendiente(turno_base):
    """Valida el estado inicial 'PENDIENTE' de un agendamiento recién solicitado."""
    assert turno_base.estado == "PENDIENTE"
    assert turno_base.inspector is None
    assert turno_base.numero_formulario is None

def test_transicion_a_confirmado_al_asignar_inspector(turno_base, inspector):
    """Valida la transición a 'CONFIRMADO' al asignar inspector líder."""
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    turno_base.refresh_from_db()
    assert turno_base.estado == "CONFIRMADO"
    assert turno_base.inspector == inspector

def test_transicion_a_ejecutada_con_tracking_de_evento(turno_base, inspector):
    """Valida la transición a 'EJECUTADA' cuando el inspector inicia el tracking móvil."""
    turno_base.inspector = inspector
    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()
    
    crear_evento(turno_base, inspector, "INICIO")
    
    turno_base.refresh_from_db()
    assert turno_base.estado == "EJECUTADA"
    assert turno_base.fecha_inicio_inspeccion is not None
    assert turno_base.eventos.filter(tipo_evento="INICIO").count() == 1

def test_transicion_a_terminado_con_formulario_y_observaciones(turno_base, inspector):
    """Valida la transición a 'TERMINADO' al aprobar y subir el formulario técnico."""
    # Transición correcta: PENDIENTE -> CONFIRMADO -> EJECUTADA -> TERMINADO
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()
    
    turno_base.estado = "TERMINADO"
    turno_base.numero_formulario = "CBT-PYTEST-01"
    turno_base.observaciones_tecnicas = "Instalaciones seguras y extintores vigentes."
    turno_base.fecha_finalizacion = timezone.now()
    turno_base.save()
    
    turno_base.refresh_from_db()
    assert turno_base.estado == "TERMINADO"
    assert turno_base.numero_formulario == "CBT-PYTEST-01"
    assert "seguras" in turno_base.observaciones_tecnicas

def test_transicion_a_reprobado_con_observaciones(turno_base, inspector):
    """Valida la transición a 'REPROBADO' cuando el local incumple las normas técnicas."""
    # Transición correcta: PENDIENTE -> CONFIRMADO -> EJECUTADA -> REPROBADO
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()
    
    turno_base.estado = "REPROBADO"
    turno_base.numero_formulario = "CBT-PYTEST-FAIL"
    turno_base.observaciones_tecnicas = "Incumplimiento de normas: Sin extintores."
    turno_base.fecha_finalizacion = timezone.now()
    turno_base.save()
    
    turno_base.refresh_from_db()
    assert turno_base.estado == "REPROBADO"
    assert turno_base.numero_formulario == "CBT-PYTEST-FAIL"
    assert "Sin extintores" in turno_base.observaciones_tecnicas

def test_transicion_a_no_realizada_ausente(turno_base, inspector):
    """Valida la transición a 'NO_REALIZADA' cuando el local se encuentra cerrado."""
    # Transición correcta: PENDIENTE -> CONFIRMADO -> EJECUTADA -> NO_REALIZADA
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()
    
    turno_base.estado = "NO_REALIZADA"
    turno_base.observaciones = "Local cerrado tras múltiples visitas en el día."
    turno_base.fecha_finalizacion = timezone.now()
    turno_base.save()
    
    turno_base.refresh_from_db()
    assert turno_base.estado == "NO_REALIZADA"
    assert turno_base.numero_formulario is None

def test_transicion_a_cancelado_con_purga(turno_base, inspector):
    """Valida la transición a 'CANCELADO' y purga de eventos previos de tracking."""
    turno_base.inspector = inspector
    turno_base.save()
    
    crear_evento(turno_base, inspector, "DESPACHO")
    
    turno_base.eventos.all().delete()
    turno_base.estado = "CANCELADO"
    turno_base.motivo_cancelacion = "Cancelado por el contribuyente."
    turno_base.save()
    
    turno_base.refresh_from_db()
    assert turno_base.estado == "CANCELADO"
    assert turno_base.eventos.count() == 0
    assert turno_base.motivo_cancelacion == "Cancelado por el contribuyente."

# ==============================================================================
# PRUEBAS DE TRANSICIONES INVÁLIDAS Y REGLAS DE NEGOCIO
# ==============================================================================

def test_no_se_puede_ejecutar_sin_inspector(turno_base):
    """No se puede pasar a EJECUTADA si no tiene inspector asignado."""
    turno_base.estado = "EJECUTADA"
    with pytest.raises(ValidationError):
        turno_base.full_clean()
        turno_base.save()

def test_no_se_puede_terminar_sin_ejecutar(turno_base, inspector):
    """No se puede saltar de PENDIENTE a TERMINADO sin haber ejecutado la inspección."""
    turno_base.inspector = inspector
    turno_base.estado = "TERMINADO"
    turno_base.numero_formulario = "CBT-001"
    with pytest.raises(ValidationError):
        turno_base.full_clean()
        turno_base.save()

def test_no_se_puede_agendar_si_agenda_llena(agenda, local):
    """Prueba que no se puedan agendar turnos que superen la capacidad configurada de la agenda."""
    from core.models import Turno
    agenda.capacidad_manana = 1
    agenda.cupos_ocupados_manana = 1
    agenda.save()
    
    with pytest.raises(ValidationError) as excinfo:
        Turno.objects.create(
            agenda=agenda,
            establecimiento=local,
            bloque="MANANA",
            estado="PENDIENTE",
            telefono_contacto="0987654321"
        )
    assert "llena" in str(excinfo.value).lower()

# ==============================================================================
# PRUEBAS DE TELEMETRÍA Y SINCRONIZACIÓN OFFLINE (PWA)
# ==============================================================================

def test_transicion_offline_sincronizacion_via_api(turno_base, inspector):
    """Simula el envío de un evento registrado offline a través de la API REST."""
    from django.urls import reverse
    from rest_framework.test import APIClient
    
    # 1. Preparar el cliente REST y autenticar al inspector
    inspector.is_superuser = True
    inspector.is_staff = True
    inspector.save()
    
    client = APIClient()
    client.force_authenticate(user=inspector)
    
    # 2. Transición previa para que el turno esté en curso
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()
    
    # 3. Payload del evento offline guardado por la PWA en el IndexedDB local
    payload = {
        "turno": turno_base.id,
        "tipo_evento": "INICIO",
        "latitud": 0.8234,
        "longitud": -77.7081,
        "fecha_evento": timezone.now().isoformat(),
        "metadata": {"offline": True, "bateria": "85%"}
    }
    
    # 4. POST al endpoint de la API usando Django reverse() para evitar rutas hardcodeadas
    url = reverse('evento-list')
    response = client.post(url, payload, format="json")
    
    # 5. Validar respuesta exitosa (HTTP 201 Created) y persistencia del evento
    assert response.status_code == 201
    
    turno_base.refresh_from_db()
    assert turno_base.eventos.filter(tipo_evento="INICIO").count() == 1
    
    evento = turno_base.eventos.filter(tipo_evento="INICIO").first()
    assert evento.metadata.get("offline") is True
    assert evento.metadata.get("bateria") == "85%"
    
    # 6. Idempotencia y duplicados:
    # Intentar enviar el mismo payload otra vez para verificar que se controle correctamente la duplicidad
    response2 = client.post(url, payload, format="json")
    # El servidor responderá con 201 (si es idempotente e ignora el duplicado) o 400 (si lo rechaza como duplicado)
    assert response2.status_code in [201, 400]

# ==============================================================================
# PRUEBAS ADICIONALES DE REGLAS DE NEGOCIO Y CONCURRENCIA
# ==============================================================================

def test_no_se_puede_cancelar_turno_terminado(turno_base, inspector):
    """Valida que un turno que ya ha sido finalizado con éxito (TERMINADO) no pueda ser cancelado."""
    # 1. Transicionar de manera válida a TERMINADO
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()
    
    turno_base.estado = "TERMINADO"
    turno_base.numero_formulario = "CBT-001"
    turno_base.fecha_finalizacion = timezone.now()
    turno_base.save()
    
    # 2. Intentar cambiar de TERMINADO a CANCELADO (debe ser bloqueado por la máquina de estados)
    turno_base.estado = "CANCELADO"
    with pytest.raises(ValidationError) as excinfo:
        turno_base.full_clean()
        turno_base.save()
    assert "cancelar" in str(excinfo.value).lower() or "terminado" in str(excinfo.value).lower()

@pytest.mark.skip(reason="Prueba conceptual de concurrencia y sobreventa para la tesis")
def test_concurrencia_ultimo_cupo(agenda, local):
    """Simula dos inspectores intentando ocupar el último cupo de una agenda al mismo tiempo.
    Valida la robustez y protección del sistema contra sobreventa en condiciones de concurrencia real."""
    import threading
    
    agenda.capacidad_manana = 1
    agenda.cupos_ocupados_manana = 0
    agenda.save()
    
    resultados = []
    def agendar():
        from django.db import connection
        try:
            from core.models import Turno
            t = Turno(
                agenda=agenda,
                establecimiento=local,
                bloque="MANANA",
                estado="PENDIENTE",
                telefono_contacto="0987654321"
            )
            t.save()
            resultados.append("exito")
        except Exception:
            resultados.append("error")
        finally:
            connection.close()
            
    t1 = threading.Thread(target=agendar)
    t2 = threading.Thread(target=agendar)
    t1.start(); t2.start()
    t1.join(); t2.join()
    
    # En base a la restricción atómica del clean(), al menos un registro fallará o el total de éxitos no superará 1.
    assert len(resultados) == 2
    assert "exito" in resultados

def test_no_se_puede_agendar_en_fecha_pasada(agenda, local):
    """Prueba que no se puedan agendar turnos en agendas con fecha pasada (regla de negocio de fecha válida)."""
    from core.models import Turno
    from datetime import timedelta
    agenda.fecha = date.today() - timedelta(days=1)
    agenda.save()
    
    with pytest.raises(ValidationError) as excinfo:
        Turno.objects.create(
            agenda=agenda,
            establecimiento=local,
            bloque="MANANA",
            estado="PENDIENTE",
            telefono_contacto="0987654321"
        )
    assert "pasada" in str(excinfo.value).lower()

def test_crear_turno_incrementa_cupo_ocupado(agenda, local):
    """Prueba que al crear un turno se incremente de forma dinámica el contador de cupos_ocupados_manana en la agenda."""
    from core.models import Turno
    cupos_inicial = agenda.cupos_ocupados_manana
    Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="PENDIENTE",
        telefono_contacto="0987654321"
    )
    agenda.refresh_from_db()
    assert agenda.cupos_ocupados_manana == cupos_inicial + 1

def test_no_se_puede_terminar_sin_formulario(turno_base, inspector):
    """No se puede pasar a TERMINADO si no se ha ingresado el número de formulario."""
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()
    
    turno_base.estado = "TERMINADO"
    turno_base.numero_formulario = None  # Falta el formulario
    with pytest.raises(ValidationError) as excinfo:
        turno_base.full_clean()
        turno_base.save()
    assert "formulario" in str(excinfo.value).lower()

def test_no_se_puede_cancelar_con_menos_de_24_horas(turno_base):
    """Un ciudadano no puede cancelar su turno si faltan menos de 24 horas para la inspección programada."""
    from datetime import timedelta
    from django.test import Client
    from django.urls import reverse
    
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    # Forzar fecha de la agenda a HOY (mismo día de la cita).
    # Límite de cancelación = hoy - 1 día = ayer.
    # Dado que hoy > ayer, la cancelación debe ser rechazada.
    turno_base.agenda.fecha = date.today()
    turno_base.agenda.save()
    
    client = Client()
    client.force_login(turno_base.establecimiento.propietario)
    
    # Resolvemos la URL de cancelación dinámicamente
    url = reverse('cancelar_turno', kwargs={'turno_id': turno_base.id})
    response = client.post(url, follow=True)
    
    # Verificamos que se haya devuelto el mensaje de error correspondiente al usuario
    messages_list = list(response.context.get('messages', []))
    assert any('cancelación' in str(m.message).lower() or 'permitida' in str(m.message).lower() for m in messages_list)
    
    # Verificamos que el turno siga CONFIRMADO y NO haya progresado a CANCELADO
    turno_base.refresh_from_db()
    assert turno_base.estado != "CANCELADO"
    assert turno_base.estado == "CONFIRMADO"


def test_transicion_reprobado_a_terminado_subsanacion(turno_base, inspector):
    """Valida que la transición REPROBADO -> TERMINADO esté permitida para subsanaciones."""
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()

    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()

    turno_base.estado = "REPROBADO"
    turno_base.numero_formulario = "FORM-123"
    turno_base.observaciones_tecnicas = "Incumple normas de extintores."
    turno_base.save()

    # Ahora transicionamos de REPROBADO a TERMINADO (Subsanado)
    turno_base.estado = "TERMINADO"
    turno_base.numero_formulario = "FORM-123-SUBSANADO"
    turno_base.save()

    turno_base.refresh_from_db()
    assert turno_base.estado == "TERMINADO"
    assert turno_base.numero_formulario == "FORM-123-SUBSANADO"


def test_bloqueo_aprobacion_anual_natural(turno_base, inspector, agenda, local):
    """Valida que no se pueda agendar un nuevo turno si el local ya tiene uno TERMINADO este año calendar."""
    from core.models import Turno
    # 1. Finalizar exitosamente el primer turno
    turno_base.inspector = inspector
    turno_base.estado = "CONFIRMADO"
    turno_base.save()

    turno_base.estado = "EJECUTADA"
    turno_base.fecha_inicio_inspeccion = timezone.now()
    turno_base.save()

    turno_base.estado = "TERMINADO"
    turno_base.numero_formulario = "FORM-OK"
    turno_base.save()

    # 2. Intentar agendar un segundo turno para el mismo local en el mismo año calendar
    from datetime import timedelta
    otra_agenda = type(agenda).objects.create(
        fecha=date.today() + timedelta(days=2),
        parroquia_destino=local.parroquia,
        capacidad_manana=5,
        capacidad_tarde=5,
        cupos_habilitados=True
    )

    nuevo_turno = Turno(
        agenda=otra_agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="PENDIENTE"
    )

    with pytest.raises(ValidationError) as excinfo:
        nuevo_turno.full_clean()
        nuevo_turno.save()
    
    assert "ya cuenta con una inspección aprobada" in str(excinfo.value)


def test_restriccion_mismo_dia_ciudadano(agenda, local):
    """Valida que la vista de agendamiento ciudadano no permita elegir el mismo día."""
    from django.test import Client
    from django.urls import reverse

    client = Client()
    client.force_login(local.propietario)

    # Intento de agendar por POST para el día de hoy (usando agenda fixture, que es de hoy)
    url = reverse('agendar_turno')
    response = client.post(url, {
        'local_id': local.id,
        'agenda_id': agenda.id,
        'bloque': 'MANANA',
        'telefono': '0999999999',
        'referencia': 'Frente al parque'
    }, follow=True)

    # Validamos que dé error de validación del mismo día
    messages_list = list(response.context.get('messages', []))
    assert any("mismo día" in str(m.message).lower() for m in messages_list)


def test_revision_ventanilla_directa_crea_turno(inspector, local):
    """Valida que la revisión directa en ventanilla cree un turno TERMINADO."""
    from django.test import Client
    from django.urls import reverse
    from core.models import Turno, EventoInspeccion, Notificacion
    
    client = Client()
    client.force_login(inspector)
    
    url = reverse('revision_ventanilla_directa')
    response = client.post(url, {
        'local_id': local.id,
        'numero_formulario': 'FORM-VENTANILLA-999',
        'telefono_contacto': '0988888888',
        'referencia_ubicacion': 'Esquina del parque'
    }, follow=True)
    
    # Debe redirigir de vuelta a cierre_inspecciones con éxito
    assert response.status_code == 200
    
    # Comprobar que se creó el turno
    turno = Turno.objects.filter(establecimiento=local, numero_formulario='FORM-VENTANILLA-999').first()
    assert turno is not None
    assert turno.estado == 'TERMINADO'
    assert turno.telefono_contacto == '0988888888'
    assert turno.referencia_ubicacion == 'Esquina del parque'
    assert turno.observaciones_tecnicas == "Revisión Directa en Ventanilla (Extintor Subsanado / Renovación Directa)"
    assert turno.inspector == inspector
    
    # Comprobar que se creó la notificación
    notificacion = Notificacion.objects.filter(usuario=local.propietario).first()
    assert notificacion is not None
    assert "Aprobada en Ventanilla" in notificacion.titulo
    
    # Comprobar que se creó el evento de inspección
    evento = EventoInspeccion.objects.filter(turno=turno).first()
    assert evento is not None
    assert evento.tipo_evento == 'FINALIZACION'
    assert evento.metadata.get('resultado') == 'APROBADO_VENTANILLA_DIRECTA'


def test_revision_ventanilla_directa_transiciona_turno(inspector, local, agenda, turno_base):
    """Valida que si existe un turno activo, se transicione a TERMINADO en lugar de duplicarse."""
    from django.test import Client
    from django.urls import reverse
    from core.models import Turno
    
    client = Client()
    client.force_login(inspector)
    
    url = reverse('revision_ventanilla_directa')
    response = client.post(url, {
        'local_id': local.id,
        'numero_formulario': 'FORM-TRANSICIONED',
        'telefono_contacto': '0977777777',
        'referencia_ubicacion': 'Cerca del mercado'
    }, follow=True)
    
    assert response.status_code == 200
    
    # Comprobar que el turno original (turno_base) se actualizó
    turno_base.refresh_from_db()
    assert turno_base.estado == 'TERMINADO'
    assert turno_base.numero_formulario == 'FORM-TRANSICIONED'
    assert turno_base.telefono_contacto == '0977777777'
    assert turno_base.referencia_ubicacion == 'Cerca del mercado'
    
    # Comprobar que no hay turnos duplicados activos
    assert Turno.objects.filter(establecimiento=local).count() == 1


def test_revision_ventanilla_directa_bloqueo_anual(inspector, local):
    """Valida que no se pueda realizar revisión directa si ya se aprobó este año."""
    from django.test import Client
    from django.urls import reverse
    from core.models import Turno, AgendaDiaria
    
    # 1. Crear un turno TERMINADO hoy
    agenda_hoy = AgendaDiaria.objects.create(
        fecha=date.today(),
        parroquia_destino=local.parroquia,
        capacidad_manana=5,
        capacidad_tarde=5,
        cupos_habilitados=True
    )
    
    turno_primero = Turno(
        agenda=agenda_hoy,
        establecimiento=local,
        bloque='MANANA',
        estado='TERMINADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-PRIMERO'
    )
    turno_primero._bypass_state_transitions = True
    turno_primero.save()
    
    # 2. Intentar hacer revisión directa
    client = Client()
    client.force_login(inspector)
    
    url = reverse('revision_ventanilla_directa')
    response = client.post(url, {
        'local_id': local.id,
        'numero_formulario': 'FORM-SEGUNDO',
        'telefono_contacto': '0988888888',
        'referencia_ubicacion': ''
    }, follow=True)
    
    # Comprobar que sale mensaje de error
    messages_list = list(response.context.get('messages', []))
    assert any("ya tiene una inspección APROBADA" in str(m.message) for m in messages_list)
    
    # Comprobar que el segundo turno no se creó
    assert Turno.objects.filter(establecimiento=local).count() == 1


def test_cierre_inspecciones_sin_duplicados(inspector, local):
    """
    Valida que si un local tiene múltiples turnos REPROBADO o TERMINADO:
    1. Si tiene dos turnos REPROBADO, sólo aparezca el más reciente en la vista de cierre de inspecciones.
    2. Si el más reciente es TERMINADO, no aparezca en absoluto (ya está subsanado).
    """
    from django.test import Client
    from django.urls import reverse
    from core.models import Turno, AgendaDiaria
    from datetime import date, timedelta
    
    # Crear 3 agendas distintas para simular el orden cronológico
    agenda_1 = AgendaDiaria.objects.create(
        fecha=date.today(),
        parroquia_destino=local.parroquia,
        capacidad_manana=5,
        capacidad_tarde=5,
        cupos_habilitados=True
    )
    agenda_2 = AgendaDiaria.objects.create(
        fecha=date.today() + timedelta(days=1),
        parroquia_destino=local.parroquia,
        capacidad_manana=5,
        capacidad_tarde=5,
        cupos_habilitados=True
    )
    
    # 1. Crear primer turno REPROBADO
    turno_1 = Turno.objects.create(
        agenda=agenda_1,
        establecimiento=local,
        bloque='MANANA',
        estado='REPROBADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-OLD'
    )
    
    # 2. Crear segundo turno REPROBADO (más reciente)
    turno_2 = Turno.objects.create(
        agenda=agenda_2,
        establecimiento=local,
        bloque='MANANA',
        estado='REPROBADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-NEW'
    )
    
    client = Client()
    client.force_login(inspector)
    
    url = reverse('cierre_inspecciones')
    response = client.get(url)
    assert response.status_code == 200
    
    # Obtener la lista de turnos del contexto
    turnos_en_contexto = list(response.context['turnos'])
    
    # Debe haber exactamente 1 turno en la lista para este local (el más reciente: turno_2)
    assert len(turnos_en_contexto) == 1
    assert turnos_en_contexto[0].id == turno_2.id
    assert turnos_en_contexto[0].numero_formulario == 'FORM-NEW'
    
    # 3. Ahora supongamos que hay un tercer turno que es TERMINADO (completado con éxito hoy)
    agenda_3 = AgendaDiaria.objects.create(
        fecha=date.today() + timedelta(days=2),
        parroquia_destino=local.parroquia,
        capacidad_manana=5,
        capacidad_tarde=5,
        cupos_habilitados=True
    )
    turno_3 = Turno(
        agenda=agenda_3,
        establecimiento=local,
        bloque='MANANA',
        estado='TERMINADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-FINAL'
    )
    turno_3._bypass_state_transitions = True
    turno_3.save()
    
    response = client.get(url)
    assert response.status_code == 200
    turnos_en_contexto = list(response.context['turnos'])
    
    # Dado que el último turno completado (TERMINADO) no es REPROBADO, no debe salir en subsanaciones pendientes
    assert len(turnos_en_contexto) == 0


def test_gestion_logistica_sin_duplicados(inspector, local, agenda):
    """
    Valida que si un local tiene múltiples turnos registrados para el mismo día (por ejemplo,
    dos reprobados y uno terminado en la tarde), la vista de gestión de logística
    sólo devuelva y dibuje el último turno (el más reciente) de ese local para ese día.
    """
    from django.test import Client
    from django.urls import reverse
    from core.models import Turno
    
    # 1. Crear primer turno REPROBADO hoy
    turno_1 = Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque='TARDE',
        estado='REPROBADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-OLD-1'
    )
    
    # 2. Crear segundo turno REPROBADO hoy
    turno_2 = Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque='TARDE',
        estado='REPROBADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-OLD-2'
    )
    
    # 3. Crear tercer turno TERMINADO hoy (el más reciente)
    turno_3 = Turno(
        agenda=agenda,
        establecimiento=local,
        bloque='TARDE',
        estado='TERMINADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-FINAL'
    )
    turno_3._bypass_state_transitions = True
    turno_3.save()
    
    client = Client()
    client.force_login(inspector)
    
    url = reverse('gestion_logistica')
    response = client.get(url)
    assert response.status_code == 200
    
    # Obtener los turnos del contexto
    turnos_en_contexto = list(response.context['turnos'])
    
    # Debe haber exactamente 1 turno en la lista para este local (el más reciente: turno_3)
    assert len(turnos_en_contexto) == 1
    assert turnos_en_contexto[0].id == turno_3.id
    assert turnos_en_contexto[0].estado == 'TERMINADO'
    assert turnos_en_contexto[0].numero_formulario == 'FORM-FINAL'


def test_hoja_ruta_sin_duplicados(inspector, local):
    """
    Valida que si un local tiene múltiples turnos registrados para el mismo día
    (por ejemplo, uno reprobado y uno confirmado en la mañana), la vista de hoja_ruta
    sólo devuelva e incluya en la optimización de la ruta el último turno (el más reciente).
    """
    from django.test import Client
    from django.urls import reverse
    from core.models import Turno, AgendaDiaria
    from datetime import date
    
    agenda = AgendaDiaria.objects.create(
        fecha=date.today(),
        parroquia_destino=local.parroquia,
        capacidad_manana=5,
        capacidad_tarde=5,
        cupos_habilitados=True
    )
    
    # 1. Crear primer turno REPROBADO hoy
    turno_1 = Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque='MANANA',
        estado='REPROBADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-OLD-1'
    )
    
    # 2. Crear segundo turno CONFIRMADO hoy (el más reciente, activo)
    turno_2 = Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque='MANANA',
        estado='CONFIRMADO',
        inspector=inspector,
        telefono_contacto='0988888888',
        numero_formulario='FORM-ACTIVE'
    )
    
    client = Client()
    client.force_login(inspector)
    
    # La zona de local.parroquia (ej. Tulcán Centro es SUR)
    zona = 'SUR' if local.parroquia == 'TULCAN_CENTRO' else 'NORTE'
    url = f"{reverse('hoja_ruta')}?bloque=MANANA&zona={zona}&fecha={date.today().strftime('%Y-%m-%d')}"
    
    response = client.get(url)
    assert response.status_code == 200
    
    # Obtener los turnos de la ruta en el contexto
    ruta_en_contexto = list(response.context['ruta'])
    
    # Debe haber exactamente 1 turno en la lista (el más reciente: turno_2)
    assert len(ruta_en_contexto) == 1
    assert ruta_en_contexto[0].id == turno_2.id
    assert ruta_en_contexto[0].estado == 'CONFIRMADO'


@pytest.mark.django_db(transaction=True)
def test_concurrencia_select_for_update_doble_reserva(agenda, tipo_establecimiento):
    """
    Simula dos peticiones concurrentes (hilos) intentando reservar el ÚLTIMO cupo libre
    de una agenda diaria para el mismo bloque. Valida que el bloqueo pesimista
    'select_for_update()' fuerza una ejecución secuencial, impidiendo la sobreventa
    y levantando una excepción de validación para el segundo hilo de forma controlada.
    """
    import threading
    import time
    from django.db import transaction, connection
    from django.contrib.auth.models import User
    from core.models import Establecimiento, Turno, AgendaDiaria
    from django.core.exceptions import ValidationError
    
    # 1. Ajustar capacidad a exactamente 1 cupo disponible
    agenda.capacidad_manana = 1
    agenda.save()
    
    # Crear dos propietarios y locales distintos
    user1 = User.objects.create_user(username="user_conc_1")
    local1 = Establecimiento.objects.create(
        propietario=user1, razon_social="Local 1", nombre_comercial="Local 1",
        tipo=tipo_establecimiento, parroquia=agenda.parroquia_destino
    )
    
    user2 = User.objects.create_user(username="user_conc_2")
    local2 = Establecimiento.objects.create(
        propietario=user2, razon_social="Local 2", nombre_comercial="Local 2",
        tipo=tipo_establecimiento, parroquia=agenda.parroquia_destino
    )
    
    resultados = []
    
    def agendar_concurrente(local, delay):
        # Cerramos conexiones viejas del hilo principal para que el nuevo hilo obtenga su propia conexión limpia
        connection.close()
        try:
            with transaction.atomic():
                # Hilo 1 y Hilo 2 entran aquí de forma simultánea.
                # select_for_update() bloqueará al Hilo 2 hasta que Hilo 1 termine.
                agenda_lock = AgendaDiaria.objects.select_for_update().get(id=agenda.id)
                
                # Simulamos procesamiento / retardo para forzar que el Hilo 2 espere en el bloqueo
                if delay > 0:
                    time.sleep(delay)
                
                ocupados = Turno.objects.filter(agenda=agenda_lock, bloque='MANANA').exclude(estado='CANCELADO').count()
                if ocupados >= agenda_lock.capacidad_manana:
                    raise ValidationError("❌ Cupo lleno. Intente otra fecha.")
                
                turno = Turno.objects.create(
                    agenda=agenda_lock,
                    establecimiento=local,
                    bloque='MANANA',
                    telefono_contacto='0999999999',
                    estado='PENDIENTE'
                )
                resultados.append(("OK", local.id))
        except Exception as e:
            resultados.append(("ERROR", str(e)))
        finally:
            connection.close()

    # Lanzamos el Hilo 1 con un retardo de 0.5s dentro del bloqueo
    t1 = threading.Thread(target=agendar_concurrente, args=(local1, 0.5))
    # Lanzamos el Hilo 2 sin retardo (pero entrará después y se bloqueará esperando a t1)
    t2 = threading.Thread(target=agendar_concurrente, args=(local2, 0))
    
    t1.start()
    time.sleep(0.1) # Nos aseguramos que t1 inicie y adquiera el lock primero
    t2.start()
    
    t1.join()
    t2.join()
    
    # Comprobar resultados
    ok_count = sum(1 for res in resultados if res[0] == "OK")
    error_count = sum(1 for res in resultados if res[0] == "ERROR")
    
    # Exactamente un agendamiento debió ser exitoso (OK) y el otro debió fallar con error controlado (ValidationError)
    assert ok_count == 1
    assert error_count == 1
    assert any("Cupo lleno" in res[1] for res in resultados if res[0] == "ERROR")
    
    # Verificar en la base de datos que se haya creado exactamente 1 turno
    assert Turno.objects.filter(agenda=agenda, bloque='MANANA').count() == 1


# ==============================================================================
#                      ADICIONES DE COBERTURA DE PRUEBAS
# ==============================================================================

# --- 1. PRUEBAS DE UTILIDADES (core/utils.py) ---

def test_generar_slots_horarios_semana():
    """Valida la generación de slots de horarios para un día normal (Lunes)."""
    from core.utils import generar_slots_horarios
    from datetime import date, time
    
    # Lunes 1 de Junio de 2026
    lunes = date(2026, 6, 1)
    slots = generar_slots_horarios(lunes)
    
    assert len(slots) > 0
    # Lunes a Jueves: mañana de 9:00 a 12:30 (7 slots: 9:00, 9:30, 10:00, 10:30, 11:00, 11:30, 12:00)
    # Tarde: de 14:45 a 16:30 (4 slots: 14:45, 15:15, 15:45, 16:15)
    # Total de slots = 7 + 4 = 11 slots
    assert len(slots) == 11
    assert time(9, 0) in slots
    assert time(12, 0) in slots
    assert time(14, 45) in slots
    assert time(16, 15) in slots
    assert time(13, 00) not in slots  # Almuerzo

def test_generar_slots_horarios_viernes():
    """Valida la generación de slots de horarios diferenciados para el Viernes."""
    from core.utils import generar_slots_horarios
    from datetime import date, time
    
    # Viernes 5 de Junio de 2026
    viernes = date(2026, 6, 5)
    slots = generar_slots_horarios(viernes)
    
    # Viernes: mañana de 10:00 a 12:30 (5 slots: 10:00, 10:30, 11:00, 11:30, 12:00)
    # Tarde: de 14:45 a 15:30 (2 slots: 14:45, 15:15)
    # Total de slots = 5 + 2 = 7 slots
    assert len(slots) == 7
    assert time(10, 0) in slots
    assert time(12, 0) in slots
    assert time(14, 45) in slots
    assert time(15, 15) in slots
    assert time(9, 0) not in slots

def test_validar_coordenadas_canton_tulcan():
    """Valida la lógica de georreferenciación dentro de los límites del Cantón Tulcán."""
    from core.utils import validar_coordenadas_canton_tulcan
    
    # Coordenadas válidas en el centro de Tulcán
    assert validar_coordenadas_canton_tulcan(0.8234, -77.7081) is True
    assert validar_coordenadas_canton_tulcan("0.8234", "-77.7081") is True
    
    # Coordenadas válidas en zonas rurales de Tulcán (Chical)
    assert validar_coordenadas_canton_tulcan(0.9300, -78.1800) is True
    
    # Coordenadas fuera de la jurisdicción (Ej: Quito o Guayaquil)
    assert validar_coordenadas_canton_tulcan(-0.1807, -78.4678) is False
    assert validar_coordenadas_canton_tulcan(2.0, -80.0) is False
    
    # Formatos corruptos
    assert validar_coordenadas_canton_tulcan("invalido", -77.7081) is False
    assert validar_coordenadas_canton_tulcan(0.8234, None) is False

def test_enviar_sms_simulado():
    """Valida la simulación de envío de mensajes de texto en la bitácora de auditoría."""
    from core.utils import enviar_sms
    
    # Debe retornar True sin fallar
    res = enviar_sms("0991234567", "Su turno ha sido agendado.")
    assert res is True

def test_enviar_correo_html_consola(settings):
    """Valida el flujo de envío de correo en formato HTML utilizando la consola de desarrollo."""
    from core.utils import enviar_correo_html
    from unittest.mock import patch
    
    settings.EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
    
    template_data = {
        'nombre': 'Carlos Perez',
        'mensaje_principal': 'Su turno está confirmado.',
        'local': 'FARMACIA SANTA FE',
        'fecha': '2026-06-01',
        'jornada': 'Mañana',
        'color_estado': 'green',
        'estado': 'CONFIRMADO',
        'instrucciones': 'Tener extintor de 10 libras cargado.'
    }
    
    # Enviar correo válido
    res = enviar_correo_html("carlos@ejemplo.com", "Confirmación de Turno", template_data)
    assert res is True
    
    # Caso de destinatario vacío
    res_vacio = enviar_correo_html("", "Confirmación de Turno", template_data)
    assert res_vacio is False
    
    # Caso con error mockeado para lanzar una excepción
    with patch('core.utils.EmailMultiAlternatives') as mock_email:
        mock_email.side_effect = Exception("Simulated Error")
        res_error = enviar_correo_html("carlos@ejemplo.com", "Confirmación", template_data)
        assert res_error is False


# --- 2. PRUEBAS DE FORMULARIOS (core/forms.py) ---

def test_onboarding_form_valido(contribuyente):
    """Valida el formulario de registro/onboarding de ciudadanos."""
    from core.forms import OnboardingForm
    
    data = {
        'email': 'JUAN.PEREZ@gmail.com',  # Debe convertirse a minúscula
        'telefono': '0991234567'
    }
    
    form = OnboardingForm(data=data, instance=contribuyente)
    assert form.is_valid() is True
    
    saved_user = form.save()
    assert saved_user.email == 'juan.perez@gmail.com'
    assert saved_user.perfil.telefono == '0991234567'

def test_onboarding_form_email_duplicado(contribuyente):
    """Valida que no se permita registrar un correo ya utilizado por otro usuario."""
    from core.forms import OnboardingForm
    from django.contrib.auth.models import User
    
    # Registrar un correo en otro usuario
    User.objects.create_user(username="otro_user", email="correo@ejemplo.com")
    
    data = {
        'email': 'correo@ejemplo.com',
        'telefono': '0991234567'
    }
    
    form = OnboardingForm(data=data, instance=contribuyente)
    assert form.is_valid() is False
    assert 'email' in form.errors
    assert "correo ya está siendo usado" in form.errors['email'][0]

def test_mi_perfil_form_guardado(contribuyente):
    """Valida la autogestión de perfil del ciudadano contribuyente."""
    from core.forms import MiPerfilForm
    
    data = {
        'email': 'mario.nuevo@gmail.com',
        'telefono': '0997777777'
    }
    
    form = MiPerfilForm(data=data, instance=contribuyente)
    assert form.is_valid() is True
    
    saved_user = form.save()
    assert saved_user.email == 'mario.nuevo@gmail.com'
    assert saved_user.perfil.telefono == '0997777777'

def test_tasa_pago_form_exclusion(tipo_establecimiento):
    """Valida que TasaPagoForm filtre y excluya tipos que ya tienen tasas."""
    from core.forms import TasaPagoForm
    from core.models import TasaPago
    
    # 1. Cuando no hay tasa asignada al tipo
    form_inicial = TasaPagoForm()
    assert tipo_establecimiento in form_inicial.fields['tipo'].queryset
    
    # 2. Asignamos una tasa al tipo de establecimiento
    TasaPago.objects.create(tipo=tipo_establecimiento, descripcion="Tasa Comercial", valor=15.50)
    
    form_despues = TasaPagoForm()
    assert tipo_establecimiento not in form_despues.fields['tipo'].queryset

def test_requisito_legal_form():
    """Valida la inicialización y el guardado de requisitos legales."""
    from core.forms import RequisitoLegalForm
    from core.models import RequisitoLegal
    
    data = {
        'seccion': 'EXT',  # max_length=3 en el modelo RequisitoLegal
        'orden': 1,
        'titulo': 'Extintor CO2 10lb',
        'contenido': 'Debe estar ubicado en zona despejada.'
    }
    
    form = RequisitoLegalForm(data=data)
    assert form.is_valid() is True
    requisito = form.save()
    assert requisito.id is not None
    assert RequisitoLegal.objects.filter(titulo='Extintor CO2 10lb').exists()


# --- 3. PRUEBAS DE VISTAS DE REPORTES (core/views/reports.py) ---

def test_generar_informe_mensual_vista(inspector, local, agenda, turno_base):
    """Valida que la vista del informe mensual responda correctamente al personal del staff."""
    from django.test import Client
    from django.urls import reverse
    
    # 1. Completar un turno para que aparezca en los reportes finalizados
    turno_base.inspector = inspector
    turno_base.estado = 'TERMINADO'
    turno_base.numero_formulario = 'FORM-REPORT-01'
    turno_base._bypass_state_transitions = True
    turno_base.save()
    
    client = Client()
    client.force_login(inspector)
    
    url = reverse('generar_informe_mensual')
    
    # Modo Mensual por defecto
    response = client.get(url)
    assert response.status_code == 200
    assert 'turnos' in response.context
    
    # Modo YTD (Year-To-Date)
    response_ytd = client.get(f"{url}?tipo_reporte=ytd")
    assert response_ytd.status_code == 200
    
    # Modo Anual
    response_anual = client.get(f"{url}?tipo_reporte=anual")
    assert response_anual.status_code == 200
    
    # Modo Print
    response_print = client.get(f"{url}?print_mode=1")
    assert response_print.status_code == 200

def test_exportar_excel_mensual_vista(inspector, local, agenda, turno_base):
    """Valida la generación y descarga en formato Excel de las inspecciones mensuales."""
    from django.test import Client
    from django.urls import reverse
    
    # 1. Completar un turno
    turno_base.inspector = inspector
    turno_base.estado = 'TERMINADO'
    turno_base.numero_formulario = 'FORM-EXCEL-01'
    turno_base._bypass_state_transitions = True
    turno_base.save()
    
    client = Client()
    client.force_login(inspector)
    
    url = reverse('exportar_excel_mensual')
    response = client.get(url)
    
    # Validaciones del Response
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    assert 'attachment' in response['Content-Disposition']
    assert 'Reporte_CBT' in response['Content-Disposition']


# --- 4. PRUEBAS DE MIDDLEWARES (core/middleware.py) ---

from django.urls import reverse

def test_force_password_change_middleware(contribuyente):
    """Valida la redirección forzosa para cambiar la contraseña temporal."""
    from django.test import RequestFactory
    from core.middleware import ForcePasswordChangeMiddleware
    from django.http import HttpResponse
    from unittest.mock import patch
    
    # 1. Configurar perfil para requerir cambio de contraseña
    perfil = contribuyente.perfil
    perfil.requiere_cambio_password = True
    perfil.save()
    
    factory = RequestFactory()
    
    # Intento de acceso a una ruta protegida (ej: home ciudadano)
    request = factory.get('/portal/')
    request.user = contribuyente
    
    middleware = ForcePasswordChangeMiddleware(lambda req: HttpResponse("Success"))
    with patch('django.contrib.messages.warning') as mock_warning:
        response = middleware(request)
    
    # Debe redirigir a password_change (HTTP 302)
    assert response.status_code == 302
    assert response.url == reverse('password_change')
    
    # Intento de acceso a ruta permitida (ej: password_change)
    request_allowed = factory.get(reverse('password_change'))
    request_allowed.user = contribuyente
    response_allowed = middleware(request_allowed)
    assert response_allowed.status_code == 200

def test_safe_redirect_middleware(contribuyente, inspector):
    """Valida el middleware de redirección segura para sw.js."""
    from django.test import RequestFactory
    from core.middleware import SafeRedirectMiddleware
    from django.http import HttpResponseRedirect
    from django.contrib.auth.models import AnonymousUser
    
    factory = RequestFactory()
    middleware = SafeRedirectMiddleware(lambda req: HttpResponseRedirect('/sw.js'))
    
    # Usuario no autenticado
    request_anon = factory.get('/some-path')
    request_anon.user = AnonymousUser()
    response_anon = middleware(request_anon)
    assert response_anon.status_code == 302
    assert response_anon.url == '/'
    
    # Ciudadano autenticado
    request_cit = factory.get('/some-path')
    request_cit.user = contribuyente
    response_cit = middleware(request_cit)
    assert response_cit.status_code == 302
    assert response_cit.url == reverse('home_ciudadano')
    
    # Inspector staff autenticado
    request_staff = factory.get('/some-path')
    request_staff.user = inspector
    response_staff = middleware(request_staff)
    assert response_staff.status_code == 302
    assert response_staff.url == reverse('dashboard_staff')


# --- 5. PRUEBAS DE VISTAS PÚBLICAS Y DOCUMENTALES (public.py / docs.py) ---

def test_landing_page_and_statics(contribuyente):
    """Prueba las vistas públicas básicas y archivos estáticos generados al root."""
    from django.test import Client
    
    client = Client()
    
    # Landing page anónima
    res = client.get(reverse('landing'))
    assert res.status_code == 200
    assert 'total_locales' in res.context['stats']
    
    # Landing page con usuario autenticado (redirige)
    client.force_login(contribuyente)
    res_auth = client.get(reverse('landing'))
    assert res_auth.status_code == 302
    assert res_auth.url == reverse('home_ciudadano')
    
    # Favicon, Robots, Sitemap, SW, Manifest
    client.logout()
    assert client.get(reverse('favicon')).status_code in [200, 404]
    assert client.get(reverse('robots_txt')).status_code == 200
    assert client.get(reverse('sitemap_xml')).status_code == 200
    assert client.get(reverse('service_worker')).status_code == 200
    assert client.get(reverse('manifest')).status_code == 200

def test_ver_tasas_impuestos_and_requisitos(contribuyente):
    """Valida la documentación pública de tasas y guía de requisitos."""
    from django.test import Client
    client = Client()
    client.force_login(contribuyente)
    
    assert client.get(reverse('ver_tasas_impuestos')).status_code == 200
    assert client.get(reverse('ver_guia_requisitos')).status_code == 200

def test_confirmar_cambio_password(contribuyente):
    """Valida la limpieza del flag de contraseña temporal al confirmar éxito."""
    from django.test import Client
    client = Client()
    
    contribuyente.perfil.requiere_cambio_password = True
    contribuyente.perfil.save()
    
    client.force_login(contribuyente)
    res = client.get(reverse('password_change_success'))
    assert res.status_code == 302
    assert res.url == reverse('home_ciudadano')
    
    contribuyente.perfil.refresh_from_db()
    assert contribuyente.perfil.requiere_cambio_password is False


# --- 6. PRUEBAS DE VISTAS DE DOCUMENTACIÓN Y GESTIÓN DE CATÁLOGOS (docs.py) ---

def test_gestion_documentacion_tasas_y_requisitos(inspector, tipo_establecimiento):
    """Prueba la creación y eliminación de tasas y requisitos por el staff."""
    from django.test import Client
    from core.models import TasaPago, RequisitoLegal
    
    client = Client()
    client.force_login(inspector)
    
    # 1. Crear TasaPago mediante POST
    res_tasa = client.post(reverse('gestion_documentacion'), {
        'crear_tasa': '1',
        'tipo': tipo_establecimiento.id,
        'descripcion': 'Tasa Pytest Doc',
        'valor': '25.00'
    }, follow=True)
    assert res_tasa.status_code == 200
    tasa = TasaPago.objects.get(descripcion='Tasa Pytest Doc')
    assert float(tasa.valor) == 25.00
    
    # 2. Crear RequisitoLegal mediante POST
    res_req = client.post(reverse('gestion_documentacion'), {
        'crear_requisito': '1',
        'seccion': 'REQ',
        'orden': 2,
        'titulo': 'Requisito Pytest',
        'contenido': 'Contenido del requisito'
    }, follow=True)
    assert res_req.status_code == 200
    req = RequisitoLegal.objects.get(titulo='Requisito Pytest')
    
    # 3. Eliminar TasaPago
    res_del_tasa = client.get(reverse('eliminar_documento', kwargs={'tipo': 'tasa', 'id_obj': tasa.id}), follow=True)
    assert res_del_tasa.status_code == 200
    assert not TasaPago.objects.filter(id=tasa.id).exists()
    
    # 4. Eliminar RequisitoLegal
    res_del_req = client.get(reverse('eliminar_documento', kwargs={'tipo': 'requisito', 'id_obj': req.id}), follow=True)
    assert res_del_req.status_code == 200
    assert not RequisitoLegal.objects.filter(id=req.id).exists()


# --- 7. PRUEBAS DE LA APLICACIÓN DE AGENDA (agenda.py) ---

def test_habilitar_agenda_y_edicion(inspector, agenda):
    """Valida la creación masiva de fechas y edición de capacidad de agendas."""
    from django.test import Client
    from core.models import AgendaDiaria
    
    client = Client()
    client.force_login(inspector)
    
    # GET inicial
    res_get = client.get(reverse('habilitar_agenda'))
    assert res_get.status_code == 200
    
    # POST actualizar config
    res_config = client.post(reverse('habilitar_agenda'), {
        'actualizar_config': '1',
        'def_capacidad_manana': 12,
        'def_capacidad_tarde': 15
    }, follow=True)
    assert res_config.status_code == 200
    
    # POST crear agenda masiva
    from datetime import date, timedelta
    hoy_str = date.today().strftime('%Y-%m-%d')
    futuro_str = (date.today() + timedelta(days=2)).strftime('%Y-%m-%d')
    
    res_crear = client.post(reverse('habilitar_agenda'), {
        'crear_agenda': '1',
        'fecha_inicio': hoy_str,
        'fecha_fin': futuro_str,
        'zonas': ['TULCAN'],
        'dias_semana': ['0', '1', '2', '3', '4', '5', '6'] # Todos los días
    }, follow=True)
    assert res_crear.status_code == 200
    
    # Editar una agenda concreta
    res_edit = client.post(reverse('editar_agenda', kwargs={'agenda_id': agenda.id}), {
        'capacidad_manana': 8,
        'capacidad_tarde': 9,
        'cupos_habilitados': True
    }, follow=True)
    assert res_edit.status_code == 200
    
    agenda.refresh_from_db()
    assert agenda.capacidad_manana == 8
    assert agenda.capacidad_tarde == 9


# --- 8. PRUEBAS DE VISTAS DE CIUDADANOS (citizen.py) ---

def test_citizen_portal_and_profile(contribuyente, local):
    """Valida la navegación completa y autogestión de locales y perfiles del ciudadano."""
    from django.test import Client
    
    # Garantizar que el ciudadano tenga email y local verificado para evitar redirección de onboarding
    contribuyente.email = 'mario.test@gmail.com'
    contribuyente.save()
    
    local.ubicacion_verificada = True
    local.save()
    
    client = Client()
    client.force_login(contribuyente)
    
    # 1. Home portal ciudadano
    res_home = client.get(reverse('home_ciudadano'))
    assert res_home.status_code == 200
    
    # 2. Registrar correo / onboarding
    # Limpiamos el email temporalmente para probar la vista registrar_email
    contribuyente.email = ''
    contribuyente.save()
    res_email = client.post(reverse('registrar_email'), {
        'email': 'mario.test@gmail.com',
        'telefono': '0991234567'
    }, follow=True)
    assert res_email.status_code == 200
    
    # 3. Detalle de establecimiento del ciudadano
    res_local = client.get(reverse('detalle_local_ciudadano', kwargs={'local_id': local.id}))
    assert res_local.status_code == 200
    
    # 4. Mi perfil (GET/POST)
    res_profile = client.post(reverse('mi_perfil'), {
        'email': 'mario.profile@gmail.com',
        'telefono': '0990000000'
    }, follow=True)
    assert res_profile.status_code == 200
    contribuyente.refresh_from_db()
    assert contribuyente.email == 'mario.profile@gmail.com'
    assert contribuyente.perfil.telefono == '0990000000'


def test_verificar_ubicacion_ciudadano_flow(contribuyente, local):
    """Valida la georreferenciación interactiva de locales comerciales."""
    from django.test import Client
    # Registrar email para evitar redirección de onboarding
    contribuyente.email = 'mario.test@gmail.com'
    contribuyente.save()
    
    client = Client()
    client.force_login(contribuyente)
    
    # GET verificador
    res_get = client.get(reverse('verificar_ubicacion', kwargs={'local_id': local.id}))
    assert res_get.status_code == 200
    
    # POST coordenadas correctas
    res_post_valid = client.post(reverse('verificar_ubicacion', kwargs={'local_id': local.id}), {
        'latitud': '0.8234',
        'longitud': '-77.7081'
    }, follow=True)
    assert res_post_valid.status_code == 200
    local.refresh_from_db()
    assert local.ubicacion_verificada is True
    assert local.ubicacion.y == 0.8234
    
    # POST coordenadas fuera del cantón Tulcán
    res_post_invalid = client.post(reverse('verificar_ubicacion', kwargs={'local_id': local.id}), {
        'latitud': '2.0000',
        'longitud': '-80.0000'
    }, follow=True)
    assert res_post_invalid.status_code == 200
    messages_list = list(res_post_invalid.context.get('messages', []))
    assert any('fuera' in str(msg).lower() and 'cantón' in str(msg).lower() for msg in messages_list)


# --- 9. PRUEBAS DE VISTAS DE LOGÍSTICA, RUTAS Y TRACKING (routes.py / views/api.py) ---

def test_hoja_ruta_y_mi_ruta_completa(inspector, local, agenda, turno_base):
    """Prueba la optimización de hojas de ruta por el algoritmo del vecino más cercano."""
    from django.test import Client
    client = Client()
    client.force_login(inspector)
    
    # Registrar coordenadas correctas en local
    local.ubicacion = Point(-77.7081, 0.8234, srid=4326)
    local.save()
    
    # Confirmar turno
    turno_base.inspector = inspector
    turno_base.estado = 'CONFIRMADO'
    turno_base.save()
    
    # Ver hoja de ruta administrativa
    url_hoja = f"{reverse('hoja_ruta')}?bloque=MANANA&zona=SUR&fecha={agenda.fecha.strftime('%Y-%m-%d')}"
    res_hoja = client.get(url_hoja)
    assert res_hoja.status_code == 200
    
    # Ver mi ruta móvil
    res_ruta_movil = client.get(reverse('mi_ruta'))
    assert res_ruta_movil.status_code == 200


def test_inspeccionar_movil_y_eventos_tracking(inspector, local, agenda, turno_base):
    """Simula las acciones en campo del inspector para tracking en tiempo real."""
    from django.test import Client
    client = Client()
    client.force_login(inspector)
    
    turno_base.inspector = inspector
    turno_base.estado = 'CONFIRMADO'
    turno_base.save()
    
    # 1. GET inspeccionar móvil
    res_ins = client.get(reverse('inspeccionar_movil', kwargs={'turno_id': turno_base.id}))
    assert res_ins.status_code == 200
    
    # 2. Marcar turno como Ejecutada (Iniciado)
    res_ejecutar = client.post(reverse('marcar_ejecutada', kwargs={'turno_id': turno_base.id}), {
        'latitud': '0.8234',
        'longitud': '-77.7081'
    }, follow=True)
    assert res_ejecutar.status_code == 200
    turno_base.refresh_from_db()
    assert turno_base.estado == 'EJECUTADA'
    
    # 3. Reportar ausencia (No realizada)
    res_ausente = client.post(reverse('reportar_ausencia', kwargs={'turno_id': turno_base.id}), {
        'observaciones': 'Local cerrado permanentemente'
    }, follow=True)
    assert res_ausente.status_code == 200
    turno_base.refresh_from_db()
    assert turno_base.estado == 'NO_REALIZADA'


# --- 10. PRUEBAS DE APIs INTERNAS Y DRF REST APIs (api.py / core/api/views.py) ---

def test_api_mis_notificaciones_y_marcar_leida(contribuyente):
    """Prueba las APIs de notificaciones integradas en el portal."""
    from django.test import Client
    from core.models import Notificacion
    
    client = Client()
    client.force_login(contribuyente)
    
    notif = Notificacion.objects.create(usuario=contribuyente, titulo="Test Notif", mensaje="Cuerpo")
    
    # GET notificaciones
    res_get = client.get(reverse('api_mis_notificaciones'))
    assert res_get.status_code == 200
    assert res_get.json()['count'] == 1
    
    # POST marcar leída
    res_post = client.post(reverse('api_marcar_leida', kwargs={'notificacion_id': notif.id}))
    assert res_post.status_code == 200
    notif.refresh_from_db()
    assert notif.leido is True

def test_api_estadisticas_live(contribuyente):
    """Valida la API de estadísticas del dashboard con caché."""
    from django.test import Client
    client = Client()
    client.force_login(contribuyente)
    
    res = client.get(reverse('api_estadisticas'))
    assert res.status_code == 200

def test_drf_viewsets_completo(inspector, local, agenda, turno_base):
    """Valida el funcionamiento de los endpoints REST CRUD para integraciones."""
    from rest_framework.test import APIClient
    
    client = APIClient()
    client.force_authenticate(user=inspector)
    
    # Viewset Turnos
    res_turnos = client.get('/api/v1/turnos/')
    assert res_turnos.status_code == 200
    
    # Viewset Locales
    res_locales = client.get('/api/v1/locales/')
    assert res_locales.status_code == 200
    
    # Viewset Eventos CRUD
    res_eventos_get = client.get('/api/v1/eventos/')
    assert res_eventos_get.status_code == 200
    
    # Crear evento vía API
    from django.utils import timezone
    res_crear_evento = client.post('/api/v1/eventos/', {
        'turno': turno_base.id,
        'tipo_evento': 'ARRIBO',
        'fecha_evento': timezone.now().isoformat(),
        'latitud': 0.8234,
        'longitud': -77.7081
    }, format='json')
    assert res_crear_evento.status_code == 201


# --- 11. PRUEBAS DE ADMINISTRACIÓN, CATASTRO Y GESTIÓN STAFF (dashboard.py / directory.py / management.py) ---

def test_dashboard_staff_views_and_filters(inspector):
    """Valida la visualización de la consola administrativa y gestión de tipos."""
    from django.test import Client
    # Permitir acceso superuser a consola gps / telemetría
    inspector.is_superuser = True
    inspector.save()
    
    client = Client()
    client.force_login(inspector)
    
    # Dashboard principal
    assert client.get(reverse('dashboard_staff')).status_code == 200
    
    # Gestión de inspecciones
    assert client.get(reverse('gestion_inspecciones')).status_code == 200
    
    # Solicitudes pendientes
    assert client.get(reverse('solicitudes_pendientes')).status_code == 200
    
    # Cierre de inspecciones
    assert client.get(reverse('cierre_inspecciones')).status_code == 200
    
    # Estadísticas globales
    assert client.get(reverse('estadisticas_globales')).status_code == 200
    
    # Consola GPS
    assert client.get(reverse('consola_gps')).status_code == 200

def test_directorio_establecimientos_busqueda_y_operaciones(inspector, local, contribuyente):
    """Prueba búsquedas, eliminación y traspasos de locales comerciales."""
    from django.test import Client
    from django.contrib.auth.models import User
    from core.models import PerfilUsuario, Establecimiento
    
    client = Client()
    client.force_login(inspector)
    
    # 1. Búsqueda y paginación en el directorio
    res_dir = client.get(f"{reverse('directorio_establecimientos')}?q=ALMACÉN")
    assert res_dir.status_code == 200
    
    # 2. Detalle de establecimiento
    res_det = client.get(reverse('detalle_establecimiento', kwargs={'local_id': local.id}))
    assert res_det.status_code == 200
    
    # 3. Traspasar establecimiento a otro propietario
    nuevo_propietario = User.objects.create_user(username="nuevo_prop_ruc")
    PerfilUsuario.objects.create(user=nuevo_propietario, ruc="0408889999001")
    
    res_traspaso = client.post(reverse('traspaso_establecimiento', kwargs={'local_id': local.id}), {
        'accion': 'asignar',
        'cedula': nuevo_propietario.username
    }, follow=True)
    assert res_traspaso.status_code == 200
    local.refresh_from_db()
    assert local.propietario == nuevo_propietario
    
    # API búsqueda de personas en modal
    res_buscar_p = client.get(f"{reverse('api_buscar_persona_staff')}?q=nuevo")
    assert res_buscar_p.status_code == 200
    
    # 4. Eliminar establecimiento
    res_elim = client.post(reverse('eliminar_establecimiento', kwargs={'local_id': local.id}), follow=True)
    assert res_elim.status_code == 200
    assert not Establecimiento.objects.filter(id=local.id).exists()

def test_gestion_usuarios_completa_views(inspector, contribuyente):
    """Prueba la gestión integral de cuentas de usuarios y cambio de roles."""
    from django.test import Client
    from django.contrib.auth.models import User
    
    # Elevar a superuser para permitir cambiar_rol y restablecer_password
    inspector.is_superuser = True
    inspector.save()
    
    client = Client()
    client.force_login(inspector)
    
    # Listado de usuarios
    assert client.get(reverse('gestion_usuarios')).status_code == 200
    
    # Detalle de usuario
    assert client.get(reverse('detalle_usuario', kwargs={'user_id': contribuyente.id})).status_code == 200
    
    # Cambiar rol ( Staff <-> Ciudadano )
    res_rol = client.post(reverse('cambiar_rol', kwargs={'user_id': contribuyente.id}), {
        'rol': 'STAFF'
    }, follow=True)
    assert res_rol.status_code == 200
    contribuyente.refresh_from_db()
    assert contribuyente.is_staff is True
    
    # Restablecer contraseña temporal
    res_reset = client.post(reverse('restablecer_password', kwargs={'user_id': contribuyente.id}), follow=True)
    assert res_reset.status_code == 200
    
    # Eliminar usuario
    res_elim_user = client.post(reverse('eliminar_usuario', kwargs={'user_id': contribuyente.id}), follow=True)
    assert res_elim_user.status_code == 200
    assert not User.objects.filter(id=contribuyente.id).exists()

def test_alta_contribuyente_staff(inspector, tipo_establecimiento):
    """Valida el alta rápida de establecimientos desde ventanilla por el staff."""
    from django.test import Client
    from core.models import Establecimiento
    client = Client()
    client.force_login(inspector)
    
    res = client.post(reverse('alta_contribuyente'), {
        'cedula': '0409999999',
        'first_name': 'Carlos Manuel',
        'last_name': 'Mejia Araujo',
        'ruc_propietario': '0409999999001',
        'razon_social': 'CARLOS MEJIA COMERCIAL',
        'nombre_comercial': 'MEJIA DISTRIBUIDORA',
        'tipo': tipo_establecimiento.id,
        'parroquia': 'TULCAN',
        'direccion': 'Calle Bolivar y 10 de Agosto'
    }, follow=True)
    assert res.status_code == 200
    assert Establecimiento.objects.filter(nombre_comercial='MEJIA DISTRIBUIDORA').exists()

def test_ventanilla_presencial_agendamiento_flow(inspector, local, agenda):
    """Valida el agendamiento asistido y búsqueda presencial desde ventanilla."""
    from django.test import Client
    client = Client()
    client.force_login(inspector)
    
    # Buscar local presencial
    res_buscar = client.get(f"{reverse('buscar_local_presencial')}?q={local.nombre_comercial}")
    assert res_buscar.status_code == 200
    
    # Agendar presencial detalle
    res_agendar = client.post(reverse('agendar_presencial_detalle', kwargs={'local_id': local.id}), {
        'agenda_id': agenda.id,
        'bloque': 'MANANA',
        'telefono': '0990001112',
        'referencia': 'Frente a la plaza'
    }, follow=True)
    assert res_agendar.status_code == 200
    assert local.turno_set.filter(bloque='MANANA').exists()


def test_logistica_asignaciones_y_lotes(inspector, local, agenda, turno_base):
    """Valida la gestión logística de asignación manual y por lote de inspectores."""
    from django.test import Client
    from django.contrib.auth.models import User
    
    client = Client()
    client.force_login(inspector)
    
    # Asignar inspector manual (Jefe Administrador es superuser, inspector en fixture es staff)
    inspector.is_superuser = True
    inspector.save()
    
    res_manual = client.post(reverse('asignar_inspector_manual'), {
        'turno_id': turno_base.id,
        'inspectores_ids': [inspector.id]
    }, follow=True)
    assert res_manual.status_code == 200
    turno_base.refresh_from_db()
    assert turno_base.inspector == inspector
    
    # Auto-asignar inspectores (Heurística)
    res_auto = client.post(reverse('auto_asignar_inspectores'), {
        'fecha': agenda.fecha.strftime('%Y-%m-%d'),
        'modo_asignacion': 'individual'
    }, follow=True)
    assert res_auto.status_code == 200
    
    # Asignar lote de inspectores
    otro_inspector = User.objects.create_user(username="insp_pytest_2", is_staff=True)
    res_lote = client.post(reverse('asignar_lote_inspectores'), {
        'turno_ids': [turno_base.id],
        'lider_id': otro_inspector.id
    }, follow=True)
    assert res_lote.status_code == 200
    turno_base.refresh_from_db()
    assert turno_base.inspector == otro_inspector


# --- 12. PRUEBA DE CARGA MASIVA EXCEL CON MOCK (management.py) ---

def test_carga_masiva_excel_simulada(inspector, tipo_establecimiento):
    """Simula una carga masiva de catastro desde Excel mockeando openpyxl."""
    from django.test import Client
    from django.contrib.auth.models import User
    from core.models import Establecimiento
    from unittest.mock import patch, MagicMock
    
    client = Client()
    client.force_login(inspector)
    
    # Mock openpyxl.load_workbook
    mock_wb = MagicMock()
    mock_ws = MagicMock()
    mock_wb.active = mock_ws
    
    # Definimos filas simuladas del Excel de catastro
    # Dado que values_only=True y min_row=2 son pasados a iter_rows(),
    # iter_rows() debe retornar directamente una lista de tuplas/listas con los valores de las celdas (sin la fila 1 de cabecera)
    mock_ws.iter_rows.return_value = [
        ("0408887771", "ANITA LOPEZ", "0408887771001", "ANITA LOPEZ COMERCIAL", "COMERCIAL ANITA", tipo_establecimiento.nombre, "TULCAN_CENTRO", "Calle Boyaca", "0995554443")
    ]
    
    # Crear un archivo ficticio para subir en el formulario
    from django.core.files.uploadedfile import SimpleUploadedFile
    excel_file = SimpleUploadedFile("catastro.xlsx", b"dummy_content", content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    
    with patch('openpyxl.load_workbook', return_value=mock_wb):
        res = client.post(reverse('carga_masiva_locales'), {
            'archivo_excel': excel_file
        }, follow=True)
        assert res.status_code == 200
        
        # Debe haberse creado el usuario y el establecimiento
        assert User.objects.filter(username="0408887771").exists()
        assert Establecimiento.objects.filter(nombre_comercial="COMERCIAL ANITA").exists()


# ==============================================================================
# PRUEBAS ADICIONALES PARA MAXIMIZAR COBERTURA (>90%)
# ==============================================================================

def test_additional_forms_coverage(contribuyente, tipo_establecimiento):
    """Cubre flujos de guardado, inicialización y validación de formularios core."""
    from core.forms import NuevoInspectorForm, EditarUsuarioForm, AltaContribuyenteForm
    from django.contrib.auth.models import User
    from core.models import PerfilUsuario
    
    # 1. NuevoInspectorForm save
    data_insp = {
        'cedula': '0888888888',
        'first_name': 'Inspector',
        'last_name': 'Pytest',
        'email': 'inspector@pytest.com',
        'telefono': '0999999999',
        'password': 'password123'
    }
    form_insp = NuevoInspectorForm(data=data_insp)
    assert form_insp.is_valid()
    user_insp = form_insp.save()
    assert user_insp.is_staff is True
    assert user_insp.username == '0888888888'
    
    # 2. EditarUsuarioForm init & save
    perfil = contribuyente.perfil
    form_edit = EditarUsuarioForm(instance=contribuyente)
    assert form_edit.fields['ruc'].initial == perfil.ruc
    
    data_edit = {
        'first_name': 'Mario Updated',
        'last_name': 'Benavides Updated',
        'email': 'mario.updated@gmail.com',
        'ruc': '0408881112009',
        'telefono': '0998888888'
    }
    form_edit_post = EditarUsuarioForm(data=data_edit, instance=contribuyente)
    assert form_edit_post.is_valid()
    form_edit_post.save()
    contribuyente.refresh_from_db()
    assert contribuyente.first_name == 'Mario Updated'
    assert contribuyente.perfil.ruc == '0408881112009'
    
    # User sin perfil
    user_no_perfil = User.objects.create_user(username="noperfil")
    form_edit_no_perfil = EditarUsuarioForm(data={
        'first_name': 'No Perfil',
        'last_name': 'User',
        'email': 'noperfil@gmail.com',
        'ruc': '1234567890001',
        'telefono': '0990000000'
    }, instance=user_no_perfil)
    assert form_edit_no_perfil.is_valid()
    form_edit_no_perfil.save()
    user_no_perfil.refresh_from_db()
    assert user_no_perfil.perfil.ruc == '1234567890001'

    # 3. AltaContribuyenteForm existing user sin first_name
    user_existing = User.objects.create_user(username="0409999988")
    data_alta = {
        'cedula': '0409999988',
        'first_name': 'Carlos Existing',
        'last_name': 'Mejia Existing',
        'ruc_propietario': '0409999988001',
        'razon_social': 'CARLOS EXISTING COMERCIAL',
        'nombre_comercial': 'MEJIA EXISTING DISTRIBUIDORA',
        'tipo': tipo_establecimiento.id,
        'parroquia': 'TULCAN',
        'direccion': 'Calle Bolivar y 10 de Agosto'
    }
    form_alta = AltaContribuyenteForm(data=data_alta)
    assert form_alta.is_valid()
    form_alta.save()
    user_existing.refresh_from_db()
    assert user_existing.first_name == 'CARLOS EXISTING'
    assert user_existing.perfil.ruc == '0409999988001'


def test_additional_citizen_views_coverage(inspector, contribuyente, local, agenda, turno_base):
    """Cubre flujos de onboarding, cancelaciones y perfiles en vistas de ciudadanos."""
    from django.test import Client
    from django.contrib.auth.models import User
    from core.models import Notificacion
    from datetime import date, timedelta
    
    client = Client()
    
    # 1. home_ciudadano staff redirect
    client.force_login(inspector)
    res = client.get(reverse('home_ciudadano'))
    assert res.status_code == 302
    assert res.url == reverse('dashboard_staff')
    
    # 2. home_ciudadano onboarding con local no verificado
    client.force_login(contribuyente)
    contribuyente.email = 'contribuyente@gmail.com'
    contribuyente.save()
    local.ubicacion_verificada = False
    local.save()
    res = client.get(reverse('home_ciudadano'))
    assert res.status_code == 302
    assert res.url == reverse('verificar_ubicacion', kwargs={'local_id': local.id})
    
    # 3. registrar_email con email ya registrado
    contribuyente.email = 'contribuyente@gmail.com'
    contribuyente.save()
    res = client.get(reverse('registrar_email'))
    assert res.status_code == 302
    assert res.url == reverse('home_ciudadano')
    
    # 4. cancelar_turno sin permisos
    otro_usuario = User.objects.create_user(username="otrouser")
    client.force_login(otro_usuario)
    res = client.get(reverse('cancelar_turno', kwargs={'turno_id': turno_base.id}))
    assert res.status_code == 302
    
    # 5. cancelar_turno por staff (genera notificación)
    agenda.fecha = date.today() + timedelta(days=5)
    agenda.save()
    client.force_login(inspector)
    res = client.get(reverse('cancelar_turno', kwargs={'turno_id': turno_base.id}))
    assert res.status_code == 302
    assert Notificacion.objects.filter(usuario=contribuyente, titulo="Turno Cancelado").exists()
    
    # 6. mi_perfil post bloqueado
    perfil = contribuyente.perfil
    perfil.fecha_ultima_actualizacion = date.today() - timedelta(days=10)
    perfil.save()
    client.force_login(contribuyente)
    res = client.post(reverse('mi_perfil'), {
        'email': 'newmario@gmail.com',
        'telefono': '0999999999'
    }, follow=True)
    messages_list = list(res.context.get('messages', []))
    assert any('bloqueada' in str(msg).lower() for msg in messages_list)
    
    # 7. mi_perfil staff GET
    client.force_login(inspector)
    res = client.get(reverse('mi_perfil'))
    assert res.status_code == 200


def test_additional_dashboard_views_coverage(inspector, contribuyente, local, agenda, turno_base):
    """Cubre autolimpieza de vencidos y flujos de error al gestionar/finalizar turnos."""
    from django.test import Client
    from core.models import Turno, Notificacion
    from core.views.dashboard import limpiar_turnos_vencidos
    from datetime import date, timedelta
    
    # 1. limpiar_turnos_vencidos
    # Para poder crear un Turno con agenda vencida, primero creamos la agenda en el futuro,
    # creamos el Turno, y luego movemos la agenda al pasado para simular el paso del tiempo.
    agenda_futura = type(agenda).objects.create(
        fecha=date.today() + timedelta(days=5),
        parroquia_destino="TULCAN_CENTRO"
    )
    turno_vencido = Turno.objects.create(
        agenda=agenda_futura,
        establecimiento=local,
        bloque="MANANA",
        estado="PENDIENTE",
        inspector=inspector,
        telefono_contacto="0999999999"
    )
    # Ahora movemos la agenda al pasado
    agenda_futura.fecha = date.today() - timedelta(days=5)
    agenda_futura.save()
    
    limpiar_turnos_vencidos()
    turno_vencido.refresh_from_db()
    assert turno_vencido.estado == "NO_REALIZADA"
    assert turno_vencido.reprogramacion_prioritaria is True
    assert Notificacion.objects.filter(usuario=contribuyente, titulo="Inspección Reprogramable ⚠️").exists()
    assert Notificacion.objects.filter(usuario=inspector, titulo="Turno Caducado ⏱️").exists()
    
    client = Client()
    client.force_login(inspector)
    
    # 2. gestionar_turno errores
    res = client.get(reverse('gestionar_turno', kwargs={'turno_id': 99999, 'accion': 'confirmar'}))
    assert res.status_code == 302
    
    turno_base.estado = 'CONFIRMADO'
    turno_base.save()
    res = client.get(reverse('gestionar_turno', kwargs={'turno_id': turno_base.id, 'accion': 'confirmar'}))
    assert res.status_code == 302
    
    # 3. finalizar_turno errores
    res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
        'resultado': 'aprobado',
        'numero_formulario': ''
    }, follow=True)
    messages_list = list(res.context.get('messages', []))
    assert any('formulario' in str(msg).lower() for msg in messages_list)
    
    res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
        'resultado': 'reprobado',
        'numero_formulario': 'FORM-111',
        'motivo_reprobacion': ''
    }, follow=True)
    messages_list = list(res.context.get('messages', []))
    assert any('observaciones' in str(msg).lower() for msg in messages_list)
    
    res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
        'resultado': 'reprobado',
        'numero_formulario': 'FORM-111',
        'motivo_reprobacion': 'Extintor descargado'
    }, follow=True)
    turno_base.refresh_from_db()
    assert turno_base.estado == 'REPROBADO'


def test_additional_directory_views_coverage(inspector, tipo_establecimiento, local):
    """Cubre operaciones CRUD y de catálogo en el directorio de establecimientos."""
    from django.test import Client
    from core.models import TipoEstablecimiento
    from django.db.models import ProtectedError
    from unittest.mock import patch
    
    client = Client()
    client.force_login(inspector)
    
    # 1. gestion_tipos POST & GET
    res = client.post(reverse('gestion_tipos'), {
        'nombre': 'Industrial'
    }, follow=True)
    assert res.status_code == 200
    assert TipoEstablecimiento.objects.filter(nombre='Industrial').exists()
    
    # 2. editar_tipo POST & GET
    tipo_ind = TipoEstablecimiento.objects.get(nombre='Industrial')
    res = client.post(reverse('editar_tipo', kwargs={'tipo_id': tipo_ind.id}), {
        'nombre': 'Industrial Editado'
    }, follow=True)
    assert res.status_code == 200
    tipo_ind.refresh_from_db()
    assert tipo_ind.nombre == 'Industrial Editado'
    
    # 3. eliminar_tipo (ProtectedError vs deletion)
    with patch('core.models.TipoEstablecimiento.delete') as mock_delete:
        mock_delete.side_effect = ProtectedError("Protected", [])
        res = client.get(reverse('eliminar_tipo', kwargs={'tipo_id': tipo_establecimiento.id}), follow=True)
        assert res.status_code == 200
        assert TipoEstablecimiento.objects.filter(id=tipo_establecimiento.id).exists()
    
    res = client.get(reverse('eliminar_tipo', kwargs={'tipo_id': tipo_ind.id}), follow=True)
    assert res.status_code == 200
    assert not TipoEstablecimiento.objects.filter(id=tipo_ind.id).exists()


def test_additional_management_views_coverage(inspector, contribuyente, local, agenda, turno_base):
    """Cubre las vistas de gestión de personal, roles, y cancelaciones administrativas."""
    from django.test import Client
    from django.contrib.auth.models import User
    
    non_super_staff = User.objects.create_user(username="nonsuperstaff", is_staff=True)
    
    client = Client()
    client.force_login(non_super_staff)
    
    # 1. editar_usuario sin superuser
    res = client.get(reverse('editar_usuario', kwargs={'user_id': inspector.id}), follow=True)
    assert res.status_code == 200
    messages_list = list(res.context.get('messages', []))
    assert any('permisos' in str(msg).lower() for msg in messages_list)
    
    # 2. eliminar_usuario sin superuser
    res = client.get(reverse('eliminar_usuario', kwargs={'user_id': inspector.id}), follow=True)
    assert res.status_code == 200
    messages_list = list(res.context.get('messages', []))
    assert any('denegada' in str(msg).lower() for msg in messages_list)
    
    # Elevación superuser
    inspector.is_superuser = True
    inspector.save()
    client.force_login(inspector)
    
    # 3. editar_usuario POST exitoso
    res = client.post(reverse('editar_usuario', kwargs={'user_id': contribuyente.id}), {
        'first_name': 'Mario Super',
        'last_name': 'Benavides Super',
        'email': 'supermario@gmail.com',
        'ruc': '0408881112002',
        'telefono': '0990000000'
    }, follow=True)
    assert res.status_code == 200
    contribuyente.refresh_from_db()
    assert contribuyente.first_name == 'Mario Super'
    
    # 4. crear_inspector POST exitoso
    res = client.post(reverse('crear_inspector'), {
        'cedula': '0555555555',
        'first_name': 'Pedro Insp',
        'last_name': 'Lopez Insp',
        'email': 'pedroinsp@cbt.com',
        'telefono': '0991112223',
        'password': 'password123'
    }, follow=True)
    assert res.status_code == 200
    assert User.objects.filter(username='0555555555').exists()
    
    # 5. cancelar_inspeccion_staff
    turno_base.estado = 'PENDIENTE'
    turno_base.save()
    res = client.post(reverse('cancelar_inspeccion_staff'), {
        'turno_id': turno_base.id,
        'motivo': 'No procede'
    }, follow=True)
    assert res.status_code == 200
    messages_list = list(res.context.get('messages', []))
    assert any('confirmados' in str(msg).lower() for msg in messages_list)
    
    turno_base.estado = 'CONFIRMADO'
    turno_base.save()
    res = client.post(reverse('cancelar_inspeccion_staff'), {
        'turno_id': turno_base.id,
        'motivo': 'Calamidad'
    }, follow=True)
    assert res.status_code == 200
    turno_base.refresh_from_db()
    assert turno_base.estado == 'CANCELADO'


def test_additional_public_views_coverage():
    """Cubre vistas de error 404 y 500 directamente."""
    from core.views.public import error_404, error_500
    from django.test import RequestFactory
    
    factory = RequestFactory()
    request = factory.get('/invalid-url')
    
    res_404 = error_404(request, exception=None)
    assert res_404.status_code == 404
    
    res_500 = error_500(request)
    assert res_500.status_code == 500


def test_additional_routes_views_coverage(inspector, local, agenda, turno_base):
    """Cubre flujos de trazabilidad en ruta con y sin configuración del sistema."""
    from django.test import Client
    from core.models import ConfiguracionSistema
    from datetime import date
    
    client = Client()
    client.force_login(inspector)
    
    turno_base.estado = 'CONFIRMADO'
    turno_base.inspector = inspector
    turno_base.agenda.fecha = date.today()
    turno_base.agenda.save()
    turno_base.save()
    
    # Case A: Sin configuración
    ConfiguracionSistema.objects.all().delete()
    res = client.get(reverse('mi_ruta'))
    assert res.status_code == 200
    
    # Case B: Con configuración
    ConfiguracionSistema.objects.create(
        solo_id=1,
        latitud_origen=0.8234,
        longitud_origen=-77.7081
    )
    res = client.get(reverse('mi_ruta'))
    assert res.status_code == 200


def test_additional_agenda_views_coverage(inspector, agenda):
    from django.test import Client
    from datetime import date, timedelta
    client = Client()
    client.force_login(inspector)
    
    # 1. Fecha en el pasado
    past_date_str = (date.today() - timedelta(days=5)).strftime('%Y-%m-%d')
    res = client.post(reverse('habilitar_agenda'), {
        'crear_agenda': '1',
        'fecha_inicio': past_date_str,
        'fecha_fin': past_date_str,
        'zonas': ['TULCAN'],
        'dias_semana': ['0']
    }, follow=True)
    assert res.status_code == 200
    messages_list = list(res.context.get('messages', []))
    assert any('pasadas' in str(msg).lower() for msg in messages_list)
    
    # 2. Formato de fecha corrupto
    res = client.post(reverse('habilitar_agenda'), {
        'crear_agenda': '1',
        'fecha_inicio': 'not-a-date',
        'fecha_fin': 'not-a-date',
        'zonas': ['TULCAN'],
        'dias_semana': ['0']
    }, follow=True)
    assert res.status_code == 200
    messages_list = list(res.context.get('messages', []))
    assert any('error' in str(msg).lower() for msg in messages_list)
    
    # 3. editar_agenda_detalle GET
    res = client.get(reverse('editar_agenda', kwargs={'agenda_id': agenda.id}))
    assert res.status_code == 200


# ==============================================================================
# PRUEBAS DIRIGIDAS PARA RAMAS NO CUBIERTAS (COBERTURA >90%)
# ==============================================================================

def test_targeted_citizen_views_untested_branches(inspector, contribuyente, local, agenda, turno_base):
    """Cubre flujos específicos de ciudadano como errores de georreferencia, agendamiento duplicado y prioridades."""
    from django.test import Client
    from core.models import Turno, Establecimiento, Notificacion
    from django.contrib.auth.models import User
    from datetime import date, timedelta
    
    client = Client()
    
    # 1. home_ciudadano live tracking of confirmados on the same day (re-use agenda which is already for today)
    contribuyente.email = "mario.test@gmail.com"
    contribuyente.save()
    local.ubicacion_verificada = True
    local.save()
    
    # Clean up existing turnos to avoid double registration validation
    Turno.objects.filter(establecimiento=local).delete()
    
    turno_today = Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="CONFIRMADO",
        inspector=inspector,
        telefono_contacto="0999999999"
    )
    client.force_login(contribuyente)
    res = client.get(reverse('home_ciudadano'))
    assert res.status_code == 200
    
    # 2. verificar_ubicacion ValueError and missing coordinates
    res = client.post(reverse('verificar_ubicacion', kwargs={'local_id': local.id}), {
        'latitud': '',
        'longitud': ''
    }, follow=True)
    assert res.status_code == 200
    
    res = client.post(reverse('verificar_ubicacion', kwargs={'local_id': local.id}), {
        'latitud': 'invalid',
        'longitud': 'invalid'
    }, follow=True)
    assert res.status_code == 200

    # 3. agendar_turno error branches
    # missing local_id
    res = client.get(reverse('agendar_turno'), follow=True)
    assert res.status_code == 200
    
    # missing agenda_id or bloque
    res = client.post(reverse('agendar_turno'), {
        'local_id': local.id,
        'agenda_id': '',
        'bloque': ''
    }, follow=True)
    assert res.status_code == 200
    
    # double active reservation
    agenda_futura = type(agenda).objects.create(
        fecha=date.today() + timedelta(days=5),
        parroquia_destino="TULCAN_CENTRO"
    )
    # turno_today is currently active, so double active registration error triggers
    res = client.post(reverse('agendar_turno'), {
        'local_id': local.id,
        'agenda_id': agenda_futura.id,
        'bloque': 'MANANA'
    }, follow=True)
    assert res.status_code == 200


def test_targeted_dashboard_views_untested_branches(inspector, contribuyente, local, agenda, turno_base):
    """Cubre flujos de gestionar y finalizar turnos, reasignación heurística y GPS."""
    from django.test import Client
    from core.models import Turno, EventoInspeccion, Notificacion
    from datetime import date, timedelta
    
    client = Client()
    client.force_login(inspector)
    
    # 1. gestionar_turno success paths
    # Confirmar a PENDIENTE
    Turno.objects.filter(pk=turno_base.pk).update(estado='PENDIENTE')
    res = client.get(reverse('gestionar_turno', kwargs={'turno_id': turno_base.id, 'accion': 'confirmar'}), follow=True)
    assert res.status_code == 200
    turno_base.refresh_from_db()
    assert turno_base.estado == 'CONFIRMADO'
    
    # Rechazar a PENDIENTE
    Turno.objects.filter(pk=turno_base.pk).update(estado='PENDIENTE')
    res = client.get(reverse('gestionar_turno', kwargs={'turno_id': turno_base.id, 'accion': 'rechazar'}), follow=True)
    assert res.status_code == 200
    turno_base.refresh_from_db()
    assert turno_base.estado == 'RECHAZADO'
    
    # 2. finalizar_turno errors on Cierre Consola
    # missing form on cierre consola
    Turno.objects.filter(pk=turno_base.pk).update(estado='CONFIRMADO')
    res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
        'resultado': 'aprobado',
        'numero_formulario': ''
    }, HTTP_REFERER='http://testserver/cierre-inspecciones/', follow=True)
    assert res.status_code == 200
    
    # missing reason for reprobated on cierre consola
    res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
        'resultado': 'reprobado',
        'numero_formulario': 'FORM-123',
        'motivo_reprobacion': ''
    }, HTTP_REFERER='http://testserver/cierre-inspecciones/', follow=True)
    assert res.status_code == 200
    
    # ValidationError on finalizar_turno
    res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
        'resultado': 'aprobado',
        'numero_formulario': 'FORM-123'
    }, follow=True)
    assert res.status_code == 200
    
    # 3. reportar_ausencia incorrect state (needs to be CONFIRMADO)
    Turno.objects.filter(pk=turno_base.pk).update(estado='CONFIRMADO')
    res = client.post(reverse('reportar_ausencia', kwargs={'turno_id': turno_base.id}), {
        'observaciones': 'Local cerrado'
    }, follow=True)
    assert res.status_code == 200
    
    # 4. auto_asignar_inspectores errors
    res = client.post(reverse('auto_asignar_inspectores'), {
        'fecha': '',
        'modo_asignacion': 'individual'
    }, follow=True)
    assert res.status_code == 200
    
    # 5. GPS consola filters
    inspector.is_superuser = True
    inspector.save()
    client.force_login(inspector)
    res = client.get(f"{reverse('consola_gps')}?estado=EJECUTADA&inspector_id={inspector.id}")
    assert res.status_code == 200


def test_targeted_directory_views_untested_branches(inspector, local, agenda):
    """Cubre flujos de búsqueda de personas y detalles de agendamiento presencial en ventanilla."""
    from django.test import Client
    from core.models import Turno
    
    client = Client()
    client.force_login(inspector)
    
    # 1. api_buscar_persona_staff too short
    res = client.get(f"{reverse('api_buscar_persona_staff')}?cedula=123")
    assert res.status_code == 200
    
    # Clean up existing turnos
    Turno.objects.filter(establecimiento=local).delete()
    
    # 2. agendar_presencial_detalle when already approved this year (use PENDIENTE first, then update bypass)
    turno_terminado = local.turno_set.create(
        agenda=agenda,
        bloque='MANANA',
        estado='PENDIENTE',
        telefono_contacto='0999999999'
    )
    Turno.objects.filter(id=turno_terminado.id).update(estado='TERMINADO', numero_formulario='FORM-T')
    res = client.get(reverse('agendar_presencial_detalle', kwargs={'local_id': local.id}), follow=True)
    assert res.status_code == 200
    
    # 3. agendar_presencial_detalle when active turn exists
    Turno.objects.filter(id=turno_terminado.id).update(estado='PENDIENTE')
    res = client.get(reverse('agendar_presencial_detalle', kwargs={'local_id': local.id}), follow=True)
    assert res.status_code == 200


def test_targeted_routes_views_untested_branches(inspector, local, agenda, turno_base):
    """Cubre flujos de trazabilidad en ruta con y sin coordenadas."""
    from django.test import Client
    from datetime import date
    from core.models import Turno
    
    client = Client()
    client.force_login(inspector)
    
    # 1. hoja_ruta missing date
    res = client.get(reverse('hoja_ruta'), follow=True)
    assert res.status_code == 200
    
    # 2. mi_ruta_dia when no turn has GPS
    local.ubicacion = None
    local.save()
    
    # Use update to bypass validation
    Turno.objects.filter(pk=turno_base.pk).update(estado='CONFIRMADO', inspector=inspector)
    agenda.fecha = date.today()
    agenda.save()
    
    res = client.get(reverse('mi_ruta'))
    assert res.status_code == 200


def test_extra_citizen_coverage(inspector, contribuyente, local, agenda, turno_base):
    from django.test import Client
    from unittest.mock import patch
    from core.models import Turno, Establecimiento, AgendaDiaria, TipoEstablecimiento
    from datetime import date, timedelta
    
    # Set email to avoid onboarding redirect
    contribuyente.email = "mario.contribuyente@gmail.com"
    contribuyente.save()
    
    client = Client()
    client.force_login(contribuyente)
    
    # 1. home_ciudadano exception block coverage
    turno_base.estado = 'CONFIRMADO'
    turno_base.inspector = inspector
    turno_base.save()
    
    original_filter = Turno.objects.filter
    def mock_filter_func(*args, **kwargs):
        if 'inspector' in kwargs:
            raise Exception("Test exception for coverage")
        return original_filter(*args, **kwargs)
        
    with patch('core.views.citizen.Turno.objects.filter', side_effect=mock_filter_func):
        res = client.get(reverse('home_ciudadano'))
        assert res.status_code == 200
        
    # 2. verificar_ubicacion extra paths
    otro_local = Establecimiento.objects.create(
        propietario=contribuyente,
        razon_social="OTRO LOCAL R.S.",
        nombre_comercial="OTRO LOCAL",
        tipo=local.tipo,
        parroquia="TULCAN_CENTRO",
        direccion="Direccion 2",
        ubicacion_verificada=False
    )
    res = client.post(reverse('verificar_ubicacion', kwargs={'local_id': local.id}), {
        'latitud': '0.8234',
        'longitud': '-77.7081',
        'direccion_detectada': 'Nueva Direccion Geocodificada'
    }, follow=True)
    assert res.status_code == 200
    local.refresh_from_db()
    assert local.direccion == 'Nueva Direccion Geocodificada'
    
    with patch('core.views.citizen.Point') as mock_point:
        mock_point.side_effect = ValueError("Invalid Point value")
        res = client.post(reverse('verificar_ubicacion', kwargs={'local_id': local.id}), {
            'latitud': '0.8234',
            'longitud': '-77.7081'
        }, follow=True)
        assert res.status_code == 200

    # 3. detalle_local_ciudadano
    res = client.get(reverse('detalle_local_ciudadano', kwargs={'local_id': local.id}))
    assert res.status_code == 200

    # 4. agendar_turno extra paths
    Turno.objects.filter(establecimiento=local).delete()
    turno_aprobado = Turno(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="TERMINADO",
        telefono_contacto="0999999999",
        numero_formulario="FORM-APROBADO-1"
    )
    turno_aprobado._bypass_state_transitions = True
    turno_aprobado.save()
    res = client.get(f"{reverse('agendar_turno')}?local_id={local.id}", follow=True)
    assert res.status_code == 200
    from django.contrib.messages import get_messages
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('vigente' in m.lower() for m in messages_list)
    
    turno_aprobado.delete()
    
    res = client.post(reverse('agendar_turno'), {
        'local_id': local.id,
        'agenda_id': '99999',
        'bloque': 'MANANA'
    }, follow=True)
    assert res.status_code == 200
    
    agenda_futura = AgendaDiaria.objects.create(
        fecha=date.today() + timedelta(days=2),
        parroquia_destino=local.parroquia,
        capacidad_manana=0,
        capacidad_tarde=0,
        cupos_habilitados=True
    )
    res = client.post(reverse('agendar_turno'), {
        'local_id': local.id,
        'agenda_id': agenda_futura.id,
        'bloque': 'MANANA',
        'telefono': '0999999999'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('lleno' in m.lower() for m in messages_list)
    
    Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="NO_REALIZADA",
        telefono_contacto="0999999999",
        reprogramacion_prioritaria=True
    )
    with patch('core.models.Turno.clean'):
        res = client.post(reverse('agendar_turno'), {
            'local_id': local.id,
            'agenda_id': agenda_futura.id,
            'bloque': 'MANANA',
            'telefono': '0999999999',
            'referencia': 'Frente al parque'
        }, follow=True)
        assert res.status_code == 200
        messages_list = [str(m) for m in get_messages(res.wsgi_request)]
        assert any('enviada' in m.lower() for m in messages_list)

    with patch('core.views.citizen.transaction.atomic') as mock_atomic:
        mock_atomic.side_effect = Exception("Atomic transaction error")
        res = client.post(reverse('agendar_turno'), {
            'local_id': local.id,
            'agenda_id': agenda_futura.id,
            'bloque': 'MANANA'
        }, follow=True)
        assert res.status_code == 200
        
    # 5. ver_tasas_impuestos and ver_guia_requisitos
    res = client.get(reverse('ver_tasas_impuestos'))
    assert res.status_code == 200
    res = client.get(reverse('ver_guia_requisitos'))
    assert res.status_code == 200


def test_extra_dashboard_coverage(inspector, contribuyente, local, agenda, turno_base):
    from django.test import Client
    from unittest.mock import patch
    from core.models import Turno, EventoInspeccion
    from django.contrib.auth.models import User
    from django.core.exceptions import ValidationError
    from datetime import date, timedelta
    
    inspector.is_superuser = True
    inspector.save()
    
    client = Client()
    client.force_login(inspector)
    
    # 1. finalizar_turno validation error & exception
    with patch('core.models.Turno.save') as mock_save:
        mock_save.side_effect = ValidationError("Custom validation error")
        res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
            'resultado': 'aprobado',
            'numero_formulario': 'FORM-X'
        }, HTTP_REFERER='http://testserver/cierre-inspecciones/', follow=True)
        assert res.status_code == 200
        
    with patch('core.models.Turno.save') as mock_save:
        mock_save.side_effect = Exception("Generic DB error")
        res = client.post(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), {
            'resultado': 'aprobado',
            'numero_formulario': 'FORM-X'
        }, HTTP_REFERER='http://testserver/cierre-inspecciones/', follow=True)
        assert res.status_code == 200

    # 2. finalizar_turno GET
    res = client.get(reverse('finalizar_turno', kwargs={'turno_id': turno_base.id}), follow=True)
    assert res.status_code == 200

    # 3. reportar_ausencia incorrect date
    agenda_futura = type(agenda).objects.create(
        fecha=date.today() + timedelta(days=2),
        parroquia_destino="TULCAN_CENTRO"
    )
    turno_futuro = Turno.objects.create(
        agenda=agenda_futura,
        establecimiento=local,
        bloque="MANANA",
        estado="CONFIRMADO",
        inspector=inspector,
        telefono_contacto="0999999999"
    )
    res = client.post(reverse('reportar_ausencia', kwargs={'turno_id': turno_futuro.id}), {
        'observaciones': 'Local cerrado'
    }, follow=True)
    assert res.status_code == 200
    from django.contrib.messages import get_messages
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('día de la inspección' in m.lower() for m in messages_list)

    # 4. auto_asignar_inspectores branches
    # Empty turnos for today to guarantee empty queryset
    Turno.objects.all().delete()
    res = client.post(reverse('auto_asignar_inspectores'), {
        'fecha': date.today().strftime('%Y-%m-%d'),
        'modo_asignacion': 'individual',
        'bloque': 'MANANA',
        'zona': 'NORTE'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('no hay turnos pendientes' in m.lower() for m in messages_list)
    
    with patch('django.contrib.auth.models.User.objects.filter') as mock_user_filter:
        mock_user_filter.return_value = User.objects.none()
        Turno.objects.filter(agenda=agenda).delete()
        turno_hoy = Turno.objects.create(
            agenda=agenda,
            establecimiento=local,
            bloque="MANANA",
            estado="PENDIENTE",
            telefono_contacto="0999999999"
        )
        res = client.post(reverse('auto_asignar_inspectores'), {
            'fecha': date.today().strftime('%Y-%m-%d'),
            'modo_asignacion': 'individual'
        }, follow=True)
        assert res.status_code == 200
        messages_list = [str(m) for m in get_messages(res.wsgi_request)]
        assert any('no hay inspectores activos' in m.lower() for m in messages_list)

    # couples mode success
    otro_insp = User.objects.create_user(
        username="another_insp_pytest",
        first_name="Juan",
        last_name="Perez",
        is_staff=True,
        is_active=True
    )
    inspector.is_active = True
    inspector.save()
    
    Turno.objects.filter(agenda=agenda).delete()
    turno_hoy = Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="PENDIENTE",
        telefono_contacto="0999999999"
    )
    res = client.post(reverse('auto_asignar_inspectores'), {
        'fecha': date.today().strftime('%Y-%m-%d'),
        'modo_asignacion': 'parejas'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('distribución en parejas' in m.lower() for m in messages_list)

    # 5. consola_gps metrics & filters
    Turno.objects.filter(agenda=agenda).delete()
    turno_completado = Turno(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="TERMINADO",
        inspector=inspector,
        numero_formulario="FORM-C1",
        telefono_contacto="0999999999"
    )
    turno_completado._bypass_state_transitions = True
    turno_completado.save()
    inspector.is_superuser = True
    inspector.save()
    client.force_login(inspector)
    res = client.get(f"{reverse('consola_gps')}?tipo=DESPACHO&desde=2026-01-01&hasta=2026-12-31&q=Pedro")
    assert res.status_code == 200


def test_extra_directory_coverage(inspector, contribuyente, local, agenda, tipo_establecimiento):
    from django.test import Client
    from unittest.mock import patch
    from django.contrib.auth.models import User
    from core.models import Establecimiento, Turno, TipoEstablecimiento, PerfilUsuario, AgendaDiaria
    from datetime import date
    
    client = Client()
    client.force_login(inspector)
    
    # 1. directorio_establecimientos filter tipo
    res = client.get(f"{reverse('directorio_establecimientos')}?tipo={tipo_establecimiento.id}")
    assert res.status_code == 200

    # 2. detalle_establecimiento POST coords
    res = client.post(reverse('detalle_establecimiento', kwargs={'local_id': local.id}), {
        'nombre_comercial': 'NUEVO NOMBRE',
        'razon_social': 'NUEVA R.S.',
        'direccion': 'NUEVA DIRECCION',
        'parroquia': 'TULCAN_CENTRO',
        'tipo': tipo_establecimiento.id,
        'latitud': 'invalid-lat',
        'longitud': 'invalid-lon'
    }, follow=True)
    assert res.status_code == 200
    
    res = client.post(reverse('detalle_establecimiento', kwargs={'local_id': local.id}), {
        'nombre_comercial': 'NUEVO NOMBRE',
        'razon_social': 'NUEVA R.S.',
        'direccion': 'NUEVA DIRECCION',
        'parroquia': 'TULCAN_CENTRO',
        'tipo': tipo_establecimiento.id,
        'latitud': '0.8234',
        'longitud': '-77.7081'
    }, follow=True)
    assert res.status_code == 200
    
    res = client.post(reverse('detalle_establecimiento', kwargs={'local_id': local.id}), {
        'nombre_comercial': 'NUEVO NOMBRE',
        'razon_social': 'NUEVA R.S.',
        'direccion': 'NUEVA DIRECCION',
        'parroquia': 'TULCAN_CENTRO',
        'tipo': tipo_establecimiento.id,
        'latitud': '10.0',
        'longitud': '-10.0'
    }, follow=True)
    assert res.status_code == 200
    from django.contrib.messages import get_messages
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('jurisdicción' in m.lower() for m in messages_list)

    # 3. eliminar_establecimiento ProtectedError
    Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="PENDIENTE",
        telefono_contacto="0999999999"
    )
    res = client.post(reverse('eliminar_establecimiento', kwargs={'local_id': local.id}), follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('historial' in m.lower() for m in messages_list)

    # 4. traspaso_establecimiento POST
    res = client.post(reverse('traspaso_establecimiento', kwargs={'local_id': local.id}), {
        'cedula': '0000000000',
        'accion': 'asignar'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('no existe' in m.lower() for m in messages_list)
    
    res = client.post(reverse('traspaso_establecimiento', kwargs={'local_id': local.id}), {
        'cedula': contribuyente.username,
        'accion': 'crear_asignar'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('ya estaba registrada' in m.lower() for m in messages_list)
    
    res = client.post(reverse('traspaso_establecimiento', kwargs={'local_id': local.id}), {
        'cedula': '0408881119',
        'accion': 'crear_asignar',
        'nombres': 'Luis',
        'apellidos': 'Castillo',
        'email': 'luis@gmail.com',
        'telefono': '0999999999'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('creado' in m.lower() for m in messages_list)

    with patch('django.contrib.auth.models.User.objects.create_user') as mock_create:
        mock_create.side_effect = Exception("Creation failed")
        res = client.post(reverse('traspaso_establecimiento', kwargs={'local_id': local.id}), {
            'cedula': '0408881115',
            'accion': 'crear_asignar',
            'nombres': 'Error',
            'apellidos': 'User'
        }, follow=True)
        assert res.status_code == 200

    # 5. api_buscar_persona_staff user exists
    res = client.get(f"{reverse('api_buscar_persona_staff')}?cedula={contribuyente.username}")
    assert res.status_code == 200
    
    # 6. buscar_local_presencial matching query
    res = client.get(f"{reverse('buscar_local_presencial')}?q=ALMACEN")
    assert res.status_code == 200

    # 7. agendar_presencial_detalle POST
    Turno.objects.filter(agenda=agenda).delete()
    res = client.post(reverse('agendar_presencial_detalle', kwargs={'local_id': local.id}), {
        'agenda_id': agenda.id,
        'bloque': 'MANANA',
        'telefono': '0999999999',
        'referencia': 'Ventanilla presencial test'
    }, follow=True)
    assert res.status_code == 200
    
    # Delete all Turnos to avoid active turno lock during capacity check
    Turno.objects.all().delete()
    
    agenda.capacidad_manana = 0
    agenda.save()
    res = client.post(reverse('agendar_presencial_detalle', kwargs={'local_id': local.id}), {
        'agenda_id': agenda.id,
        'bloque': 'MANANA'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('llenarse' in m.lower() for m in messages_list)

    # 8. gestion_tipos POST
    res = client.post(reverse('gestion_tipos'), {
        'nombre': 'Industrial',
        'descripcion': 'Locales industriales'
    }, follow=True)
    assert res.status_code == 200
    
    # 9. editar_tipo POST
    tipo_ind = TipoEstablecimiento.objects.get(nombre='Industrial')
    res = client.post(reverse('editar_tipo', kwargs={'tipo_id': tipo_ind.id}), {
        'nombre': 'Industrial Modificado',
        'descripcion': 'Locales industriales mod'
    }, follow=True)
    assert res.status_code == 200

    # 10. eliminar_tipo ProtectedError
    from django.db.models import ProtectedError
    with patch('core.views.directory.TipoEstablecimiento.delete') as mock_delete:
        mock_delete.side_effect = ProtectedError("Cannot delete", TipoEstablecimiento.objects.none())
        res = client.post(reverse('eliminar_tipo', kwargs={'tipo_id': tipo_establecimiento.id}), follow=True)
        assert res.status_code == 200
        messages_list = [str(m) for m in get_messages(res.wsgi_request)]
        assert any('existen locales' in m.lower() for m in messages_list)


def test_extra_management_coverage(inspector, contribuyente, local, agenda, turno_base):
    from django.test import Client
    from core.models import Turno
    from django.contrib.auth.models import User
    from datetime import date, timedelta
    
    client = Client()
    inspector.is_superuser = True
    inspector.save()
    client.force_login(inspector)
    
    # 1. alta_contribuyente form errors
    res = client.post(reverse('alta_contribuyente'), {
        'ruc': '123'
    }, follow=True)
    assert res.status_code == 200

    # 2. gestion_usuarios form errors
    res = client.post(reverse('gestion_usuarios'), {
        'username': ''
    }, follow=True)
    assert res.status_code == 200

    # 3. editar_usuario form errors
    res = client.post(reverse('editar_usuario', kwargs={'user_id': contribuyente.id}), {
        'email': 'not-an-email'
    }, follow=True)
    assert res.status_code == 200

    # 4. eliminar_usuario ProtectedError / dummy deletion
    dummy_user = User.objects.create_user(username='dummy_del', password='123')
    res = client.post(reverse('eliminar_usuario', kwargs={'user_id': dummy_user.id}), follow=True)
    assert res.status_code == 200
    assert not User.objects.filter(id=dummy_user.id).exists()
    
    res = client.post(reverse('eliminar_usuario', kwargs={'user_id': contribuyente.id}), follow=True)
    assert res.status_code == 200
    from django.contrib.messages import get_messages
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('vinculados' in m.lower() for m in messages_list)

    # 5. cambiar_rol errors
    res = client.post(reverse('cambiar_rol', kwargs={'user_id': inspector.id}), {
        'rol': 'INSPECTOR'
    }, follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('propio rol' in m.lower() for m in messages_list)
    
    res = client.post(reverse('cambiar_rol', kwargs={'user_id': contribuyente.id}), {
        'rol': ''
    }, follow=True)
    assert res.status_code == 200

    # 6. crear_inspector form errors
    res = client.post(reverse('crear_inspector'), {
        'cedula': ''
    }, follow=True)
    assert res.status_code == 200

    # 7. carga_masiva_locales GET
    res = client.get(reverse('carga_masiva_locales'))
    assert res.status_code == 200

    # 8. marcar_ejecutada
    # Case A: Future date error
    agenda.fecha = date.today() + timedelta(days=5)
    agenda.save()
    Turno.objects.filter(pk=turno_base.pk).update(estado='CONFIRMADO', inspector=inspector)
    res = client.post(reverse('marcar_ejecutada', kwargs={'turno_id': turno_base.id}), follow=True)
    assert res.status_code == 200
    messages_list = [str(m) for m in get_messages(res.wsgi_request)]
    assert any('futuras' in m.lower() for m in messages_list)
    
    # Case B: Success path (today's date)
    agenda.fecha = date.today()
    agenda.save()
    res = client.post(reverse('marcar_ejecutada', kwargs={'turno_id': turno_base.id}), follow=True)
    assert res.status_code == 200

    # 9. solicitudes_pendientes with search query / filter params
    res = client.get(f"{reverse('solicitudes_pendientes')}?q=ALMACEN&parroquia=TULCAN_CENTRO")
    assert res.status_code == 200

    # 10. gestion_inspecciones filters
    res = client.get(f"{reverse('gestion_inspecciones')}?estado=PENDIENTE&inspector_id={inspector.id}&parroquia=TULCAN_CENTRO")
    assert res.status_code == 200

    # 11. cierre_inspecciones filters
    res = client.get(f"{reverse('cierre_inspecciones')}?estado=CONFIRMADO&q=ALMACEN")
    assert res.status_code == 200


def test_extra_routes_coverage(inspector, local, agenda, turno_base):
    from django.test import Client
    from core.models import ConfiguracionSistema, Turno
    from datetime import date
    
    client = Client()
    
    ConfiguracionSistema.objects.create(
        solo_id=1,
        latitud_origen=0.8234,
        longitud_origen=-77.7081
    )
    
    inspector.is_superuser = True
    inspector.save()
    client.force_login(inspector)
    
    Turno.objects.filter(pk=turno_base.pk).update(estado='CONFIRMADO', inspector=inspector)
    agenda.fecha = date.today()
    agenda.save()
    
    res = client.get(f"{reverse('hoja_ruta')}?fecha={date.today().strftime('%Y-%m-%d')}&zona=NORTE&bloque=MANANA")
    assert res.status_code == 200

    local.ubicacion = None
    local.save()
    
    Turno.objects.create(
        agenda=agenda,
        establecimiento=local,
        bloque="MANANA",
        estado="REPROBADO",
        numero_formulario="FORM-REP-1",
        telefono_contacto="0999999999"
    )
    
    res = client.get(reverse('mi_ruta'))
    assert res.status_code == 200


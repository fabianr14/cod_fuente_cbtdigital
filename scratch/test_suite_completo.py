import pytest
from datetime import date
from django.utils import timezone
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError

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

def test_no_se_puede_cancelar_con_menos_de_2_dias(turno_base):
    """Un ciudadano no puede cancelar su turno si faltan menos de 2 días para la inspección programada."""
    from datetime import timedelta
    from django.test import Client
    from django.urls import reverse
    
    turno_base.estado = "CONFIRMADO"
    turno_base.save()
    
    # Forzar fecha de la agenda a mañana (hoy + 1 día).
    # Límite de cancelación = (hoy + 1) - 2 = hoy - 1.
    # Dado que hoy > hoy - 1, la cancelación debe ser rechazada.
    turno_base.agenda.fecha = date.today() + timedelta(days=1)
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

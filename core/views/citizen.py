from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from datetime import date, timedelta

from ..models import (
    Establecimiento, Turno, AgendaDiaria, PerfilUsuario, Notificacion
)
from ..forms import OnboardingForm, MiPerfilForm
import logging
import traceback

logger = logging.getLogger('auditoria')

@login_required
def home_ciudadano(request):
    if request.user.is_staff:
        return redirect('dashboard_staff')


    # 1. Onboarding: Email
    if not request.user.email:
        messages.warning(request, "Paso 1: Registro de Correo Electrónico requerido.")
        return redirect('registrar_email')

    # Optimización: Cargar locales y perfil en una sola consulta
    mis_locales = request.user.establecimientos.all().select_related('propietario__perfil')
    
    # 2. Onboarding: Mapa & Control de Aprobados Anuales
    current_year = date.today().year
    for local in mis_locales:
        local.aprobado_este_ano = Turno.objects.filter(
            establecimiento=local,
            estado='TERMINADO',
            agenda__fecha__year=current_year
        ).exists()
        
        if not local.ubicacion_verificada:
            total = sum(1 for l in mis_locales if not l.ubicacion_verificada)
            msg = f"¡Atención! Tiene {total} locales pendientes de ubicación. Configure '{local.nombre_comercial}'."
            messages.info(request, msg)
            return redirect('verificar_ubicacion', local_id=local.id)

    # 3. Dashboard
    today = date.today()
    
    selected_id = request.GET.get('local_id')
    selected_local = next((l for l in mis_locales if str(l.id) == selected_id), mis_locales.first()) if selected_id else mis_locales.first()
    
    turnos_activos = Turno.objects.filter(
        establecimiento__in=mis_locales,
        estado__in=['PENDIENTE', 'CONFIRMADO', 'EJECUTADA']
    ).select_related('agenda', 'establecimiento', 'inspector').order_by('agenda__fecha')
    
    # Identificar si hay una inspección hoy para tracking (Cálculo Seguro)
    turno_hoy = None
    for t in turnos_activos:
        t.puede_cancelar = t.estado in ['PENDIENTE', 'CONFIRMADO'] and today <= (t.agenda.fecha - timedelta(days=1))
        if t.agenda.fecha == today and t.estado == 'CONFIRMADO':
            turno_hoy = t
            if t.inspector:
                try:
                    # Posición en ruta
                    ruta_ids = list(Turno.objects.filter(
                        agenda=t.agenda,
                        inspector=t.inspector,
                        estado__in=['CONFIRMADO', 'EJECUTADA', 'TERMINADO']
                    ).order_by('hora_estimada', 'id').values_list('id', flat=True))
                    
                    try:
                        t.posicion_ruta = ruta_ids.index(t.id) + 1
                    except ValueError:
                        t.posicion_ruta = None
                    
                    # ÚLTIMO EVENTO: Vital para el tracking en vivo
                    t.ultimo_evento = t.eventos.order_by('fecha_evento').last()
                    
                except Exception:
                    t.posicion_ruta = None
                    t.ultimo_evento = None
            break
    
    # Historial filtrado por local seleccionado (Ya estable)
    historial = []
    if selected_local:
        activos_ids = [t.id for t in turnos_activos]
        historial = Turno.objects.filter(
            establecimiento=selected_local
        ).exclude(id__in=activos_ids).select_related('agenda', 'inspector').order_by('-agenda__fecha')[:10]

    return render(request, 'ciudadano/home.html', {
        'locales': mis_locales,
        'selected_local': selected_local,
        'turnos_activos': turnos_activos,
        'turno_hoy': turno_hoy,
        'historial': historial,
        'today': today
    })

@login_required
def registrar_email(request):
    if request.user.email: return redirect('home_ciudadano')
    if request.method == 'POST':
        form = OnboardingForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "¡Datos de contacto guardados correctamente!")
            return redirect('home_ciudadano')
    else:
        form = OnboardingForm(instance=request.user)
    return render(request, 'ciudadano/registrar_email.html', {'form': form})

@login_required
def verificar_ubicacion(request, local_id):
    local = get_object_or_404(Establecimiento, id=local_id, propietario=request.user)
    if request.method == 'POST':
        lat = request.POST.get('latitud')
        lon = request.POST.get('longitud')
        if lat and lon:
            from ..utils import validar_coordenadas_canton_tulcan
            if not validar_coordenadas_canton_tulcan(lat, lon):
                messages.error(request, "❌ Ubicación Inválida: Las coordenadas seleccionadas se encuentran fuera de la jurisdicción del Cantón Tulcán.")
                return redirect('verificar_ubicacion', local_id=local.id)
            try:
                local.ubicacion = Point(float(lon), float(lat), srid=4326)
                local.ubicacion_verificada = True
                
                # Geocodificación inversa asistida: si se proporcionó una dirección detectada, guardarla en el local
                direccion_detectada = request.POST.get('direccion_detectada')
                if direccion_detectada:
                    local.direccion = direccion_detectada.strip()
                
                local.save()
                
                restantes = request.user.establecimientos.filter(ubicacion_verificada=False).exists()
                if restantes:
                    messages.success(request, "Ubicación guardada. Siguiente local...")
                else:
                    messages.success(request, "¡Todo listo! Locales configurados.")
                    
                return redirect('home_ciudadano')
            except ValueError:
                messages.error(request, "Error en coordenadas.")
        else:
            messages.error(request, "Por favor, fije su ubicación en el mapa.")
    
    from ..models import PuntoReferencia
    puntos = PuntoReferencia.objects.all().order_by('sector', 'nombre')
    return render(request, 'ciudadano/verificar_ubicacion.html', {
        'local': local,
        'puntos_referencia': puntos
    })

@login_required
def detalle_local_ciudadano(request, local_id):
    local = get_object_or_404(Establecimiento, id=local_id, propietario=request.user)
    historial = Turno.objects.filter(establecimiento=local).order_by('-agenda__fecha').select_related('agenda')
    
    today = date.today()
    for t in historial:
        t.puede_cancelar = t.estado in ['PENDIENTE', 'CONFIRMADO'] and today <= (t.agenda.fecha - timedelta(days=1))
        
    return render(request, 'ciudadano/detalle_local.html', {
        'local': local, 
        'historial': historial
    })

@login_required
def agendar_turno(request):
    try:
        local_id = request.GET.get('local_id') or request.POST.get('local_id')
        
        if not local_id:
            messages.error(request, "Local no especificado.")
            return redirect('home_ciudadano')

        # Protección: Solo el dueño puede agendar
        local = get_object_or_404(Establecimiento, id=local_id, propietario=request.user)

        # Validar si el local ya cuenta con una inspección aprobada este año natural
        current_year = date.today().year
        if Turno.objects.filter(
            establecimiento=local,
            estado='TERMINADO',
            agenda__fecha__year=current_year
        ).exists():
            messages.warning(request, f"El establecimiento '{local.nombre_comercial}' ya cuenta con una inspección aprobada para el año natural {current_year}. Su permiso está vigente hasta el 31 de diciembre.")
            return redirect('home_ciudadano')

        # 3. Determinamos si ya tiene un turno activo para mostrar en la UI
        turno_activo = Turno.objects.filter(
            establecimiento=local,
            estado__in=['PENDIENTE', 'CONFIRMADO'],
            agenda__fecha__gte=date.today()
        ).first()
        
        # 4. Obtención de agendas disponibles para su parroquia (Restricción del mismo día para ciudadanos)
        agendas = AgendaDiaria.objects.filter(
            parroquia_destino=local.parroquia,
            fecha__gt=date.today(), # Filtrar hoy: no elegir turnos el mismo día
            cupos_habilitados=True
        ).order_by('fecha')
        
        # Revisar si el local tiene un turno vencido con prioridad
        turno_prioritario = Turno.objects.filter(
            establecimiento=local,
            estado='NO_REALIZADA',
            reprogramacion_prioritaria=True
        ).first()

        if request.method == 'POST':
            agenda_id = request.POST.get('agenda_id')
            bloque = request.POST.get('bloque')
            telefono = request.POST.get('telefono')
            referencia = request.POST.get('referencia')

            # Validaciones básicas
            if not agenda_id or not bloque:
                messages.error(request, "Datos incompletos para agendar.")
                return redirect(f"/portal/agendar/?local_id={local.id}")

            # Salvaguarda backend: Evitar doble reserva activa
            if Turno.objects.filter(
                establecimiento=local,
                estado__in=['PENDIENTE', 'CONFIRMADO'],
                agenda__fecha__gte=date.today()
            ).exists():
                messages.error(request, "Este establecimiento ya tiene una cita activa o confirmada programada.")
                return redirect(f"/portal/agendar/?local_id={local.id}")

            # Transacción para evitar sobreventa de cupos
            with transaction.atomic():
                try:
                    agenda = AgendaDiaria.objects.select_for_update().get(id=agenda_id)
                except AgendaDiaria.DoesNotExist:
                    messages.error(request, "Agenda no encontrada.")
                    return redirect(f"/portal/agendar/?local_id={local.id}")

                if agenda.fecha <= date.today():
                    messages.error(request, "❌ No se puede agendar un turno para el mismo día de la inspección.")
                    return redirect(f"/portal/agendar/?local_id={local.id}")

                ocupados = Turno.objects.filter(agenda=agenda, bloque=bloque).exclude(estado='CANCELADO').count()
                cap = agenda.capacidad_manana if bloque == 'MANANA' else agenda.capacidad_tarde

                if ocupados >= cap and not turno_prioritario:
                    messages.error(request, "❌ Cupo lleno. Intente otra fecha.")
                    return redirect(f"/portal/agendar/?local_id={local.id}")
                
                Turno.objects.create(
                    agenda=agenda,
                    establecimiento=local,
                    bloque=bloque,
                    telefono_contacto=telefono,
                    referencia_ubicacion=referencia,
                    estado='PENDIENTE'
                )
                
                if turno_prioritario:
                    turno_prioritario.reprogramacion_prioritaria = False
                    turno_prioritario.save()
                
                # Notificar Staff
                for insp in User.objects.filter(is_staff=True):
                    Notificacion.objects.create(
                        usuario=insp,
                        titulo="Nueva Solicitud 📥",
                        mensaje=f"{local.nombre_comercial} solicitó turno.",
                        tipo="INFO"
                    )

                messages.success(request, "Solicitud enviada.")
                return redirect('home_ciudadano')

        # Calcular disponibilidad para la vista
        opciones = []
        for ag in agendas:
            ocup_manana = Turno.objects.filter(agenda=ag, bloque='MANANA').exclude(estado='CANCELADO').count()
            ocup_tarde = Turno.objects.filter(agenda=ag, bloque='TARDE').exclude(estado='CANCELADO').count()
            
            # Evitar división por cero y manejar nulos
            cap_m = ag.capacidad_manana or 0
            cap_t = ag.capacidad_tarde or 0
            
            pct_manana = int((ocup_manana / cap_m) * 100) if cap_m > 0 else 100
            pct_tarde = int((ocup_tarde / cap_t) * 100) if cap_t > 0 else 100
            
            bloques = []
            
            # Mañana
            bloques.append({
                'codigo': 'MANANA', 
                'label': 'MAÑANA', 
                'hora': '09:00 - 12:30', 
                'ocupados': ocup_manana, 
                'total': cap_m, 
                'pct': pct_manana,
                'disponible': True if turno_prioritario else (ocup_manana < cap_m if cap_m > 0 else False),
                'prioridad': bool(turno_prioritario)
            })
            
            # Tarde
            bloques.append({
                'codigo': 'TARDE', 
                'label': 'TARDE', 
                'hora': '14:45 - 16:30', 
                'ocupados': ocup_tarde, 
                'total': cap_t, 
                'pct': pct_tarde,
                'disponible': True if turno_prioritario else (ocup_tarde < cap_t if cap_t > 0 else False),
                'prioridad': bool(turno_prioritario)
            })
                
            opciones.append({'info': ag, 'bloques': bloques})

        return render(request, 'ciudadano/agendar.html', {
            'opciones': opciones,
            'local': local,
            'turno_activo': turno_activo
        })
    except Exception:
        logger.error(f"FATAL ERROR in agendar_turno: {traceback.format_exc()}")
        messages.error(request, "Error interno del sistema.")
        return redirect('home_ciudadano')

@login_required
@transaction.atomic
def cancelar_turno(request, turno_id):
    turno = get_object_or_404(Turno, id=turno_id)
    
    if not request.user.is_staff and turno.establecimiento.propietario != request.user:
        messages.error(request, "No tiene permiso.")
        return redirect(request.META.get('HTTP_REFERER', 'home_ciudadano'))

    # Regla: Solo hasta 24 horas antes (ej: viernes -> jueves)
    limite = turno.agenda.fecha - timedelta(days=1)
    if date.today() > limite:
        messages.error(request, f"La cancelación solo es permitida hasta 24 horas antes de la cita (Límite: {limite.strftime('%d/%m/%Y')}).")
        return redirect(request.META.get('HTTP_REFERER', 'home_ciudadano'))

    turno.estado = 'CANCELADO'
    turno.save()
    logger.info(f"AUDITORÍA | ACCIÓN: CANCELAR TURNO | USUARIO: {request.user.username} | TURNO: {turno.id} | LOCAL: {turno.establecimiento.nombre_comercial}")
    
    if request.user.is_staff:
        Notificacion.objects.create(
            usuario=turno.establecimiento.propietario,
            titulo="Turno Cancelado",
            mensaje=f"Su turno para {turno.establecimiento.nombre_comercial} ha sido cancelado.",
            tipo="WARNING"
        )
    
    messages.success(request, "El turno ha sido cancelado.")
    
    return redirect(request.META.get('HTTP_REFERER', 'home_ciudadano'))

@login_required
@transaction.atomic
def mi_perfil(request):
    user = request.user
    perfil = getattr(user, 'perfil', None)
    
    dias = 0
    puede = True
    
    if perfil and perfil.fecha_ultima_actualizacion:
        f_unlock = perfil.fecha_ultima_actualizacion + timedelta(days=90)
        if date.today() < f_unlock:
            puede = False
            dias = (f_unlock - date.today()).days
    
    if request.method == 'POST':
        if not puede and not user.is_superuser:
            messages.error(request, f"Edición bloqueada. Espere {dias} días.")
            return redirect('mi_perfil')
            
        form = MiPerfilForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, "Perfil actualizado.")
            return redirect('mi_perfil')
    else:
        form = MiPerfilForm(instance=user)

    extra = {'puede_editar': puede, 'dias_restantes': dias}
    if user.is_staff:
        extra['total_inspecciones'] = Turno.objects.filter(inspector=user, estado='CONFIRMADO').count()
        extra['tipo_usuario'] = 'INSPECTOR'
        base_template = 'base_staff.html'
    else:
        extra['locales'] = user.establecimientos.all()
        extra['tipo_usuario'] = 'CIUDADANO'
        base_template = 'base_citizen.html'

    template_name = 'perfil.html' if user.is_staff else 'ciudadano/perfil.html'
    return render(request, template_name, {'form': form, 'base_template': base_template, **extra})

@login_required
def ver_tasas_impuestos(request):
    """
    Renderiza el cuadro tarifario oficial.
    """
    return render(request, 'ciudadano/docs/tasas.html', {
        'anio_fiscal': date.today().year
    })

@login_required
def ver_guia_requisitos(request):
    """
    Renderiza la guía de requisitos técnicos.
    """
    return render(request, 'ciudadano/docs/requisitos.html', {
        'anio_fiscal': date.today().year
    })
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
    from .dashboard import limpiar_turnos_vencidos
    limpiar_turnos_vencidos()
    if request.user.is_staff:
        return redirect('dashboard_staff')

    # 1. Onboarding: Email
    if not request.user.email:
        messages.warning(request, "Paso 1: Registro de Correo Electrónico requerido.")
        return redirect('registrar_email')

    mis_locales = request.user.establecimientos.all()
    
    # 2. Onboarding: Mapa
    for local in mis_locales:
        if not local.ubicacion_verificada:
            total = mis_locales.filter(ubicacion_verificada=False).count()
            msg = f"¡Atención! Tiene {total} locales pendientes de ubicación. Configure '{local.nombre_comercial}'."
            messages.info(request, msg)
            return redirect('verificar_ubicacion', local_id=local.id)

    # 3. Dashboard
    today = date.today()
    
    selected_id = request.GET.get('local_id')
    selected_local = mis_locales.filter(id=selected_id).first() if selected_id else mis_locales.first()
    
    # Solo los que están en proceso
    turnos_qs = Turno.objects.filter(
        establecimiento__in=mis_locales,
        estado__in=['PENDIENTE', 'CONFIRMADO', 'EJECUTADA']
    ).order_by('agenda__fecha')
    
    # Añadir flag de cancelación a cada turno
    for t in turnos_qs:
        t.puede_cancelar = today <= (t.agenda.fecha - timedelta(days=2))
    
    turnos_activos = turnos_qs
    
    historial = []
    if selected_local:
        # Todo lo que NO esté en activos es historial para este local
        historial = Turno.objects.filter(
            establecimiento=selected_local
        ).exclude(id__in=turnos_activos).order_by('-agenda__fecha')

    return render(request, 'ciudadano/home.html', {
        'locales': mis_locales,
        'selected_local': selected_local,
        'turnos_activos': turnos_activos,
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
            try:
                local.ubicacion = Point(float(lon), float(lat), srid=4326)
                local.ubicacion_verificada = True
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
    
    return render(request, 'ciudadano/verificar_ubicacion.html', {'local': local})

@login_required
def detalle_local_ciudadano(request, local_id):
    local = get_object_or_404(Establecimiento, id=local_id, propietario=request.user)
    historial = Turno.objects.filter(establecimiento=local).order_by('-agenda__fecha')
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

        # 3. Determinamos si ya tiene un turno activo para mostrar en la UI
        turno_activo = Turno.objects.filter(
            establecimiento=local,
            estado__in=['PENDIENTE', 'CONFIRMADO'],
            agenda__fecha__gte=date.today()
        ).first()
        
        # 4. Obtención de agendas disponibles para su parroquia
        agendas = AgendaDiaria.objects.filter(
            parroquia_destino=local.parroquia,
            fecha__gte=date.today(),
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

            # Transacción para evitar sobreventa de cupos
            with transaction.atomic():
                try:
                    agenda = AgendaDiaria.objects.select_for_update().get(id=agenda_id)
                except AgendaDiaria.DoesNotExist:
                    messages.error(request, "Agenda no encontrada.")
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
def cancelar_turno(request, turno_id):
    turno = get_object_or_404(Turno, id=turno_id)
    
    if not request.user.is_staff and turno.establecimiento.propietario != request.user:
        messages.error(request, "No tiene permiso.")
        return redirect(request.META.get('HTTP_REFERER', 'home_ciudadano'))

    # Regla: Solo hasta 2 días antes (ej: viernes -> miércoles)
    limite = turno.agenda.fecha - timedelta(days=2)
    if date.today() > limite:
        messages.error(request, f"La cancelación solo es permitida hasta 2 días antes de la cita (Límite: {limite.strftime('%d/%m/%Y')}).")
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
    else:
        extra['locales'] = user.establecimientos.all()
        extra['tipo_usuario'] = 'CIUDADANO'

    return render(request, 'perfil.html', {'form': form, **extra})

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
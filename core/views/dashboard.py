from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Count, Q
from django.contrib.gis.geos import Point
from datetime import date, datetime
from django.db import transaction
from django.http import HttpResponse

from ..models import Turno, Establecimiento, Notificacion
from ..utils import enviar_correo_html
import logging

logger = logging.getLogger('auditoria')

def limpiar_turnos_vencidos():
    """Convierte turnos pasados no realizados en prioridad."""
    hoy = date.today()
    vencidos = Turno.objects.filter(
        agenda__fecha__lt=hoy,
        estado__in=['PENDIENTE', 'CONFIRMADO']
    )
    
    if vencidos.exists():
        for turno in vencidos:
            Notificacion.objects.create(
                usuario=turno.establecimiento.propietario,
                titulo="Inspección Reprogramable ⚠️",
                mensaje=f"Estimado usuario, la inspección de {turno.establecimiento.nombre_comercial} no pudo completarse. Tiene prioridad para reagendar.",
                tipo="WARNING"
            )
            if turno.inspector:
                Notificacion.objects.create(
                    usuario=turno.inspector,
                    titulo="Turno Caducado ⏱️",
                    mensaje=f"El turno de {turno.establecimiento.nombre_comercial} venció y fue auto-cancelado.",
                    tipo="ERROR"
                )
        vencidos.update(
            estado='NO_REALIZADA',
            observaciones="Cierre Automático: Inspección no realizada el día programado.",
            reprogramacion_prioritaria=True
        )
        logger.info(f"SISTEMA: Autocierre ejecutado. {vencidos.count()} turnos vencidos marcados como prioritarios.")

def es_staff(user): return user.is_staff

@login_required
@user_passes_test(es_staff)
def dashboard_staff(request):
    limpiar_turnos_vencidos()
    stats = Turno.objects.aggregate(
        pendientes=Count('id', filter=Q(estado='PENDIENTE')),
        confirmados=Count('id', filter=Q(estado='CONFIRMADO')),
        rechazados=Count('id', filter=Q(estado='RECHAZADO')),
    )

    pendientes = Turno.objects.filter(estado='PENDIENTE')\
        .select_related('establecimiento__propietario', 'agenda')\
        .order_by('agenda__fecha', 'bloque')

    proximos = Turno.objects.filter(
        estado='CONFIRMADO', 
        agenda__fecha__gte=date.today()
    ).select_related('establecimiento__propietario', 'agenda').order_by('agenda__fecha')[:10]

    context = {
        'kpi_locales': Establecimiento.objects.count(),
        'kpi_hoy': Turno.objects.filter(agenda__fecha=date.today()).count(),
        'stats': stats, 
        'lista_pendientes': pendientes,
        'lista_proximos': proximos,
        'hoy': date.today(),
        'mes_actual': date.today().month,
        'anio_actual': date.today().year
    }
    return render(request, 'staff/dashboard.html', context)

@login_required
@user_passes_test(es_staff)
def gestionar_turno(request, turno_id, accion):
    with transaction.atomic():
        try:
            turno = Turno.objects.select_for_update().get(id=turno_id)
        except Turno.DoesNotExist:
            return redirect('dashboard_staff')

        if turno.estado != 'PENDIENTE':
            messages.warning(request, "Turno ya procesado.")
            return redirect('dashboard_staff')

        email = turno.establecimiento.propietario.email 
        propietario = turno.establecimiento.propietario
        
        datos_email = {
            'nombre': propietario.first_name,
            'local': turno.establecimiento.nombre_comercial,
            'fecha': turno.agenda.fecha.strftime("%d/%m/%Y"),
            'jornada': turno.get_bloque_display(),
        }
        
        if accion == 'confirmar':
            turno.estado = 'CONFIRMADO'
            turno.inspector = request.user 
            logger.info(f"AUDITORÍA | ACCIÓN: CONFIRMAR | INSPECTOR: {request.user.username} | TURNO: {turno.id} | LOCAL: {turno.establecimiento.nombre_comercial}")
            
            Notificacion.objects.create(
                usuario=propietario, titulo="¡Turno Aprobado! ✅",
                mensaje=f"Inspección confirmada para el {turno.agenda.fecha}.", tipo="SUCCESS", link="/portal/"
            )
            
            subject = "Inspección Confirmada ✅"
            datos_email['mensaje_principal'] = "Solicitud APROBADA."
            datos_email['estado'] = "CONFIRMADO"
            datos_email['color_estado'] = "#198754"
            datos_email['instrucciones'] = "Esté presente en el local."
        
        elif accion == 'rechazar':
            turno.estado = 'RECHAZADO'
            logger.info(f"AUDITORÍA | ACCIÓN: RECHAZAR | INSPECTOR: {request.user.username} | TURNO: {turno.id} | LOCAL: {turno.establecimiento.nombre_comercial}")
            
            Notificacion.objects.create(
                usuario=propietario, titulo="Solicitud Rechazada ⚠️",
                mensaje="No pudimos procesar su turno.", tipo="WARNING", link="/portal/"
            )

            subject = "Actualización de Solicitud ⚠️"
            datos_email['mensaje_principal'] = "Solicitud no procesada."
            datos_email['estado'] = "RECHAZADO"
            datos_email['color_estado'] = "#dc3545"
            datos_email['instrucciones'] = "Seleccione nueva fecha."
        
        turno.save()
    
    if email: enviar_correo_html(email, subject, datos_email)
    return redirect(request.META.get('HTTP_REFERER', 'dashboard_staff'))

@login_required
@user_passes_test(es_staff)
def finalizar_turno(request, turno_id):
    if request.method == 'POST':
        turno = get_object_or_404(Turno, id=turno_id)
        resultado = request.POST.get('resultado', 'aprobado')
        
        if resultado == 'aprobado':
            num = request.POST.get('numero_formulario')
            if num:
                turno.numero_formulario = num
                turno.estado = 'TERMINADO'
                from django.utils import timezone
                turno.fecha_finalizacion = timezone.now()
                turno.save()
                
                Notificacion.objects.create(
                    usuario=turno.establecimiento.propietario,
                    titulo="Inspección Aprobada ✅",
                    mensaje=f"Su local ha pasado la inspección. Formulario N° {num}.",
                    tipo="SUCCESS"
                )
                messages.success(request, f"Inspección aprobada. Formulario N° {num}.")
            else:
                messages.error(request, "Ingrese el número de formulario para aprobar.")
                
        elif resultado == 'reprobado':
            motivo = request.POST.get('motivo_reprobacion')
            if motivo:
                turno.estado = 'REPROBADO'
                turno.observaciones = f"REPROBADO: {motivo}"
                from django.utils import timezone
                turno.fecha_finalizacion = timezone.now()
                turno.save()
                
                Notificacion.objects.create(
                    usuario=turno.establecimiento.propietario,
                    titulo="Inspección No Aprobada ❌",
                    mensaje=f"Su local no cumplió las normas. Motivo: {motivo[:50]}...",
                    tipo="ERROR"
                )
                messages.warning(request, "Inspección marcada como REPROBADA.")
            else:
                messages.error(request, "Debe ingresar el motivo de la reprobación.")
                
    return redirect(request.META.get('HTTP_REFERER', 'dashboard_staff'))

@login_required
@user_passes_test(es_staff)
def reportar_ausencia(request, turno_id):
    if request.method == 'POST':
        turno = get_object_or_404(Turno, id=turno_id)
        
        if turno.agenda.fecha != date.today():
            messages.error(request, "Solo puede reportar ausencia el día de la inspección.")
            return redirect(request.META.get('HTTP_REFERER', 'dashboard_staff'))

        # FIX: Antes era 'AUSENTE' lo cual no existía en ESTADOS_TURNO. 
        # El estado correcto del modelo es 'NO_REALIZADA'
        turno.estado = 'NO_REALIZADA'
        turno.observaciones = "El inspector acudió al sitio pero no hubo atención (Ausente)."
        turno.save()
        
        Notificacion.objects.create(
            usuario=turno.establecimiento.propietario,
            titulo="Visita Fallida 🏠",
            mensaje="Nuestro inspector visitó su local hoy pero no fue atendido. Debe agendar de nuevo.",
            tipo="WARNING"
        )
        messages.warning(request, "Turno marcado como NO REALIZADO (Cliente Ausente).")
            
    return redirect(request.META.get('HTTP_REFERER', 'dashboard_staff'))
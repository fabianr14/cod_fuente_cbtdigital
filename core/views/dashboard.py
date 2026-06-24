from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Count, Q
from django.contrib.gis.geos import Point
from datetime import date, datetime
from django.db import transaction
from django.utils import timezone
from django.contrib.auth.models import User
from django.http import HttpResponse
import json

from ..models import Turno, Establecimiento, Notificacion, EventoInspeccion
from ..utils import enviar_correo_html
import logging

logger = logging.getLogger('auditoria')

@transaction.atomic
def limpiar_turnos_vencidos():
    """Convierte turnos pasados no realizados en prioridad usando bulk_create para notificaciones."""
    hoy = date.today()
    vencidos = Turno.objects.filter(
        agenda__fecha__lt=hoy,
        estado__in=['PENDIENTE', 'CONFIRMADO', 'EJECUTADA']
    )
    
    if vencidos.exists():
        nuevas_notifs = []
        count = vencidos.count()
        # Usamos una copia con select_related para las notificaciones (eficiencia)
        vencidos_info = vencidos.select_related('establecimiento__propietario', 'inspector')
        for turno in vencidos_info:
            # Notificación para el ciudadano
            nuevas_notifs.append(Notificacion(
                usuario=turno.establecimiento.propietario,
                titulo="Inspección Reprogramable ⚠️",
                mensaje=f"Estimado usuario, la inspección de {turno.establecimiento.nombre_comercial} no pudo completarse. Tiene prioridad para reagendar.",
                tipo="WARNING"
            ))
            # Notificación para el inspector si estaba asignado
            if turno.inspector:
                nuevas_notifs.append(Notificacion(
                    usuario=turno.inspector,
                    titulo="Turno Caducado ⏱️",
                    mensaje=f"El turno de {turno.establecimiento.nombre_comercial} venció y fue auto-cancelado.",
                    tipo="ERROR"
                ))
        
        # Guardar todas las notificaciones de una sola vez
        if nuevas_notifs:
            Notificacion.objects.bulk_create(nuevas_notifs)
            
        # Actualización masiva (sin select_related)
        vencidos.update(
            estado='NO_REALIZADA',
            observaciones="Cierre Automático: Inspección no realizada el día programado.",
            reprogramacion_prioritaria=True
        )
        logger.info(f"SISTEMA: Autocierre ejecutado. {count} turnos vencidos procesados.")

def es_staff(user): return user.is_staff

@login_required
@user_passes_test(es_staff)
def dashboard_staff(request):
    hoy = date.today()
    
    # Optimización: Una sola query para todos los conteos importantes
    stats = Turno.objects.aggregate(
        pendientes=Count('id', filter=Q(estado='PENDIENTE')),
        confirmados=Count('id', filter=Q(estado='CONFIRMADO')),
        rechazados=Count('id', filter=Q(estado='RECHAZADO')),
        hoy_total=Count('id', filter=Q(agenda__fecha=hoy))
    )

    # Optimización: select_related para evitar N+1
    pendientes_list = Turno.objects.filter(estado='PENDIENTE')\
        .select_related('establecimiento__propietario', 'agenda')\
        .only('id', 'establecimiento__nombre_comercial', 'establecimiento__propietario__first_name', 'agenda__fecha', 'bloque', 'estado')\
        .order_by('agenda__fecha', 'bloque')

    from django.core.paginator import Paginator
    paginator = Paginator(pendientes_list, 10)
    page_number = request.GET.get('page')
    pendientes_paginados = paginator.get_page(page_number)

    proximos = Turno.objects.filter(
        estado='CONFIRMADO', 
        agenda__fecha__gte=hoy
    ).select_related('establecimiento__propietario', 'agenda', 'inspector')\
     .order_by('agenda__fecha')[:10]

    total_locales = Establecimiento.objects.count()
    top_categorias = list(Establecimiento.objects.values('tipo__nombre')
                          .annotate(count=Count('id'))
                          .order_by('-count')[:5])
    cat_labels = [c['tipo__nombre'] if c['tipo__nombre'] else 'OTROS' for c in top_categorias]
    cat_data = [c['count'] for c in top_categorias]

    context = {
        'kpi_locales': total_locales,
        'kpi_hoy': stats['hoy_total'],
        'stats': stats, 
        'cat_labels': cat_labels,
        'cat_data': cat_data,
        'lista_pendientes': pendientes_paginados,
        'lista_proximos': proximos,
        'hoy': hoy,
        'mes_actual': hoy.month,
        'anio_actual': hoy.year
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
        
        try:
            turno.save()
        except Exception as e:
            logger.error(f"CRITICAL ERROR SAVING TURNO: {str(e)}")
            messages.error(request, f"Error al guardar: {str(e)}")
            return redirect('dashboard_staff')
    
    if email: 
        try:
            enviar_correo_html(email, subject, datos_email)
        except:
            pass
            
    return redirect(request.META.get('HTTP_REFERER', 'dashboard_staff'))

@login_required
@user_passes_test(es_staff)
@transaction.atomic
def finalizar_turno(request, turno_id):
    if request.method == 'POST':
        turno = get_object_or_404(Turno, id=turno_id)
        resultado = request.POST.get('resultado', 'aprobado')
        num = request.POST.get('numero_formulario')
        
        # Determinar origen para redirección inteligente
        referer = request.META.get('HTTP_REFERER', '')
        es_consola_cierre = 'cierre' in referer or 'dashboard' in referer
        
        url_retorno = 'mi_ruta' if not es_consola_cierre else 'cierre_inspecciones'
        
        # Ambos resultados requieren y guardan el número del formulario entregado
        if not num:
            messages.error(request, "Debe ingresar el número del formulario físico entregado.")
            if es_consola_cierre:
                return redirect('cierre_inspecciones')
            return redirect('inspeccionar_movil', turno_id=turno.id)

        turno.numero_formulario = num
        
        from django.core.exceptions import ValidationError
        try:
            if resultado == 'aprobado':
                turno.estado = 'TERMINADO'
                motivo_aprobacion = request.POST.get('motivo_reprobacion', '')
                if motivo_aprobacion:
                    turno.observaciones_tecnicas = motivo_aprobacion
                elif not turno.observaciones_tecnicas:
                    turno.observaciones_tecnicas = "Aprobado sin observaciones."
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
                
                # Tracking Event: FIN
                EventoInspeccion.objects.create(
                    turno=turno,
                    tipo_evento='FINALIZACION',
                    fecha_evento=timezone.now(),
                    metadata={'resultado': 'APROBADO', 'formulario': num}
                )
                
            elif resultado == 'reprobated' or resultado == 'reprobado':
                motivo = request.POST.get('motivo_reprobacion')
                if not motivo:
                    messages.error(request, "Debe detallar las observaciones pendientes.")
                    if es_consola_cierre:
                        return redirect('cierre_inspecciones')
                    return redirect('inspeccionar_movil', turno_id=turno.id)

                turno.estado = 'REPROBADO'
                turno.observaciones_tecnicas = motivo
                from django.utils import timezone
                turno.fecha_finalizacion = timezone.now()
                turno.save()
                
                Notificacion.objects.create(
                    usuario=turno.establecimiento.propietario,
                    titulo="Pendiente de Verificación ⚠️",
                    mensaje=f"Formulario N° {num} con observaciones: {motivo[:50]}... Subsane en estación.",
                    tipo="WARNING"
                )
                messages.warning(request, f"Trámite registrado con observaciones. Formulario N° {num}.")
                
                # Tracking Event: FIN
                EventoInspeccion.objects.create(
                    turno=turno,
                    tipo_evento='FINALIZACION',
                    fecha_evento=timezone.now(),
                    metadata={'resultado': 'REPROBADO', 'motivo': motivo, 'formulario': num}
                )
        except ValidationError as ve:
            # Obtener el mensaje legible de la validación
            msg = ve.messages[0] if hasattr(ve, 'messages') else str(ve)
            messages.error(request, f"No se pudo completar la operación: {msg}")
            if es_consola_cierre:
                return redirect('cierre_inspecciones')
            return redirect('inspeccionar_movil', turno_id=turno.id)
        except Exception as e:
            messages.error(request, f"Error inesperado al guardar la inspección: {str(e)}")
            if es_consola_cierre:
                return redirect('cierre_inspecciones')
            return redirect('inspeccionar_movil', turno_id=turno.id)

        return redirect(url_retorno)
        
    return redirect('dashboard_staff')

@login_required
@user_passes_test(es_staff)
@transaction.atomic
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
        
        # Tracking Event: FIN (por ausencia)
        EventoInspeccion.objects.create(
            turno=turno,
            tipo_evento='FINALIZACION',
            fecha_evento=timezone.now(),
            metadata={'resultado': 'AUSENTE'}
        )
            
    return redirect(request.META.get('HTTP_REFERER', 'dashboard_staff'))
@login_required
@user_passes_test(es_staff)
def gestion_logistica(request):
    """
    Consola de Mando Central: Mapa en vivo y gestión de rutas basada en eventos.
    """
    hoy = date.today()
    fecha_str = request.GET.get('fecha', hoy.strftime('%Y-%m-%d'))
    try:
        fecha_filtro = datetime.strptime(fecha_str, '%Y-%m-%d').date()
    except ValueError:
        fecha_filtro = hoy

    # 1. Turnos de la fecha, garantizando un único turno por establecimiento (el más reciente)
    from django.db.models import Subquery, OuterRef
    
    latest_turno_id = Turno.objects.filter(
        establecimiento=OuterRef('establecimiento'),
        agenda__fecha=fecha_filtro
    ).order_by('-id').values('id')[:1]
    
    turnos = Turno.objects.filter(
        id=Subquery(latest_turno_id)
    ).select_related(
        'establecimiento', 'agenda', 'inspector'
    ).order_by('hora_estimada')

    bloque = request.GET.get('bloque', '')
    zona = request.GET.get('zona', '')
    q = request.GET.get('q', '')

    if bloque:
        turnos = turnos.filter(bloque=bloque)
    if zona:
        filtro_zona = 'GONZALEZ_SUAREZ' if zona == 'NORTE' else 'TULCAN'
        turnos = turnos.filter(establecimiento__parroquia=filtro_zona)

    # 2. Estado de Inspectores (Live Tracking) / Agrupación en Equipos
    # Buscamos inspectores líderes únicos
    lideres_ids = turnos.filter(inspector__isnull=False).values_list('inspector_id', flat=True).distinct()
    lideres_activos = User.objects.filter(id__in=lideres_ids).order_by('first_name', 'id')
    
    staff_live = []
    equipo_por_lider_id = {}
    
    for i, leader in enumerate(lideres_activos, 1):
        team_name = f"Equipo {i}"
        
        # Obtener los asistentes únicos que apoyan a este líder hoy (en turnos de este día/filtros)
        asistentes_lider_ids = turnos.filter(inspector=leader, asistentes__isnull=False).values_list('asistentes__id', flat=True).distinct()
        asistentes_lider = User.objects.filter(id__in=asistentes_lider_ids).order_by('first_name', 'id')
        
        # Obtener el último evento de este líder hoy o en la fecha de filtro con GPS real
        ultimo_ev = EventoInspeccion.objects.filter(
            inspector=leader,
            fecha_evento__date=fecha_filtro,
            latitud__isnull=False,
            longitud__isnull=False
        ).order_by('-fecha_evento').first()
        
        # Si no hay evento en la fecha del filtro, buscar su última posición reportada globalmente con GPS real
        if not ultimo_ev:
            ultimo_ev = EventoInspeccion.objects.filter(
                inspector=leader,
                latitud__isnull=False,
                longitud__isnull=False
            ).order_by('-fecha_evento').first()
            
        proximos = turnos.filter(
            inspector=leader,
            estado='CONFIRMADO'
        ).distinct().count()
        
        completados = turnos.filter(
            inspector=leader,
            estado__in=['TERMINADO', 'REPROBADO']
        ).distinct().count()
        
        team_info = {
            'team_name': team_name,
            'user': leader,
            'asistentes': list(asistentes_lider),
            'ultimo_evento': ultimo_ev,
            'proximos_turnos': proximos,
            'completados': completados
        }
        staff_live.append(team_info)
        equipo_por_lider_id[leader.id] = team_info

    # Calcular inspectores ocupados en esta fecha y bloque (antes del filtro q)
    turnos_ocupados = Turno.objects.filter(
        agenda__fecha=fecha_filtro,
        estado__in=['PENDIENTE', 'CONFIRMADO', 'EJECUTADA']
    )
    if bloque:
        turnos_ocupados = turnos_ocupados.filter(bloque=bloque)
    busy_lideres = turnos_ocupados.filter(inspector__isnull=False).values_list('inspector_id', flat=True)
    busy_asistentes = turnos_ocupados.filter(asistentes__isnull=False).values_list('asistentes__id', flat=True)
    busy_inspectors_ids = list(set(list(busy_lideres) + list(busy_asistentes)))

    # 3. Aplicar filtro de búsqueda por texto q si se proporciona
    if q:
        turnos = turnos.filter(
            Q(establecimiento__nombre_comercial__icontains=q) |
            Q(establecimiento__razon_social__icontains=q) |
            Q(establecimiento__direccion__icontains=q)
        )

    # 4. Asignar team_name a los turnos para renderizarlo en las plantillas y el mapa
    for t in turnos:
        if t.inspector_id and t.inspector_id in equipo_por_lider_id:
            t.team_name = equipo_por_lider_id[t.inspector_id]['team_name']
        else:
            t.team_name = None

    # 5. Inspectores para asignación
    todos_inspectores = User.objects.filter(is_staff=True, is_active=True).order_by('first_name')

    # 6. Paginación de Turnos (10 por página)
    from django.core.paginator import Paginator
    turnos_todos = list(turnos)
    for t in turnos_todos:
        if t.inspector_id and t.inspector_id in equipo_por_lider_id:
            t.team_name = equipo_por_lider_id[t.inspector_id]['team_name']
        else:
            t.team_name = None

    paginator = Paginator(turnos, 10)
    page_number = request.GET.get('page')
    turnos_paginados = paginator.get_page(page_number)

    context = {
        'fecha_filtro': fecha_filtro,
        'turnos': turnos_paginados,
        'turnos_todos': turnos_todos,
        'staff_live': staff_live,
        'inspectores': todos_inspectores,
        'busy_inspectors_ids': busy_inspectors_ids,
        'hoy': hoy,
        'bloque_actual': bloque,
        'zona_actual': zona,
        'q_actual': q,
    }
    
    return render(request, 'staff/gestion_logistica.html', context)


@login_required
@user_passes_test(lambda u: u.is_superuser) # Solo el Jefe Administrador (Superuser)
@transaction.atomic
def asignar_inspector_manual(request):
    """
    Asignación manual en caliente de múltiples inspectores a una cita operativa.
    El primer inspector seleccionado es el LIDER; los restantes son ASISTENTES.
    Permite también cambiar la jornada de la cita (bloque).
    """
    if request.method == 'POST':
        turno_id = request.POST.get('turno_id')
        inspector_ids = request.POST.getlist('inspectores_ids') # Obtiene múltiples IDs de checkboxes
        nuevo_bloque = request.POST.get('bloque')
        
        turno = get_object_or_404(Turno, id=turno_id)
        
        original_estado = turno.estado
        original_bloque = turno.bloque
        original_inspector = turno.inspector
        
        from django.core.exceptions import ValidationError
        
        try:
            with transaction.atomic():
                # 1. Actualizar el bloque si viene en POST y es válido
                if nuevo_bloque in ['MANANA', 'TARDE']:
                    turno.bloque = nuevo_bloque
                
                # 2. Si el turno estaba en NO_REALIZADA y el bloque cambió o se reasigna inspector,
                # permitimos cambiar el estado a CONFIRMADO (o PENDIENTE si no hay líder) activándolo de nuevo
                if original_estado == 'NO_REALIZADA':
                    turno._bypass_state_transitions = True
                    turno.estado = 'CONFIRMADO' if (turno.inspector or inspector_ids) else 'PENDIENTE'
                
                if inspector_ids:
                    # Asignar líder (el primero de la lista)
                    lider_id = inspector_ids[0]
                    lider = get_object_or_404(User, id=lider_id, is_staff=True)
                    
                    # Si el turno cambia de inspector, y ya se había iniciado su recorrido o ejecución,
                    # reiniciamos el estado a CONFIRMADO y eliminamos eventos previos de tracking para este turno.
                    if turno.inspector != lider or turno.estado == 'EJECUTADA':
                        # Eliminar todos los eventos de tracking antiguos de este turno para que el nuevo equipo empiece de cero
                        turno.eventos.all().delete()
                        turno.estado = 'CONFIRMADO'
                        logger.info(f"HOT-SWAP | Cita operativa {turno.id} reasignada a {lider.username}. Se reiniciaron eventos de tracking y estado de ejecución.")
                    
                    turno.inspector = lider
                    
                    if turno.estado == 'PENDIENTE':
                        turno.estado = 'CONFIRMADO'
                    
                    # Guardamos el turno. Esto disparará clean() y full_clean()
                    turno.save()
                    
                    # Asignar asistentes (los restantes)
                    asistentes_ids = inspector_ids[1:]
                    asistentes = User.objects.filter(id__in=asistentes_ids, is_staff=True)
                    turno.asistentes.set(asistentes) # Limpia y re-asigna
                    
                    # Notificaciones al propietario e inspectores
                    Notificacion.objects.create(
                        usuario=turno.establecimiento.propietario,
                        titulo="Inspectores Asignados 🚒",
                        mensaje=f"Se ha asignado un equipo de prevención liderado por {lider.get_full_name()} para su inspección.",
                        tipo="SUCCESS"
                    )
                    
                    # Notificar a todo el equipo
                    for ins in [lider] + list(asistentes):
                        Notificacion.objects.create(
                            usuario=ins,
                            titulo="Nueva Inspección Asignada 📋",
                            mensaje=f"Tienes asignada la inspección conjunta en el local {turno.establecimiento.nombre_comercial}.",
                            tipo="INFO"
                        )
                    
                    nombres_equipo = ", ".join([u.get_full_name() for u in [lider] + list(asistentes)])
                    messages.success(
                        request,
                        f"Se asignó el equipo ({nombres_equipo}) y jornada ({turno.get_bloque_display()}) al local {turno.establecimiento.nombre_comercial}."
                    )
                else:
                    # Limpiar asignaciones y restaurar estado
                    turno.inspector = None
                    if turno.estado == 'EJECUTADA':
                        turno.estado = 'CONFIRMADO'
                    
                    # Guardamos el turno.
                    turno.save()
                    
                    # Una vez guardado con éxito, limpiamos asistentes y eventos
                    turno.asistentes.clear()
                    turno.eventos.all().delete()
                    
                    messages.info(
                        request,
                        f"Se actualizó la jornada ({turno.get_bloque_display()}) y se eliminó el equipo asignado del local {turno.establecimiento.nombre_comercial}."
                    )
        except ValidationError as e:
            if hasattr(e, 'message_dict'):
                error_msg = "; ".join([f"{k}: {', '.join(v)}" for k, v in e.message_dict.items()])
            elif hasattr(e, 'messages'):
                error_msg = "; ".join(e.messages)
            else:
                error_msg = str(e)
            messages.error(request, f"No se pudo guardar la asignación: {error_msg}")
            
    return redirect(request.META.get('HTTP_REFERER', 'gestion_logistica'))


@login_required
@user_passes_test(lambda u: u.is_superuser) # Solo el Jefe Administrador (Superuser)
@transaction.atomic
def asignar_lote_inspectores(request):
    """
    Asignación masiva en lote para múltiples turnos a la vez.
    Soporta dos modos:
    1. Selección explícita mediante turno_ids (Checkboxes).
    2. Selección por filtros (fecha, bloque, zona) de todo un sector/jornada.
    """
    if request.method == 'POST':
        lider_id = request.POST.get('lider_id') # ID del Inspector Líder
        asistentes_ids = request.POST.getlist('asistentes_ids') # Lista de IDs de Asistentes
        
        if not lider_id:
            messages.error(request, "Debe seleccionar al menos un Inspector Líder.")
            return redirect(request.META.get('HTTP_REFERER', 'gestion_logistica'))
            
        lider = get_object_or_404(User, id=lider_id, is_staff=True)
        asistentes = User.objects.filter(id__in=asistentes_ids, is_staff=True)
        
        turno_ids = request.POST.getlist('turno_ids') # Lista de IDs de turnos seleccionados
        por_filtro = request.POST.get('asignacion_por_filtro') == '1'
        
        if por_filtro:
            from django.db.models import Subquery, OuterRef
            from datetime import date, datetime
            
            fecha_str = request.POST.get('filtro_fecha')
            try:
                fecha_filtro = datetime.strptime(fecha_str, '%Y-%m-%d').date()
            except (ValueError, TypeError):
                fecha_filtro = date.today()
                
            bloque = request.POST.get('filtro_bloque', '')
            zona = request.POST.get('filtro_zona', '')
            
            # Recreamos la consulta de turnos activos para el lote (excluyendo terminados/reprobados)
            latest_turno_id = Turno.objects.filter(
                establecimiento=OuterRef('establecimiento'),
                agenda__fecha=fecha_filtro
            ).order_by('-id').values('id')[:1]
            
            turnos_lote = Turno.objects.filter(
                id=Subquery(latest_turno_id)
            ).exclude(estado__in=['TERMINADO', 'REPROBADO'])
            
            if bloque:
                turnos_lote = turnos_lote.filter(bloque=bloque)
            if zona:
                filtro_zona = 'GONZALEZ_SUAREZ' if zona == 'NORTE' else 'TULCAN'
                turnos_lote = turnos_lote.filter(establecimiento__parroquia=filtro_zona)
                
            turno_ids = list(turnos_lote.values_list('id', flat=True))
            
        if not turno_ids:
            messages.error(request, "Debe seleccionar al menos una cita para asignar o filtrar un sector con citas pendientes.")
            return redirect(request.META.get('HTTP_REFERER', 'gestion_logistica'))
            
        count = 0
        for t_id in turno_ids:
            turno = get_object_or_404(Turno, id=t_id)
            
            # Si el turno cambia de inspector, y ya se había iniciado su recorrido o ejecución,
            # reiniciamos el estado a CONFIRMADO y eliminamos eventos previos de tracking para este turno.
            if turno.inspector != lider or turno.estado == 'EJECUTADA':
                turno.eventos.all().delete()
                turno.estado = 'CONFIRMADO'
                
            turno.inspector = lider
            if turno.estado == 'PENDIENTE':
                turno.estado = 'CONFIRMADO'
            turno.save()
            
            turno.asistentes.set(asistentes)
            
            # Notificaciones al propietario
            Notificacion.objects.create(
                usuario=turno.establecimiento.propietario,
                titulo="Inspectores Asignados 🚒",
                mensaje=f"Se ha asignado un equipo de prevención liderado por {lider.get_full_name()} para su inspección.",
                tipo="SUCCESS"
            )
            count += 1
            
        # Notificar a todo el equipo de inspectores
        for ins in [lider] + list(asistentes):
            Notificacion.objects.create(
                usuario=ins,
                titulo="Nuevas Inspecciones Asignadas en Lote 📋",
                mensaje=f"Se te han asignado {count} inspecciones en lote bajo el liderazgo de {lider.get_full_name()}.",
                tipo="INFO"
            )
            
        nombres_equipo = ", ".join([u.get_full_name() for u in [lider] + list(asistentes)])
        messages.success(request, f"¡Asignación en Lote Completada! Se asignó el equipo ({nombres_equipo}) a {count} citas.")
        
    return redirect(request.META.get('HTTP_REFERER', 'gestion_logistica'))


@login_required
@user_passes_test(lambda u: u.is_superuser) # Solo el Jefe Administrador (Superuser)
@transaction.atomic
def auto_asignar_inspectores(request):
    """
    Algoritmo Round-Robin balanceado para repartir automáticamente 
    las inspecciones del día entre todos los inspectores activos,
    con soporte para asignaciones individuales o en parejas (equipos de 2).
    """
    if request.method == 'POST':
        fecha_str = request.POST.get('fecha')
        modo = request.POST.get('modo_asignacion', 'individual') # 'individual' o 'parejas'
        
        try:
            fecha_filtro = datetime.strptime(fecha_str, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            fecha_filtro = date.today()
            
        bloque = request.POST.get('bloque', '')
        zona = request.POST.get('zona', '')
            
        # 1. Obtener turnos sin asignar del día que cumplan con los filtros activos
        turnos_sin_asignar = Turno.objects.filter(
            agenda__fecha=fecha_filtro,
            inspector__isnull=True,
            estado__in=['PENDIENTE', 'CONFIRMADO']
        ).order_by('hora_estimada')
        
        if bloque:
            turnos_sin_asignar = turnos_sin_asignar.filter(bloque=bloque)
        if zona:
            filtro_zona = 'GONZALEZ_SUAREZ' if zona == 'NORTE' else 'TULCAN'
            turnos_sin_asignar = turnos_sin_asignar.filter(establecimiento__parroquia=filtro_zona)
        
        if not turnos_sin_asignar.exists():
            messages.info(request, "No hay turnos pendientes de asignación que coincidan con la fecha y filtros seleccionados.")
            return redirect(request.META.get('HTTP_REFERER', 'gestion_logistica'))
            
        # 2. Obtener inspectores activos
        inspectores = list(User.objects.filter(is_staff=True, is_active=True).order_by('id'))
        
        if not inspectores:
            messages.error(request, "No hay inspectores activos registrados en el sistema.")
            return redirect(request.META.get('HTTP_REFERER', 'gestion_logistica'))
            
        total_asignados = 0
        
        if modo == 'parejas' and len(inspectores) >= 2:
            # Formar parejas consecutivas de inspectores
            parejas = []
            for i in range(0, len(inspectores), 2):
                if i + 1 < len(inspectores):
                    parejas.append((inspectores[i], inspectores[i+1]))
                else:
                    # Si queda uno impar, hace pareja con el primero
                    parejas.append((inspectores[i], inspectores[0]))
            
            idx = 0
            for turno in turnos_sin_asignar:
                lider, asistente = parejas[idx]
                turno.inspector = lider
                if turno.estado == 'PENDIENTE':
                    turno.estado = 'CONFIRMADO'
                turno.save()
                
                # Asistente
                turno.asistentes.set([asistente])
                
                # Notificación
                Notificacion.objects.create(
                    usuario=turno.establecimiento.propietario,
                    titulo="Equipo Asignado 🚒",
                    mensaje=f"Pareja asignada para inspección: {lider.get_full_name()} y {asistente.get_full_name()}.",
                    tipo="SUCCESS"
                )
                
                idx = (idx + 1) % len(parejas)
                total_asignados += 1
                
            messages.success(request, f"¡Distribución en parejas completada! Se asignaron {total_asignados} turnos de forma automática a parejas de inspectores.")
            
        else:
            # Asignación individual estándar
            idx = 0
            for turno in turnos_sin_asignar:
                inspector = inspectores[idx]
                turno.inspector = inspector
                turno.asistentes.clear() # Limpia asistentes en modo individual
                if turno.estado == 'PENDIENTE':
                    turno.estado = 'CONFIRMADO'
                turno.save()
                
                # Notificación
                Notificacion.objects.create(
                    usuario=turno.establecimiento.propietario,
                    titulo="Inspector Asignado 🚒",
                    mensaje=f"Inspector asignado: {inspector.get_full_name()}.",
                    tipo="SUCCESS"
                )
                
                idx = (idx + 1) % len(inspectores)
                total_asignados += 1
                
            messages.success(request, f"¡Distribución individual completada! Se asignaron {total_asignados} turnos de forma automática.")
            
    return redirect(request.META.get('HTTP_REFERER', 'gestion_logistica'))


@login_required
@user_passes_test(es_staff)
def inspeccionar_movil(request, turno_id):
    """
    Formulario móvil ultra-simplificado para registrar el resultado e informe físico de la inspección.
    """
    turno = get_object_or_404(Turno, id=turno_id)
    
    # Buscar el número de formulario de la inspección fallida previa (si existe) para el mismo local
    ultimo_reprobado = Turno.objects.filter(
        establecimiento=turno.establecimiento,
        estado='REPROBADO',
        numero_formulario__isnull=False
    ).exclude(numero_formulario='').order_by('-agenda__fecha', '-id').first()
    
    formulario_previo = ultimo_reprobado.numero_formulario if ultimo_reprobado else ''
    
    return render(request, 'staff/inspeccionar_movil.html', {
        'turno': turno,
        'formulario_previo': formulario_previo
    })


@login_required
@user_passes_test(lambda u: u.is_superuser)
def consola_gps(request):
    inspector_id = request.GET.get('inspector', '')
    tipo_evento = request.GET.get('tipo', '')
    fecha_desde = request.GET.get('desde', '')
    fecha_hasta = request.GET.get('hasta', '')
    query = request.GET.get('q', '')

    eventos = EventoInspeccion.objects.all().select_related('turno__establecimiento', 'inspector').order_by('-fecha_evento')

    if inspector_id:
        eventos = eventos.filter(inspector_id=inspector_id)
    if tipo_evento:
        eventos = eventos.filter(tipo_evento=tipo_evento)
    if fecha_desde:
        eventos = eventos.filter(fecha_evento__date__gte=fecha_desde)
    if fecha_hasta:
        eventos = eventos.filter(fecha_evento__date__lte=fecha_hasta)
    if query:
        eventos = eventos.filter(
            Q(inspector__first_name__icontains=query) |
            Q(inspector__last_name__icontains=query) |
            Q(turno__establecimiento__nombre_comercial__icontains=query) |
            Q(turno__establecimiento__propietario__first_name__icontains=query)
        )

    from django.core.paginator import Paginator
    paginator = Paginator(eventos, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # ==========================================================================
    #             MÉTRICAS DE NEGOCIO (CONTROL DE UNIDAD DE PREVENCIÓN)
    # ==========================================================================
    from django.db.models import Avg, F, ExpressionWrapper, fields
    from ..models import OPCIONES_PARROQUIA

    # 1. Duración promedio global (INICIO -> FINALIZACION)
    avg_seconds = Turno.objects.filter(
        estado__in=['TERMINADO', 'REPROBADO'],
        fecha_inicio_inspeccion__isnull=False,
        fecha_finalizacion__isnull=False
    ).annotate(
        duration=ExpressionWrapper(
            F('fecha_finalizacion') - F('fecha_inicio_inspeccion'),
            output_field=fields.DurationField()
        )
    ).aggregate(avg=Avg('duration'))['avg']
    
    avg_minutes = int(avg_seconds.total_seconds() / 60) if avg_seconds else 35

    # 2. Desglose de resultados globales
    stats_outcomes = Turno.objects.filter(
        estado__in=['TERMINADO', 'REPROBADO', 'NO_REALIZADA', 'CANCELADO']
    ).aggregate(
        terminados=Count('id', filter=Q(estado='TERMINADO')),
        reprobados=Count('id', filter=Q(estado='REPROBADO')),
        ausentes=Count('id', filter=Q(estado='NO_REALIZADA')),
        cancelados=Count('id', filter=Q(estado='CANCELADO'))
    )

    # 3. Zonas/Parroquias con Mayor Riesgo (Locales Reprobados)
    risk_parroquias = Establecimiento.objects.filter(
        turno__estado='REPROBADO'
    ).values('parroquia').annotate(
        reprobados=Count('turno', filter=Q(turno__estado='REPROBADO'))
    ).order_by('-reprobados')[:5]

    parroquias_nombres = dict(OPCIONES_PARROQUIA)
    for rp in risk_parroquias:
        rp['nombre'] = parroquias_nombres.get(rp['parroquia'], rp['parroquia'])

    # 4. Métricas por Inspector (Productividad, Efectividad y PWA Sync Status)
    inspectores_raw = User.objects.filter(is_staff=True, is_active=True).annotate(
        total_completados=Count('inspecciones_lideradas', filter=Q(inspecciones_lideradas__estado__in=['TERMINADO', 'REPROBADO'])),
        aprobadas=Count('inspecciones_lideradas', filter=Q(inspecciones_lideradas__estado='TERMINADO')),
        reprobadas=Count('inspecciones_lideradas', filter=Q(inspecciones_lideradas__estado='REPROBADO')),
        ausentes=Count('inspecciones_lideradas', filter=Q(inspecciones_lideradas__estado='NO_REALIZADA')),
    ).order_by('-total_completados')

    inspectores_stats = []
    for insp in inspectores_raw:
        last_event = EventoInspeccion.objects.filter(inspector=insp).order_by('-fecha_evento').first()
        
        # Calcular tasa de aprobación
        tasa_aprobacion = 0
        if insp.total_completados > 0:
            tasa_aprobacion = int((insp.aprobadas / insp.total_completados) * 100)
            
        inspectores_stats.append({
            'user': insp,
            'total_completados': insp.total_completados,
            'aprobadas': insp.aprobadas,
            'reprobadas': insp.reprobadas,
            'ausentes': insp.ausentes,
            'tasa_aprobacion': tasa_aprobacion,
            'ultimo_evento': last_event
        })

    # Catálogos para filtros
    inspectores_lista = User.objects.filter(is_staff=True, is_active=True).order_by('first_name')
    tipos_eventos = ['DESPACHO', 'ARRIBO', 'INICIO', 'FINALIZACION']

    return render(request, 'staff/consola_gps.html', {
        'eventos': page_obj,
        'inspectores': inspectores_lista,
        'tipos_eventos': tipos_eventos,
        'inspector_sel': int(inspector_id) if inspector_id else '',
        'tipo_sel': tipo_evento,
        'desde_sel': fecha_desde,
        'hasta_sel': fecha_hasta,
        'query': query,
        # Nuevas variables de métricas
        'avg_minutes': avg_minutes,
        'stats_outcomes': stats_outcomes,
        'risk_parroquias': risk_parroquias,
        'inspectores_stats': inspectores_stats,
    })

@login_required
@user_passes_test(es_staff)
def estadisticas_globales(request):
    # 1. Calcular datos inmediatamente 
    stats = Turno.objects.aggregate(
        pendientes=Count('id', filter=Q(estado='PENDIENTE')),
        confirmados=Count('id', filter=Q(estado='CONFIRMADO')),
        rechazados=Count('id', filter=Q(estado='RECHAZADO')),
        terminados=Count('id', filter=Q(estado='TERMINADO')),
        cancelados=Count('id', filter=Q(estado='CANCELADO')),
        no_realizadas=Count('id', filter=Q(estado='NO_REALIZADA')),
    )
    
    # 2. Preparar datos para Chart.js
    chart_data = {
        'pie': [
            stats['terminados'], 
            stats['pendientes'], 
            stats['confirmados'], 
            stats['rechazados']
        ],
        'bar': [
            stats['terminados'], 
            stats['rechazados'], 
            stats['cancelados'], 
            stats['no_realizadas']
        ]
    }
    
    return render(request, 'staff/estadisticas.html', {
        'stats': stats,
        'chart_data_json': json.dumps(chart_data)
    })


from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib.auth.models import User
from django.http import JsonResponse
from django.db import transaction
from django.db.models import Count, Q
from ..models import Notificacion, PerfilUsuario, Turno

@login_required
def api_buscar_propietario(request):
    cedula = request.GET.get('cedula')
    response = {
        'existe': False, 
        'nombres': '', 
        'first_name': '',
        'last_name': '',
        'ruc': '',
        'locales': [] # Nueva lista vacía por defecto
    }
    
    if cedula and len(cedula) >= 10:
        try:
            user = User.objects.get(username=cedula)
            response['existe'] = True
            response['nombres'] = user.first_name
            response['first_name'] = user.first_name
            response['last_name'] = user.last_name
            
            # RUC
            if hasattr(user, 'perfil'):
                response['ruc'] = user.perfil.ruc
            
            # BUSCAR LOCALES EXISTENTES
            # Usamos .values() para obtener solo los datos necesarios y enviarlos como JSON
            locales = user.establecimientos.all().values(
                'nombre_comercial', 
                'direccion', 
                'parroquia' # Esto devuelve el código (ej: TULCAN_CENTRO)
            )
            
            # Convertimos el QuerySet a una lista para que sea serializable
            response['locales'] = list(locales)

        except User.DoesNotExist:
            pass
            
    return JsonResponse(response)

@login_required
def api_mis_notificaciones(request):
    from django.utils import timezone
    notificaciones = Notificacion.objects.filter(usuario=request.user, leido=False)[:5]
    data = []
    for n in notificaciones:
        data.append({
            'id': n.id,
            'titulo': n.titulo,
            'mensaje': n.mensaje,
            'tipo': n.tipo,
            'fecha': timezone.localtime(n.fecha_creacion).strftime("%H:%M"),
            'link': n.link
        })
    return JsonResponse({'count': len(data), 'notificaciones': data})

@login_required
@require_POST
@transaction.atomic
def api_marcar_leida(request, notificacion_id):
    try:
        if notificacion_id == 0:
            Notificacion.objects.filter(usuario=request.user, leido=False).update(leido=True)
        else:
            n = Notificacion.objects.get(id=notificacion_id, usuario=request.user)
            n.leido = True
            n.save()
        return JsonResponse({'status': 'ok'})
    except Notificacion.DoesNotExist:
        return JsonResponse({'status': 'error'}, status=404)

@login_required
def api_estadisticas(request):
    """
    Devuelve estadísticas con caché de 30 segundos para evitar saturación.
    """
    from django.core.cache import cache
    # Intentar obtener de caché
    cache_key = 'dashboard_stats_global'
    stats = cache.get(cache_key)

    if not stats:
        # Si no existe, calcular
        stats = Turno.objects.aggregate(
            pendientes=Count('id', filter=Q(estado='PENDIENTE')),
            confirmados=Count('id', filter=Q(estado='CONFIRMADO')),
            rechazados=Count('id', filter=Q(estado='RECHAZADO')),
            terminados=Count('id', filter=Q(estado='TERMINADO')),
            cancelados=Count('id', filter=Q(estado='CANCELADO')),
            no_realizadas=Count('id', filter=Q(estado='NO_REALIZADA')),
        )
        # Guardar en caché por 30 segundos
        cache.set(cache_key, stats, 30)
    
    return JsonResponse(stats)
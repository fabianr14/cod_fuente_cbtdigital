from django.shortcuts import render
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.gis.geos import Point
from datetime import date, datetime

from django.db import models
from ..models import Turno

def es_staff(user): 
    return user.is_staff

@login_required
@user_passes_test(es_staff)
def hoja_ruta(request):
    # Coordenadas de la estación origen (Estación CBT)
    from ..models import ConfiguracionSistema
    config = ConfiguracionSistema.objects.first()
    if config:
        origen = Point(float(config.longitud_origen), float(config.latitud_origen), srid=4326)
    else:
        origen = Point(-77.7071697, 0.8234943, srid=4326)
 
    
    bloque = request.GET.get('bloque', 'MANANA')
    zona = request.GET.get('zona', 'SUR')
    
    try:
        fecha_obj = datetime.strptime(request.GET.get('fecha', ''), '%Y-%m-%d').date()
    except ValueError:
        fecha_obj = date.today()

    from django.db.models import Subquery, OuterRef
    
    latest_turno_id = Turno.objects.filter(
        establecimiento=OuterRef('establecimiento'),
        agenda__fecha=fecha_obj
    ).order_by('-id').values('id')[:1]

    if request.user.is_superuser:
        # El Administrador planifica y visualiza por subgrupos y jornadas estrictas
        filtro_zona = 'GONZALEZ_SUAREZ' if zona == 'NORTE' else 'TULCAN_CENTRO'
        pendientes_qs = Turno.objects.filter(
            id=Subquery(latest_turno_id),
            estado__in=['CONFIRMADO', 'EJECUTADA'],
            bloque=bloque,
            establecimiento__parroquia=filtro_zona
        ).select_related('establecimiento', 'agenda')
    else:
        # El Inspector en su perfil ve TODA su ruta asignada de la fecha (líder o asistente)
        # de forma unificada sin importar la zona administrativa o jornada, previniendo mapas vacíos.
        pendientes_qs = Turno.objects.filter(
            id=Subquery(latest_turno_id),
            estado__in=['CONFIRMADO', 'EJECUTADA']
        ).filter(
            models.Q(inspector=request.user) | models.Q(asistentes=request.user)
        ).select_related('establecimiento', 'agenda').distinct()
        
    pendientes = list(pendientes_qs)

    ruta_optimizada = []
    punto_actual = origen
    
    # Algoritmo de Vecino Más Cercano (Nearest Neighbor)
    while pendientes:
        pendientes_con_ubicacion = [p for p in pendientes if p.establecimiento.ubicacion]
        
        # Si quedan pendientes pero no tienen ubicación en el mapa, los mandamos al final
        if not pendientes_con_ubicacion:
            ruta_optimizada.extend(pendientes)
            break 
 
        siguiente = min(
            pendientes_con_ubicacion, 
            key=lambda t: t.establecimiento.ubicacion.distance(punto_actual)
        )
        ruta_optimizada.append(siguiente)
        pendientes.remove(siguiente)
        
        # Ocasionalmente el mismo objeto puede estar duplicado en listas en memoria
        if siguiente in pendientes: 
            pendientes.remove(siguiente) 
            
        punto_actual = siguiente.establecimiento.ubicacion

    return render(request, 'staff/hoja_ruta.html', {
        'ruta': ruta_optimizada,
        'hoy': fecha_obj,
        'bloque_actual': bloque,
        'zona_actual': zona
    })
@login_required
@user_passes_test(es_staff)
def mi_ruta_dia(request):
    """
    Vista móvil para que el inspector vea su ruta y controle los eventos de tracking.
    """
    hoy = date.today()
    # Origen: Estación de Bomberos
    from ..models import ConfiguracionSistema
    config = ConfiguracionSistema.objects.first()
    if config:
        punto_actual = Point(float(config.longitud_origen), float(config.latitud_origen), srid=4326)
    else:
        punto_actual = Point(-77.7071697, 0.8234943, srid=4326)
 

    from django.db.models import Subquery, OuterRef
    
    latest_turno_id = Turno.objects.filter(
        establecimiento=OuterRef('establecimiento'),
        agenda__fecha=hoy
    ).order_by('-id').values('id')[:1]

    # Buscamos turnos donde el usuario sea líder o asistente
    pendientes_qs = Turno.objects.filter(
        id=Subquery(latest_turno_id),
        estado__in=['CONFIRMADO', 'EJECUTADA']
    ).filter(
        models.Q(inspector=request.user) | models.Q(asistentes=request.user)
    ).select_related('establecimiento', 'agenda').prefetch_related('eventos').distinct()

    pendientes = list(pendientes_qs)
    ruta_optimizada = []

    # Ordenar por cercanía (Nearest Neighbor)
    while pendientes:
        con_gps = [p for p in pendientes if p.establecimiento.ubicacion]
        if not con_gps:
            ruta_optimizada.extend(pendientes)
            break
        
        siguiente = min(con_gps, key=lambda t: t.establecimiento.ubicacion.distance(punto_actual))
        # Añadimos datos de tracking al objeto en memoria
        siguiente.ultimo_evento = siguiente.get_evento_actual()
        siguiente.posicion = len(ruta_optimizada) + 1
        
        ruta_optimizada.append(siguiente)
        pendientes.remove(siguiente)
        punto_actual = siguiente.establecimiento.ubicacion

    # Consultar el último número de formulario de inspección fallida previa para cada establecimiento
    establecimientos_ids = [t.establecimiento_id for t in ruta_optimizada]
    form_previo_map = {}
    if establecimientos_ids:
        ultimos_reprobados = Turno.objects.filter(
            establecimiento_id__in=establecimientos_ids,
            estado='REPROBADO',
            numero_formulario__isnull=False
        ).exclude(numero_formulario='').order_by('establecimiento_id', '-agenda__fecha', '-id')
        
        for r in ultimos_reprobados:
            if r.establecimiento_id not in form_previo_map:
                form_previo_map[r.establecimiento_id] = r.numero_formulario

    for t in ruta_optimizada:
        t.formulario_previo = form_previo_map.get(t.establecimiento_id, '')

    return render(request, 'staff/mi_ruta_movil.html', {
        'ruta': ruta_optimizada,
        'hoy': hoy
    })

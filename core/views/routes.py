from django.shortcuts import render
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.gis.geos import Point
from datetime import date, datetime

from ..models import Turno

def es_staff(user): 
    return user.is_staff

@login_required
@user_passes_test(es_staff)
def hoja_ruta(request):
    # Coordenadas de la estación origen (Estación CBT)
    origen = Point(-77.7071697, 0.8234943, srid=4326) 
    
    bloque = request.GET.get('bloque', 'MANANA')
    zona = request.GET.get('zona', 'SUR')
    
    try:
        fecha_obj = datetime.strptime(request.GET.get('fecha', ''), '%Y-%m-%d').date()
    except ValueError:
        fecha_obj = date.today()

    filtro_zona = 'GONZALEZ_SUAREZ' if zona == 'NORTE' else 'TULCAN_CENTRO'

    pendientes_qs = Turno.objects.filter(
        estado='CONFIRMADO',
        agenda__fecha=fecha_obj,
        bloque=bloque,
        establecimiento__parroquia=filtro_zona
    ).select_related('establecimiento', 'agenda')

    if not request.user.is_superuser:
        pendientes_qs = pendientes_qs.filter(inspector=request.user)
        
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

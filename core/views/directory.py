from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from django.db import transaction
from django.db.models import Q, ProtectedError
from django.http import JsonResponse
from datetime import date
from django.core.paginator import Paginator

from ..models import Establecimiento, Turno, AgendaDiaria, TipoEstablecimiento, OPCIONES_PARROQUIA, Notificacion, PerfilUsuario
from ..forms import TipoEstablecimientoForm

def es_staff(user): return user.is_staff

@login_required
@user_passes_test(es_staff)
def directorio_establecimientos(request):
    query = request.GET.get('q', '')
    filtro_tipo = request.GET.get('tipo', '')
    
    locales_list = Establecimiento.objects.all().select_related('propietario__perfil', 'tipo').order_by('nombre_comercial')
    
    if query:
        locales_list = locales_list.filter(
            Q(nombre_comercial__icontains=query) | 
            Q(propietario__perfil__ruc__icontains=query) | 
            Q(propietario__first_name__icontains=query)
        )
    
    if filtro_tipo:
        locales_list = locales_list.filter(tipo_id=filtro_tipo)

    paginator = Paginator(locales_list, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    tipos = TipoEstablecimiento.objects.all()
    
    return render(request, 'staff/directorio.html', {
        'locales': page_obj,
        'tipos': tipos,
        'query': query,
        'filtro_tipo': int(filtro_tipo) if filtro_tipo else ''
    })

@login_required
@user_passes_test(es_staff)
def detalle_establecimiento(request, local_id):
    local = get_object_or_404(Establecimiento, id=local_id)
    historial = Turno.objects.filter(establecimiento=local).order_by('-agenda__fecha')
    
    if request.method == 'POST':
        local.nombre_comercial = request.POST.get('nombre_comercial').upper()
        local.razon_social = request.POST.get('razon_social').upper()
        local.direccion = request.POST.get('direccion').upper()
        local.parroquia = request.POST.get('parroquia')
        
        tipo_id = request.POST.get('tipo')
        if tipo_id:
            local.tipo_id = tipo_id

        lat = request.POST.get('latitud')
        lon = request.POST.get('longitud')
        if lat and lon:
            from ..utils import validar_coordenadas_canton_tulcan
            if not validar_coordenadas_canton_tulcan(lat, lon):
                messages.error(request, "❌ Ubicación Inválida: Las coordenadas seleccionadas se encuentran fuera de la jurisdicción del Cantón Tulcán.")
                return redirect('detalle_establecimiento', local_id=local.id)
            try:
                local.ubicacion = Point(float(lon), float(lat), srid=4326)
                local.ubicacion_verificada = True 
            except ValueError:
                pass

        local.save()
        messages.success(request, "Ficha del establecimiento actualizada correctamente.")
        return redirect('detalle_establecimiento', local_id=local.id)

    tipos = TipoEstablecimiento.objects.all().order_by('nombre')
    return render(request, 'staff/detalle_local.html', {
        'local': local, 
        'historial': historial,
        'tipos': tipos,
        'parroquias': OPCIONES_PARROQUIA
    })

@login_required
@user_passes_test(es_staff)
def eliminar_establecimiento(request, local_id):
    local = get_object_or_404(Establecimiento, pk=local_id)
    nombre = local.nombre_comercial
    
    if request.method == 'POST':
        try:
            local.delete()
            messages.success(request, f"El establecimiento '{nombre}' ha sido eliminado correctamente.")
        except ProtectedError:
            messages.error(request, f"⚠️ No se puede eliminar: El establecimiento '{nombre}' tiene un historial de inspecciones registrado que debe conservarse por motivos de auditoría.")
        except Exception as e:
            messages.error(request, f"Error al eliminar: {str(e)}")
            
    return redirect('directorio_establecimientos')

@login_required
@user_passes_test(es_staff)
@transaction.atomic
def traspasar_establecimiento(request, local_id):
    local = get_object_or_404(Establecimiento, pk=local_id)
    
    if request.method == 'POST':
        cedula = request.POST.get('cedula')
        accion = request.POST.get('accion')
        
        if accion == 'asignar':
            usuario_nuevo = User.objects.filter(username=cedula).first()
            if usuario_nuevo:
                local.propietario = usuario_nuevo
                local.save()
                messages.success(request, f"Traspaso exitoso a {usuario_nuevo.first_name} {usuario_nuevo.last_name}.")
            else:
                messages.error(request, "El usuario no existe.")

        elif accion == 'crear_asignar':
            nombres = request.POST.get('nombres')
            apellidos = request.POST.get('apellidos')
            email = request.POST.get('email')
            telefono = request.POST.get('telefono')
            
            if User.objects.filter(username=cedula).exists():
                messages.warning(request, "Esa cédula ya estaba registrada.")
                return redirect('directorio_establecimientos')

            try:
                nuevo_user = User.objects.create_user(
                    username=cedula, email=email, password=cedula,
                    first_name=nombres, last_name=apellidos
                )
                PerfilUsuario.objects.create(user=nuevo_user, ruc=cedula, telefono=telefono, requiere_cambio_password=True)
                local.propietario = nuevo_user
                local.save()
                messages.success(request, f"Usuario creado y traspaso realizado. Bienvenido {nombres}.")
            except Exception as e:
                messages.error(request, f"Error en el proceso: {str(e)}")
                
    return redirect('detalle_establecimiento', local_id=local.id)

@login_required
@user_passes_test(es_staff)
def api_buscar_persona_staff(request):
    cedula = request.GET.get('cedula')
    if cedula and len(cedula) >= 10:
        try:
            user = User.objects.get(username=cedula)
            return JsonResponse({
                'existe': True, 'first_name': user.first_name, 'last_name': user.last_name,
                'email': user.email, 'telefono': user.perfil.telefono if hasattr(user, 'perfil') else ''
            })
        except User.DoesNotExist:
            pass
    return JsonResponse({'existe': False})

@login_required
@user_passes_test(es_staff)
def buscar_local_presencial(request):
    query = request.GET.get('q')
    locales = []
    if query:
        locales = Establecimiento.objects.filter(
            Q(propietario__perfil__ruc__icontains=query) |
            Q(nombre_comercial__icontains=query) |
            Q(razon_social__icontains=query)
        )[:10]
    return render(request, 'staff/buscar_local.html', {'locales': locales, 'query': query})

@login_required
@user_passes_test(es_staff)
def agendar_presencial_detalle(request, local_id):
    local = get_object_or_404(Establecimiento, id=local_id)
    
    # Validar si el establecimiento ya tiene una inspección aprobada este año natural
    current_year = date.today().year
    aprobado_este_año = Turno.objects.filter(
        establecimiento=local,
        estado='TERMINADO',
        agenda__fecha__year=current_year
    ).exists()
    
    if aprobado_este_año:
        messages.warning(request, f"El establecimiento '{local.nombre_comercial}' ya tiene una inspección APROBADA (TERMINADA) para el año natural en curso ({current_year}). No se permite agendar nuevos turnos.")
        return redirect('detalle_establecimiento', local_id=local.id)

    turno_activo = Turno.objects.filter(establecimiento=local, estado__in=['PENDIENTE', 'CONFIRMADO'], agenda__fecha__gte=date.today()).first()
    
    if turno_activo:
        return render(request, 'staff/agendar_presencial.html', {'local': local, 'turno_activo': turno_activo, 'opciones': None})

    agendas = AgendaDiaria.objects.filter(parroquia_destino=local.parroquia, fecha__gte=date.today(), cupos_habilitados=True).order_by('fecha')

    if request.method == 'POST':
        with transaction.atomic():
            agenda = AgendaDiaria.objects.select_for_update().get(id=request.POST.get('agenda_id'))
            bloque = request.POST.get('bloque')
            
            ocupados = Turno.objects.filter(agenda=agenda, bloque=bloque).exclude(estado='CANCELADO').count()
            capacidad = agenda.capacidad_manana if bloque == 'MANANA' else agenda.capacidad_tarde
            
            if ocupados >= capacidad:
                messages.error(request, "❌ Error: El cupo seleccionado acaba de llenarse.")
                return redirect('agendar_presencial_detalle', local_id=local.id)

            Turno.objects.create(
                agenda=agenda, establecimiento=local, bloque=bloque, estado='CONFIRMADO',
                inspector=request.user, observaciones="VENTANILLA",
                telefono_contacto=request.POST.get('telefono'), referencia_ubicacion=request.POST.get('referencia')
            )
            
            Notificacion.objects.create(usuario=local.propietario, titulo="Turno Asignado ✅", mensaje=f"Confirmado turno presencial para {local.nombre_comercial}.", tipo="SUCCESS", link="/portal/")
            messages.success(request, "Turno confirmado exitosamente.")
            return redirect('dashboard_staff')

    opciones = []
    for ag in agendas:
        ocup_man = Turno.objects.filter(agenda=ag, bloque='MANANA').exclude(estado='CANCELADO').count()
        ocup_tar = Turno.objects.filter(agenda=ag, bloque='TARDE').exclude(estado='CANCELADO').count()
        bloques = []
        if ag.capacidad_manana > 0: bloques.append({'codigo': 'MANANA', 'label': 'MAÑANA', 'hora': '09:00 - 12:30', 'ocupados': ocup_man, 'total': ag.capacidad_manana, 'pct': int((ocup_man / ag.capacidad_manana) * 100), 'disponible': ocup_man < ag.capacidad_manana})
        if ag.capacidad_tarde > 0: bloques.append({'codigo': 'TARDE', 'label': 'TARDE', 'hora': '14:45 - 16:30', 'ocupados': ocup_tar, 'total': ag.capacidad_tarde, 'pct': int((ocup_tar / ag.capacidad_tarde) * 100), 'disponible': ocup_tar < ag.capacidad_tarde})
        if bloques: opciones.append({'info': ag, 'bloques': bloques})

    return render(request, 'staff/agendar_presencial.html', {'local': local, 'opciones': opciones})

@login_required
@user_passes_test(es_staff)
def gestion_tipos(request):
    if request.method == 'POST':
        form = TipoEstablecimientoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Tipo agregado correctamente.")
            return redirect('gestion_tipos')
    else:
        form = TipoEstablecimientoForm()
    tipos = TipoEstablecimiento.objects.all().order_by('nombre')
    return render(request, 'staff/gestion_tipos.html', {'form': form, 'tipos': tipos})

@login_required
@user_passes_test(es_staff)
def editar_tipo(request, tipo_id):
    tipo = get_object_or_404(TipoEstablecimiento, id=tipo_id)
    if request.method == 'POST':
        form = TipoEstablecimientoForm(request.POST, instance=tipo)
        if form.is_valid():
            form.save()
            messages.success(request, "Tipo actualizado correctamente.")
            return redirect('gestion_tipos')
    else:
        form = TipoEstablecimientoForm(instance=tipo)
    return render(request, 'staff/editar_tipo.html', {'form': form, 'tipo': tipo})

@login_required
@user_passes_test(es_staff)
def eliminar_tipo(request, tipo_id):
    tipo = get_object_or_404(TipoEstablecimiento, id=tipo_id)
    try:
        tipo.delete()
        messages.success(request, "Tipo eliminado correctamente.")
    except ProtectedError:
        messages.error(request, "⚠️ No se puede eliminar: Existen locales registrados con este tipo.")
    except Exception as e:
        messages.error(request, f"Error al eliminar: {e}")
        
    return redirect('gestion_tipos')

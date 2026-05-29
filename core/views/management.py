from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Q, ProtectedError, Count
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from datetime import date
from django.db import transaction
from django.core.paginator import Paginator

from ..forms import (
    AltaContribuyenteForm, TipoEstablecimientoForm, EditarUsuarioForm, NuevoInspectorForm, CargaMasivaForm
)
from ..models import (
    Establecimiento, TipoEstablecimiento, AgendaDiaria, Turno, OPCIONES_PARROQUIA, Notificacion, PerfilUsuario, EventoInspeccion
)
from ..utils import enviar_correo_html
import openpyxl

def es_staff(user): return user.is_staff
def es_superuser(user): return user.is_superuser

# --- VENTANILLA ---
# (Las funciones buscar_local_presencial y agendar_presencial_detalle fueron migradas y optimizadas en core/views/directory.py)

# --- ALTA Y DIRECTORIO ---
@login_required
@user_passes_test(es_staff)
@transaction.atomic
def alta_contribuyente(request):
    if request.method == 'POST':
        form = AltaContribuyenteForm(request.POST)
        if form.is_valid():
            form.save(); messages.success(request, "Registrado."); return redirect('dashboard_staff')
    else: form = AltaContribuyenteForm()
    return render(request, 'staff/alta_contribuyente.html', {'form': form})

# (La función directorio_establecimientos fue migrada y optimizada en core/views/directory.py)

# (La función detalle_establecimiento fue migrada y optimizada en core/views/directory.py)

# --- USUARIOS Y TIPOS ---
@login_required
@user_passes_test(es_staff)
def gestion_usuarios(request):
    query = request.GET.get('q', '')
    
    if request.user.is_superuser:
        usuarios_list = User.objects.exclude(pk=request.user.pk)
    else:
        usuarios_list = User.objects.filter(is_staff=False, is_superuser=False)
    
    if query:
        usuarios_list = usuarios_list.filter(
            Q(username__icontains=query) |
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query) |
            Q(email__icontains=query) |
            Q(perfil__ruc__icontains=query) |
            Q(perfil__telefono__icontains=query)
        ).distinct()

    usuarios_list = usuarios_list.order_by('-date_joined')
    
    from django.core.paginator import Paginator
    paginator = Paginator(usuarios_list, 10)
    page_number = request.GET.get('page')
    usuarios_paginados = paginator.get_page(page_number)
    
    return render(request, 'staff/gestion_usuarios.html', {'usuarios': usuarios_paginados, 'query': query})

@login_required
@user_passes_test(es_staff)
def detalle_usuario(request, user_id):
    usuario = get_object_or_404(User, pk=user_id)
    locales = usuario.establecimientos.all()
    return render(request, 'staff/detalle_usuario.html', {'usuario': usuario, 'locales': locales})

@login_required
@user_passes_test(es_staff)
@transaction.atomic
def editar_usuario(request, user_id):
    usuario = get_object_or_404(User, pk=user_id)
    
    if not request.user.is_superuser and (usuario.is_staff or usuario.is_superuser):
         messages.error(request, "No tiene permisos para editar a este usuario.")
         return redirect('gestion_usuarios')

    if request.method == 'POST':
        form = EditarUsuarioForm(request.POST, instance=usuario)
        if form.is_valid():
            form.save()
            messages.success(request, "Usuario actualizado.")
            return redirect('detalle_usuario', user_id=usuario.id)
    else:
        form = EditarUsuarioForm(instance=usuario)
    return render(request, 'staff/editar_usuario.html', {'form': form, 'usuario': usuario})

@login_required
@user_passes_test(es_staff)
def eliminar_usuario(request, user_id):
    usuario = get_object_or_404(User, pk=user_id)
    if not request.user.is_superuser and usuario.is_staff:
        messages.error(request, "Acción denegada.")
        return redirect('gestion_usuarios')
    try:
        usuario.delete()
        messages.success(request, "Usuario eliminado.")
    except ProtectedError:
        messages.error(request, "No se puede eliminar: Tiene registros vinculados.")
    return redirect('gestion_usuarios')

@login_required
@user_passes_test(es_superuser)
def cambiar_rol(request, user_id):
    usuario = get_object_or_404(User, pk=user_id)
    if usuario.pk == request.user.pk:
        messages.error(request, "No puedes cambiar tu propio rol.")
        return redirect('gestion_usuarios')
    if usuario.is_staff:
        usuario.is_staff = False
        msg = f"Rol de {usuario.username} cambiado a: CIUDADANO"
    else:
        usuario.is_staff = True
        msg = f"Rol de {usuario.username} cambiado a: INSPECTOR"
    usuario.save()
    messages.success(request, msg)
    return redirect('gestion_usuarios')

@login_required
@user_passes_test(es_superuser)
@transaction.atomic
def restablecer_password(request, user_id):
    usuario = get_object_or_404(User, pk=user_id)
    
    # La nueva clave es EXACTAMENTE el username con el que el usuario hace login
    # Forzamos conversión a string y limpieza de cualquier espacio invisible
    nueva_clave = str(usuario.username).strip()
    
    usuario.set_password(nueva_clave)
    usuario.save()
    
    # Asegurar que el perfil existe y marcar cambio obligatorio
    # Si se crea uno nuevo, usamos el username como RUC por defecto
    perfil, created = PerfilUsuario.objects.get_or_create(
        user=usuario,
        defaults={'ruc': nueva_clave}
    )
    perfil.requiere_cambio_password = True
    perfil.save()
    
    messages.success(request, f"ÉXITO: La contraseña de {usuario.first_name} ha sido restablecida.")
    messages.info(request, f"La clave actual es ahora su número de usuario: {nueva_clave}")
    
    return redirect('detalle_usuario', user_id=usuario.id)

@login_required
@user_passes_test(es_superuser)
def crear_inspector(request):
    if request.method == 'POST':
        form = NuevoInspectorForm(request.POST)
        if form.is_valid():
            try:
                form.save()
                messages.success(request, "Inspector registrado.")
                return redirect('gestion_usuarios')
            except Exception as e:
                messages.error(request, f"Error al registrar: {e}")
    else:
        form = NuevoInspectorForm()
    return render(request, 'staff/crear_inspector.html', {'form': form})

@login_required
@user_passes_test(es_staff)
@transaction.atomic
def carga_masiva_locales(request):
    if request.method == 'POST':
        form = CargaMasivaForm(request.POST, request.FILES)
        if form.is_valid():
            excel_file = request.FILES['archivo_excel']
            
            try:
                wb = openpyxl.load_workbook(excel_file)
                ws = wb.active
                
                count_creados = 0
                count_actualizados = 0
                errores = []

                # Iterar filas (saltando la cabecera)
                for index, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                    if not row or row[0] is None or str(row[0]).strip() == "":
                        continue
                    # Estructura esperada: 
                    # 0:CEDULA, 1:NOMBRES, 2:RUC, 3:RAZON, 4:COMERCIAL, 5:TIPO, 6:PARROQUIA_CODE, 7:DIRECCION, 8:TELEFONO
                    try:
                        cedula = str(row[0]).strip()
                        nombres = str(row[1]).upper().strip()
                        ruc = str(row[2]).strip()
                        razon = str(row[3]).upper().strip()
                        comercial = str(row[4]).upper().strip()
                        tipo_nombre = str(row[5]).upper().strip()
                        parroquia_code = str(row[6]).upper().strip() # Debe coincidir con los códigos (ej: TULCAN_CENTRO)
                        direccion = str(row[7]).upper().strip()
                        telefono = str(row[8]).strip() if row[8] else ""

                        # 1. Usuario
                        user, created = User.objects.get_or_create(username=cedula)
                        if created:
                            user.set_password(cedula)
                        user.first_name = nombres
                        user.save()

                        # 2. Perfil
                        if hasattr(user, 'perfil'):
                            user.perfil.ruc = ruc
                            user.perfil.telefono = telefono
                            if created:
                                user.perfil.requiere_cambio_password = True
                            user.perfil.save()
                        else:
                            PerfilUsuario.objects.create(user=user, ruc=ruc, telefono=telefono, requiere_cambio_password=created)

                        # 3. Tipo Local (Buscar o Crear)
                        tipo_obj, _ = TipoEstablecimiento.objects.get_or_create(nombre=tipo_nombre)

                        # 4. Establecimiento
                        local, created_local = Establecimiento.objects.update_or_create(
                            propietario=user,
                            nombre_comercial=comercial,
                            defaults={
                                'razon_social': razon,
                                'tipo': tipo_obj,
                                'parroquia': parroquia_code,
                                'direccion': direccion,
                                # Dejamos ubicacion en None para que el usuario la ponga luego
                            }
                        )

                        if created_local: count_creados += 1
                        else: count_actualizados += 1

                    except Exception as e:
                        errores.append(f"Fila {index}: {str(e)}")

                # Resumen
                if count_creados > 0 or count_actualizados > 0:
                    messages.success(request, f"Proceso terminado: {count_creados} nuevos, {count_actualizados} actualizados.")
                
                if errores:
                    messages.warning(request, f"Hubo {len(errores)} errores. Revise el formato.")
                
                return redirect('directorio_establecimientos')

            except Exception as e:
                messages.error(request, f"Error leyendo el archivo: {e}")
    else:
        form = CargaMasivaForm()

    return render(request, 'staff/carga_masiva.html', {'form': form})

@login_required
@user_passes_test(es_staff)
def marcar_ejecutada(request, turno_id):
    if request.method == 'POST':
        turno = get_object_or_404(Turno, id=turno_id)
        
        # Solo si es hoy o antes (no se puede ejecutar futuro)
        if turno.agenda.fecha > date.today():
            messages.error(request, "No puede ejecutar inspecciones futuras.")
            return redirect('dashboard_staff')

        turno.estado = 'EJECUTADA'
        turno.save()
        
        # Notificar al ciudadano que la visita ocurrió
        Notificacion.objects.create(
            usuario=turno.establecimiento.propietario,
            titulo="Visita Realizada 🚒",
            mensaje="El inspector ha registrado la visita. Procesando informe final.",
            tipo="INFO", link="/portal/"
        )
        messages.success(request, f"Visita a {turno.establecimiento.nombre_comercial} registrada. Pendiente N° Formulario.")
            
    return redirect('dashboard_staff')

@login_required
@user_passes_test(es_staff)
def solicitudes_pendientes(request):
    q = request.GET.get('q', '')
    filtro_estado = request.GET.get('filtro', 'todos')
    hoy = date.today()
    
    # Consulta Base (Solo Pendientes)
    qs_base = Turno.objects.filter(estado='PENDIENTE').select_related('establecimiento__propietario__perfil', 'agenda')

    # 1. Calcular Conteos para los Botones 
    conteos = qs_base.aggregate(
        total=Count('id'),
        urgentes=Count('id', filter=Q(agenda__fecha__lte=hoy)), # Hoy o atrasados
        manana=Count('id', filter=Q(bloque='MANANA')),
        tarde=Count('id', filter=Q(bloque='TARDE'))
    )

    # 2. Aplicar Búsqueda
    if q:
        qs_base = qs_base.filter(
            Q(establecimiento__nombre_comercial__icontains=q) |
            Q(establecimiento__propietario__first_name__icontains=q) |
            Q(establecimiento__propietario__last_name__icontains=q) |
            Q(establecimiento__propietario__perfil__ruc__icontains=q)
        )

    # 3. Aplicar Filtro Seleccionado
    if filtro_estado == 'urgente':
        qs_base = qs_base.filter(agenda__fecha__lte=hoy)
    elif filtro_estado == 'manana':
        qs_base = qs_base.filter(bloque='MANANA')
    elif filtro_estado == 'tarde':
        qs_base = qs_base.filter(bloque='TARDE')
        
    # Ordenamiento: Fecha cercana -> Bloque -> ID
    qs_base = qs_base.order_by('agenda__fecha', 'bloque', 'id')

    # Paginación (10 elementos por página)
    paginator = Paginator(qs_base, 10) 
    page_number = request.GET.get('page')
    pendientes_page = paginator.get_page(page_number)
    
    context = {
        'pendientes': pendientes_page,
        'query': q,
        'filtro_actual': filtro_estado,
        'hoy': hoy,
        'conteos': conteos 
    }
        
    return render(request, 'staff/solicitudes.html', context)

@login_required
@user_passes_test(es_staff)
def gestion_inspecciones(request):
    # PESTAÑA 1: PROGRAMADAS (Activas: Confirmadas Futuras/Hoy)
    programadas = Turno.objects.filter(
        estado='CONFIRMADO',
        agenda__fecha__gte=date.today()
    ).select_related('establecimiento__propietario', 'agenda').order_by('agenda__fecha', 'bloque')
    
    # PESTAÑA 2: HISTORIAL (Procesadas)
    q_search = request.GET.get('q', '')
    q_estado = request.GET.get('estado', '')
    
    # Base: Excluir lo que está pendiente o activo
    historial_list = Turno.objects.exclude(
        estado__in=['PENDIENTE', 'CONFIRMADO']
    ).select_related(
        'establecimiento__propietario__perfil', 
        'agenda', 
        'inspector'
    ).order_by('-agenda__fecha', '-id') # Lo más reciente primero

    # 1. Filtro de Texto (Búsqueda Profunda)
    if q_search:
        historial_list = historial_list.filter(
            Q(establecimiento__nombre_comercial__icontains=q_search) |
            Q(establecimiento__direccion__icontains=q_search) |
            Q(establecimiento__propietario__perfil__ruc__icontains=q_search) |
            Q(establecimiento__propietario__first_name__icontains=q_search) |
            Q(establecimiento__propietario__last_name__icontains=q_search)
        )
    
    # 2. Filtro de Estado
    if q_estado and q_estado != 'TODOS':
        historial_list = historial_list.filter(estado=q_estado)

    # 3. Paginación (10 por página)
    paginator = Paginator(historial_list, 10)
    page_number = request.GET.get('page')
    historial_page = paginator.get_page(page_number)

    return render(request, 'staff/gestion_inspecciones.html', {
        'programadas': programadas,
        'historial': historial_page,
        'filtros': {'q': q_search, 'estado': q_estado}
    })

@login_required
@user_passes_test(es_staff)
def cancelar_inspeccion_staff(request):
    if request.method == 'POST':
        turno_id = request.POST.get('turno_id')
        motivo = request.POST.get('motivo')
        
        turno = get_object_or_404(Turno, id=turno_id)
        
        if turno.estado != 'CONFIRMADO':
            messages.error(request, "Solo se pueden cancelar turnos confirmados.")
            return redirect('gestion_inspecciones')

        turno.estado = 'CANCELADO'
        turno.motivo_cancelacion = motivo
        turno.save()
        
        Notificacion.objects.create(
            usuario=turno.establecimiento.propietario,
            titulo="Inspección Cancelada ❌",
            mensaje=f"Su turno ha sido cancelado. Motivo: {motivo}",
            tipo="ERROR",
            link="/portal/"
        )
        
        # Intentar enviar correo si existe
        email = turno.establecimiento.propietario.email
        if email:
            enviar_correo_html(email, "Cancelación de Inspección", {
                'nombre': turno.establecimiento.propietario.first_name,
                'mensaje_principal': f"La inspección programada para el {turno.agenda.fecha} ha sido cancelada.",
                'estado': "CANCELADO",
                'color_estado': "#dc3545",
                'instrucciones': f"Motivo: {motivo}. Por favor agende nuevamente."
            })

        messages.success(request, "Inspección cancelada correctamente.")
        
    return redirect('gestion_inspecciones')

@login_required
@user_passes_test(es_staff)
def cierre_inspecciones(request):
    # 1. Capturar parámetros de filtro
    q = request.GET.get('q', '')
    estado_filter = request.GET.get('estado', 'observaciones') # 'observaciones', 'revision'
    
    # 2. Si el filtro es 'revision', buscamos locales; de lo contrario, buscamos turnos REPROBADO
    turnos_list = []
    locales = []
    
    if estado_filter == 'revision':
        if q:
            locales = Establecimiento.objects.filter(
                Q(propietario__perfil__ruc__icontains=q) |
                Q(nombre_comercial__icontains=q) |
                Q(razon_social__icontains=q)
            ).select_related('propietario__perfil', 'tipo').order_by('nombre_comercial')[:10]
    else:
        # Mostramos únicamente turnos REPROBADO (Con Observaciones) para subsanación,
        # pero garantizando que sea el último turno completado (TERMINADO o REPROBADO) de cada establecimiento.
        from django.db.models import Subquery, OuterRef
        
        latest_completed_turno_id = Turno.objects.filter(
            establecimiento=OuterRef('establecimiento'),
            estado__in=['TERMINADO', 'REPROBADO']
        ).order_by('-agenda__fecha', '-id').values('id')[:1]
        
        turnos_list = Turno.objects.filter(
            id=Subquery(latest_completed_turno_id),
            estado='REPROBADO'
        ).select_related(
            'establecimiento__propietario__perfil', 
            'agenda', 
            'inspector'
        ).order_by('agenda__fecha', 'bloque')
        
        if q:
            turnos_list = turnos_list.filter(
                Q(establecimiento__nombre_comercial__icontains=q) |
                Q(establecimiento__propietario__perfil__ruc__icontains=q) |
                Q(establecimiento__direccion__icontains=q) |
                Q(numero_formulario__icontains=q)
            )

    # 3. Paginación si estamos en la pestaña de Subsanaciones
    page_obj = None
    if estado_filter != 'revision':
        paginator = Paginator(turnos_list, 10) 
        page_number = request.GET.get('page')
        page_obj = paginator.get_page(page_number)
        
    return render(request, 'staff/cierre.html', {
        'turnos': page_obj,
        'locales': locales,
        'query': q,
        'estado_filter': estado_filter
    })

@login_required
@user_passes_test(es_staff)
@transaction.atomic
def revision_ventanilla_directa(request):
    if request.method == 'POST':
        local_id = request.POST.get('local_id')
        local = get_object_or_404(Establecimiento, id=local_id)
        
        # 1. Validar restricción anual
        current_year = date.today().year
        aprobado_este_ano = Turno.objects.filter(
            establecimiento=local,
            estado='TERMINADO',
            agenda__fecha__year=current_year
        ).exists()
        
        if aprobado_este_ano:
            messages.error(request, f"❌ Error: El establecimiento '{local.nombre_comercial}' ya tiene una inspección APROBADA en el presente año natural ({current_year}).")
            return redirect('cierre_inspecciones')
            
        # 2. Capturar inputs
        num_formulario = request.POST.get('numero_formulario')
        telefono = request.POST.get('telefono_contacto')
        referencia = request.POST.get('referencia_ubicacion', '')
        
        if not num_formulario or not telefono:
            messages.error(request, "❌ Error: El número de formulario físico y el teléfono de contacto son obligatorios.")
            return redirect('cierre_inspecciones')
            
        # 3. Obtener o crear AgendaDiaria para hoy
        agenda, _ = AgendaDiaria.objects.get_or_create(
            fecha=date.today(),
            defaults={
                'parroquia_destino': local.parroquia,
                'capacidad_manana': 5,
                'capacidad_tarde': 5,
                'cupos_habilitados': True
            }
        )
        
        # 4. Buscar si tiene un turno activo para transicionarlo o anularlo
        turno_activo = Turno.objects.filter(
            establecimiento=local, 
            estado__in=['PENDIENTE', 'CONFIRMADO', 'REPROBADO']
        ).first()
        
        from django.utils import timezone
        if turno_activo:
            turno = turno_activo
            turno.agenda = agenda  # Mover a la agenda de hoy
            turno.estado = 'TERMINADO'
            turno.numero_formulario = num_formulario
            turno.telefono_contacto = telefono
            if referencia:
                turno.referencia_ubicacion = referencia
            turno.observaciones_tecnicas = "Revisión Directa en Ventanilla (Extintor Subsanado / Renovación Directa)"
            turno.fecha_finalizacion = timezone.now()
            turno.inspector = request.user
            turno._bypass_state_transitions = True
            turno.save()
        else:
            turno = Turno(
                agenda=agenda,
                establecimiento=local,
                bloque='MANANA',
                estado='TERMINADO',
                inspector=request.user,
                telefono_contacto=telefono,
                referencia_ubicacion=referencia,
                numero_formulario=num_formulario,
                observaciones_tecnicas="Revisión Directa en Ventanilla (Extintor Subsanado / Renovación Directa)",
                fecha_finalizacion=timezone.now()
            )
            turno._bypass_state_transitions = True
            turno.save()
            
        # 5. Crear Notificación
        Notificacion.objects.create(
            usuario=local.propietario,
            titulo="Inspección Aprobada en Ventanilla ✅",
            mensaje=f"Su local '{local.nombre_comercial}' ha sido aprobado en ventanilla. Formulario N° {num_formulario}.",
            tipo="SUCCESS",
            link="/portal/"
        )
        
        # 6. Registrar Evento de Logística
        EventoInspeccion.objects.create(
            turno=turno,
            inspector=request.user,
            tipo_evento='FINALIZACION',
            fecha_evento=timezone.now(),
            metadata={'resultado': 'APROBADO_VENTANILLA_DIRECTA', 'formulario': num_formulario}
        )
        
        messages.success(request, f"✅ Éxito: Revisión en ventanilla registrada para '{local.nombre_comercial}'. Formulario N° {num_formulario} aprobado.")
        return redirect('cierre_inspecciones')
        
    return redirect('cierre_inspecciones')
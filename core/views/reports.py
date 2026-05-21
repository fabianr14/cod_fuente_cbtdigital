from django.shortcuts import render
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpResponse
from django.core.paginator import Paginator
from datetime import date
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from ..models import Turno

def es_staff(user): return user.is_staff

@login_required
@user_passes_test(es_staff)
def generar_informe_mensual(request):
    hoy = date.today()
    
    try:
        anio = int(request.GET.get('anio', hoy.year))
        mes = int(request.GET.get('mes', hoy.month))
    except ValueError:
        anio = hoy.year
        mes = hoy.month

    tipo_reporte = request.GET.get('tipo_reporte', 'mensual')
    print_mode = request.GET.get('print_mode') == '1'

    turnos = Turno.objects.filter(
        estado='TERMINADO',
        agenda__fecha__year=anio
    ).select_related('establecimiento__propietario', 'agenda', 'inspector').order_by('agenda__fecha')

    titulo_periodo = f"Año {anio}"
    
    if tipo_reporte == 'mensual':
        turnos = turnos.filter(agenda__fecha__month=mes)
        nombres_meses = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
        titulo_periodo = f"{nombres_meses[mes]} {anio}"
        
    elif tipo_reporte == 'ytd':
        turnos = turnos.filter(agenda__fecha__lte=hoy)
        titulo_periodo = f"Enero - {hoy.strftime('%B')} {anio} (A la fecha)"
        
    elif tipo_reporte == 'anual':
        titulo_periodo = f"Ejercicio Fiscal {anio}"

    total_registros = turnos.count()

    if not print_mode:
        paginator = Paginator(turnos, 20)
        page_number = request.GET.get('page')
        turnos_paginados = paginator.get_page(page_number)
    else:
        turnos_paginados = turnos

    rango_anios = range(2024, hoy.year + 2)

    return render(request, 'staff/informe_mensual.html', {
        'turnos': turnos_paginados,
        'mes': mes,
        'anio': anio,
        'rango_anios': rango_anios,
        'tipo_reporte': tipo_reporte,
        'titulo_periodo': titulo_periodo,
        'total': total_registros,
        'print_mode': print_mode,
        'anio_actual': hoy.year
    })

@login_required
@user_passes_test(es_staff)
def exportar_excel_mensual(request):
    try:
        mes = int(request.GET.get('mes', date.today().month))
        anio = int(request.GET.get('anio', date.today().year))
    except ValueError:
        mes = date.today().month
        anio = date.today().year

    turnos = Turno.objects.filter(
        estado='TERMINADO',
        agenda__fecha__year=anio
    ).select_related('establecimiento__propietario', 'agenda', 'inspector').order_by('agenda__fecha')

    titulo_reporte = f"Inspecciones {anio}"
    if mes > 0:
        turnos = turnos.filter(agenda__fecha__month=mes)
        titulo_reporte = f"Inspecciones {mes}-{anio}"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Reporte {anio}"

    font_header = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    fill_header = PatternFill(start_color='B02A37', end_color='B02A37', fill_type='solid')
    alignment_center = Alignment(horizontal='center', vertical='center')
    thin_border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    ws.merge_cells('A1:H1')
    ws['A1'] = f"REPORTE DE INSPECCIONES - {titulo_reporte}"
    ws['A1'].font = Font(size=14, bold=True)
    ws['A1'].alignment = alignment_center

    headers = ['N°', 'Fecha', 'N° Formulario', 'Nombre Comercial', 'Dirección', 'RUC', 'Inspector', 'Observaciones']
    ws.append([]); ws.append(headers)

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=3, column=col_num)
        cell.font = font_header; cell.fill = fill_header; cell.alignment = alignment_center; cell.border = thin_border

    for idx, turno in enumerate(turnos, 1):
        inspector = f"{turno.inspector.first_name} {turno.inspector.last_name}" if turno.inspector else "--"
        ruc = "N/A"
        if hasattr(turno.establecimiento.propietario, 'perfil'):
             ruc = turno.establecimiento.propietario.perfil.ruc
        
        ws.append([
            idx, turno.agenda.fecha, turno.numero_formulario or "S/N",
            turno.establecimiento.nombre_comercial, turno.establecimiento.direccion,
            ruc, inspector, (turno.observaciones_tecnicas or turno.observaciones or "")
        ])
        
        for col_num in range(1, len(headers) + 1):
            cell = ws.cell(row=idx+3, column=col_num)
            cell.border = thin_border
            if col_num in [1, 2, 3, 6]: cell.alignment = alignment_center

    dims = {'A': 5, 'B': 12, 'C': 15, 'D': 35, 'E': 40, 'F': 15, 'G': 25, 'H': 30}
    for col, width in dims.items(): ws.column_dimensions[col].width = width

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename=Reporte_CBT_{titulo_reporte}.xlsx'
    wb.save(response)
    return response

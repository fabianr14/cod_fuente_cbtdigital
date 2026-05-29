from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from datetime import date
from django.core.paginator import Paginator

from ..models import TasaPago, RequisitoLegal
from ..forms import TasaPagoForm, RequisitoLegalForm

def es_staff(user): return user.is_staff

def ver_tasas_impuestos(request):
    tasas = TasaPago.objects.all()
    return render(request, 'ciudadano/docs/tasas.html', {
        'anio_fiscal': date.today().year,
        'tasas': tasas
    })

def ver_guia_requisitos(request):
    requisitos = RequisitoLegal.objects.all()
    return render(request, 'ciudadano/docs/requisitos.html', {
        'anio_fiscal': date.today().year,
        'requisitos': requisitos
    })

@login_required
@user_passes_test(es_staff)
def gestion_documentacion(request):
    all_tasas = TasaPago.objects.all().order_by('orden', 'id')
    all_requisitos = RequisitoLegal.objects.all().order_by('seccion', 'id')
    
    paginator_tasas = Paginator(all_tasas, 10)
    page_tasa_num = request.GET.get('page_tasa')
    tasas_page = paginator_tasas.get_page(page_tasa_num)

    paginator_req = Paginator(all_requisitos, 10)
    page_req_num = request.GET.get('page_req')
    requisitos_page = paginator_req.get_page(page_req_num)
    
    form_tasa = TasaPagoForm()
    form_req = RequisitoLegalForm()

    if request.method == 'POST':
        if 'crear_tasa' in request.POST:
            f = TasaPagoForm(request.POST)
            if f.is_valid(): 
                f.save()
                messages.success(request, "Tasa agregada.")
                return redirect('gestion_documentacion')
            
        elif 'crear_requisito' in request.POST:
            f = RequisitoLegalForm(request.POST)
            if f.is_valid(): 
                f.save()
                messages.success(request, "Requisito agregado.")
                return redirect('gestion_documentacion')

    return render(request, 'staff/gestion_documentacion.html', {
        'tasas': tasas_page,
        'requisitos': requisitos_page,
        'all_tasas': all_tasas,
        'all_requisitos': all_requisitos,
        'form_tasa': form_tasa,
        'form_req': form_req
    })

@login_required
@user_passes_test(es_staff)
def eliminar_documento(request, tipo, id_obj):
    try:
        if tipo == 'tasa': 
            TasaPago.objects.get(id=id_obj).delete()
        elif tipo == 'requisito': 
            RequisitoLegal.objects.get(id=id_obj).delete()
        messages.success(request, "Documento eliminado.")
    except: 
        messages.error(request, "Error al eliminar el documento.")
    return redirect('gestion_documentacion')

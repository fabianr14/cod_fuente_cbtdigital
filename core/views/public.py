from django.shortcuts import render, redirect
from ..models import TasaPago

def error_404(request, exception):
    """Muestra la página de página no encontrada."""
    return render(request, '404.html', status=404)

def error_500(request):
    """Muestra la página de error interno del servidor."""
    return render(request, '500.html', status=500)

def landing_page(request):
    """
    Página de inicio pública. Muestra servicios e información institucional.
    Si el usuario ya inició sesión, se le redirige automáticamente a su portal correspondiente.
    """
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect('dashboard_staff')
        return redirect('home_ciudadano')

    tasas_ejemplo = TasaPago.objects.all()[:4]
    
    return render(request, 'landing.html', {
        'tasas': tasas_ejemplo
    })

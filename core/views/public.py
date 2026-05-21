from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.conf import settings
from ..models import TasaPago
import os

def service_worker(request):
    """Sirve el service worker desde el root para control total de scope."""
    path = os.path.join(settings.BASE_DIR, 'core', 'static', 'sw.js')
    if not os.path.exists(path):
        return HttpResponse("console.log('Service worker not found')", content_type="application/javascript")
    with open(path, 'rb') as f:
        response = HttpResponse(f.read(), content_type="application/javascript")
        response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

def manifest(request):
    """Sirve el manifest desde el root."""
    path = os.path.join(settings.BASE_DIR, 'core', 'static', 'manifest.json')
    if not os.path.exists(path):
        return HttpResponse("{}", content_type="application/json")
    with open(path, 'rb') as f:
        response = HttpResponse(f.read(), content_type="application/json")
        response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        return response

def favicon(request):
    """Sirve el logo como favicon desde el root."""
    path = os.path.join(settings.BASE_DIR, 'core', 'static', 'img', 'logo_cbt.png')
    if not os.path.exists(path):
        return HttpResponse(status=404)
    with open(path, 'rb') as f:
        return HttpResponse(f.read(), content_type="image/png")

def robots_txt(request):
    """Genera el archivo robots.txt dinámicamente."""
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /api/",
        "Sitemap: https://cbtagendamiento.org/sitemap.xml"
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")

def sitemap_xml(request):
    """Genera un sitemap XML básico para indexación."""
    content = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <url>
            <loc>https://cbtagendamiento.org/</loc>
            <lastmod>2026-05-16</lastmod>
            <changefreq>weekly</changefreq>
            <priority>1.0</priority>
        </url>
        <url>
            <loc>https://cbtagendamiento.org/portal/docs/tasas/</loc>
            <priority>0.8</priority>
        </url>
        <url>
            <loc>https://cbtagendamiento.org/portal/docs/requisitos/</loc>
            <priority>0.8</priority>
        </url>
    </urlset>"""
    return HttpResponse(content, content_type="application/xml")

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

    tasas_ejemplo = TasaPago.objects.select_related('tipo').all().order_by('orden')
    
    # Estadísticas para el landing
    from ..models import Turno, Establecimiento, User
    stats = {
        'total_locales': Establecimiento.objects.count(),
        'total_inspecciones': Turno.objects.filter(estado='TERMINADO').count() + 1200, # +1200 histórico estimado
        'eficiencia': '98%'
    }
    
    return render(request, 'landing.html', {
        'tasas': tasas_ejemplo,
        'stats': stats
    })

def confirmar_cambio_password(request):
    """
    Limpia el flag de cambio obligatorio y redirige al portal.
    """
    if request.user.is_authenticated:
        perfil = getattr(request.user, 'perfil', None)
        if perfil:
            perfil.requiere_cambio_password = False
            perfil.save()
    
    from django.contrib import messages
    messages.success(request, "¡Contraseña actualizada con éxito! Ya puedes navegar libremente.")
    
    if request.user.is_staff:
        return redirect('dashboard_staff')
    return redirect('home_ciudadano')

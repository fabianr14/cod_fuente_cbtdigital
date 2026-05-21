from django.shortcuts import redirect
from django.urls import reverse

class ForcePasswordChangeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # Usar el flag del perfil para mayor rendimiento y precisión
            perfil = getattr(request.user, 'perfil', None)
            if perfil and perfil.requiere_cambio_password:
                
                # Rutas permitidas
                allowed_paths = [
                    reverse('password_change'),
                    reverse('password_change_success'),
                    reverse('logout'),
                ]
                
                # Permitir archivos estáticos y media
                if request.path.startswith('/static/') or request.path.startswith('/media/'):
                    return self.get_response(request)

                if request.path not in allowed_paths:
                    from django.contrib import messages
                    messages.warning(request, "Por seguridad, debe cambiar su contraseña temporal antes de continuar.")
                    return redirect('password_change')

        response = self.get_response(request)
        return response

class SafeRedirectMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code in [301, 302]:
            location = response.get('Location', '')
            if 'sw.js' in location:
                if request.user.is_authenticated:
                    if request.user.is_staff:
                        response['Location'] = reverse('dashboard_staff')
                    else:
                        response['Location'] = reverse('home_ciudadano')
                else:
                    response['Location'] = '/'
        return response
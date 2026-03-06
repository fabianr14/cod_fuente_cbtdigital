from django.shortcuts import redirect
from django.urls import reverse

class ForcePasswordChangeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # Verificar si la contraseña es igual al usuario (Cédula)
            # check_password compara el hash
            if request.user.check_password(request.user.username):
                
                # Lista de rutas permitidas para evitar bucle infinito
                allowed_paths = [
                    reverse('password_change'),
                    reverse('logout'),
                    '/accounts/password_change/done/', # Django default success url
                ]
                
                if request.path not in allowed_paths:
                    return redirect('password_change')

        response = self.get_response(request)
        return response
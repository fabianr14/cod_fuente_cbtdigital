import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from core.models import Establecimiento, User

def check_profiles():
    for local in Establecimiento.objects.all():
        try:
            ruc = local.propietario.perfil.ruc
        except Exception as e:
            print(f"ERROR: Local '{local.nombre_comercial}' (ID: {local.id}) owner '{local.propietario.username}' has NO PROFILE: {e}")

if __name__ == "__main__":
    check_profiles()

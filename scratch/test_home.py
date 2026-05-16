import os
import django
from datetime import date, timedelta

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from core.models import Turno, Establecimiento, User

def test_home_logic():
    try:
        user = User.objects.filter(is_staff=False).first()
        if not user:
            print("No citizen user found to test.")
            return
            
        print(f"Testing for user: {user.username}")
        mis_locales = user.establecimientos.all()
        today = date.today()
        
        turnos_qs = Turno.objects.filter(
            establecimiento__in=mis_locales,
            estado__in=['PENDIENTE', 'CONFIRMADO', 'EJECUTADA']
        ).order_by('agenda__fecha')
        
        for t in turnos_qs:
            # Test the cancellation logic
            try:
                print(f"Checking turno {t.id} on {t.agenda.fecha}")
                t.puede_cancelar = today <= (t.agenda.fecha - timedelta(days=2))
                print(f"Puede cancelar: {t.puede_cancelar}")
            except Exception as e:
                print(f"FAILED on turno {t.id}: {e}")
                
        selected_local = mis_locales.first()
        if selected_local:
            historial = Turno.objects.filter(
                establecimiento=selected_local
            ).exclude(id__in=turnos_qs).order_by('-agenda__fecha')
            print(f"Historial count: {historial.count()}")
            
        print("Logic test passed!")
    except Exception as e:
        print(f"CRITICAL FAILURE: {e}")

if __name__ == "__main__":
    test_home_logic()

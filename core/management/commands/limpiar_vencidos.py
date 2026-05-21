from django.core.management.base import BaseCommand
from core.views.dashboard import limpiar_turnos_vencidos

class Command(BaseCommand):
    help = 'Cierra automáticamente los turnos caducados en el sistema a medianoche.'

    def handle(self, *args, **options):
        limpiar_turnos_vencidos()
        self.stdout.write(self.style.SUCCESS('Cierre y auto-limpieza completados con éxito.'))

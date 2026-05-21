from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from core.models import Turno, Establecimiento
from .serializers import TurnoSerializer, EstablecimientoSerializer

class TurnoViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API para consultar el historial de inspecciones y turnos.
    Solo lectura. Permite filtrar por estado y fecha.
    """
    permission_classes = [IsAuthenticated] # Solo usuarios logueados
    serializer_class = TurnoSerializer
    
    def get_queryset(self):
        # Filtrado básico: Staff ve todo, Ciudadano ve solo lo suyo
        user = self.request.user
        if user.is_staff:
            return Turno.objects.all().order_by('-agenda__fecha')
        return Turno.objects.filter(establecimiento__propietario=user).order_by('-agenda__fecha')

class EstablecimientoViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API para consultar el catastro de locales registrados.
    """
    permission_classes = [IsAuthenticated]
    serializer_class = EstablecimientoSerializer
    
    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return Establecimiento.objects.all()
        return user.establecimientos.all()
from core.models import EventoInspeccion
from .serializers import EventoInspeccionSerializer

class EventoInspeccionViewSet(viewsets.ModelViewSet):
    """
    API para registrar y sincronizar eventos de inspección (Tracking).
    """
    permission_classes = [IsAuthenticated]
    serializer_class = EventoInspeccionSerializer

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return EventoInspeccion.objects.all().order_by('fecha_evento')
        return EventoInspeccion.objects.filter(turno__establecimiento__propietario=user).order_by('fecha_evento')

    def get_permissions(self):
        if self.action in ['create', 'update', 'partial_update', 'destroy']:
            return [IsAuthenticated(), IsAdminUser()]
        return super().get_permissions()

    def perform_create(self, serializer):
        # El inspector es el usuario autenticado
        serializer.save(inspector=self.request.user)

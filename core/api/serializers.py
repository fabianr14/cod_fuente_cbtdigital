from rest_framework import serializers
from core.models import Turno, Establecimiento, TipoEstablecimiento

class TipoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoEstablecimiento
        fields = ['id', 'nombre']

class EstablecimientoSerializer(serializers.ModelSerializer):
    tipo = TipoSerializer(read_only=True)
    
    class Meta:
        model = Establecimiento
        fields = ['id', 'nombre_comercial', 'ruc_propietario', 'direccion', 'parroquia', 'tipo', 'ubicacion_verificada']
        
    # Campo calculado para devolver el RUC fácilmente
    ruc_propietario = serializers.CharField(source='propietario.perfil.ruc', read_only=True)

class TurnoSerializer(serializers.ModelSerializer):
    establecimiento = EstablecimientoSerializer(read_only=True)
    fecha = serializers.DateField(source='agenda.fecha', read_only=True)
    jornada = serializers.CharField(source='get_bloque_display', read_only=True)
    
    class Meta:
        model = Turno
        fields = ['id', 'fecha', 'jornada', 'estado', 'numero_formulario', 'motivo_cancelacion', 'establecimiento']
from core.models import EventoInspeccion

class EventoInspeccionSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventoInspeccion
        fields = ['id', 'turno', 'tipo_evento', 'fecha_evento', 'latitud', 'longitud', 'metadata']

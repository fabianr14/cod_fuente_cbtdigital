from django.contrib import admin
from .models import (
    ConfiguracionSistema, 
    TipoEstablecimiento, 
    Establecimiento, 
    AgendaDiaria, 
    Turno, 
    PerfilUsuario, 
    TasaPago, 
    RequisitoLegal, 
    EventoInspeccion,
    PuntoReferencia
)

@admin.register(ConfiguracionSistema)
class ConfiguracionSistemaAdmin(admin.ModelAdmin):
    list_display = ('solo_id', 'def_capacidad_manana', 'def_capacidad_tarde', 'latitud_origen', 'longitud_origen')
    list_editable = ('def_capacidad_manana', 'def_capacidad_tarde', 'latitud_origen', 'longitud_origen')
    
    # Previene crear más de un registro de configuración global
    def has_add_permission(self, request):
        if self.model.objects.exists():
            return False
        return super().has_add_permission(request)

@admin.register(Establecimiento)
class EstablecimientoAdmin(admin.ModelAdmin):
    list_display = ('nombre_comercial', 'propietario', 'tipo', 'parroquia', 'ubicacion_verificada')
    search_fields = ('nombre_comercial', 'razon_social', 'propietario__username')
    list_filter = ('parroquia', 'ubicacion_verificada')

@admin.register(AgendaDiaria)
class AgendaDiariaAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'parroquia_destino', 'capacidad_manana', 'capacidad_tarde', 'cupos_habilitados')
    list_filter = ('parroquia_destino', 'cupos_habilitados')
    date_hierarchy = 'fecha'

@admin.register(Turno)
class TurnoAdmin(admin.ModelAdmin):
    list_display = ('id', 'establecimiento', 'agenda', 'bloque', 'estado', 'inspector')
    list_filter = ('estado', 'bloque', 'agenda__fecha')
    search_fields = ('establecimiento__nombre_comercial', 'inspector__username', 'numero_formulario')

@admin.register(PuntoReferencia)
class PuntoReferenciaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'sector', 'latitud', 'longitud')
    list_filter = ('sector',)
    search_fields = ('nombre',)

admin.site.register(TipoEstablecimiento)
admin.site.register(PerfilUsuario)
admin.site.register(TasaPago)
admin.site.register(RequisitoLegal)
admin.site.register(EventoInspeccion)

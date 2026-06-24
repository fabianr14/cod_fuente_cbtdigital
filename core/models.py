from django.contrib.gis.db import models
from django.contrib.auth.models import User

# ==============================================================================
#                               CONSTANTES
# ==============================================================================

OPCIONES_PARROQUIA = [
    ('TULCAN', 'Tulcán'),
    ('GONZALEZ_SUAREZ', 'González Suárez'),
    ('JULIO_ANDRADE', 'Julio Andrade'),
    ('EL_CARMELO', 'El Carmelo'),
    ('MALDONADO', 'Maldonado'),
    ('PIARTAL', 'Piartal'),
    ('SANTA_MARTHA_DE_CUBA', 'Santa Martha de Cuba'),
    ('TOBAR_DONOSO', 'Tobar Donoso'),
    ('TUFINO', 'Tufiño'),
    ('URBINA', 'Urbina'),
    ('CHICAL', 'Chical'),
]

# ==============================================================================
#                               MODELS
# ==============================================================================

class ConfiguracionSistema(models.Model):
    solo_id = models.IntegerField(default=1) 
    def_capacidad_manana = models.PositiveIntegerField(default=5)
    def_capacidad_tarde = models.PositiveIntegerField(default=5)
    latitud_origen = models.DecimalField(max_digits=12, decimal_places=9, default=0.8234943)
    longitud_origen = models.DecimalField(max_digits=12, decimal_places=9, default=-77.7071697)


class TipoEstablecimiento(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    def __str__(self): return self.nombre

class Establecimiento(models.Model):
    propietario = models.ForeignKey(User, on_delete=models.CASCADE, related_name='establecimientos')
    razon_social = models.CharField(max_length=255)
    nombre_comercial = models.CharField(max_length=255)
    tipo = models.ForeignKey(TipoEstablecimiento, on_delete=models.SET_NULL, null=True)
    parroquia = models.CharField(max_length=50, choices=OPCIONES_PARROQUIA)
    direccion = models.CharField(max_length=255)
    
    ubicacion = models.PointField(null=True, blank=True, srid=4326)
    ubicacion_verificada = models.BooleanField(default=False)
    
    def __str__(self):
        return f"{self.nombre_comercial} ({self.propietario.username})"

class AgendaDiaria(models.Model):
    fecha = models.DateField(unique=True, db_index=True)
    parroquia_destino = models.CharField(max_length=50, choices=OPCIONES_PARROQUIA, db_index=True)
    capacidad_manana = models.PositiveIntegerField(default=5)
    capacidad_tarde = models.PositiveIntegerField(default=5)
    cupos_habilitados = models.BooleanField(default=True)
    
    @property
    def cupos_ocupados_manana(self):
        if hasattr(self, '_cupos_ocupados_manana_override'):
            return self._cupos_ocupados_manana_override
        return self.turnos.filter(bloque='MANANA').count()

    @cupos_ocupados_manana.setter
    def cupos_ocupados_manana(self, value):
        self._cupos_ocupados_manana_override = value

    @property
    def cupos_ocupados_tarde(self):
        if hasattr(self, '_cupos_ocupados_tarde_override'):
            return self._cupos_ocupados_tarde_override
        return self.turnos.filter(bloque='TARDE').count()

    @cupos_ocupados_tarde.setter
    def cupos_ocupados_tarde(self, value):
        self._cupos_ocupados_tarde_override = value

    def __str__(self):
        return f"{self.fecha} - {self.parroquia_destino}"

class Turno(models.Model):
    ESTADOS = [
        ('PENDIENTE', 'PENDIENTE (En Revisión)'),
        ('CONFIRMADO', 'CONFIRMADO (Programado)'),
        ('EJECUTADA', 'EJECUTADA (Pendiente Informe)'), 
        ('RECHAZADO', 'RECHAZADO (Por Inspector)'),
        ('REPROBADO', 'REPROBADO (No Cumple Normas)'),
        ('TERMINADO', 'TERMINADO (Inspección Exitosa)'),
        ('CANCELADO', 'CANCELADO (Por Usuario/Staff)'),
        ('NO_REALIZADA', 'NO REALIZADA (Ausente/Incumplido)'),
    ]
    BLOQUES = [
        ('MANANA', 'MAÑANA'),
        ('TARDE', 'TARDE'),
    ]
    agenda = models.ForeignKey(AgendaDiaria, on_delete=models.CASCADE, related_name='turnos')
    establecimiento = models.ForeignKey(Establecimiento, on_delete=models.PROTECT)
    
    # Inspector Líder (Mantenemos por compatibilidad y jerarquía)
    inspector = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='inspecciones_lideradas')
    
    # Soporte para múltiples inspectores adicionales
    asistentes = models.ManyToManyField(User, related_name='inspecciones_asistidas', blank=True)
    
    bloque = models.CharField(max_length=10, choices=BLOQUES, db_index=True)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE', db_index=True)
    
    telefono_contacto = models.CharField(max_length=15)
    referencia_ubicacion = models.CharField(max_length=255, null=True, blank=True)
    numero_formulario = models.CharField(max_length=50, null=True, blank=True)
    
    # DATOS DEL INFORME TÉCNICO (Sincronización Offline)
    resultado_inspeccion = models.TextField(null=True, blank=True) # JSON o Texto con el checklist
    observaciones_tecnicas = models.TextField(null=True, blank=True)
    recomendaciones = models.TextField(null=True, blank=True)
    
    # AUDITORÍA Y TIEMPOS
    fecha_creacion = models.DateTimeField(auto_now_add=True, null=True)
    fecha_inicio_inspeccion = models.DateTimeField(null=True, blank=True)
    fecha_finalizacion = models.DateTimeField(null=True, blank=True)
    
    # Coordenadas capturadas en el sitio (para verificar presencia)
    latitud_gps = models.DecimalField(max_digits=12, decimal_places=9, null=True, blank=True)
    longitud_gps = models.DecimalField(max_digits=12, decimal_places=9, null=True, blank=True)
    
    reprogramacion_prioritaria = models.BooleanField(default=False, db_index=True)
    motivo_cancelacion = models.TextField(null=True, blank=True)
    hora_estimada = models.TimeField(null=True, blank=True) 
    observaciones = models.TextField(blank=True, null=True) # Para compatibilidad legacy
    
    def __str__(self):
        return f"{self.establecimiento.nombre_comercial} - {self.estado}"

    def get_posicion_ruta(self):
        """Calcula la posición de este turno en la ruta del inspector asignado hoy."""
        if not self.inspector or self.estado in ['PENDIENTE', 'RECHAZADO', 'CANCELADO']:
            return None
        
        # Obtenemos todos los turnos confirmados para el mismo inspector y agenda
        ruta_hoy = Turno.objects.filter(
            agenda=self.agenda,
            inspector=self.inspector,
            estado__in=['CONFIRMADO', 'EJECUTADA', 'TERMINADO']
        ).order_by('hora_estimada', 'id')
        
        for i, turno in enumerate(ruta_hoy):
            if turno.id == self.id:
                return i + 1
        return None

    def get_evento_actual(self):
        """Retorna el último evento registrado para esta inspección."""
        return self.eventos.last()

    def clean(self):
        from django.core.exceptions import ValidationError
        from datetime import date
        
        # 0. Validación de fecha pasada (solo aplica para registros nuevos)
        if not self.pk and self.agenda and self.agenda.fecha:
            if self.agenda.fecha < date.today():
                raise ValidationError("No se puede agendar un turno en una fecha pasada.")
        
        # 1. Validación de Agenda Llena
        if self.agenda:
            ocupados = self.agenda.cupos_ocupados_manana if self.bloque == 'MANANA' else self.agenda.cupos_ocupados_tarde
            capacidad = self.agenda.capacidad_manana if self.bloque == 'MANANA' else self.agenda.capacidad_tarde
            
            # Si no hay override manual, descontamos a nosotros mismos si ya estamos registrados
            if not hasattr(self.agenda, '_cupos_ocupados_manana_override') and not hasattr(self.agenda, '_cupos_ocupados_tarde_override'):
                existentes = Turno.objects.filter(agenda=self.agenda, bloque=self.bloque)
                if self.pk:
                    existentes = existentes.exclude(pk=self.pk)
                ocupados = existentes.count()

            if ocupados >= capacidad:
                raise ValidationError(f"La agenda para el bloque {self.bloque} está llena.")

        # 2. Validación de Transición de Estados y Reglas de Negocio
        original = None
        if self.pk:
            try:
                original = Turno.objects.get(pk=self.pk)
            except Turno.DoesNotExist:
                pass

        if original and original.estado in ['TERMINADO', 'REPROBADO', 'CANCELADO', 'NO_REALIZADA']:
            if self.estado != original.estado:
                # Permitir la transición de REPROBADO a TERMINADO para la subsanación en ventanilla
                if original.estado == 'REPROBADO' and self.estado == 'TERMINADO':
                    pass
                elif getattr(self, '_bypass_state_transitions', False):
                    pass
                else:
                    raise ValidationError(f"No se puede modificar un turno que ya se encuentra en estado terminal: {original.estado}.")

        if self.estado == 'EJECUTADA':
            if not self.inspector:
                raise ValidationError("No se puede iniciar una inspección sin un inspector asignado.")

        if self.estado == 'TERMINADO':
            if not self.numero_formulario:
                raise ValidationError("Un turno terminado requiere un número de formulario.")
            if not getattr(self, '_bypass_state_transitions', False):
                if original and original.estado == 'PENDIENTE':
                    raise ValidationError("No se puede pasar de PENDIENTE a TERMINADO directamente.")
                if not original:
                    raise ValidationError("No se puede crear un turno directamente en estado TERMINADO.")

        # 3. Validación de aprobación anual (Un local no puede agendar más si ya aprobó en el año natural actual)
        if not self.pk and self.establecimiento and self.agenda and self.agenda.fecha:
            año_agenda = self.agenda.fecha.year
            aprobado_este_año = Turno.objects.filter(
                establecimiento=self.establecimiento,
                estado='TERMINADO',
                agenda__fecha__year=año_agenda
            ).exists()
            if aprobado_este_año:
                raise ValidationError(f"El establecimiento '{self.establecimiento.nombre_comercial}' ya cuenta con una inspección aprobada (TERMINADA) para el año natural {año_agenda}.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

class Notificacion(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notificaciones')
    titulo = models.CharField(max_length=100)
    mensaje = models.TextField()
    tipo = models.CharField(max_length=20, default='INFO')
    link = models.CharField(max_length=255, null=True, blank=True)
    leido = models.BooleanField(default=False)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-fecha_creacion']

class PerfilUsuario(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='perfil')
    ruc = models.CharField(max_length=13, db_index=True)
    telefono = models.CharField(max_length=15, null=True, blank=True)
    fecha_ultima_actualizacion = models.DateField(null=True, blank=True)
    requiere_cambio_password = models.BooleanField(default=False)

class TasaPago(models.Model):
    tipo = models.ForeignKey(TipoEstablecimiento, on_delete=models.CASCADE)
    descripcion = models.CharField(max_length=255)
    valor = models.DecimalField(max_digits=6, decimal_places=2)
    orden = models.IntegerField(default=0)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

class RequisitoLegal(models.Model):
    seccion = models.CharField(max_length=3)
    titulo = models.CharField(max_length=200)
    contenido = models.TextField()
    es_obligatorio = models.BooleanField(default=True)
    orden = models.IntegerField(default=0)
    def __str__(self): return self.titulo

# ==============================================================================
#                                SIGNALS
# ==============================================================================
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.signals import user_logged_in

@receiver(post_save, sender=User)
def manejar_cambio_password(sender, instance, **kwargs):
    """
    Si el usuario cambia su contraseña y tiene el flag de 'requiere_cambio_password',
    lo limpiamos. (Nota: Esto es una simplificación, ya que post_save no nos dice
    si cambió el password específicamente, pero sirve si se usa junto con el middleware).
    """
    pass

# ==============================================================================
#                      TRACKING POR EVENTOS (LOGÍSTICA)
# ==============================================================================

class EventoInspeccion(models.Model):
    TIPOS_EVENTO = [
        ('ASIGNACION', 'Inspección Asignada'),
        ('DESPACHO', 'Inspector en Camino (En Ruta)'),
        ('ARRIBO', 'Inspector en el Sitio'),
        ('INICIO', 'Inicio de Inspección Técnica'),
        ('PAUSA', 'Inspección Pausada'),
        ('REANUDACION', 'Inspección Reanudada'),
        ('FINALIZACION', 'Inspección Finalizada'),
        ('SINCRONIZACION', 'Datos Sincronizados con Servidor'),
        ('REASIGNACION', 'Inspección Reasignada a otro compañero'),
    ]

    turno = models.ForeignKey(Turno, on_delete=models.CASCADE, related_name='eventos')
    inspector = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='eventos_registrados')
    
    tipo_evento = models.CharField(max_length=20, choices=TIPOS_EVENTO, db_index=True)
    fecha_evento = models.DateTimeField(db_index=True) # Se usa el tiempo del dispositivo para offline
    fecha_registro_servidor = models.DateTimeField(auto_now_add=True) # Cuándo llegó realmente al servidor
    
    # Geolocalización en el momento del evento
    latitud = models.DecimalField(max_digits=12, decimal_places=9, null=True, blank=True)
    longitud = models.DecimalField(max_digits=12, decimal_places=9, null=True, blank=True)
    
    # Datos adicionales (ej. motivo de pausa, nombre de quien recibe, etc.)
    metadata = models.JSONField(null=True, blank=True)
    
    class Meta:
        ordering = ['fecha_evento']
        verbose_name = 'Evento de Inspección'
        verbose_name_plural = 'Eventos de Inspección'

    def __str__(self):
        return f"{self.turno.id} - {self.tipo_evento} - {self.fecha_evento}"


# ==============================================================================
#                      PUNTOS DE REFERENCIA DINÁMICOS
# ==============================================================================

class PuntoReferencia(models.Model):
    SECTORES = [
        ('CENTRO', '🏢 SECTOR CENTRO (TULCÁN)'),
        ('NORTE', '🌳 SECTOR NORTE (TULCÁN)'),
        ('SUR', '🏟️ SECTOR SUR (TULCÁN)'),
        ('RURAL', '🌾 PARROQUIAS RURALES'),
    ]
    nombre = models.CharField(max_length=150, unique=True, verbose_name="Nombre del Punto")
    sector = models.CharField(max_length=15, choices=SECTORES, default='CENTRO', verbose_name="Sector")
    latitud = models.DecimalField(max_digits=12, decimal_places=9, verbose_name="Latitud")
    longitud = models.DecimalField(max_digits=12, decimal_places=9, verbose_name="Longitud")

    class Meta:
        verbose_name = "Punto de Referencia"
        verbose_name_plural = "Puntos de Referencia"
        ordering = ['sector', 'nombre']

    def __str__(self):
        return f"{self.nombre} ({self.get_sector_display()})"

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
    fecha = models.DateField(unique=True)
    parroquia_destino = models.CharField(max_length=50, choices=OPCIONES_PARROQUIA)
    capacidad_manana = models.PositiveIntegerField(default=5)
    capacidad_tarde = models.PositiveIntegerField(default=5)
    cupos_habilitados = models.BooleanField(default=True)
    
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
    establecimiento = models.ForeignKey(Establecimiento, on_delete=models.CASCADE)
    inspector = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    
    bloque = models.CharField(max_length=10, choices=BLOQUES)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE')
    
    telefono_contacto = models.CharField(max_length=15)
    referencia_ubicacion = models.CharField(max_length=255, null=True, blank=True)
    numero_formulario = models.CharField(max_length=50, null=True, blank=True)
    
    # NUEVOS CAMPOS DE AUDITORÍA
    fecha_creacion = models.DateTimeField(auto_now_add=True, null=True)
    fecha_finalizacion = models.DateTimeField(null=True, blank=True)
    
    reprogramacion_prioritaria = models.BooleanField(default=False)
    motivo_cancelacion = models.TextField(null=True, blank=True)
    hora_estimada = models.TimeField(null=True, blank=True) 
    observaciones = models.TextField(blank=True, null=True)
    
    def __str__(self):
        return f"{self.establecimiento.nombre_comercial} - {self.estado}"

class Notificacion(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notificaciones')
    titulo = models.CharField(max_length=100)
    mensaje = models.TextField()
    tipo = models.CharField(max_length=20, default='INFO')
    leido = models.BooleanField(default=False)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-fecha_creacion']

class PerfilUsuario(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='perfil')
    ruc = models.CharField(max_length=13)
    telefono = models.CharField(max_length=15, null=True, blank=True)
    fecha_ultima_actualizacion = models.DateField(null=True, blank=True)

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
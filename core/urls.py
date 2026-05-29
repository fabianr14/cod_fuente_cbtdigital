from django.urls import path
from django.views.generic import RedirectView
from django.contrib.auth import views as auth_views
from . import views
from django.urls import path, include 
from rest_framework import routers
from core.api import views as api_views
from rest_framework import permissions
from drf_yasg.views import get_schema_view
from drf_yasg import openapi

# Router Automático
router = routers.DefaultRouter()
router.register(r'turnos', api_views.TurnoViewSet, basename='turno')
router.register(r'locales', api_views.EstablecimientoViewSet, basename='local')
router.register(r'eventos', api_views.EventoInspeccionViewSet, basename='evento')

# Configuración Swagger (Documentación)
schema_view = get_schema_view(
   openapi.Info(
      title="API CBT Digital",
      default_version='v1',
      description="Interfaz de programación para integración con sistemas externos (Municipio, ECU911).",
      terms_of_service="https://cbtagendamiento.org/terms/",
      contact=openapi.Contact(email="tecnologia@bomberostulcan.gob.ec"),
      license=openapi.License(name="BSD License"),
   ),
   public=True,
   permission_classes=(permissions.IsAuthenticated,),
)


urlpatterns = [
    # ==========================================================================
    #                              RUTA RAÍZ (PORTADA)
    # ==========================================================================
    path('', views.landing_page, name='landing'),
    path('favicon.ico', views.favicon, name='favicon'),
    path('robots.txt', views.robots_txt, name='robots_txt'),
    path('sitemap.xml', views.sitemap_xml, name='sitemap_xml'),
    path('sw.js', views.service_worker, name='service_worker'),
    path('manifest.json', views.manifest, name='manifest'),

    # ==========================================================================
    #                        SISTEMA DE AUTENTICACIÓN (CLAVES)
    # ==========================================================================
    # Recuperación de Contraseña
    path('accounts/password_reset/', auth_views.PasswordResetView.as_view(template_name='registration/password_reset_form.html'), name='password_reset'),
    path('accounts/password_reset/done/', auth_views.PasswordResetDoneView.as_view(template_name='registration/password_reset_done.html'), name='password_reset_done'),
    path('accounts/reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='registration/password_reset_confirm.html'), name='password_reset_confirm'),
    path('accounts/reset/done/', auth_views.PasswordResetCompleteView.as_view(template_name='registration/password_reset_complete.html'), name='password_reset_complete'),
    
    path('accounts/password_change/', auth_views.PasswordChangeView.as_view(template_name='registration/password_change_form.html', success_url='/accounts/password_change/success/'), name='password_change'),
    path('accounts/password_change/success/', views.confirmar_cambio_password, name='password_change_success'),

    # ==========================================================================
    #                              PANEL DE COMANDO (STAFF)
    # ==========================================================================
    
    # Dashboard Principal
    path('panel-operativo/', views.dashboard_staff, name='dashboard_staff'),
    
    # Gestión de Turnos (Acciones del Flujo)
    path('turno/<int:turno_id>/<str:accion>/', views.gestionar_turno, name='gestionar_turno'),
    path('turno/finalizar/<int:turno_id>/', views.finalizar_turno, name='finalizar_turno'),
    path('turno/cancelar/<int:turno_id>/', views.cancelar_turno, name='cancelar_turno'),
    
    # Acciones de Campo (Nuevas)
    path('turno/ejecutar/<int:turno_id>/', views.marcar_ejecutada, name='marcar_ejecutada'),
    path('turno/ausente/<int:turno_id>/', views.reportar_ausencia, name='reportar_ausencia'),

    # Módulos de Gestión Staff
    path('panel-operativo/solicitudes/', views.solicitudes_pendientes, name='solicitudes_pendientes'),
    path('panel-operativo/inspecciones/', views.gestion_inspecciones, name='gestion_inspecciones'),
    path('panel-operativo/inspecciones/cancelar/', views.cancelar_inspeccion_staff, name='cancelar_inspeccion_staff'),
    path('panel-operativo/cierre/', views.cierre_inspecciones, name='cierre_inspecciones'),
    path('panel-operativo/cierre/revision-directa/', views.revision_ventanilla_directa, name='revision_ventanilla_directa'),
    path('panel-operativo/estadisticas/', views.estadisticas_globales, name='estadisticas_globales'),

    # Hoja de Ruta (Mapas y Tracking)
    path('panel-operativo/hoja-ruta/', views.hoja_ruta, name='hoja_ruta'),
    path('panel-operativo/mi-ruta/', views.mi_ruta_dia, name='mi_ruta'),
    path('panel-operativo/mi-ruta/inspeccionar/<int:turno_id>/', views.inspeccionar_movil, name='inspeccionar_movil'),

    # ==========================================================================
    #                            HERRAMIENTAS OPERATIVAS
    # ==========================================================================

    # 1. Alta de Contribuyente
    path('panel-operativo/alta/', views.alta_contribuyente, name='alta_contribuyente'),
    
    # 2. Gestión de Agenda
    path('panel-operativo/habilitar-agenda/', views.habilitar_agenda, name='habilitar_agenda'),
    path('panel-operativo/agenda/editar/<int:agenda_id>/', views.editar_agenda_detalle, name='editar_agenda'),

    # 3. Ventanilla
    path('panel-operativo/ventanilla/buscar/', views.buscar_local_presencial, name='buscar_local_presencial'),
    path('panel-operativo/ventanilla/agendar/<int:local_id>/', views.agendar_presencial_detalle, name='agendar_presencial_detalle'),

    # ==========================================================================
    #                          BASE DE DATOS Y CONFIGURACIÓN
    # ==========================================================================

    # 1. Directorio
    path('panel-operativo/local/<int:local_id>/', views.detalle_establecimiento, name='detalle_establecimiento'),

    # === GESTIÓN AVANZADA DE ESTABLECIMIENTOS ===
    path('panel-operativo/directorio/', views.directorio_establecimientos, name='directorio_establecimientos'),
    path('panel-operativo/directorio/carga-masiva/', views.carga_masiva_locales, name='carga_masiva_locales'),
    
    # Nueva Ruta: Eliminar Local
    path('panel-operativo/local/eliminar/<int:local_id>/', views.eliminar_establecimiento, name='eliminar_establecimiento'),
    
    # Nueva Ruta: Cambiar Propietario (Traspaso)
    path('panel-operativo/local/traspaso/<int:local_id>/', views.traspasar_establecimiento, name='traspaso_establecimiento'),
    
    # API Auxiliar para buscar personas en el modal de traspaso
    path('api/staff/buscar-persona/', views.api_buscar_persona_staff, name='api_buscar_persona_staff'),
    

    # 2. Informes
    path('panel-operativo/informes/', views.generar_informe_mensual, name='generar_informe_mensual'),
    path('panel-operativo/informes/excel/', views.exportar_excel_mensual, name='exportar_excel_mensual'),

    # 3. Configuración
    path('panel-operativo/tipos/', views.gestion_tipos, name='gestion_tipos'),
    path('panel-operativo/tipos/editar/<int:tipo_id>/', views.editar_tipo, name='editar_tipo'),
    path('panel-operativo/tipos/eliminar/<int:tipo_id>/', views.eliminar_tipo, name='eliminar_tipo'),
    
    # Gestión Documental
    path('panel-operativo/documentacion/', views.gestion_documentacion, name='gestion_documentacion'),
    path('panel-operativo/documentacion/eliminar/<str:tipo>/<int:id_obj>/', views.eliminar_documento, name='eliminar_documento'),

    # 4. Gestión de Usuarios y Logística
    path('panel-operativo/logistica/', views.gestion_logistica, name='gestion_logistica'),
    path('panel-operativo/telemetria/', views.consola_gps, name='consola_gps'),
    path('panel-operativo/logistica/asignar-manual/', views.asignar_inspector_manual, name='asignar_inspector_manual'),
    path('panel-operativo/logistica/asignar-lote/', views.asignar_lote_inspectores, name='asignar_lote_inspectores'),
    path('panel-operativo/logistica/auto-asignar/', views.auto_asignar_inspectores, name='auto_asignar_inspectores'),
    path('panel-operativo/usuarios/', views.gestion_usuarios, name='gestion_usuarios'),
    path('panel-operativo/usuarios/nuevo-inspector/', views.crear_inspector, name='crear_inspector'),
    path('panel-operativo/usuarios/detalle/<int:user_id>/', views.detalle_usuario, name='detalle_usuario'),
    path('panel-operativo/usuarios/editar/<int:user_id>/', views.editar_usuario, name='editar_usuario'),
    path('panel-operativo/usuarios/eliminar/<int:user_id>/', views.eliminar_usuario, name='eliminar_usuario'),
    path('panel-operativo/usuarios/rol/<int:user_id>/', views.cambiar_rol, name='cambiar_rol'),
    path('panel-operativo/usuarios/reset/<int:user_id>/', views.restablecer_password, name='restablecer_password'),

    # ==========================================================================
    #                                API INTERNA
    # ==========================================================================
    path('api/buscar-propietario/', views.api_buscar_propietario, name='api_buscar_propietario'),
    path('api/notificaciones/', views.api_mis_notificaciones, name='api_mis_notificaciones'),
    path('api/notificaciones/leer/<int:notificacion_id>/', views.api_marcar_leida, name='api_marcar_leida'),
    path('api/estadisticas/live/', views.api_estadisticas, name='api_estadisticas'),

    # ==========================================================================
    #                                PORTAL CIUDADANO
    # ==========================================================================
    path('portal/', views.home_ciudadano, name='home_ciudadano'),
    path('portal/registrar-email/', views.registrar_email, name='registrar_email'),
    path('portal/verificar-ubicacion/<int:local_id>/', views.verificar_ubicacion, name='verificar_ubicacion'),
    path('portal/local/<int:local_id>/', views.detalle_local_ciudadano, name='detalle_local_ciudadano'),
    path('portal/agendar/', views.agendar_turno, name='agendar_turno'),
    path('portal/mi-perfil/', views.mi_perfil, name='mi_perfil'),
    
    # Documentación Pública
    path('portal/docs/tasas/', views.ver_tasas_impuestos, name='ver_tasas_impuestos'),
    path('portal/docs/requisitos/', views.ver_guia_requisitos, name='ver_guia_requisitos'),

    path('api/v1/', include(router.urls)),
    path('api/docs/', schema_view.with_ui('swagger', cache_timeout=0), name='schema-swagger-ui'),

    
]
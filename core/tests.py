from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point

# Importamos los modelos de tu app 'core'
from core.models import PerfilUsuario, Establecimiento

class VistasCoreTest(TestCase):
    
    def setUp(self):
        """Preparamos los datos de prueba antes de ejecutar los tests"""
        self.client = Client()
        
        # 1. Creamos un ciudadano de prueba
        self.user = User.objects.create_user(
            username='0401234567', 
            password='password123', 
            first_name='Juan', 
            last_name='Perez'
        )
        
        # 2. Obtenemos el perfil (si se creó automático) o lo creamos, y le ponemos RUC
        self.perfil, created = PerfilUsuario.objects.get_or_create(user=self.user)
        self.perfil.ruc = '0401234567001'
        self.perfil.save()
        
        # 3. Le asignamos un local georreferenciado
        self.local = Establecimiento.objects.create(
            propietario=self.user,
            nombre_comercial="LOCAL DE PRUEBA CBT",
            parroquia='TULCAN_CENTRO',
            ubicacion=Point(-77.70, 0.82, srid=4326)
        )

    def test_api_buscar_propietario(self):
        """Verifica que la API devuelva los datos correctos en formato JSON"""
        # Autenticar ciudadano
        self.client.login(username='0401234567', password='password123')
        
        # Hacemos la petición GET simulando la búsqueda por cédula
        response = self.client.get(reverse('api_buscar_propietario'), {'cedula': '0401234567'})
        
        # Validamos que responda con éxito (HTTP 200)
        self.assertEqual(response.status_code, 200)
        
        # Convertimos la respuesta a diccionario
        data = response.json()
        
        # Validamos que los datos sean exactamente los que creamos en setUp
        self.assertTrue(data['existe'])
        self.assertEqual(data['ruc'], '0401234567001')
        self.assertEqual(data['first_name'], 'Juan')
        self.assertEqual(data['locales'][0]['nombre_comercial'], "LOCAL DE PRUEBA CBT")

    def test_dashboard_staff_protegido(self):
        """Verifica que un ciudadano normal no pueda entrar al dashboard operativo"""
        # Iniciamos sesión como el ciudadano normal
        self.client.login(username='0401234567', password='password123')
        
        # Intentamos entrar al dashboard del staff
        response = self.client.get(reverse('dashboard_staff'))
        
        # Como no es staff, Django debe bloquearlo y redirigirlo (HTTP 302)
        self.assertEqual(response.status_code, 302)
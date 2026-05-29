from django.db import migrations

def seed_puntos_referencia(apps, schema_editor):
    PuntoReferencia = apps.get_model('core', 'PuntoReferencia')
    
    hitos = [
        # SECTOR CENTRO
        {"nombre": "Parque Ayora", "sector": "CENTRO", "latitud": 0.8142, "longitud": -77.7175},
        {"nombre": "Parque Central (Municipio)", "sector": "CENTRO", "latitud": 0.8118, "longitud": -77.7180},
        {"nombre": "Catedral de Tulcán", "sector": "CENTRO", "latitud": 0.8115, "longitud": -77.7183},
        {"nombre": "Cementerio de Tulcán (José María Azael Franco)", "sector": "CENTRO", "latitud": 0.8135, "longitud": -77.7215},
        {"nombre": "Mercado Central", "sector": "CENTRO", "latitud": 0.8105, "longitud": -77.7190},
        
        # SECTOR NORTE
        {"nombre": "Parque El Ocho", "sector": "NORTE", "latitud": 0.8235, "longitud": -77.7135},
        {"nombre": "Terminal Terrestre de Tulcán", "sector": "NORTE", "latitud": 0.8258, "longitud": -77.7171},
        {"nombre": "Universidad Politécnica Estatal del Carchi (UPEC)", "sector": "NORTE", "latitud": 0.8302, "longitud": -77.7161},
        {"nombre": "Hospital Luis G. Dávila", "sector": "NORTE", "latitud": 0.8290, "longitud": -77.7105},
        
        # SECTOR SUR
        {"nombre": "Parque del Civismo", "sector": "SUR", "latitud": 0.8035, "longitud": -77.7185},
        {"nombre": "Redondel del Minguero (Entrada Sur)", "sector": "SUR", "latitud": 0.7970, "longitud": -77.7165},
        {"nombre": "Estadio Olímpico de Tulcán", "sector": "SUR", "latitud": 0.8055, "longitud": -77.7198},
        
        # PARROQUIAS RURALES
        {"nombre": "Julio Andrade (Centro)", "sector": "RURAL", "latitud": 0.6558, "longitud": -77.7258},
        {"nombre": "Tufiño (Centro)", "sector": "RURAL", "latitud": 0.8030, "longitud": -77.8580},
        {"nombre": "Urbina (Centro)", "sector": "RURAL", "latitud": 0.8180, "longitud": -77.7780},
        {"nombre": "Santa Martha de Cuba", "sector": "RURAL", "latitud": 0.6120, "longitud": -77.7100},
        {"nombre": "El Chical (Centro)", "sector": "RURAL", "latitud": 0.9230, "longitud": -78.1880},
        {"nombre": "Maldonado (Centro)", "sector": "RURAL", "latitud": 0.9080, "longitud": -78.1060},
    ]
    
    for hito in hitos:
        PuntoReferencia.objects.get_or_create(
            nombre=hito["nombre"],
            defaults={
                "sector": hito["sector"],
                "latitud": hito["latitud"],
                "longitud": hito["longitud"]
            }
        )

def remove_puntos_referencia(apps, schema_editor):
    PuntoReferencia = apps.get_model('core', 'PuntoReferencia')
    PuntoReferencia.objects.all().delete()

class Migration(migrations.Migration):

    dependencies = [
        ('core', '0008_puntoreferencia'),
    ]

    operations = [
        migrations.RunPython(seed_puntos_referencia, reverse_code=remove_puntos_referencia),
    ]

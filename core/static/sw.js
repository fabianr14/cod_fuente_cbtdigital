// ============================================================
//  CBT Digital - Service Worker v9
//  Estrategia dual: Cache-First para rutas de campo del inspector
//  + Network-First para el resto de la aplicación
// ============================================================

const CACHE_NAME = 'cbt-portal-v10';

// Recursos estáticos: siempre se precachean en la instalación
const STATIC_ASSETS = [
    '/static/css/tailwind_prod_v1.css',
    '/static/img/logo_cbt.png',
    '/static/img/icon-192.png',
    '/static/img/icon-512.png',
    'https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css',
    'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap',
    '/static/js/leaflet.1.9.4.min.js',
    '/static/css/leaflet.1.9.4.min.css',
    '/static/img/marker-icon-2x-red.png',
    '/static/img/marker-shadow.png',
    '/static/js/chart.4.4.7.min.js',
    '/static/css/leaflet-routing-machine.3.2.12.min.css',
    '/static/js/leaflet-routing-machine.3.2.12.min.js',
    '/static/img/marker-icon-2x-black.png',
    'https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js'
];

// Rutas de campo que deben funcionar 100% offline (Cache-First)
// El inspector no puede perder acceso a estas páginas sin señal
const FIELD_ROUTES = [
    '/panel-operativo/mi-ruta/',
    '/panel-operativo/mi-ruta/inspeccionar/',
];

// ============================================================
//  INSTALACIÓN: cachear todos los activos estáticos
// ============================================================
self.addEventListener('install', event => {
    event.waitUntil(
        caches.open(CACHE_NAME)
            .then(cache => {
                // Cachear estáticos. Si alguno falla, continuar igual.
                return Promise.allSettled(
                    STATIC_ASSETS.map(url => cache.add(url).catch(e => console.warn('SW: no se pudo cachear', url, e)))
                );
            })
            .then(() => self.skipWaiting())
    );
});

// ============================================================
//  ACTIVACIÓN: limpiar versiones obsoletas
// ============================================================
self.addEventListener('activate', event => {
    event.waitUntil(
        caches.keys().then(keys => {
            return Promise.all(
                keys.map(key => {
                    if (key !== CACHE_NAME) {
                        console.log('SW: eliminando caché obsoleta:', key);
                        return caches.delete(key);
                    }
                })
            );
        }).then(() => self.clients.claim())
    );
});

// ============================================================
//  FETCH: estrategia diferenciada por tipo de recurso
// ============================================================
self.addEventListener('fetch', event => {
    const url = new URL(event.request.url);

    // ── 1. Ignorar peticiones no-GET (POST, PATCH, etc.) ──────
    if (event.request.method !== 'GET') return;

    // ── 2. Ignorar APIs de tiempo real (geolocalización, admin) ──
    if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/admin/')) {
        return;
    }

    // ── 3. Recursos de Mapas (Tiles) → Cache-First con caché dedicado ────────────
    if (url.hostname === 'basemaps.cartocdn.com' || url.hostname === 'tile.openstreetmap.org') {
        event.respondWith(
            caches.match(event.request).then(cached => {
                if (cached) return cached;
                return fetch(event.request).then(response => {
                    if (response && response.status === 200) {
                        const clone = response.clone();
                        caches.open('cbt-maps-tiles').then(c => c.put(event.request, clone));
                    }
                    return response;
                }).catch(() => caches.match(event.request));
            })
        );
        return;
    }

    // ── 4. Recursos estáticos → Cache-First ───────────────────
    if (url.pathname.startsWith('/static/') || url.origin !== self.location.origin) {
        event.respondWith(
            caches.match(event.request).then(cached => {
                if (cached) return cached;
                return fetch(event.request).then(response => {
                    if (response && response.status === 200) {
                        const clone = response.clone();
                        caches.open(CACHE_NAME).then(c => c.put(event.request, clone));
                    }
                    return response;
                }).catch(() => caches.match(event.request));
            })
        );
        return;
    }

    // ── 4. Rutas de campo del inspector → Network-First, siempre cachear ──
    // Si falla la red se sirve desde caché. Crítico para modo rural.
    const isFieldRoute = FIELD_ROUTES.some(r => url.pathname.startsWith(r));

    event.respondWith(
        fetch(event.request, { credentials: 'include' })
            .then(response => {
                // Cachear cualquier respuesta exitosa (incluyendo redirecciones)
                if (response && (response.status === 200 || response.type === 'opaqueredirect')) {
                    const clone = response.clone();
                    caches.open(CACHE_NAME).then(c => {
                        c.put(event.request, clone);
                        console.log('SW: cacheada ruta:', url.pathname);
                    });
                }
                return response;
            })
            .catch(() => {
                // Sin red → servir desde caché
                return caches.match(event.request).then(cached => {
                    if (cached) {
                        console.log('SW: sirviendo desde caché offline:', url.pathname);
                        return cached;
                    }
                    // Última opción: página de sin conexión genérica
                    console.warn('SW: recurso no disponible offline:', url.pathname);
                    return new Response(
                        `<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Sin Conexión - CBT Digital</title>
    <style>
        body { font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; 
               display: flex; align-items: center; justify-content: center; min-height: 100vh; 
               margin: 0; flex-direction: column; text-align: center; padding: 2rem; }
        h1 { font-size: 1.5rem; font-weight: 900; margin-bottom: 0.5rem; }
        p  { color: #94a3b8; font-size: 0.875rem; }
        a  { margin-top: 1.5rem; display: inline-block; background: #dc2626; color: white; 
             padding: 0.75rem 2rem; border-radius: 1rem; font-weight: 700; text-decoration: none; }
    </style>
</head>
<body>
    <div style="font-size:4rem; margin-bottom:1rem;">🚒</div>
    <h1>Sin Señal de Red</h1>
    <p>Esta página no fue precargada para modo offline.<br>
       Regrese a la hoja de ruta para continuar sus inspecciones.</p>
    <a href="/panel-operativo/mi-ruta/">← Volver a Mi Ruta</a>
</body>
</html>`,
                        { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } }
                    );
                });
            })
    );
});

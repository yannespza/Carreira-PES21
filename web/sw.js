// App de Carreira PES 21 — service worker (4.29): o app sempre busca a versão nova no PC; se o PC estiver
// desligado ou fora da rede, mostra um aviso em vez da tela de erro do navegador.
const CACHE = 'carreira-v1';
const OFFLINE = '/offline.html';
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll([OFFLINE, '/icone-192.png'])).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => { e.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;          // dados e imagens: direto do PC
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE)));
});

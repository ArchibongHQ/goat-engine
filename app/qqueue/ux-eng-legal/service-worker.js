// Q86 service worker placeholder. Money, auth and chat: network only.
const CACHE="goat-shell-v1";
self.addEventListener("install",e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(["/","/tokens.css"])));});
self.addEventListener("fetch",e=>{const u=new URL(e.request.url);
 if(/\/api\/(payments|auth|chat)/.test(u.pathname))return; // network only
 e.respondWith(fetch(e.request).catch(()=>caches.match(e.request)));});

// Personal responses and device credentials never enter Cache Storage.
const cache = "pip-phone-shell-v4";
const shell = ["/","/pip-theme.css","/phone.css","/phone.js","/manifest.webmanifest","/sprout.png"];
self.addEventListener("install", event => event.waitUntil(caches.open(cache).then(c => c.addAll(shell))));
self.addEventListener("activate", event => event.waitUntil(
  Promise.all(["pip-phone-shell-v1","pip-phone-shell-v2","pip-phone-shell-v3"].map(name => caches.delete(name))).then(() => self.clients.claim())
));
self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method === "GET" && url.origin === self.location.origin && shell.includes(url.pathname)) {
    event.respondWith(fetch(event.request).catch(() => caches.match(url.pathname)));
  }
});

// Minimal service worker so SaySure can be installed as a PWA.
// It does not cache documents: agreements stay in the temporary session only.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});

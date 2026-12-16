/* Service Worker COTES·LAB — Réception des notifications Web Push (Chrome Android / Desktop / iOS PWA). */
"use strict";

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let payload = {};
  if (event.data) {
    try {
      payload = event.data.json();
    } catch (_) {
      payload = {
        title: "COTES·LAB · Nouveau pari",
        body: event.data.text(),
      };
    }
  }

  const title = String(payload.title || "COTES·LAB · Nouveau pari détecté");
  const targetUrl = String(payload.url || "./#/opportunites");
  const options = {
    body: String(payload.body || "Ouvre COTES·LAB pour voir le détail du pari."),
    icon: "./icon-192.png",
    badge: "./badge-96.png",
    tag: String(payload.tag || "cotes-lab-alert"),
    renotify: true,
    vibrate: [140, 60, 140],
    data: { url: targetUrl },
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetUrl = (event.notification && event.notification.data && event.notification.data.url) || "./#/opportunites";

  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clientsList) => {
      for (let i = 0; i < clientsList.length; i += 1) {
        const client = clientsList[i];
        if (client.url && client.url.indexOf("/cotes-lab") !== -1 && "focus" in client) {
          if (typeof client.navigate === "function") {
            return client.navigate(targetUrl).then(() => client.focus()).catch(() => client.focus());
          }
          return client.focus();
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetUrl);
      }
      return undefined;
    })
  );
});

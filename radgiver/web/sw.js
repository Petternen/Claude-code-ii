"use strict";
self.addEventListener("push", e => {
  const d = e.data ? e.data.json() : {tittel: "Porteføljen din", tekst: "Du har et nytt varsel"};
  e.waitUntil(self.registration.showNotification(d.tittel, {body: d.tekst, icon: "/ikon-180.png", tag: "radgiver"}));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(clients.matchAll({type: "window"}).then(v => v.length ? v[0].focus() : clients.openWindow("/#rapport")));
});

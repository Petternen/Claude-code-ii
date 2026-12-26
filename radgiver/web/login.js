"use strict";
document.getElementById("login").addEventListener("submit", async e => {
  e.preventDefault();
  const feil = document.getElementById("feil"); feil.textContent = "";
  try {
    const r = await fetch("/api/logginn", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({passord: document.getElementById("passord").value})});
    if (r.ok) return location.replace("/");
    feil.textContent = (await r.json()).feil;
  } catch { feil.textContent = "Får ikke kontakt. Prøv igjen"; }
});

"use strict";
(async () => {
  const list = document.getElementById("status");
  try {
    const parts = await (await api("/api/status/")).json();
    list.replaceChildren(...parts.map((part) => el("li", {},
      el("div", { class: "grow" }, el("div", {}, part.name), el("div", { class: "muted small text-break" }, part.detail)),
      el("span", { class: `tag ${part.ok ? "good" : "bad"}` }, part.ok ? "Ready" : "Not ready"))));
  } catch (error) {
    list.replaceChildren(el("li", {}, error.message));
  }
})();

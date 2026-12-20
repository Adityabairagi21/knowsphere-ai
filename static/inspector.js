"use strict";
(() => {
  const box = document.getElementById("result");
  const button = document.getElementById("search-button");

  function hit(c, limit) {
    const percent = (value) => `${Math.max(0, Math.min(100, value * 100))}%`;
    return el("div", { class: `hit ${c.selected ? "" : "dropped"}` },
      el("div", { class: "hit-head" },
        el("span", { class: `tag ${c.selected ? "good" : ""}` }, c.selected ? "Used" : "Not used"),
        el("strong", { class: "text-break fw-semibold" }, c.filename), el("span", { class: "muted" }, c.location),
        el("span", { class: "ms-sm-auto d-flex align-items-center gap-2 num small" }, el("span", { class: "meter", "aria-hidden": "true" }, el("span", { style: `width:${percent(c.similarity)}` }), limit !== null && el("i", { style: `left:${percent(limit)}` })), `similarity ${c.similarity.toFixed(3)}`)),
      el("div", { class: "small muted mt-1" }, [c.reason, c.keyword_score ? `keyword score ${c.keyword_score.toFixed(1)}` : "", `chunk ${c.chunk_id.split(":").pop()}`].filter(Boolean).join(" · ")),
      c.flagged_lines ? el("div", { class: "small mt-1", style: "color:var(--warn)" }, `${c.flagged_lines} line(s) looked like instructions to the assistant and were removed before the model read this passage.`) : null,
      c.text ? el("details", { class: "mt-1 small" }, el("summary", {}, "Show the passage"), el("div", { class: "excerpt" }, c.text)) : el("div", { class: "small mt-1" }, c.deleted ? "The document was deleted." : ""));
  }

  function draw(data) {
    const used = data.candidates.filter((c) => c.selected).length;
    const limit = data.threshold ?? null;
    const facts = [["Question", data.question], ["Searched for", data.queries.join(" | ") || data.processed], ["Result", data.status || null], ["Search time", `${data.seconds} s`]];
    box.replaceChildren(
      el("section", { class: "panel mb-4" }, ...facts.filter(([, v]) => v).map(([k, v]) => el("div", { class: "setting" , style: "grid-template-columns:130px minmax(0,1fr)" }, el("span", { class: "muted" }, k), el("span", { class: "text-break" }, v)))),
      el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Passages"), el("span", { class: "muted small" }, data.candidates.length ? `${used} used of ${data.total ?? data.candidates.length} found` : "")),
        ...(data.candidates.length ? data.candidates.map((c) => hit(c, limit)) : [el("div", { class: "empty" }, "There are no indexed documents to search.")])));
  }

  document.getElementById("search").addEventListener("submit", async (event) => {
    event.preventDefault();
    button.disabled = true;
    try {
      draw(await (await api("/api/search/", { method: "POST", json: { question: document.getElementById("query").value } })).json());
    } catch (error) {
      box.replaceChildren(notice(error.message));
    }
    button.disabled = false;
  });
  const saved = document.getElementById("log-data");
  if (saved) draw(JSON.parse(saved.textContent));
})();

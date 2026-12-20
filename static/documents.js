"use strict";
(() => {
  const list = document.getElementById("documents");
  const input = document.getElementById("files");
  const drop = document.getElementById("drop");
  const problems = document.getElementById("problems");
  const reindexAll = document.getElementById("reindex-all");
  const uploading = new Map();
  let documents = [];
  let timer = null;

  const TONE = { ready: "good", failed: "bad", queued: "busy", processing: "busy" };
  const size = (bytes) => bytes < 1048576 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
  const day = (value) => new Date(value).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const fail = (name, text) => problems.append(notice(name ? `${name}: ${text}` : text));

  function row(doc) {
    const busy = doc.status === "queued" || doc.status === "processing";
    const meta = [size(doc.size), doc.page_count && plural(doc.page_count, "page"), doc.status === "ready" && plural(doc.chunk_count, "chunk"), `Uploaded ${day(doc.uploaded_at)}`];
    return el("li", {},
      el("span", { class: "filetype", "aria-hidden": "true" }, doc.file_type.toUpperCase()),
      el("div", { class: "grow" },
        el("a", { class: "text-reset d-block text-break", href: `/documents/${doc.id}/file/`, target: "_blank", rel: "noopener" }, doc.filename),
        el("div", { class: "doc-meta" }, ...meta.filter(Boolean).map((text) => el("span", {}, text))),
        doc.error && el("div", { class: "field-error" }, doc.error),
        ...doc.warnings.map((text) => el("div", { class: "small", style: "color:var(--warn)" }, text)),
        doc.outdated && el("div", { class: "small", style: "color:var(--warn)" }, "Uses the old chunk settings")),
      el("span", { class: `tag ${TONE[doc.status]}` }, doc.status_text),
      el("div", { class: "d-flex" },
        el("button", { class: "icon-btn", disabled: busy, "aria-label": `Re-index ${doc.filename}`, title: "Re-index", onclick: () => reindex(doc) }, icon("arrow-repeat")),
        el("button", { class: "icon-btn danger", "aria-label": `Delete ${doc.filename}`, title: "Delete", onclick: () => remove(doc) }, icon("trash3"))));
  }

  function draw() {
    const waiting = [...uploading.values()].map((name) => el("li", {},
      el("span", { class: "filetype" }, name.split(".").pop().slice(0, 4).toUpperCase()), el("div", { class: "grow text-break" }, name), el("span", { class: "tag busy" }, "Uploading")));
    if (!documents.length && !waiting.length) {
      list.replaceChildren(el("li", { class: "d-block empty" }, el("h2", {}, "No documents yet"), el("p", { class: "mb-0" }, "Upload a file above. It is ready for questions as soon as it has been read and indexed.")));
    } else {
      list.replaceChildren(...waiting, ...documents.map(row));
    }
    reindexAll.hidden = !documents.length;
    document.getElementById("outdated").hidden = !documents.some((doc) => doc.outdated);
  }

  async function load() {
    clearTimeout(timer);
    try {
      documents = await (await api("/api/documents/")).json();
      draw();
    } catch (error) {
      if (!documents.length) list.replaceChildren(el("li", {}, error.message));
    }
    if (documents.some((doc) => doc.status === "queued" || doc.status === "processing")) timer = setTimeout(load, 1500);
  }

  async function upload(files) {
    problems.replaceChildren();
    const limit = Number(input.dataset.max);
    await Promise.all([...files].map(async (file) => {
      if (!/\.(pdf|docx|txt)$/i.test(file.name)) return fail(file.name, "This file type is not supported. Upload a PDF, DOCX or TXT file.");
      if (file.size > limit * 1048576) return fail(file.name, `The file is larger than ${limit} MB.`);
      const key = Symbol(file.name);
      uploading.set(key, file.name);
      draw();
      const body = new FormData();
      body.append("file", file);
      try {
        await api("/api/documents/", { method: "POST", body });
      } catch (error) {
        fail(file.name, error.message);
      }
      uploading.delete(key);
    }));
    load();
  }

  async function reindex(doc) {
    try { await api(`/api/documents/${doc.id}/reindex/`, { method: "POST" }); } catch (error) { fail(doc.filename, error.message); }
    load();
  }

  async function remove(doc) {
    if (!await confirmAction("Delete this document?", `“${doc.filename}” and its index are deleted. Old answers stay, but their source text is removed.`, "Delete")) return;
    try { await api(`/api/documents/${doc.id}/`, { method: "DELETE" }); } catch (error) { fail(doc.filename, error.message); }
    load();
  }

  input.addEventListener("change", () => { upload(input.files); input.value = ""; });
  ["dragenter", "dragover"].forEach((name) => drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((name) => drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (event) => upload(event.dataTransfer.files));
  reindexAll.addEventListener("click", async () => {
    try { await api("/api/documents/reindex/", { method: "POST" }); } catch (error) { fail("", error.message); }
    load();
  });
  load();
})();

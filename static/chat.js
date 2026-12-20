"use strict";
(() => {
  const data = JSON.parse(document.getElementById("chat-data").textContent);
  const messages = document.getElementById("messages");
  const scroll = document.getElementById("scroll");
  const form = document.getElementById("ask");
  const question = document.getElementById("question");
  const send = document.getElementById("send");
  const scope = document.getElementById("scope");
  const conversations = document.getElementById("conversations");
  const history = document.getElementById("history");
  const historyButton = document.getElementById("history-button");
  let conversation = data.conversation;
  let running = null;

  const STAGES = { searching: "Searching your documents", reading: "Reading the passages", checking: "Checking the answer against the sources" };
  const LABELS = { answered: ["good", "Found in your documents"], partial: ["warn", "Only partly in your documents"], conflict: ["warn", "Your documents disagree"], clarify: ["", "More detail needed"], refused: ["", "Not in your documents"], error: ["bad", "Not answered"] };

  /* Bold text and citation numbers inside one line. Everything else is plain text. */
  function inline(text, onCite) {
    return text.split(/(\*\*[^*]+\*\*|\[\d{1,2}\])/g).filter(Boolean).map((part) => {
      const cite = part.match(/^\[(\d+)\]$/);
      if (cite) return onCite ? el("button", { type: "button", class: "cite", "aria-label": `Show source ${cite[1]}`, onclick: () => onCite(Number(cite[1])) }, cite[1]) : "";
      return part.startsWith("**") && part.endsWith("**") && part.length > 4 ? el("strong", {}, part.slice(2, -2)) : part;
    });
  }

  function paragraphs(text, onCite) {
    const nodes = [];
    let list = null;
    for (const line of text.split("\n").map((l) => l.trim())) {
      const item = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)/);
      if (item) {
        if (!list) nodes.push(list = el("ul"));
        list.append(el("li", {}, ...inline(item[1], onCite)));
      } else {
        list = null;
        if (line) nodes.push(el("p", {}, ...inline(line, onCite)));
      }
    }
    return nodes;
  }

  function source(c) {
    const link = c.document && el("a", { href: `/documents/${c.document}/file/${c.page ? `#page=${c.page}` : ""}`, target: "_blank", rel: "noopener", class: "btn btn-quiet btn-sm" },
      c.page ? `Open page ${c.page}` : "Open the document", icon("box-arrow-up-right"));
    return el("details", { class: "source", "data-number": c.number },
      el("summary", {}, el("span", { class: "n" }, c.number),
        el("div", { class: "flex-grow-1 overflow-hidden" }, el("div", { class: "cut" }, c.filename), el("div", { class: "muted small cut" }, `${c.location}, relevance ${Math.round(c.similarity * 100)}%`)),
        el("span", { class: "chev d-flex" }, icon("chevron-down"))),
      el("div", { class: "source-body" }, c.excerpt ? el("div", { class: "excerpt", tabindex: "0" }, c.excerpt) : el("p", { class: "muted" }, "This document was deleted, so its text is no longer available."), link));
  }

  function fillReply(box, m) {
    const open = (number) => {
      const target = box.querySelector(`.source[data-number="${number}"]`);
      if (!target) return;
      box.querySelectorAll(".source.lit").forEach((s) => s.classList.remove("lit"));
      target.open = true;
      target.classList.add("lit");
      target.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      target.querySelector("summary").focus({ preventScroll: true });
    };
    const [tone, label] = LABELS[m.status] || ["", ""];
    box.className = `reply ${m.status}`;
    box.replaceChildren(...[
      el("div", { class: "reply-text" }, ...paragraphs(m.content, open)),
      m.citations.length ? el("div", { class: "sources" }, el("h3", {}, m.citations.length === 1 ? "Source" : "Sources"), ...m.citations.map(source)) : null,
      el("div", { class: "reply-foot small muted" }, el("span", { class: `tag ${tone}`, title: m.checks.join("\n") }, label), m.seconds ? el("span", { class: "num" }, `${m.seconds} s`) : null,
        m.log && m.status !== "error" ? el("a", { href: `/inspector/?log=${m.log}` }, "See how it was found") : null),
    ].filter(Boolean));
  }

  function addQuestion(text) {
    document.getElementById("starter")?.remove();
    messages.append(el("div", { class: "question" }, text));
  }

  const nearBottom = () => scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 120;
  const toBottom = () => { scroll.scrollTop = scroll.scrollHeight; };

  function grow() {
    question.style.height = "auto";
    question.style.height = `${question.scrollHeight}px`;
  }

  function setRunning(controller) {
    running = controller;
    send.replaceChildren(icon(controller ? "stop-fill" : "arrow-up"));
    send.setAttribute("aria-label", controller ? "Stop" : "Send");
  }

  function addConversation(id, title) {
    document.getElementById("no-conversations").hidden = true;
    conversations.querySelector(`li[data-id="${id}"]`)?.remove();
    conversations.querySelector("[aria-current]")?.removeAttribute("aria-current");
    conversations.prepend(el("li", { "data-id": id }, el("a", { class: "cut", href: `/chat/${id}/`, "aria-current": "page" }, title),
      el("button", { class: "icon-btn danger", "data-delete": id, "aria-label": `Delete the conversation ${title}` }, icon("trash3"))));
  }

  async function ask(text) {
    addQuestion(text);
    const stage = el("div", { class: "stage", role: "status" }, STAGES.searching);
    const draft = el("div", { class: "reply-text draft" });
    const box = el("article", { class: "reply" }, draft, stage);
    messages.append(box);
    toBottom();
    const controller = new AbortController();
    setRunning(controller);
    let answer = "";
    let finished = false;
    const handle = (event) => {
      const follow = nearBottom();
      if (event.type === "start") {
        if (!conversation) window.history.replaceState(null, "", `/chat/${event.conversation}/`);
        conversation = event.conversation;
        addConversation(event.conversation, event.title);
      } else if (event.type === "stage") {
        stage.textContent = STAGES[event.value];
      } else if (event.type === "token") {
        answer += event.value;
        draft.replaceChildren(...paragraphs(answer, null));
      } else if (event.type === "answer") {
        finished = true;
        fillReply(box, event.message);
      }
      if (follow) toBottom();
    };
    try {
      const documents = [...scope.querySelectorAll("input:checked")].map((i) => i.value);
      const response = await api("/api/ask/", { method: "POST", signal: controller.signal, json: { question: text, conversation, ...(documents.length && { documents }) } });
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let rest = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const lines = (rest + value).split("\n");
        rest = lines.pop();
        lines.filter(Boolean).forEach((line) => handle(JSON.parse(line)));
      }
      if (!finished) throw new Error("The connection was lost before the answer was complete. Try again.");
    } catch (error) {
      const text = error.name === "AbortError" ? "The answer was stopped before it was complete." : error instanceof TypeError ? OFFLINE : error.message;
      fillReply(box, { status: "error", content: text, citations: [], checks: [], log: null });
    }
    setRunning(null);
    question.focus();
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (running) return running.abort();
    const text = question.value.trim();
    if (!text) return;
    question.value = "";
    grow();
    ask(text);
  });
  question.addEventListener("input", grow);
  question.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!running) form.requestSubmit();
    }
  });
  scope.addEventListener("change", () => {
    const chosen = [...scope.querySelectorAll("input:checked")];
    document.getElementById("scope-text").textContent = chosen.length === 0 ? "All documents" : chosen.length === 1 ? chosen[0].dataset.name : `${chosen.length} documents`;
  });
  conversations.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-delete]");
    if (!button) return;
    const id = button.dataset.delete;
    if (!await confirmAction("Delete this conversation?", "All its questions and answers are deleted.", "Delete")) return;
    try {
      await api(`/api/conversations/${id}/`, { method: "DELETE" });
      if (Number(id) === conversation) location.assign("/chat/");
      else button.closest("li").remove();
    } catch (error) {
      messages.append(notice(error.message));
      toBottom();
    }
  });
  historyButton.addEventListener("click", () => historyButton.setAttribute("aria-expanded", history.classList.toggle("open")));

  for (const m of data.messages) {
    if (m.role === "user") addQuestion(m.content);
    else { const box = el("article", { class: "reply" }); messages.append(box); fillReply(box, m); }
  }
  toBottom();
  if (matchMedia("(min-width: 992px)").matches && !question.disabled) question.focus();
})();

"use strict";

/* Small helpers used by every page. Text from documents or the model is only ever added as text, never as HTML. */
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `${document.body.dataset.icons}#${name}`);
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

const OFFLINE = "The server cannot be reached. Check that it is running and try again.";

async function api(url, options = {}) {
  const headers = { "X-CSRFToken": document.body.dataset.csrf, ...options.headers };
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.json);
  }
  let response;
  try {
    response = await fetch(url, { ...options, headers });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error(OFFLINE);
  }
  if (response.ok) return response;
  if (response.status === 401 || response.status === 403) throw new Error("You are signed out. Reload the page and sign in again.");
  if (response.status === 429) throw new Error("Too many requests. Wait a minute and try again.");
  if (response.status === 413) throw new Error("The file is too large.");
  const data = await response.json().catch(() => ({}));
  throw new Error(data.error || "Something went wrong. Try again.");
}

function notice(text, kind = "bad") {
  return el("div", { class: `notice ${kind}` }, icon("exclamation-triangle"), el("div", {}, text));
}

/* Ask before something is deleted. Resolves to true or false. */
function confirmAction(title, text, action) {
  const box = document.getElementById("confirm");
  document.getElementById("confirm-title").textContent = title;
  document.getElementById("confirm-text").textContent = text;
  const yes = document.getElementById("confirm-yes");
  yes.textContent = action;
  const modal = bootstrap.Modal.getOrCreateInstance(box);
  return new Promise((resolve) => {
    let answer = false;
    yes.onclick = () => { answer = true; modal.hide(); };
    box.addEventListener("hidden.bs.modal", () => resolve(answer), { once: true });
    modal.show();
  });
}

(() => {
  const button = document.getElementById("menu-button");
  if (button) {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("backdrop");
    const toggle = (open) => {
      sidebar.classList.toggle("open", open);
      backdrop.hidden = !open;
      button.setAttribute("aria-expanded", open);
      if (open) sidebar.querySelector("nav a").focus();
    };
    button.addEventListener("click", () => toggle(!sidebar.classList.contains("open")));
    backdrop.addEventListener("click", () => toggle(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && sidebar.classList.contains("open")) { toggle(false); button.focus(); }
    });
  }
  /* Django writes plain inputs. Give them the Bootstrap look. */
  document.querySelectorAll(".auth-fields input, .settings-form input, .settings-form select").forEach((field) => {
    if (field.type === "hidden") return;
    field.classList.add(field.type === "checkbox" ? "form-check-input" : field.tagName === "SELECT" ? "form-select" : "form-control");
    if (field.type === "checkbox") field.setAttribute("role", "switch");
  });
})();

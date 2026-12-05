// WFHeaven demo: the upload and feedback screens (Phase 1).
// Everything from the server is shown with textContent, never as HTML.
"use strict";

const MAX_BYTES = 5 * 1024 * 1024;
const TYPES = [".pdf", ".docx", ".txt"];

// Messages for each error code the Worker returns (src/index.ts).
const ERRORS = {
  paused: "The demo is paused right now. Try again later.",
  consent: "Tick the box to agree before you continue.",
  no_file: "Choose your CV first.",
  file_type: "Use a PDF, Word (.docx) or text file.",
  too_large: "Your CV is larger than 5 MB.",
  unreadable: "This file couldn't be read. Try a PDF or a text copy.",
  bot: "The bot check didn't pass. Wait a moment and try again.",
  invite: "This invite link has expired or has been used 3 times. Ask Gergely for a new one.",
  daily: "The demo has reached today's limit. Try again tomorrow.",
  ip: "The demo has reached today's limit. Try again tomorrow.",
  refusal: "Claude couldn't draft a profile from this CV. Try a text copy with only your work history.",
  failed: "Something went wrong. Try again in a minute.",
};

const $ = (id) => document.getElementById(id);
const invite = new URLSearchParams(location.search).get("invite") || "";
let widgetId = null;
let file = null;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// ---------------------------------------------------------------- start

async function start() {
  let access = { allowed: false };
  try {
    // A POST, so the code stays out of the request URL that server logs record.
    const response = await fetch("/api/access", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ invite }),
    });
    if (response.ok) access = await response.json();
  } catch {
    // Treat a network error like no access: show the note.
  }
  $("card-loading").hidden = true;
  if (!access.allowed) {
    $("card-closed").hidden = false;
    return;
  }
  $("card-upload").hidden = false;
  loadTurnstile(access.siteKey);
}

function loadTurnstile(siteKey) {
  window.onTurnstileLoad = () => {
    widgetId = window.turnstile.render("#turnstile", { sitekey: siteKey, action: "draft" });
  };
  const script = document.createElement("script");
  script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=onTurnstileLoad";
  script.async = true;
  document.head.append(script);
}

function chooseFile(chosen) {
  file = chosen || null;
  $("dz-hint").textContent = file ? `${file.name} · ${formatSize(file.size)}` : "PDF, Word or text, up to 5 MB";
  showError("");
}

function formatSize(bytes) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function showError(code) {
  const box = $("form-error");
  box.textContent = code ? ERRORS[code] || ERRORS.failed : "";
  box.hidden = !code;
}

function localProblem() {
  if (!file) return "no_file";
  const name = file.name.toLowerCase();
  if (!TYPES.some((type) => name.endsWith(type))) return "file_type";
  if (file.size > MAX_BYTES) return "too_large";
  if (!$("consent").checked) return "consent";
  return "";
}

async function submit(event) {
  event.preventDefault();
  const problem = localProblem();
  if (problem) return showError(problem);
  const token = widgetId !== null ? window.turnstile.getResponse(widgetId) : "";
  if (!token) return showError("bot");

  const body = new FormData();
  body.append("invite", invite);
  body.append("consent", "yes");
  body.append("cf-turnstile-response", token);
  body.append("cv", file, file.name);

  setBusy(true);
  showError("");
  try {
    const response = await fetch("/api/draft", { method: "POST", body });
    const result = await response.json().catch(() => ({ error: "failed" }));
    if (!response.ok || !result.draft) return showError(result.error || "failed");
    showFeedback(result.draft);
  } catch {
    showError("failed");
  } finally {
    setBusy(false);
    // A Turnstile token works once, so get a fresh one for the next try.
    if (widgetId !== null) window.turnstile.reset(widgetId);
  }
}

function setBusy(busy) {
  const button = $("analyse");
  button.disabled = busy;
  button.classList.toggle("busy", busy);
  button.setAttribute("aria-busy", String(busy));
}

// ------------------------------------------------------------- feedback

const capitalize = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

function listInWords(items) {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

function neverShowMe(profile) {
  const parts = [];
  if (profile.exclude_seniority.length) parts.push(`${listInWords(profile.exclude_seniority)} roles`);
  if (profile.exclude_titles.length) parts.push(`${listInWords(profile.exclude_titles)} jobs`);
  return capitalize(parts.join("; ").toLowerCase());
}

function levelText(draft) {
  const years = draft.profile.experience_years;
  const about = `about ${years} ${years === 1 ? "year" : "years"}`;
  return draft.level ? `${draft.level} · ${about}` : capitalize(about);
}

function showFeedback(draft) {
  const p = draft.profile;
  $("sheet-title").textContent = draft.headline || "Your draft profile";
  $("sheet-level").textContent = levelText(draft);

  const roles = $("sheet-roles");
  roles.replaceChildren();
  for (const role of p.target_titles) {
    const bar = el("span", "bar");
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", `Strength ${role.weight} of 10`);
    const fill = el("span");
    fill.style.width = `${role.weight * 10}%`;
    bar.append(fill);
    roles.append(el("span", "", capitalize(role.phrase)), bar);
  }

  $("sheet-skills").replaceChildren(...p.skills.map((s) => el("span", "chip", s.phrase)));
  $("sheet-languages").replaceChildren(...p.languages.map((l) => el("span", "chip lang", capitalize(l.phrase))));
  $("sheet-never").textContent = neverShowMe(p);

  $("remarks-list").replaceChildren(
    ...draft.remarks.map((remark) => {
      const li = el("li");
      const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      icon.setAttribute("aria-hidden", "true");
      icon.setAttribute("width", "18");
      icon.setAttribute("height", "18");
      const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
      use.setAttribute("href", "#alert");
      icon.append(use);
      li.append(icon, el("span", "", remark));
      return li;
    }),
  );

  // Claude's questions are the assistant's first message.
  const bubble = el("div", "bubble");
  if (draft.questions.length === 1) {
    bubble.append(el("p", "", draft.questions[0]));
  } else {
    const list = el("ol");
    list.append(...draft.questions.map((q) => el("li", "", q)));
    bubble.append(list);
  }
  $("chat-log").replaceChildren(bubble);

  for (const id of ["soon-edit", "soon-picks"]) $(id).hidden = true;
  $("view-start").hidden = true;
  $("view-feedback").hidden = false;
  window.scrollTo(0, 0);
  $("feedback-title").focus();
}

function startOver(event) {
  event.preventDefault();
  $("upload-form").reset();
  chooseFile(null);
  $("view-feedback").hidden = true;
  $("view-start").hidden = false;
  window.scrollTo(0, 0);
}

// --------------------------------------------------------------- wiring

document.addEventListener("DOMContentLoaded", () => {
  $("cv").addEventListener("change", (e) => chooseFile(e.target.files[0]));
  const zone = $("dropzone");
  zone.addEventListener("dragover", (e) => {
    e.preventDefault();
    zone.classList.add("dragging");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragging"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("dragging");
    if (e.dataTransfer.files.length) chooseFile(e.dataTransfer.files[0]);
  });
  $("upload-form").addEventListener("submit", submit);
  for (const link of document.querySelectorAll('[data-action="start-over"]')) link.addEventListener("click", startOver);
  for (const button of document.querySelectorAll("[data-soon]")) {
    button.addEventListener("click", () => {
      $(button.dataset.soon).hidden = false;
    });
  }
  start();
});

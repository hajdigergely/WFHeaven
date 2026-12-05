// WFHeaven demo: upload, feedback with the follow-up chat, sign-up, and the inbox screen.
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
  // Sign-up (step 3) and "Send it again" (step 4).
  countries: "Add at least one country you'll work from.",
  email: "Enter your email address, like you@example.com.",
  salary: "Enter the salary as a number, like 40,000, or leave it empty.",
  signups: "This invite link has reached its limit of confirmation emails. Ask Gergely for help.",
  full: "The demo is full right now. Ask Gergely for help.",
  email_failed: "The confirmation email couldn't be sent. Try again in a minute.",
  profile: "Your profile couldn't be saved. Start over with your CV.",
  // The follow-up chat (step 2).
  chat_limit: "You've used all 20 messages for this profile. Your sheet keeps every change so far.",
  chat_expired: "This chat has ended. Start over with your CV to tune your profile again.",
  chat_refusal: "Claude couldn't answer that. Your message is back in the box, so you can send it again.",
};

// The chat's own words, besides Claude's answers.
const CHAT = {
  skip: "Skip",
  updated: "Sheet updated:",
  undo: "Undo",
  undone: "Undone.",
  writing: "Writing an answer",
};

const RESENT = "Sent again. Check your inbox.";

const $ = (id) => document.getElementById(id);
const invite = new URLSearchParams(location.search).get("invite") || "";
let widgetId = null;
let signupWidgetId = null;
let siteKey = "";
let file = null;
let draft = null; // The profile on the character sheet, kept in memory only.
let countries = []; // Every country the sign-up offers (countries.json).
let chosen = []; // The tester's countries, in the order they added them.
let resendToken = "";
// The follow-up chat. The conversation lives only here, in the page's memory (ADR 0014).
let chatToken = "";
let history = []; // { role: "assistant" | "user" | "undo", text }
let chatBusy = false;
let lastUndo = null; // Undoes the latest change only.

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

function loadTurnstile(key) {
  siteKey = key;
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

function showError(code, boxId = "form-error") {
  const box = $(boxId);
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
    showFeedback(result.draft, result.chat);
  } catch {
    showError("failed");
  } finally {
    setBusy(false);
    // A Turnstile token works once, so get a fresh one for the next try.
    if (widgetId !== null) window.turnstile.reset(widgetId);
  }
}

function setBusy(busy, buttonId = "analyse") {
  const button = $(buttonId);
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

function showFeedback(result, token) {
  draft = result;
  renderSheet();
  startChat(token);
  $("soon-edit").hidden = true;
  showView("feedback", "feedback-title");
}

function renderSheet() {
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
    const name = el("span", "", capitalize(role.phrase));
    // A title with a low weight only counts when nothing better fits.
    if (role.weight <= 2) name.append(" ", el("span", "fallback", "fallback"));
    roles.append(name, bar);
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

}

// ------------------------------------------------------------- the chat

function startChat(token) {
  chatToken = token || "";
  history = [];
  lastUndo = null;
  $("chat-log").replaceChildren();
  $("msg").value = "";
  showChatError("");
  // Claude's first question opens the conversation; the next ones come one at a time.
  const first = draft.questions[0];
  if (first) {
    $("chat-log").append(bubble(first));
    history.push({ role: "assistant", text: first });
  }
  showQuickReplies(first ? [] : null);
}

function bubble(text, className = "bubble") {
  return el("div", className, text);
}

/** Claude's suggested answers, plus Skip while a question is open. null: no question open. */
function showQuickReplies(replies) {
  const box = $("quick-replies");
  box.replaceChildren();
  if (replies === null) return;
  for (const text of [...replies, CHAT.skip]) {
    const button = el("button", "quick-reply", text);
    button.type = "button";
    button.addEventListener("click", () => sendMessage(text));
    box.append(button);
  }
}

function showChatError(code) {
  const box = $("chat-error");
  box.textContent = code ? ERRORS[code] || ERRORS.failed : "";
  box.hidden = !code;
}

function setChatBusy(busy) {
  chatBusy = busy;
  $("send").disabled = busy;
  $("msg").setAttribute("aria-busy", String(busy));
  for (const button of $("quick-replies").querySelectorAll("button")) button.disabled = busy;
}

async function sendMessage(text) {
  const message = text.trim();
  if (!message || chatBusy) return;
  showChatError("");
  const log = $("chat-log");
  log.append(bubble(message, "bubble me"));
  const typing = bubble("…", "bubble typing");
  typing.setAttribute("aria-label", CHAT.writing);
  log.append(typing);
  setChatBusy(true);
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ chat: chatToken, draft, history, message }),
    });
    const result = await response.json().catch(() => ({ error: "failed" }));
    typing.remove();
    if (!response.ok || !result.draft) {
      log.lastElementChild.remove(); // Take the message back, so it can be sent again.
      if (result.error !== "chat_limit" && result.error !== "chat_expired") $("msg").value = message;
      return showChatError(result.error || "failed");
    }
    $("msg").value = "";
    showAnswer(message, result);
  } catch {
    typing.remove();
    log.lastElementChild.remove();
    $("msg").value = message;
    showChatError("failed");
  } finally {
    setChatBusy(false);
  }
}

function showAnswer(message, result) {
  const before = draft;
  draft = result.draft;
  history.push({ role: "user", text: message });
  if (result.reply) history.push({ role: "assistant", text: result.reply });

  const turn = el("div", "turn");
  if (result.reply) turn.append(bubble(result.reply));
  if (result.changes.length) {
    // Only the latest change can be undone: an answer that changes nothing keeps it.
    if (lastUndo) lastUndo.remove();
    const note = el("div", "updated");
    note.append(checkIcon(), el("span"));
    note.lastChild.append(el("strong", "", CHAT.updated), ` ${result.changes.join("; ")}`);
    const undo = el("button", "", CHAT.undo);
    undo.type = "button";
    undo.addEventListener("click", () => {
      draft = before;
      renderSheet();
      history.push({ role: "undo", text: "" });
      undo.replaceWith(el("span", "", CHAT.undone));
      lastUndo = null;
    });
    note.append(undo);
    lastUndo = undo;
    turn.append(note);
    renderSheet();
  }
  $("chat-log").append(turn);

  if (result.next_question) {
    $("chat-log").append(bubble(result.next_question));
    history.push({ role: "assistant", text: result.next_question });
    showQuickReplies(result.quick_replies);
  } else {
    showQuickReplies(null);
  }
}

function checkIcon() {
  const ns = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(ns, "svg");
  for (const [name, value] of Object.entries({ "aria-hidden": "true", width: "16", height: "16", viewBox: "0 0 24 24", fill: "none", stroke: "#1E6B45", "stroke-width": "2.4" })) {
    icon.setAttribute(name, value);
  }
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", "M5 12l5 5L20 7");
  icon.append(path);
  return icon;
}

const VIEWS = ["start", "feedback", "signup", "inbox"];

function showView(name, focusId) {
  for (const view of VIEWS) $(`view-${view}`).hidden = view !== name;
  window.scrollTo(0, 0);
  if (focusId) $(focusId).focus();
}

// ---------------------------------------------------------------- sign-up

async function showSignup() {
  showView("signup", "signup-title");
  if (!countries.length) {
    try {
      countries = await (await fetch("/countries.json")).json();
    } catch {
      countries = [];
    }
    $("country-list").replaceChildren(...countries.map((name) => Object.assign(document.createElement("option"), { value: name })));
  }
  if (signupWidgetId === null && window.turnstile && siteKey) {
    // Shows itself only if Cloudflare needs the visitor to do something.
    signupWidgetId = window.turnstile.render("#turnstile-signup", {
      sitekey: siteKey,
      action: "signup",
      appearance: "interaction-only",
    });
  }
}

function addCountry() {
  const input = $("country");
  const typed = input.value.trim().toLowerCase();
  const match = countries.find((name) => name.toLowerCase() === typed);
  if (!match) return;
  if (!chosen.includes(match)) chosen.push(match);
  input.value = "";
  renderCountries();
  showError("", "signup-error");
}

function renderCountries() {
  $("country-chips").replaceChildren(
    ...chosen.map((name) => {
      const chip = el("span", "country-chip", name);
      const remove = el("button", "", "×");
      remove.type = "button";
      remove.setAttribute("aria-label", `Remove ${name}`);
      remove.addEventListener("click", () => {
        chosen = chosen.filter((other) => other !== name);
        renderCountries();
        $("country").focus();
      });
      chip.append(remove);
      return chip;
    }),
  );
}

function salaryValue() {
  const raw = $("salary").value.replace(/[\s,.]/g, "");
  if (raw === "") return "";
  return /^\d{1,8}$/.test(raw) ? Number(raw) : null;
}

async function submitSignup(event) {
  event.preventDefault();
  addCountry();
  const email = $("email").value.trim();
  const salary = salaryValue();
  let problem = "";
  if (!chosen.length) problem = "countries";
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) problem = "email";
  else if (salary === null) problem = "salary";
  else if (!$("consent2").checked) problem = "consent";
  if (problem) return showError(problem, "signup-error");

  const token = signupWidgetId !== null ? window.turnstile.getResponse(signupWidgetId) : "";
  if (!token) return showError("bot", "signup-error");

  setBusy(true, "signup-button");
  showError("", "signup-error");
  try {
    const response = await fetch("/api/signup", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        invite,
        turnstile: token,
        consent: "yes",
        email,
        min_salary: salary,
        ai_training: document.querySelector('input[name="ai"]:checked').value,
        countries: chosen,
        profile: draft.profile,
      }),
    });
    const result = await response.json().catch(() => ({ error: "failed" }));
    if (!response.ok || !result.ok) return showError(result.error || "failed", "signup-error");
    resendToken = result.resend || "";
    $("inbox-email").textContent = email;
    $("resend-status").hidden = true;
    showView("inbox", "inbox-title");
  } catch {
    showError("failed", "signup-error");
  } finally {
    setBusy(false, "signup-button");
    if (signupWidgetId !== null) window.turnstile.reset(signupWidgetId);
  }
}

async function sendAgain(event) {
  event.preventDefault();
  const status = $("resend-status");
  let message = ERRORS.failed;
  try {
    const response = await fetch("/api/resend", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ resend: resendToken }),
    });
    const result = await response.json().catch(() => ({ error: "failed" }));
    message = response.ok ? RESENT : ERRORS[result.error] || ERRORS.failed;
  } catch {
    // Keep the general message.
  }
  status.textContent = message;
  status.hidden = false;
}

function startOver(event) {
  event.preventDefault();
  $("upload-form").reset();
  chooseFile(null);
  showView("start");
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
  $("to-signup").addEventListener("click", showSignup);
  $("signup-form").addEventListener("submit", submitSignup);
  $("country").addEventListener("change", addCountry);
  $("country").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addCountry();
    }
  });
  $("back-to-profile").addEventListener("click", (e) => {
    e.preventDefault();
    showView("feedback", "feedback-title");
  });
  $("send-again").addEventListener("click", sendAgain);
  $("chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage($("msg").value);
  });
  for (const link of document.querySelectorAll('[data-action="start-over"]')) link.addEventListener("click", startOver);
  for (const button of document.querySelectorAll("[data-soon]")) {
    button.addEventListener("click", () => {
      $(button.dataset.soon).hidden = false;
    });
  }
  start();
});

// WFHeaven demo: the pages that email links open, /confirm and /leave.
// The token is in the link's fragment (#...), which browsers never send to a
// server, so it stays out of request logs. Mail apps that open the
// List-Unsubscribe address put it in ?t= instead.
"use strict";

const token = location.hash.slice(1) || new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);

function show(state) {
  for (const name of ["ask", "done", "error"]) $(`state-${name}`).hidden = name !== state;
  if (state !== "ask") $(`state-${state}`).querySelector("h1").focus();
  // Drop the token from the address bar and the browser history.
  history.replaceState(null, "", location.pathname);
}

async function post(path, body) {
  try {
    const response = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    return response.ok;
  } catch {
    return false;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  if (!token) return show("error");
  if (document.body.dataset.page === "leave") {
    // One click in the email is enough: the page deletes the data as it opens.
    show((await post("/api/leave", { token })) ? "done" : "error");
    return;
  }
  const button = $("confirm-button");
  button.addEventListener("click", async () => {
    button.disabled = true;
    button.classList.add("busy");
    show((await post("/api/confirm", { token })) ? "done" : "error");
  });
});

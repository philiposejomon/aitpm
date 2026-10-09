/* Simulated Slack client for the Virtual TPM demo.
 * Sends input to POST /api/command (mimics a Slack slash-command payload)
 * and renders the returned chat blocks. Buttons/selects POST /api/action.
 */
const ME = { user_id: "U0901", user_name: "jo" };
const messagesEl = document.getElementById("messages");
const inputEl = document.getElementById("input");
const sendBtn = document.getElementById("send");

function now() {
  return new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

/* Minimal Slack-ish formatting: escape HTML, then **bold**, `code`, newlines. */
function fmt(s) {
  return esc(s)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\n/g, "<br>");
}

async function api(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error("HTTP " + res.status);
  return res.json();
}

function scrollDown() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function addUserMsg(text) {
  const div = document.createElement("div");
  div.className = "msg";
  div.innerHTML =
    `<div class="avatar me">J</div>
     <div class="msg-body">
       <div class="msg-head"><span class="name">jo</span>${now()}</div>
       <div class="txt">${fmt(text)}</div>
     </div>`;
  messagesEl.appendChild(div);
  scrollDown();
}

function renderBlock(b, host) {
  const wrap = document.createElement("div");

  if (b.kind === "text") {
    const badge = b.model ? `<span class="model-badge">via ${esc(b.model)}</span>` : "";
    wrap.innerHTML = `<div class="txt">${fmt(b.text)}${badge}</div>`;
  } else if (b.kind === "ephemeral") {
    wrap.innerHTML = `<div class="ephemeral"><span class="only-you">Only visible to you</span>${fmt(b.text)}</div>`;
  } else if (b.kind === "passcode") {
    wrap.innerHTML =
      `<div class="passcode-box">🔐 <strong>Sensitive action needs confirmation</strong><br>${fmt(b.text)}
       <div class="code">${esc(b.code)}</div>
       <div class="hint">Reply with this 6-digit code to proceed. Single-use, expires in 10 minutes.</div></div>`;
  } else if (b.kind === "model_picker") {
    const opts = b.options.map(o =>
      `<option value="${esc(o.value)}"${o.selected ? " selected" : ""}>${esc(o.label)} — ${esc(o.note)}</option>`
    ).join("");
    wrap.innerHTML = `<select class="model-select" data-action="model.set">${opts}</select>`;
    wrap.querySelector("select").addEventListener("change", (e) => {
      doAction("model.set", e.target.value);
    });
  } else if (b.kind === "card") {
    const conns = (b.connectors || []).map(c => `<li>${esc(c)}</li>`).join("");
    const terms = b.terms ? `<div class="terms">${fmt(b.terms)}</div>` : "";
    const btns = (b.buttons || []).map(x =>
      `<button class="btn ${x.style === "primary" ? "primary" : ""}"
               data-action="${esc(x.action)}" data-value="${esc(x.value || "")}">${esc(x.label)}</button>`
    ).join("");
    wrap.innerHTML =
      `<div class="block-card"><h4>${fmt(b.title)}</h4><div class="txt">${fmt(b.text)}</div>
       ${conns ? `<ul class="conn-list">${conns}</ul>` : ""}${terms}
       <div class="btn-row">${btns}</div></div>`;
    wrap.querySelectorAll("button").forEach(btn =>
      btn.addEventListener("click", () =>
        doAction(btn.dataset.action, btn.dataset.value)));
  } else {
    wrap.innerHTML = `<div class="txt">${fmt(b.text || JSON.stringify(b))}</div>`;
  }
  host.appendChild(wrap);
}

function addBotMsg(blocks) {
  const div = document.createElement("div");
  div.className = "msg";
  const body = document.createElement("div");
  body.className = "msg-body";
  body.innerHTML = `<div class="msg-head"><span class="name">Virtual TPM</span>${now()}</div>`;
  const host = document.createElement("div");
  body.appendChild(host);
  div.innerHTML = `<div class="avatar bot">V</div>`;
  div.appendChild(body);
  messagesEl.appendChild(div);
  (blocks || []).forEach(b => renderBlock(b, host));
  scrollDown();
}

async function doAction(action, value) {
  try {
    const data = await api("/api/action",
      { user_id: ME.user_id, action, value: value || "" });
    addBotMsg(data.blocks);
  } catch (e) {
    addBotMsg([{ kind: "text", text: "⚠️ The demo backend isn't responding. Is it running? (`uvicorn app.main:app --reload`)" }]);
  }
}

async function send() {
  const text = inputEl.value.trim();
  if (!text) return;
  inputEl.value = "";
  addUserMsg(text);
  sendBtn.disabled = true;
  try {
    const data = await api("/api/command",
      { user_id: ME.user_id, user_name: ME.user_name, text });
    addBotMsg(data.blocks);
  } catch (e) {
    addBotMsg([{ kind: "text", text: "⚠️ The demo backend isn't responding. Is it running? (`uvicorn app.main:app --reload`)" }]);
  } finally {
    sendBtn.disabled = false;
    inputEl.focus();
  }
}

sendBtn.addEventListener("click", send);
inputEl.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
document.getElementById("reset-btn").addEventListener("click", async () => {
  messagesEl.innerHTML = "";
  await doAction("demo.reset", "");
  addBotMsg([{ kind: "text", text: "👋 Hi! I'm *Virtual TPM*. Type `/asktpm` to begin — first I'll ask you to connect your tools." }]);
});

/* Welcome message on load. */
addBotMsg([{ kind: "text", text: "👋 Hi! I'm *Virtual TPM*. Type `/asktpm` to begin — first I'll ask you to connect your tools." }]);
inputEl.focus();

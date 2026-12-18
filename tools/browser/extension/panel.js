// The AI Kit side panel: a chat beside the page. Messages go to the extension's mailbox (sw.js), which the
// kit's agent reads; the agent's steps and answers come back the same way.
const $ = (id) => document.getElementById(id);
const log = $("log"), input = $("input");
let port = null, state = {}, connectedAt = 0;

function connect() {
  port = chrome.runtime.connect({name: "panel"});
  port.onMessage.addListener((m) => {
    if (m.reset) { log.querySelectorAll(".msg,.step,.info,.error").forEach((e) => e.remove()); $("hello").hidden = false; }
    for (const e of m.events || []) show(e);
    if (m.state) setState(m.state);
  });
  port.onDisconnect.addListener(() => setTimeout(connect, 500));
}
const send = (m) => { try { port.postMessage(m); } catch (e) { connect(); port.postMessage(m); } };
setInterval(() => { try { port.postMessage({type: "ping"}); } catch (e) {} }, 20000);   // keeps the mailbox awake

function linkify(text) {
  const div = document.createElement("div");
  for (const part of text.split(/(https?:\/\/[^\s)\]]+)/)) {
    if (/^https?:\/\//.test(part)) {
      const a = document.createElement("a"); a.href = part; a.textContent = part; a.target = "_blank"; div.append(a);
    } else div.append(document.createTextNode(part.replace(/\*\*(.+?)\*\*/g, "$1")));
  }
  return div;
}

function show(e) {
  $("hello").hidden = true;
  const el = document.createElement("div");
  if (e.kind === "question") {
    el.className = "msg question";
    el.append(linkify(e.text));
    const row = document.createElement("div"); row.className = "choices";
    for (const c of e.choices || []) {
      const b = document.createElement("button"); b.textContent = c;
      b.onclick = () => { send({type: "answer", id: e.qid, text: c}); row.querySelectorAll("button").forEach((x) => x.disabled = true); b.classList.add("primary"); };
      row.append(b);
    }
    if (!e.open) row.querySelectorAll("button").forEach((x) => x.disabled = true);
    el.append(row);
    if (e.open) setTimeout(() => (row.querySelector("button") || input).focus(), 50);
  } else {
    if (e.kind !== "step") log.querySelectorAll(".question button").forEach((x) => x.disabled = true);   // answered
    el.className = (["user", "answer"].includes(e.kind) ? "msg " : "") + e.kind;
    el.append(e.kind === "answer" ? linkify(e.text) : document.createTextNode(e.text));
  }
  log.append(el);
  log.scrollTop = log.scrollHeight;
}

function setState(s) {
  state = s || {}; connectedAt = Date.now();
  const st = $("status");
  st.textContent = !s.alive ? "Not connected" : s.paused ? "Paused: the page is yours" : s.busy ? `Working… ${s.elapsed || 0} s` : "Ready";
  st.className = s.busy ? "busy" : "";
  $("ctl").hidden = !s.busy;
  $("pause").hidden = !!s.paused; $("resume").hidden = !s.paused;
  $("send").disabled = !!s.busy && !s.waiting;
  $("conn").hidden = !!s.alive;
  if (s.mode && document.activeElement !== $("mode")) $("mode").value = s.mode;
}
setInterval(() => { if (Date.now() - connectedAt > 6000) setState({alive: false}); }, 2000);

function go() {
  const text = input.value.trim();
  if (!text) return;
  if (state.waiting) send({type: "answer", text});       // an answer typed instead of a button
  else send({type: "send", text, mode: $("mode").value});
  input.value = "";
}
$("send").onclick = go;
$("stop").onclick = () => send({type: "stop"});
$("pause").onclick = () => send({type: "pause"});
$("resume").onclick = () => send({type: "resume"});
$("new").onclick = () => send({type: "new"});
$("mode").onchange = () => send({type: "mode", mode: $("mode").value});
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && state.busy) { e.preventDefault(); send({type: "stop"}); }
  else if (e.altKey && e.key.toLowerCase() === "p" && state.busy) { e.preventDefault(); send({type: state.paused ? "resume" : "pause"}); }
  else if (e.altKey && e.key.toLowerCase() === "n") { e.preventDefault(); send({type: "new"}); }
});
connect();
input.focus();

// The mailbox between the side panel and the kit's agent. The agent (kit_browser.py) reads and writes it
// through the browser's debugging connection; nothing here touches the network, and web pages cannot reach it.
chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true});

self.kitOutbox = [];          // panel -> agent: {type: "send" | "stop" | "pause" | "resume" | "new" | "answer", ...}
self.kitEvents = [];          // agent -> panel: the conversation so far (the agent sends what is new)
self.kitState = {};           // agent -> panel: {busy, paused, elapsed, mode, tab}
const ports = new Set();

self.kitTake = () => { const o = self.kitOutbox; self.kitOutbox = []; return o; };
self.kitPush = (events, state) => {
  let reset = false;
  if (events && events.reset) { self.kitEvents = []; events = events.items; reset = true; }
  for (const e of events || []) self.kitEvents.push(e);
  if (self.kitEvents.length > 400) self.kitEvents = self.kitEvents.slice(-400);
  if (state) self.kitState = state;
  for (const p of ports) p.postMessage({reset, events: events || [], state: self.kitState});
  return self.kitEvents.length;
};

// The signed-in browser: while a job runs, pages open only on the user's list of sites (kit_browser.py, fence).
self.kitFence = (on, sites) => chrome.declarativeNetRequest.updateSessionRules({removeRuleIds: [1], addRules: on ? [{
  id: 1, priority: 1, action: {type: "block"},
  condition: {resourceTypes: ["main_frame"], regexFilter: "^https?://", ...(sites.length ? {excludedRequestDomains: sites} : {})},
}] : []});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "panel") return;
  ports.add(port);
  port.postMessage({reset: true, events: self.kitEvents, state: self.kitState});
  port.onMessage.addListener((m) => { if (m && m.type && m.type !== "ping") self.kitOutbox.push(m); });
  port.onDisconnect.addListener(() => ports.delete(port));
});

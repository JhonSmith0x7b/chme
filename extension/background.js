// A background tab gets a lastAccessed timestamp even before its first visit.
const unseenKey = id => `unseen:${id}`;
const clearUnseen = id => chrome.storage.session.remove(unseenKey(id));

chrome.tabs.onCreated.addListener(tab => {
  if (!tab.active) chrome.storage.session.set({ [unseenKey(tab.id)]: true });
});
chrome.tabs.onActivated.addListener(({ tabId, windowId }) => {
  clearUnseen(tabId);
  if (picker?.windowId === windowId && picker.origin !== tabId) dismiss();
});
chrome.tabs.onRemoved.addListener(id => {
  clearUnseen(id);
  removeTab(id);
});
chrome.tabs.onDetached.addListener(removeTab);

const HOLD_MS = 145;
// The foreground document owns the deadline. Only race a delayed backup
// against it in case the focused frame is throttled or disappears.
const HOLD_BACKUP_MS = 60;
const IDLE_MS = 5000;
const UNCONFIRMED_MS = 1200;
const REPEAT_GAP_MS = 65;
const REPEAT_START_MS = 350;
// The first OS repeat can arrive much later than the subsequent repeats.
const FALLBACK_QUIET_MS = 1500;
const FALLBACK_CHECK_MS = 120;
let fallback;
let picker;
let pending = Promise.resolve();

// Order commands and release events even when the first query is still running.
function enqueue(task) {
  pending = pending.then(task).catch(error => {
    dismiss();
    console.warn("ChMe could not switch tabs", error);
  });
}

async function recentTabs(windowId) {
  const tabs = await chrome.tabs.query(windowId == null ? { currentWindow: true } : { windowId });
  const current = tabs.find(tab => tab.active);
  if (!current || tabs.length < 2) return [];
  const unseen = await chrome.storage.session.get(tabs.map(tab => unseenKey(tab.id)));
  const others = tabs.filter(tab => !tab.active && tab.lastAccessed > 0 && !unseen[unseenKey(tab.id)]);
  others.sort((a, b) => b.lastAccessed - a.lastAccessed);
  return [current, ...others];
}

function send(session, type, data = {}, topOnly = false) {
  const message = { type, token: session.token, ...data };
  const options = topOnly ? { frameId: 0 } : {};
  // Internal pages, the Web Store and tabs loaded before installation have no listener.
  return chrome.tabs.sendMessage(session.origin, message, options).catch(() => undefined);
}

function sendPress(session, guardSince) {
  return send(session, "press", { started: session.last, showAt: session.showAt, guardSince });
}

async function beginPress(session, started, guarded) {
  const guardSince = guarded ? fallback.last : 0;
  const press = () => sendPress(session, guardSince);
  const result = await press();
  const url = session.tabs[0].url;
  if (result || guarded || picker !== session || !/^https?:/.test(url) ||
      url.startsWith("https://chromewebstore.google.com/")) return result;

  // A just-activated document can be visible before its keyboard focus
  // arrives. Distinguish that from a tab left open across an extension update.
  if (!await send(session, "ready", {}, true)) {
    if (picker !== session) return;
    try {
      // The command grants activeTab on its origin only. Never reload a
      // user's page or request persistent access to other hosts.
      await chrome.scripting.executeScript({
        target: { tabId: session.origin, allFrames: true },
        files: ["switcher.js"], injectImmediately: true
      });
    } catch {
      return;
    }
  }
  // Preserve the original press time and token across retries. A real
  // Ctrl release during handoff is a tap, silence alone isn't one.
  for (const delay of [0, 16, 32, 48, HOLD_MS]) {
    const remaining = HOLD_MS - (Date.now() - started);
    if (delay && remaining > 0) {
      await new Promise(resolve => setTimeout(resolve, Math.min(delay, remaining)));
    }
    if (picker !== session) return;
    const reply = await press();
    if (reply || Date.now() - started >= HOLD_MS) return reply;
  }
}

function dismiss() {
  if (!picker) return;
  clearTimeout(picker.holdBackup);
  clearTimeout(picker.expiry);
  clearTimeout(picker.repeatTimer);
  send(picker, "dismiss");
  picker = undefined;
}

function removeTab(id) {
  if (!picker) return;
  const index = picker.tabs.findIndex(tab => tab.id === id);
  if (index < 0) return;
  if (index === 0 || picker.tabs.length === 2 || index === picker.index) {
    dismiss();
    return;
  }
  picker.tabs.splice(index, 1);
  if (index < picker.index) picker.index--;
  if (picker.visible) show(picker);
}

function show(session) {
  if (picker !== session) return;
  clearTimeout(session.holdBackup);
  const data = { index: session.index, idleMs: IDLE_MS };
  if (!session.visible || session.length !== session.tabs.length) {
    session.byId = new Map();
    data.rows = session.tabs.map(tab => {
      session.byId.set(tab.id, tab);
      const host = URL.canParse(tab.url) ? new URL(tab.url).hostname : "";
      return { id: tab.id, title: tab.title || host || "Untitled tab", host };
    });
    session.length = session.tabs.length;
  }
  session.visible = true;
  session.shownAt = Date.now();
  // A navigation can replace either frame during a gesture. Never keep
  // cycling an invisible picker in the old document.
  send(session, "show", data, true).then(shown => {
    if (!shown && picker === session) dismiss();
  });
}

function move(session, direction) {
  const length = session.tabs.length;
  session.index = (session.index + direction + length) % length;
}

// No round trip to the page between steps. When Chrome swallows Q up,
// briefly check the first extra command after a pause for auto-repeat.
function cycle(session, direction, started) {
  const gap = started - session.last;
  session.last = started;
  armExpiry(session);
  const unpaired = !session.released && direction === session.direction;
  clearTimeout(session.repeatTimer);
  if (unpaired && gap < REPEAT_GAP_MS) {
    // Some keyboards start repeating unusually early. Keep the original
    // selection in that case too, without ever changing the active tab.
    if (session.earlyStep) {
      move(session, -direction);
      session.earlyStep = false;
      show(session);
    } else if (session.visible && started - session.shownAt >= IDLE_MS / 2) {
      // Keep the page's local timer alive during a long OS repeat.
      show(session);
    }
    session.deferred = 0;
    return;
  }
  if (session.deferred) move(session, session.deferred);
  session.deferred = 0;
  session.released = false;
  session.direction = direction;
  const firstExtra = !session.cycled;
  session.cycled = true;
  session.earlyStep = firstExtra && unpaired && gap < REPEAT_START_MS;
  if (firstExtra && unpaired && gap >= REPEAT_START_MS && gap < FALLBACK_QUIET_MS) {
    session.deferred = direction;
    session.repeatTimer = setTimeout(() => {
      if (picker !== session) return;
      move(session, direction);
      session.deferred = 0;
      show(session);
    }, REPEAT_GAP_MS);
    return;
  }
  move(session, direction);
  show(session);
}

function armExpiry(session, delay = IDLE_MS) {
  clearTimeout(session.expiry);
  session.expiry = setTimeout(() => {
    if (picker === session) dismiss();
  }, delay);
}

async function activate(origin, windowId, target) {
  if (target.id === origin) return;
  const [active] = await chrome.tabs.query({ windowId, active: true });
  if (active?.id === origin) await chrome.tabs.update(target.id, { active: true });
}

function clearFallback() {
  clearTimeout(fallback?.timer);
  fallback = undefined;
}

// A command without a focused page might be the first OS repeat after a
// long delay. Only that ambiguous fallback needs a short confirmation window.
async function directSwitch(session, guarded) {
  const { origin, windowId, tabs, direction, last: started } = session;
  const target = direction > 0 ? tabs[1] : tabs.at(-1);
  const guardSince = fallback?.last;
  clearFallback();
  const candidate = fallback = { windowId, last: started };
  if (!guarded) return activate(origin, windowId, target);
  const isolated = started - guardSince >= FALLBACK_CHECK_MS;
  const web = /^https?:/.test(tabs[0].url);
  if (!web && !isolated) return;
  candidate.timer = setTimeout(() => {
    enqueue(async () => {
      if (picker || fallback !== candidate) return;
      // Chrome may dispatch Q before the landing page sees Control. Use
      // the existing repeat check to re-read the modifier before switching.
      if (web) {
        const current = await chrome.tabs.get(origin);
        if (!current.active || current.windowId !== windowId) return;
        picker = session;
        const reply = await sendPress(session, guardSince);
        if (picker !== session) return;
        if (reply && reply !== "guarded") return acceptPress(session, reply);
        picker = undefined;
      }
      if (isolated) await activate(origin, windowId, target);
    });
  }, FALLBACK_CHECK_MS);
}

async function step(windowId, direction, started) {
  if (picker && windowId != null && picker.windowId !== windowId) dismiss();
  if (picker) {
    cycle(picker, direction, started);
    return;
  }
  const tabs = await recentTabs(windowId);
  if (tabs.length < 2) return;
  const session = {
    origin: tabs[0].id, windowId: tabs[0].windowId, token: crypto.randomUUID(),
    tabs, index: 0, visible: false, last: started, direction, showAt: started + HOLD_MS
  };
  picker = session;
  const guarded = fallback?.windowId === session.windowId &&
    started - fallback.last < FALLBACK_QUIET_MS;
  const result = await beginPress(session, started, guarded);
  if (picker !== session) return;
  if (!result || result === "guarded") {
    picker = undefined;
    return directSwitch(session, guarded);
  }
  return acceptPress(session, result);
}

function acceptPress(session, result) {
  const { origin, windowId, tabs, direction } = session;
  clearFallback();
  move(session, direction);
  if (result === "tap") {
    picker = undefined;
    return activate(origin, windowId, tabs[session.index]);
  }
  session.released = result === "released";
  // A late injection may miss both modifier events. Without evidence
  // that Ctrl is still down, don't leave the overlay waiting indefinitely.
  armExpiry(session, result === "unconfirmed" ? UNCONFIRMED_MS : IDLE_MS);
  session.holdBackup = setTimeout(() => {
    if (!session.visible) show(session);
  }, Math.max(0, session.showAt + HOLD_BACKUP_MS - Date.now()));
}

chrome.commands.onCommand.addListener((command, tab) => {
  if (command !== "toggle-last-tab" && command !== "cycle-backward") return;
  const started = Date.now();
  enqueue(() => step(tab?.windowId, command === "cycle-backward" ? -1 : 1, started));
});

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (!sender.tab) return;
  if (message.type === "icons" && sender.frameId === 0 && picker?.visible &&
      picker.token === message.token && sender.tab.id === picker.origin) {
    loadIcons(picker, message.ids).then(respond);
    return true;
  }
  if (!["commit", "cancel", "q-up", "held", "hold-due"].includes(message.type)) return;
  enqueue(async () => {
    if (!picker || picker.token !== message.token || sender.tab.id !== picker.origin) return;
    if (message.type === "hold-due") {
      if (!picker.visible) show(picker);
      return;
    }
    if (message.type === "q-up" || message.type === "held") {
      if (message.type === "q-up") picker.released = true;
      armExpiry(picker);
      return;
    }
    if (picker.deferred) move(picker, picker.deferred);
    const { origin, windowId, tabs, index } = picker;
    dismiss();
    if (message.type === "commit") await activate(origin, windowId, tabs[index]);
  });
});

// Use Chrome's internal favicon service. Never load a remote icon from the visited site.
async function loadIcons(session, ids) {
  const images = {};
  await Promise.all(ids.map(async id => {
    const tab = session.byId.get(id);
    if (!tab?.favIconUrl || !tab.url?.startsWith("http")) return;
    const url = new URL(chrome.runtime.getURL("/_favicon/"));
    url.searchParams.set("pageUrl", tab.url);
    url.searchParams.set("size", 32);
    try {
      const response = await fetch(url);
      if (!response.ok) return;
      const bytes = new Uint8Array(await response.arrayBuffer());
      if (bytes.length < 65536) images[tab.id] = "data:image/png;base64," + btoa(String.fromCharCode(...bytes));
    } catch {
      // Keep the letter tile when no icon is cached.
    }
  }));
  return images;
}

(() => {
  // Static registration and recovery of an already-open tab can overlap.
  // Keep exactly one set of listeners in the extension's isolated world.
  if (globalThis.chmeSwitcher) return;
  globalThis.chmeSwitcher = true;

  // Chrome owns the shortcut. Control may have gone down before this
  // document gained focus, and a quick tap may end before the worker wakes.
  const LATE_COMMAND_MS = 400;
  let control = false;
  let pressedAt = 0;
  let releasedAt = 0;
  let qReleased = false;
  let token;
  let holdTimer;
  let displayToken;
  let view;

  function notify(type) {
    if (token && chrome.runtime?.id) chrome.runtime.sendMessage({ type, token }).catch(() => {});
  }

  function finish(type) {
    if (!token) return;
    clearTimeout(holdTimer);
    closeView(token);
    pressedAt = releasedAt = 0;
    notify(type);
    token = undefined;
  }

  function cancel() {
    control = qReleased = false;
    pressedAt = releasedAt = 0;
    finish("cancel");
    displayToken = undefined;
    if (view) closeView(view.token);
  }

  function isControl(event) {
    return event.key === "Control" || event.code === "ControlLeft" || event.code === "ControlRight";
  }

  window.addEventListener("keydown", event => {
    if (!event.isTrusted) return;
    if (isControl(event) && !event.repeat) {
      if (token && control) cancel();
      pressedAt = Date.now();
      releasedAt = 0;
      control = true;
      qReleased = false;
      if (token) notify("held");
    } else if (token && event.key === "Escape") {
      event.preventDefault();
      event.stopImmediatePropagation();
      finish("cancel");
    } else if (token && !event.ctrlKey) {
      cancel();
    }
  }, true);

  window.addEventListener("keyup", event => {
    if (!event.isTrusted) return;
    const isQ = event.code === "KeyQ" || event.key.toLowerCase() === "q";
    if (isControl(event) || (isQ && !event.ctrlKey && (control || token))) {
      control = qReleased = false;
      // Never reuse a release already consumed by another picker.
      releasedAt = token ? 0 : Date.now();
      finish("commit");
    } else if (event.ctrlKey && isQ) {
      qReleased = true;
      notify("q-up");
    }
  }, true);
  window.addEventListener("blur", cancel);
  window.addEventListener("pagehide", cancel);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancel();
  });

  chrome.runtime.onMessage.addListener((message, _sender, respond) => {
    if (message.type === "press") {
      if (document.hidden || (!control && !document.hasFocus())) return;
      // Parent frames also report focus while a child owns the keyboard.
      if (!control && document.activeElement?.matches("iframe,frame")) {
        if (window === window.top) displayToken = message.token;
        return;
      }
      if (!control && !qReleased) {
        // After a direct switch, the landing page can receive only the
        // tail of the previous gesture. Its last Ctrl up isn't a new tap.
        if (message.guardSince && pressedAt <= message.guardSince &&
            !(releasedAt > message.guardSince && releasedAt < message.started)) {
          respond("guarded");
          return;
        }
        // The worker timestamps the command when it wakes. Only borrow an
        // earlier release from an unconsumed Ctrl pair in this document.
        const recentPair = pressedAt > message.guardSince && releasedAt >= pressedAt &&
          message.started - releasedAt <= LATE_COMMAND_MS;
        if (releasedAt >= message.started || recentPair) {
          pressedAt = releasedAt = 0;
          respond("tap");
          return;
        }
      }
      // A shortcut in a focused page is sufficient to arm the release,
      // even when Chrome did not deliver the initial Control keydown.
      token = message.token;
      if (window === window.top) displayToken = token;
      // Use the original deadline even after delayed focus or late injection.
      // Only the document that owns the keyboard schedules this notification.
      clearTimeout(holdTimer);
      holdTimer = setTimeout(() => {
        if (token === message.token && !document.hidden) notify("hold-due");
      }, Math.max(0, message.showAt - Date.now()));
      respond(qReleased ? "released" : control ? "held" : "unconfirmed");
    } else if (message.type === "ready" && window === window.top) {
      respond(true);
    } else if (message.type === "dismiss") {
      if (token === message.token) {
        clearTimeout(holdTimer);
        token = undefined;
      }
      closeView(message.token);
    } else if (message.type === "show" && window === window.top) {
      // A queued paint must never recreate a picker after release or
      // overwrite a newer one. Its commit may still be in flight.
      if (displayToken !== message.token) {
        respond(true);
        return;
      }
      if (document.hidden || (!document.hasFocus() && token !== message.token)) return;
      clearTimeout(holdTimer);
      if (message.rows) {
        if (view) closeView(view.token);
        displayToken = message.token;
        view = createView(message.token, message.rows);
      }
      if (view?.token === message.token) {
        // Also remove the DOM locally if the worker disappears mid-gesture.
        clearTimeout(view.expiry);
        view.expiry = setTimeout(() => closeView(message.token), message.idleMs + 500);
        view.select(message.index);
        respond(true);
      }
    }
  });

  function closeView(id) {
    if (displayToken === id) displayToken = undefined;
    if (view?.token !== id) return;
    clearTimeout(view.expiry);
    view.destroy();
    view = undefined;
  }

  const ROW_HEIGHT = 58;
  const MAX_VISIBLE = 7;
  const BUFFER = 2;
  const PANEL_CHROME = 124;

  function createView(id, rows) {
    const host = document.createElement("div");
    host.setAttribute("data-chme-switcher", "");
    host.popover = "manual";
    const root = host.attachShadow({ mode: "closed" });
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(styles);
    root.adoptedStyleSheets = [sheet];
    // Only fixed markup here. Page titles and host names are always text nodes.
    root.innerHTML = `
      <section aria-label="Recent tabs">
        <header>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke-width="2.3"
               stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path stroke="#aaa5ff" d="M3 11V9q0-3 3-3h14m-4-4 4 4-4 4"/>
            <path stroke="#71edd4" d="M21 13v2q0 3-3 3H4m4 4-4-4 4-4"/>
          </svg>
          Recent tabs <span class="count"></span>
        </header>
        <div role="listbox" aria-label="Recent tabs"><div class="track"></div></div>
        <footer><span>Release <kbd>Ctrl</kbd> to switch</span><span><kbd>Shift</kbd><kbd>Q</kbd> Back</span><span><kbd>Esc</kbd> Cancel</span></footer>
      </section>`;
    const count = root.querySelector(".count");
    const list = root.querySelector('[role="listbox"]');
    const colors = ["#7969d5", "#bf596b", "#237f87", "#336ebd", "#ae6927", "#538452"];
    const track = list.firstElementChild;
    const mounted = new Map();
    const spare = [];
    let selected;
    let first = 0;
    let capacity;

    function createCell() {
      const row = document.createElement("div");
      row.setAttribute("role", "option");
      row.setAttribute("aria-setsize", rows.length);
      const tile = document.createElement("div");
      tile.className = "tile";
      const text = document.createElement("div");
      const name = document.createElement("strong");
      const site = document.createElement("small");
      name.dir = "auto";
      text.append(name, site);
      row.append(tile, text);
      return { row, tile, name, site };
    }

    function bind(cell, i) {
      const { row, tile, name, site } = cell;
      const { title, host: domain } = rows[i];
      row.setAttribute("aria-posinset", i + 1);
      row.setAttribute("aria-selected", "false");
      name.textContent = title;
      site.textContent = domain && domain !== title ? domain : "";
      const label = domain?.replace(/^www\./, "") || title;
      const code = label.codePointAt(0);
      tile.textContent = String.fromCodePoint(code).toUpperCase();
      tile.style.backgroundColor = colors[code % colors.length];
      if (i === 0) {
        const current = document.createElement("span");
        current.textContent = "Current";
        row.append(current);
      } else if (row.lastElementChild.localName === "span") {
        row.lastElementChild.remove();
      }
    }

    function paintIcon(i) {
      const cell = mounted.get(i);
      if (!cell || !rows[i].icon) return;
      const image = document.createElement("img");
      image.alt = "";
      image.onload = () => {
        // Both the response and the decode can outlive a recycled row.
        if (!host.isConnected || mounted.get(i) !== cell) return;
        cell.tile.style.backgroundColor = "#fff";
        cell.tile.replaceChildren(image);
      };
      image.src = rows[i].icon;
    }

    function loadIcons(indices) {
      const ids = indices.map(i => rows[i].id);
      chrome.runtime.sendMessage({ type: "icons", token: id, ids }).then(images => {
        if (!images || !host.isConnected) return;
        for (const i of indices) {
          rows[i].icon = images[rows[i].id] || null;
          paintIcon(i);
        }
      }).catch(() => {});
    }

    function renderWindow() {
      const start = Math.max(0, first - BUFFER);
      const end = Math.min(rows.length, first + capacity + BUFFER);
      for (const [i, cell] of mounted) {
        if (i >= start && i < end) continue;
        mounted.delete(i);
        cell.row.remove();
        spare.push(cell);
      }

      // Keep overlapping rows in place and in document order in both directions.
      const needed = [];
      let next = null;
      for (let i = end - 1; i >= start; i--) {
        let cell = mounted.get(i);
        if (!cell) {
          cell = spare.pop() || createCell();
          mounted.set(i, cell);
          bind(cell, i);
          track.insertBefore(cell.row, next);
          if (rows[i].icon === undefined) {
            rows[i].icon = null; // Pending or unavailable. Request once per gesture.
            needed.push(i);
          } else {
            paintIcon(i);
          }
        }
        next = cell.row;
      }
      track.style.top = `${(start - first) * ROW_HEIGHT}px`;
      if (needed.length) loadIcons(needed);
    }

    function select(index, resized = false) {
      if (!resized && selected === index) return;
      mounted.get(selected)?.row.setAttribute("aria-selected", "false");
      const previousFirst = first;
      // Scroll only when the selection leaves the visible rows. No layout reads.
      first = Math.max(index - capacity + 1, Math.min(first, index, rows.length - capacity));
      if (selected === undefined || first !== previousFirst || resized) renderWindow();
      selected = index;
      mounted.get(index).row.setAttribute("aria-selected", "true");
      count.textContent = `${index + 1} / ${rows.length}`;
    }

    function resize() {
      const available = Math.floor((window.innerHeight - PANEL_CHROME) / ROW_HEIGHT);
      capacity = Math.min(rows.length, MAX_VISIBLE, Math.max(1, available));
      list.style.height = `${capacity * ROW_HEIGHT}px`;
      if (selected !== undefined) select(selected, true);
    }

    resize();
    document.documentElement.append(host);
    host.showPopover();
    window.addEventListener("resize", resize);
    return {
      token: id,
      select,
      destroy() {
        window.removeEventListener("resize", resize);
        host.remove();
      }
    };
  }

  const styles = `
    :host {
      all: initial !important;
      position: fixed !important; inset: 0 !important; margin: 0 !important;
      width: 100vw !important; height: 100vh !important;
      display: grid !important; place-items: center !important;
      background: rgb(10 12 26 / 20%) !important;
      pointer-events: auto !important; user-select: none !important;
      font: 13px/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif !important;
      color: #f5f6ff !important; color-scheme: dark !important;
      direction: ltr !important;
    }
    :host::backdrop { background: transparent; pointer-events: none }
    * { box-sizing: border-box }
    section {
      width: min(478px, 94vw); padding: 0 9px;
      background: linear-gradient(125deg, #272934fa, #181923fc);
      border: 1px solid #ffffff25; border-radius: 20px; overflow: hidden;
      box-shadow: 0 24px 80px #090a1960, 0 4px 14px #090a193d;
    }
    header, footer, footer span, [role=option] { display: flex; align-items: center }
    header { height: 52px; padding: 0 12px; gap: 9px; font-size: 14px; font-weight: 620 }
    .count { margin-left: auto; color: #b6bacb; font: 12px ui-monospace, monospace }
    [role=listbox] { overflow: clip }
    .track { position: relative }
    [role=option] { height: ${ROW_HEIGHT}px; gap: 12px; border-radius: 11px; padding: 0 13px }
    small:empty { display: none }
    [aria-selected=true] { background: linear-gradient(100deg, #6956ea, #5146c6); box-shadow: inset 0 0 0 1px #ffffff22 }
    [role=option] > div:nth-child(2) { min-width: 0; flex: 1 }
    [role=option] span { color: #c1c4d6; font-size: 11px; font-weight: 500 }
    .tile { width: 32px; height: 32px; border-radius: 9px; display: grid; place-items: center;
            font-weight: 650; font-size: 16px; color: #fff; flex: none }
    img { width: 20px; height: 20px }
    small, strong { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-align: left }
    strong { font-size: 14px; font-weight: 550; letter-spacing: -.1px }
    small { margin-top: 2px; font-size: 12px; color: #acb1c4 }
    [aria-selected=true] :is(small, span) { color: #e2deff }
    footer { justify-content: space-between; margin: 8px 7px 0; padding: 12px 5px 14px;
             border-top: 1px solid #ffffff19; color: #c0c4d3; font-size: 11px }
    footer span { gap: 5px }
    kbd { border: 1px solid #ffffff24; border-bottom-width: 2px; background: #ffffff0c;
          border-radius: 5px; padding: 1px 5px; color: #e1e4ef; font: inherit }
    @media(max-width:420px) { footer span:nth-child(2) { display:none } }
  `;
})();

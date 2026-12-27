/* Retention Tracker marker for Anki's review screen.
 *
 * A small pill in one corner. Hover it to open a panel with what's left today,
 * your retention and your focus score. Only the pill
 * takes the mouse — the panel is click-through — and the grip drags it.
 *
 * It lives in a shadow root, so card templates can't restyle it and it can't
 * restyle them. Python drives it with RTMarker.update(payload).
 *
 * Level with the top bar (payload.mode), it's split over two pages: "bar" is the pill in the
 * top bar's page, "sheet" its panel in the card's page, opened from the pill through Python.
 */
(function () {
  if (window.RTMarker) return;

  var KEY = "ret-marker-pos";
  // The same glass as the top bar (calm_home.TOOLBAR_CSS). Colours: --fg text, --fg2 labels,
  // --fg3 small print, --tr tracks, --am amber, --teal the pomodoro.
  var CSS = [
    ":host { all: initial; }",
    ".hud { --fg: rgba(255,255,255,.93); --fg2: rgba(255,255,255,.68); --fg3: rgba(255,255,255,.5);",
    "  --tr: rgba(255,255,255,.14); --ln: rgba(255,255,255,.08); --ok: #4fc597; --am: #ffcc4d; --teal: #3fc1a9;",
    "  --glass: rgba(22,20,30,.6); --glass2: rgba(24,24,30,.84); --edge: rgba(255,255,255,.08);",
    "  position: relative; font: 13px/1.3 -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Roboto, sans-serif;",
    "  color: var(--fg); -webkit-font-smoothing: antialiased; text-align: left; direction: ltr;",
    "  letter-spacing: normal; word-spacing: normal; text-transform: none; font-style: normal;",
    "  font-weight: 400; text-indent: 0; text-shadow: none; white-space: nowrap; font-variant-numeric: tabular-nums; }",
    ":host(.light) .hud { --fg: #1a1e26; --fg2: #555d6b; --fg3: #717986; --tr: rgba(20,26,40,.13); --ln: rgba(20,26,40,.09);",
    "  --ok: #1f8a5f; --am: #8f6700; --teal: #0e7d6e; --glass: rgba(255,255,255,.72); --glass2: rgba(255,255,255,.9);",
    "  --edge: rgba(20,26,40,.09); }",
    ":host(.lite) .hud, :host(.noblur) .hud { --glass: rgba(26,25,32,.96); --glass2: rgba(26,25,32,.98); }",
    ":host(.lite.light) .hud, :host(.noblur.light) .hud { --glass: rgba(255,255,255,.97); --glass2: rgba(255,255,255,.99); }",
    ":host(.lite) .pill, :host(.lite) .panel, :host(.noblur) .pill, :host(.noblur) .panel { -webkit-backdrop-filter: none; backdrop-filter: none; }",
    "b { font-weight: 600; color: var(--fg); } svg { display: block; flex: none; }",
    ".pill { position: relative; display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 12px 0 10px;",
    "  border-radius: 12px; box-sizing: border-box; background: var(--glass); border: 1px solid var(--edge);",
    "  box-shadow: 0 3px 10px rgba(0,0,0,.2); -webkit-backdrop-filter: blur(16px) saturate(1.3);",
    "  backdrop-filter: blur(16px) saturate(1.3); font-size: 12.5px; font-weight: 500; color: var(--fg2);",
    "  user-select: none; -webkit-user-select: none; pointer-events: auto; cursor: default; }",
    ":host(.light) .pill { box-shadow: 0 3px 10px rgba(20,26,40,.1); }",
    ".pill .grp { display: flex; align-items: center; gap: 6px; }",
    ".pill.noxt .xt { display: none; }",
    ".pill > .dv { width: 1px; height: 14px; background: var(--tr); }",
    // News from another add-on fills the pill: it slides up into it, and the numbers slide back down.
    ".pill .news { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }",
    "@keyframes rt-in { from { opacity: 0; transform: translateY(8px); } } @keyframes rt-back { from { opacity: 0; transform: translateY(-8px); } }",
    ".pill.nin > * { animation: rt-in .28s ease-out; } .pill.nout > * { animation: rt-back .28s ease-out; }",
    ":host(.lite) .pill > * { animation: none; }",
    ".up1 { color: var(--ok); } .dn1 { color: var(--am); } .up1, .dn1 { font-size: 11.5px; font-weight: 600; }",
    ".grip { display: flex; align-items: center; margin: 0 -5px 0 -2px; color: var(--fg3); cursor: grab; font-size: 13px; }",
    ".grip:hover { color: var(--fg); }",
    ".panel { position: absolute; right: 0; top: 42px; width: 256px; padding: 14px; box-sizing: border-box;",
    "  border-radius: 14px; background: var(--glass2); border: 1px solid var(--edge); box-shadow: 0 10px 30px rgba(0,0,0,.3);",
    "  -webkit-backdrop-filter: blur(24px) saturate(1.3); backdrop-filter: blur(24px) saturate(1.3);",
    "  opacity: 0; visibility: hidden; transform: translateY(-4px); pointer-events: none;",
    "  transition: opacity .15s, transform .15s, visibility 0s linear .15s; }",
    ":host(.light) .panel { box-shadow: 0 10px 30px rgba(20,26,40,.14); }",
    ".hud.open .panel { opacity: 1; visibility: visible; transform: none;",
    "  transition: opacity .15s .1s, transform .15s .1s, visibility 0s linear .1s; }",
    ".hud.left .panel { right: auto; left: 0; }",
    ".hud.up .panel { top: auto; bottom: 42px; transform: translateY(4px); }",
    ".hud.up.open .panel { transform: none; }",
    ".hud.sheet .pill { display: none; } .hud.sheet .panel { top: 0; }",
    // Beside an iPhone's notch: no glass, in the middle of the room there
    ":host(.notch) .hud { display: flex; justify-content: center; }",
    ":host(.notch) .pill { background: none; border-color: transparent; box-shadow: none; -webkit-backdrop-filter: none; backdrop-filter: none;",
    "  gap: 7px; padding: 0 9px; font-size: 14px; } :host(.notch) .nt .pomo-t { display: none; }",
    // On a phone's card
    ":host(.small) .pill { height: 26px; padding: 0 9px; gap: 9px; border-radius: 9px; font-size: 11.5px; }",
    ":host(.small) .panel { top: 32px; } :host(.small) .hud.up .panel { top: auto; bottom: 32px; }",
    ":host(.tight) .pill { font-size: 12.5px; gap: 5px; padding: 0 3px; }",
    ".sec + .sec { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--ln); }",
    ".row { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }",
    ".label { font-size: 12.5px; color: var(--fg2); }",
    ".sub { font-size: 11.5px; color: var(--fg3); } .sub.am { color: var(--am); } .note { margin-top: 8px; }",
    ".big { font-size: 17px; font-weight: 600; letter-spacing: -.01em; }",
    ".two { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; } .two .big { display: block; margin-top: 1px; }",
    ".bar { height: 4px; border-radius: 2px; background: var(--tr); margin: 7px 0 6px; overflow: hidden; }",
    ".bar i { display: block; height: 100%; border-radius: 2px; }",
    ".tm { font-size: 15px; font-weight: 600; color: var(--teal); } .tm.held { color: var(--fg3); }",
    ".pill.drift { border-color: color-mix(in srgb, var(--am) 45%, transparent); } .pill.drift .t { color: var(--am); }",
    ".ring { position: absolute; pointer-events: none; }",
    // This card is left out of the focus score: dashed outline, dimmed contents, pause mark.
    ".pill.paused { border-style: dashed; border-color: var(--fg3); }",
    ".pill.paused > :not(.pz):not(.grip) { opacity: .45; }",
    ".pz { display: inline-flex; gap: 2px; margin-right: -1px; }",
    ".pz i { display: block; width: 3px; height: 10px; border-radius: 1px; background: var(--fg2); }",
    // Pomodoro: a break under way edges the pill in teal; click does something
    ".pill.brk { border-color: color-mix(in srgb, var(--teal) 55%, transparent); }",
    ".pill.click { cursor: pointer; }",
    // A panel holding a link (the pomodoro's Stop / Start) takes the mouse, so it can be clicked
    ".hud.open .panel.live { pointer-events: auto; }",
    ".pomo-act { cursor: pointer; font-size: 12px; font-weight: 600; color: var(--teal); }",
    ".pomo-act:hover { text-decoration: underline; }"
  ].join("\n");

  var host = null, hud = null, pill = null, panel = null, base = "", root = null, mode = "", closing = null, ticker = 0, fits = null, finger = false, beside = false, news = "", wide = 0;
  var lastPillHtml = null, lastPillTitle = null, lastBase = null, lastPomo = "", lastDraggable = false, lastSize = "", panelHtml = "", flushedPanelHtml = null;

  function setClass(el, cls, on) {
    on = !!on;
    if (el.classList.contains(cls) !== on) el.classList.toggle(cls, on);
  }

  function flushPanel() {
    if (!panel || flushedPanelHtml === panelHtml) return false;
    panel.innerHTML = panelHtml;
    flushedPanelHtml = panelHtml;
    setClass(panel, "live", !!panel.querySelector(".pomo-act"));
    return true;
  }

  function ensure() {
    if (host && host.isConnected) return;
    lastPillHtml = null; lastPillTitle = null; lastBase = null; lastPomo = "";
    lastDraggable = false; lastSize = ""; panelHtml = ""; flushedPanelHtml = null;
    host = document.createElement("ret-marker");
    host.id = "ret-marker";
    root = host.attachShadow({ mode: "open" });
    var style = document.createElement("style");
    style.textContent = CSS;
    hud = document.createElement("div");
    hud.className = "hud";
    pill = document.createElement("div");
    pill.className = "pill";
    panel = document.createElement("div");
    panel.className = "panel";
    hud.appendChild(pill);
    hud.appendChild(panel);
    root.appendChild(style);
    root.appendChild(hud);
    document.body.appendChild(host);
    // Open the panel toward the middle of the window, wherever the pill sits.
    // A finger has no hover: a tap opens the panel and closes it.
    pill.addEventListener("pointerdown", function (ev) { finger = ev.pointerType === "touch"; });
    pill.addEventListener("mouseenter", function () {
      if (mode === "bar" && finger) return;
      if (mode === "bar") { send("heatmap:ls:1"); return; }
      clearTimeout(closing);
      var r = host.getBoundingClientRect();
      hud.classList.toggle("up", r.top + r.height / 2 > window.innerHeight / 2);
      hud.classList.toggle("left", r.left + r.width / 2 < window.innerWidth / 2);
      if (panelHtml && flushPanel()) tickPomo();
      if (panel.childNodes.length) hud.classList.add("open");
    });
    // Leaving the pill closes the panel, unless the mouse goes on into a panel with a link
    // to click (it gets a moment to cross the gap between them).
    pill.addEventListener("mouseleave", function () {
      if (mode === "bar" && finger) return;
      if (mode === "bar") { send("heatmap:ls:0"); return; }
      clearTimeout(closing);
      if (panel.classList.contains("live")) closing = setTimeout(close, 250); else close();
    });
    panel.addEventListener("mouseenter", function () { clearTimeout(closing); });
    panel.addEventListener("mouseleave", function () { clearTimeout(closing); closing = setTimeout(close, 150); });
    panel.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
    panel.addEventListener("click", function (ev) {
      var a = ev.target.closest && ev.target.closest(".pomo-act");
      if (a && window.pycmd) pycmd("heatmap:pomo:" + a.getAttribute("data-act"));
    });
    // Never take focus or start a text selection: keys stay with the reviewer.
    pill.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
    // The pomodoro's break: start it, or end it early (not from the drag handle)
    pill.addEventListener("click", function (ev) {
      if (mode === "bar" && finger) {
        send("heatmap:ls:tap");
        if (beside && !pill.classList.contains("brk")) return;     // the panel has Pause
      }
      if (!pill.classList.contains("click") || (ev.target.closest && ev.target.closest(".grip"))) return;
      if (window.pycmd) pycmd("heatmap:pomo:click");
    });
  }

  // On a phone the card's text starts below the pill. How much room that takes depends on the
  // card's own margins; it only grows, so the text doesn't jump from card to card.
  var room = 0;
  function push(on) {
    var s = document.getElementById("hm-pill-top"), q = document.getElementById("qa");
    if (!on || !q) { if (s) s.textContent = ""; return; }
    if (!s) { s = document.createElement("style"); s.id = "hm-pill-top"; document.head.appendChild(s); }
    var top = firstLine(q), had = s.textContent ? room : 0;
    if (top !== null) room = Math.min(44, Math.max(room, Math.ceil(44 - (top + window.scrollY - had))));
    var css = "#qa { padding-top: " + room + "px !important; }";
    if (s.textContent !== css) s.textContent = css;
  }
  function firstLine(q) {
    var w = document.createTreeWalker(q, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT), r = document.createRange(), n, b;
    while ((n = w.nextNode())) {
      if (n.nodeType === 1) { if (!/^(IMG|SVG|VIDEO|CANVAS)$/i.test(n.tagName)) continue; b = n.getBoundingClientRect(); }
      else {
        if (!n.data.trim() || /^(STYLE|SCRIPT)$/.test(n.parentElement.tagName)) continue;
        r.selectNodeContents(n); b = r.getBoundingClientRect();
      }
      if (b.height > 1 && b.width > 1) return b.top;
    }
    return null;
  }
  function send(m) { if (window.pycmd) pycmd(m); }
  // a tap on the card closes a panel that was opened from the top bar
  document.addEventListener("touchstart", function (ev) {
    if (mode === "sheet" && ev.target !== host) close();
  }, { passive: true, capture: true });
  function close() { if (hud) hud.classList.remove("open"); }

  // In the top bar's page: is there room beside the bar's own buttons (and other add-ons'
  // panels)? Python hears about it when that changes, and puts the pill on the card instead.
  function hasRoom() {
    var t = document.querySelector(".toolbar"), a = pill.getBoundingClientRect(), ok = !!t;
    [].forEach.call(document.querySelectorAll(".toolbar, .left-tray > *, .right-tray > *"), function (e) {
      var b = e.getBoundingClientRect();
      if (b.width && b.left < a.right + 12 && b.right > a.left - 12) ok = false;
    });
    return ok;
  }
  // News keeps the pill's width, so nothing beside it moves; a longer line may widen it a little.
  var NEWS = 340;
  function roomy(w) {
    var mw = Math.max(wide, w) + "px";
    if (pill.style.maxWidth !== mw) pill.style.maxWidth = mw;
  }
  function checkFit() {
    if (mode !== "bar" || beside || !host || !host.isConnected) return;
    pill.classList.remove("noxt");
    if (news) roomy(NEWS);
    var ok = hasRoom();
    // As wide as there's room for, and never narrower than the numbers were
    for (var w = NEWS - 10; !ok && news && wide; w -= 10) { roomy(w); ok = hasRoom(); if (w <= wide) break; }
    if (!ok && pill.querySelector(".xt")) { pill.classList.add("noxt"); ok = hasRoom(); }    // another add-on's part gives way first
    var vis = ok ? "visible" : "hidden";
    if (host.style.visibility !== vis) host.style.setProperty("visibility", vis, "important");
    if (ok !== fits) { fits = ok; send("heatmap:ls:fit:" + (ok ? 1 : 0)); }
  }
  window.addEventListener("resize", checkFit);
  function watchBar() {
    var t = document.querySelector(".toolbar");
    if (t && !t._rtFit && window.ResizeObserver) { t._rtFit = new ResizeObserver(checkFit); t._rtFit.observe(t); }
  }

  // The pomodoro's countdowns (data-end, ms) tick here once a second, with the ring
  // beside one (data-total, s) emptying as it goes.
  function tickPomo() {
    if (!root || !host || !host.isConnected) return;
    var now = Date.now();
    [].forEach.call(root.querySelectorAll(".pomo-t[data-end]"), function (e) {
      var s = Math.max(0, Math.round((+e.getAttribute("data-end") - now) / 1000));
      e.textContent = Math.floor(s / 60) + ":" + ("0" + s % 60).slice(-2);
      var total = +e.getAttribute("data-total"), arc = total && e.parentNode.querySelector(".pomo-arc");
      if (arc) arc.setAttribute("stroke-dasharray", (50.27 * s / total).toFixed(2) + " 50.27");
    });
  }

  function applySaved() {
    try {
      var s = localStorage.getItem(KEY);
      if (!s) return;
      var p = JSON.parse(s);
      var mx = Math.max(PAD, window.innerWidth - host.offsetWidth - PAD);
      var my = Math.max(PAD, window.innerHeight - host.offsetHeight - PAD);
      host.style.setProperty("left", Math.max(PAD, Math.min(mx, p.left)) + "px", "important");
      host.style.setProperty("top", Math.max(PAD, Math.min(my, p.top)) + "px", "important");
      host.style.setProperty("right", "auto", "important");
      host.style.setProperty("bottom", "auto", "important");
    } catch (_) {}
  }

  function addGrip() {
    var g = document.createElement("div");
    g.className = "grip";
    g.textContent = "⋮";
    g.title = TX("Drag to move · double-click to reset");
    g.onmousedown = function (ev) {
      ev.preventDefault(); ev.stopPropagation();
      hud.classList.remove("open");
      var r = host.getBoundingClientRect(), ox = ev.clientX - r.left, oy = ev.clientY - r.top;
      g.style.cursor = "grabbing";
      function mv(e2) {
        var nx = Math.max(PAD, Math.min(Math.max(PAD, window.innerWidth - host.offsetWidth - PAD), e2.clientX - ox));
        var ny = Math.max(PAD, Math.min(Math.max(PAD, window.innerHeight - host.offsetHeight - PAD), e2.clientY - oy));
        host.style.setProperty("left", nx + "px", "important");
        host.style.setProperty("top", ny + "px", "important");
        host.style.setProperty("right", "auto", "important");
        host.style.setProperty("bottom", "auto", "important");
      }
      function up() {
        document.removeEventListener("mousemove", mv);
        document.removeEventListener("mouseup", up);
        g.style.cursor = "grab";
        try {
          localStorage.setItem(KEY, JSON.stringify({
            left: parseInt(host.style.left) || 0, top: parseInt(host.style.top) || 0 }));
        } catch (_) {}
      }
      document.addEventListener("mousemove", mv);
      document.addEventListener("mouseup", up);
    };
    g.ondblclick = function (ev) {
      ev.stopPropagation();
      try { localStorage.removeItem(KEY); } catch (_) {}
      host.setAttribute("style", base);
    };
    pill.appendChild(g);
  }

  // After each answer: an outline drawn once around the pill — a soft head with a tail
  // that fades continuously, leaving a faint line that then fades. Green when the answer
  // was focused, amber when it wasn't. Style "fade" just fades the outline in and out.
  // The choice is the add-on's setting, not the system's Reduce Motion, which Anki's web
  // view passes through and which would otherwise always turn the drawing off.
  // Drawn on a canvas for its ~0.9 s: the tail is stamped as closely spaced dots whose
  // strength falls off smoothly, so there are no bands between steps. The head doesn't
  // stop at the start: it glides on for OVER of a lap, slowing, and fades evenly over
  // the time that takes, so the end is one motion.
  var DURATION = 950, OVER = 0.75, PAD = 3, TAIL = 0.3;

  function playRing(kind, style) {
    var light = host.classList.contains("light");
    var rgb = kind === "focus" ? "0,204,51" : (light ? "190,148,10" : "255,204,0");
    var old = hud.querySelector("canvas.ring");
    if (old) { if (old.finish) old.finish("replaced"); else old.remove(); }
    var dpr = window.devicePixelRatio || 1;
    var pr = pill.getBoundingClientRect();
    var cssZoom = pill.currentCSSZoom || (pill.offsetWidth && Math.abs(pr.width - pill.offsetWidth) > 1 && Math.abs(pr.width / pill.offsetWidth - 1) > 0.02 ? pr.width / pill.offsetWidth : 1);
    if (!cssZoom) cssZoom = 1;
    var cv = document.createElement("canvas");
    cv.className = "ring";
    // Anchor via CSS box (not integer offsetLeft/offsetTop/offsetWidth/offsetHeight) so fractional
    // page zoom (setZoomFactor), CSS zoom, and DPI scaling keep the ring symmetric on all 4 sides.
    if (host.classList.contains("notch")) {
      var hr = hud.getBoundingClientRect();
      var pl = (pr.left - hr.left) / cssZoom, pt = (pr.top - hr.top) / cssZoom;
      var pw = pr.width ? pr.width / cssZoom : pill.offsetWidth;
      var ph = pr.height ? pr.height / cssZoom : pill.offsetHeight;
      cv.style.left = (pl - PAD) + "px";
      cv.style.top = (pt - PAD) + "px";
      cv.style.width = (pw + 2 * PAD) + "px";
      cv.style.height = (ph + 2 * PAD) + "px";
    } else {
      cv.style.left = -PAD + "px";
      cv.style.top = -PAD + "px";
      cv.style.width = "calc(100% + " + (2 * PAD) + "px)";
      cv.style.height = "calc(100% + " + (2 * PAD) + "px)";
    }
    hud.appendChild(cv);
    var cr = cv.getBoundingClientRect();
    var w = cr.width ? cr.width / cssZoom : pill.offsetWidth + 2 * PAD;
    var h = cr.height ? cr.height / cssZoom : pill.offsetHeight + 2 * PAD;
    var bw = Math.max(1, Math.round((cr.width || w) * dpr));
    var bh = Math.max(1, Math.round((cr.height || h) * dpr));
    cv.width = bw; cv.height = bh;
    var ctx = cv.getContext("2d");
    ctx.scale(bw / w, bh / h);

    // the outline: the pill's rounded rectangle, 2 px out; perimeter P, measured clockwise from
    // the left end of the top edge (where the canvas roundRect path starts too)
    var x0 = 1, y0 = 1, W = w - 2, H = h - 2, r = Math.min(14, H / 2), L = W - 2 * r, U = H - 2 * r, Q = Math.PI * r / 2;
    var P = 2 * (L + U) + 4 * Q;
    function arc(cx, cy, from, t) { var a = from + t / r; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; }
    function at(t) {
      var X = x0 + W, Y = y0 + H;
      if (t < L) return [x0 + r + t, y0];
      if ((t -= L) < Q) return arc(X - r, y0 + r, -Math.PI / 2, t);
      if ((t -= Q) < U) return [X, y0 + r + t];
      if ((t -= U) < Q) return arc(X - r, Y - r, 0, t);
      if ((t -= Q) < L) return [X - r - t, Y];
      if ((t -= L) < Q) return arc(x0 + r, Y - r, Math.PI / 2, t);
      if ((t -= Q) < U) return [x0, Y - r - t];
      return arc(x0 + r, y0 + r, Math.PI, t - U);
    }
    function outlinePath() {
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x0, y0, W, H, r);
      else {
        ctx.moveTo(x0 + r, y0); ctx.arcTo(x0 + W, y0, x0 + W, y0 + H, r); ctx.arcTo(x0 + W, y0 + H, x0, y0 + H, r);
        ctx.arcTo(x0, y0 + H, x0, y0, r); ctx.arcTo(x0, y0, x0 + W, y0, r); ctx.closePath();
      }
    }
    var lineA = light ? .3 : .22, headA = light ? .3 : .24;
    var ease = function (u) { return -(Math.cos(Math.PI * u) - 1) / 2; };    // gentle ease-in-out (sine)
    var t0 = performance.now(), still = style === "fade", end = still ? 1400 : DURATION;

    function draw(t) {
      ctx.clearRect(0, 0, w, h);
      if (still) {
        var k = Math.sin(Math.PI * Math.min(1, t / 1400));
        ctx.strokeStyle = "rgba(" + rgb + "," + (lineA * 1.6 * k) + ")"; ctx.lineWidth = 1.2;
        outlinePath(); ctx.stroke();
        return;
      }
      // 1.75 laps: about half a second to the start point, then a slowing, fading second lap
      var u = Math.min(1, t / DURATION);
      var head = ease(u) * P * (1 + OVER);
      var cross = Math.acos(1 - 2 / (1 + OVER)) / Math.PI;     // when the head passes the start
      var past = Math.min(1, Math.max(0, (u - cross) / (1 - cross)));
      var fade = 0.5 * (1 + Math.cos(Math.PI * past));
      // the line left behind
      ctx.setLineDash([Math.max(0, Math.min(head, P)), P + 10]);
      ctx.strokeStyle = "rgba(" + rgb + "," + (lineA * fade) + ")"; ctx.lineWidth = 1.2;
      outlinePath(); ctx.stroke(); ctx.setLineDash([]);
      // the head and its tail: dots every 0.5 px. Neighbouring dots overlap, so each one is
      // given the share that makes the stack add up to the intended strength (not several
      // times it), and the strength eases off along a cosine: level at the head, no edge
      // where the head ends and the tail begins, and a soft end.
      var tail = TAIL * P, step = 0.5, rad = 0.85, n = Math.max(1, Math.floor(tail / step));
      var share = step / (2 * rad);
      for (var i = n; i >= 0; i--) {
        var d = head - i * step;
        if (d < 0) continue;
        var f = i / n, A = headA * Math.pow(0.5 * (1 + Math.cos(Math.PI * f)), 1.6) * fade;
        if (A < 0.003) continue;
        var pt = at(d % P);
        ctx.fillStyle = "rgba(" + rgb + "," + (1 - Math.pow(1 - A, share)) + ")";
        ctx.beginPath(); ctx.arc(pt[0], pt[1], rad, 0, Math.PI * 2); ctx.fill();
      }
    }

    // Frames come from requestAnimationFrame; if that stalls (Qt's web view can pause it),
    // a 40 ms timer keeps the ring moving, and it's always gone shortly after its end,
    // whatever happens. How each ring went is reported for the diagnostic log.
    var frames = 0, timerFrames = 0, maxGap = 0, lastT = t0, done = false, err = "";
    var rafPending = false, timer = 0;
    function schedule() {
      if (!rafPending) {
        rafPending = true;
        requestAnimationFrame(function () { rafPending = false; tick(false); });
      }
      clearTimeout(timer);
      timer = setTimeout(function () { tick(true); }, 40);
    }
    function tick(viaTimer) {
      if (done) return;
      var now = performance.now();
      if (frames && now - lastT < 12) { schedule(); return; }   // both fired at once: draw once
      if (frames) maxGap = Math.max(maxGap, now - lastT);
      lastT = now;
      frames++;
      if (viaTimer) timerFrames++;
      var t = now - t0;
      try { draw(t); } catch (e) { err = String((e && e.message) || e); t = end; }
      if (t < end) schedule(); else finish("done");
    }
    function finish(why) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      clearTimeout(hard);
      cv.remove();
      try {
        if (window.pycmd) pycmd("heatmap:ringlog:" + JSON.stringify({ how: why, kind: kind, frames: frames,
          timer: timerFrames, gap: Math.round(maxGap), ms: Math.round(performance.now() - t0), err: err }));
      } catch (_) {}
    }
    cv.finish = finish;
    var hard = setTimeout(function () { finish("timeout"); }, end + 400);
    schedule();
  }

  window.RTMarker = {
    update: function (p) {
      ensure();
      if (mode !== (p.mode || "")) { mode = p.mode || ""; fits = null; clearTimeout(closing); close(); }
      if (!ticker) ticker = setInterval(tickPomo, 1000);
      var isSheet = mode === "sheet";
      setClass(hud, "sheet", isSheet);
      if (isSheet) setClass(hud, "left", !!p.left);
      var nextBase = "position:fixed !important; z-index:2147482000 !important; margin:0 !important;" +
                     "pointer-events:none !important;" + p.corner;
      var draggable = !!p.draggable;
      var styleChanged = nextBase !== lastBase;
      var dragChanged = draggable !== lastDraggable;
      base = nextBase;
      if (styleChanged || (dragChanged && !draggable)) {
        lastBase = nextBase;
        host.setAttribute("style", base);
      }
      if (beside !== !!p.notch) { beside = !!p.notch; fits = beside || null; }
      setClass(host, "notch", beside);
      setClass(host, "tight", !!p.tight);
      setClass(host, "small", !!p.small);
      push(!!p.push);
      setClass(host, "light", !p.night);
      setClass(host, "lite", !!p.lite);
      setClass(host, "noblur", !!p.noblur);
      var size = window.innerWidth + "x" + window.innerHeight;
      var sizeChanged = size !== lastSize;
      lastSize = size;
      var pillChanged = false;
      if (!isSheet) {
        var was = news;
        news = p.news || "";
        if (news && !was) wide = pill.offsetWidth;        // 0 the first time it's drawn
        var nextMinW = news && wide ? wide + "px" : "";
        if (pill.style.minWidth !== nextMinW) pill.style.minWidth = nextMinW;
        if (news) roomy(NEWS); else if (pill.style.maxWidth) pill.style.maxWidth = "";
        setClass(pill, "nin", !!news && news !== was);
        setClass(pill, "nout", !news && !!was);
        var nextPill = (p.paused ? '<span class="pz"><i></i><i></i></span>' : "") + (p.pill || "");
        pillChanged = nextPill !== lastPillHtml;
        if (pillChanged) {
          pill.innerHTML = nextPill;
          lastPillHtml = nextPill;
        }
        setClass(pill, "drift", p.focus === "drift");
        setClass(pill, "paused", !!p.paused);
        var nextPomo = p.pomo || "";
        if (nextPomo !== lastPomo) {
          if (lastPomo) lastPomo.split(" ").forEach(function (c) { if (c) pill.classList.remove(c); });
          if (nextPomo) nextPomo.split(" ").forEach(function (c) { if (c) pill.classList.add(c); });
          lastPomo = nextPomo;
        }
        var nextTitle = p.pomo_title || "";
        if (nextTitle !== lastPillTitle) {
          pill.title = nextTitle;
          lastPillTitle = nextTitle;
        }
        if (draggable) {
          if (pillChanged || !pill.querySelector(".grip")) addGrip();
          if (styleChanged || dragChanged || pillChanged || sizeChanged) applySaved();
        } else if (dragChanged) {
          var oldGrip = pill.querySelector(".grip");
          if (oldGrip) oldGrip.remove();
        }
        lastDraggable = draggable;
      } else {
        if (lastPillHtml) { pill.innerHTML = ""; lastPillHtml = null; }
        news = ""; wide = 0; lastDraggable = false;
      }
      panelHtml = p.panel || "";
      if (!panelHtml) {
        if (flushedPanelHtml) flushPanel();
        hud.classList.remove("open");
      } else if (hud.classList.contains("open") || p.preview) {
        flushPanel();
      }
      if (mode === "bar") { watchBar(); checkFit(); }
      // The pill redraws more than once per card: play each answer's ring once.
      if (p.ring && window.__rtRingId !== p.ring.id) {
        window.__rtRingId = p.ring.id;
        if (!isSheet && !(mode === "bar" && !fits)) playRing(p.ring.kind, p.ring.style);
      }
      tickPomo();
    },
    // the pill in the top bar was hovered (on) or left. A panel with a link to click waits a
    // moment, so the mouse can cross over to it.
    peek: function (on) {
      if (mode !== "sheet" || !host || !host.isConnected) return;
      clearTimeout(closing);
      if (on === "tap") on = !hud.classList.contains("open");
      if (on) {
        if (panelHtml && flushPanel()) tickPomo();
        if (panel.childNodes.length) hud.classList.add("open");
      }
      else if (panel.classList.contains("live")) closing = setTimeout(close, 350);
      else close();
    },
    isOpen: function () { return !!hud && !!host && host.isConnected && hud.classList.contains("open"); },
    remove: function () {
      clearInterval(ticker); ticker = 0; fits = null; news = ""; wide = 0;
      lastPillHtml = null; lastPillTitle = null; lastBase = null; lastPomo = "";
      lastDraggable = false; lastSize = ""; panelHtml = ""; flushedPanelHtml = null;
      if (host && host.parentNode) host.parentNode.removeChild(host);
      host = null;
    }
  };
})();

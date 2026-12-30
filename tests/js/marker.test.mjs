import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..", "..");
const MARKER_SRC = fs.readFileSync(path.join(ROOT, "addon", "marker.js"), "utf-8");

function makeMarkerEnv(opts = {}) {
  const dom = new JSDOM("<!doctype html><html><head></head><body></body></html>", {
    url: "http://localhost/",
    pretendToBeVisual: true,
    runScripts: "dangerously",
  });
  const { window } = dom;

  const pycmds = [];
  window.pycmd = (msg) => pycmds.push(msg);
  window.TX = (s) => s;

  // Deterministic viewport & DPR
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: opts.innerWidth ?? 1024,
  });
  Object.defineProperty(window, "innerHeight", {
    configurable: true,
    writable: true,
    value: opts.innerHeight ?? 768,
  });
  Object.defineProperty(window, "devicePixelRatio", {
    configurable: true,
    writable: true,
    value: opts.dpr ?? 1,
  });

  window.matchMedia = () => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
  });

  window.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };

  // Controllable rAF queue
  let rafId = 0;
  const rafQueue = new Map();
  window.requestAnimationFrame = (cb) => {
    const id = ++rafId;
    rafQueue.set(id, cb);
    return id;
  };
  window.cancelAnimationFrame = (id) => {
    rafQueue.delete(id);
  };
  function flushRaf(now = 0) {
    const batch = [...rafQueue.entries()];
    rafQueue.clear();
    for (const [, cb] of batch) cb(now);
  }

  // Element.prototype.animate stub
  if (!window.Element.prototype.animate) {
    window.Element.prototype.animate = function () {
      const anim = { onfinish: null, cancel() {}, finish() { if (this.onfinish) this.onfinish(); } };
      return anim;
    };
  }

  // Canvas 2D mock capturing calls
  const canvasCtxCalls = [];
  window.HTMLCanvasElement.prototype.getContext = function () {
    return {
      scale(x, y) { canvasCtxCalls.push(["scale", x, y]); },
      clearRect() {},
      beginPath() {},
      moveTo() {},
      arcTo() {},
      closePath() {},
      roundRect() {},
      stroke() {},
      setLineDash() {},
      arc() {},
      fill() {},
      strokeStyle: "",
      fillStyle: "",
      lineWidth: 1,
    };
  };

  // Default offsetWidth/offsetHeight so layout math is deterministic
  const rectMap = new WeakMap();
  const origGetBCR = window.Element.prototype.getBoundingClientRect;
  window.Element.prototype.getBoundingClientRect = function () {
    if (rectMap.has(this)) return rectMap.get(this);
    return origGetBCR.call(this);
  };
  function setRect(el, r) {
    rectMap.set(el, {
      left: r.left ?? 0,
      top: r.top ?? 0,
      right: (r.left ?? 0) + (r.width ?? 0),
      bottom: (r.top ?? 0) + (r.height ?? 0),
      width: r.width ?? 0,
      height: r.height ?? 0,
    });
  }

  // Load marker.js
  window.eval(MARKER_SRC);

  function cleanup() {
    try {
      window.RTMarker?.remove();
    } catch (_) {}
    dom.window.close();
  }

  return { dom, window, document: window.document, pycmds, flushRaf, setRect, canvasCtxCalls, cleanup };
}

function basePayload(overrides = {}) {
  return {
    mode: "",
    corner: "top:12px;right:12px;",
    night: true,
    lite: false,
    noblur: false,
    notch: false,
    tight: false,
    small: false,
    left: false,
    push: false,
    draggable: false,
    focus: "",
    paused: false,
    pomo: "",
    pomo_title: "",
    pill: "<span>10</span>",
    panel: '<div class="sec">Details</div>',
    news: "",
    preview: false,
    ...overrides,
  };
}

test("creates <ret-marker> with open shadow root only once", (t) => {
  const env = makeMarkerEnv();
  t.after(env.cleanup);

  env.window.RTMarker.update(basePayload());
  const hosts = env.document.querySelectorAll("ret-marker");
  assert.equal(hosts.length, 1);
  const host = hosts[0];
  assert.ok(host.shadowRoot);

  // Calling update again reuses the exact same host & shadow root
  env.window.RTMarker.update(basePayload({ pill: "<span>11</span>" }));
  const hosts2 = env.document.querySelectorAll("ret-marker");
  assert.equal(hosts2.length, 1);
  assert.equal(hosts2[0], host);
});

test("lazy panel flush skips closed panel writes and flushes on open/hover/peek/preview", (t) => {
  const env = makeMarkerEnv();
  t.after(env.cleanup);

  env.window.RTMarker.update(basePayload({ panel: '<div class="sec">Lazy 1</div>' }));
  const host = env.document.querySelector("ret-marker");
  const root = host.shadowRoot;
  const pill = root.querySelector(".pill");
  const panel = root.querySelector(".panel");

  // Closed panel must NOT have written innerHTML yet
  assert.equal(panel.innerHTML, "");

  // mouseenter flushes and opens panel
  pill.dispatchEvent(new env.window.MouseEvent("mouseenter", { bubbles: false }));
  assert.equal(panel.innerHTML, '<div class="sec">Lazy 1</div>');
  assert.equal(env.window.RTMarker.isOpen(), true);

  // Empty panel clears HTML and closes
  env.window.RTMarker.update(basePayload({ panel: "" }));
  assert.equal(panel.innerHTML, "");
  assert.equal(env.window.RTMarker.isOpen(), false);

  // preview: true forces immediate flush even while closed
  env.window.RTMarker.update(basePayload({ panel: '<div class="sec">Preview</div>', preview: true }));
  assert.equal(panel.innerHTML, '<div class="sec">Preview</div>');

  // Switch to sheet mode and test peek(true) / peek("tap")
  env.window.RTMarker.update(basePayload({ mode: "sheet", panel: '<div class="sec">Sheet A</div>' }));
  assert.equal(panel.innerHTML, '<div class="sec">Preview</div>'); // not flushed until peek
  env.window.RTMarker.peek(true);
  assert.equal(panel.innerHTML, '<div class="sec">Sheet A</div>');
  assert.equal(env.window.RTMarker.isOpen(), true);
  env.window.RTMarker.peek("tap");
  assert.equal(env.window.RTMarker.isOpen(), false);
  env.window.RTMarker.update(basePayload({ mode: "sheet", panel: '<div class="sec">Sheet B</div>' }));
  env.window.RTMarker.peek("tap");
  assert.equal(panel.innerHTML, '<div class="sec">Sheet B</div>');
  assert.equal(env.window.RTMarker.isOpen(), true);
});

test("redundant update() calls skip pill/base/title/pomo DOM mutations", (t) => {
  const env = makeMarkerEnv();
  t.after(env.cleanup);

  const p = basePayload({ pill: "<span>42</span>", pomo: "brk click", pomo_title: "Break" });
  env.window.RTMarker.update(p);
  const host = env.document.querySelector("ret-marker");
  const pill = host.shadowRoot.querySelector(".pill");
  const firstChild = pill.firstChild;

  // Track setAttribute calls on host
  let styleSets = 0;
  const origSetAttr = host.setAttribute.bind(host);
  host.setAttribute = (k, v) => {
    if (k === "style") styleSets++;
    return origSetAttr(k, v);
  };

  env.window.RTMarker.update(p);
  assert.equal(pill.firstChild, firstChild, "pill innerHTML should not be rewritten");
  assert.equal(styleSets, 0, "host style should not be rewritten");
  assert.equal(pill.title, "Break");
  assert.ok(pill.classList.contains("brk"));
  assert.ok(pill.classList.contains("click"));
});

test("toggles noblur, lite, light, notch, tight, small, sheet, drift, paused, pomo classes", (t) => {
  const env = makeMarkerEnv();
  t.after(env.cleanup);

  env.window.RTMarker.update(basePayload({
    night: false,
    lite: true,
    noblur: true,
    notch: true,
    tight: true,
    small: true,
    focus: "drift",
    paused: true,
    pomo: "brk click",
  }));
  const host = env.document.querySelector("ret-marker");
  const hud = host.shadowRoot.querySelector(".hud");
  const pill = host.shadowRoot.querySelector(".pill");

  for (const c of ["light", "lite", "noblur", "notch", "tight", "small"]) {
    assert.ok(host.classList.contains(c), `host should have .${c}`);
  }
  for (const c of ["drift", "paused", "brk", "click"]) {
    assert.ok(pill.classList.contains(c), `pill should have .${c}`);
  }
  assert.equal(hud.classList.contains("sheet"), false);

  env.window.RTMarker.update(basePayload({
    mode: "sheet",
    night: true,
    lite: false,
    noblur: false,
    notch: false,
    tight: false,
    small: false,
  }));
  for (const c of ["light", "lite", "noblur", "notch", "tight", "small"]) {
    assert.equal(host.classList.contains(c), false, `host should NOT have .${c}`);
  }
  assert.ok(hud.classList.contains("sheet"));
});

test("entering mode: 'sheet' clears pill.innerHTML and resets stale state", (t) => {
  const env = makeMarkerEnv();
  t.after(env.cleanup);

  env.window.RTMarker.update(basePayload({
    mode: "",
    pill: "<span>99</span>",
    news: "Sync done",
    draggable: true,
  }));
  const host = env.document.querySelector("ret-marker");
  const pill = host.shadowRoot.querySelector(".pill");
  assert.ok(pill.innerHTML.includes("99"));
  assert.ok(pill.querySelector(".grip"));

  env.window.RTMarker.update(basePayload({ mode: "sheet", pill: "<span>99</span>", draggable: true }));
  assert.equal(pill.innerHTML, "");

  // Returning to non-sheet re-renders pill & re-adds grip cleanly
  env.window.RTMarker.update(basePayload({ mode: "", pill: "<span>99</span>", draggable: true }));
  assert.ok(pill.innerHTML.includes("99"));
  assert.ok(pill.querySelector(".grip"));
});

test("applySaved() and dragging clamp coordinates to [PAD, max(PAD, innerWidth - offsetWidth - PAD)]", (t) => {
  const env = makeMarkerEnv({ innerWidth: 300, innerHeight: 200 });
  t.after(env.cleanup);

  env.window.localStorage.setItem("ret-marker-pos", JSON.stringify({ left: 9999, top: -50 }));
  env.window.RTMarker.update(basePayload({ draggable: true }));
  const host = env.document.querySelector("ret-marker");
  Object.defineProperty(host, "offsetWidth", { configurable: true, value: 120 });
  Object.defineProperty(host, "offsetHeight", { configurable: true, value: 34 });

  // Trigger applySaved via size change
  env.window.innerWidth = 301;
  env.window.RTMarker.update(basePayload({ draggable: true }));
  // max left = 301 - 120 - 3 = 178, min top = 3
  assert.equal(host.style.left, "178px");
  assert.equal(host.style.top, "3px");

  // Tiny viewport: innerWidth < offsetWidth + 2*PAD (no negative coordinates)
  env.window.innerWidth = 80;
  env.window.innerHeight = 30;
  env.window.localStorage.setItem("ret-marker-pos", JSON.stringify({ left: 500, top: 500 }));
  env.window.RTMarker.update(basePayload({ draggable: true }));
  assert.equal(host.style.left, "3px");
  assert.equal(host.style.top, "3px");

  // Dragging beyond viewport bounds clamps as well
  env.window.innerWidth = 300;
  env.window.innerHeight = 200;
  const grip = host.shadowRoot.querySelector(".grip");
  env.setRect(host, { left: 10, top: 10, width: 120, height: 34 });
  grip.onmousedown({
    preventDefault() {},
    stopPropagation() {},
    clientX: 20,
    clientY: 20,
  });
  env.document.dispatchEvent(new env.window.MouseEvent("mousemove", { clientX: -100, clientY: 999 }));
  assert.equal(host.style.left, "3px");
  assert.equal(host.style.top, "163px"); // 200 - 34 - 3
  env.document.dispatchEvent(new env.window.MouseEvent("mouseup"));
  const saved = JSON.parse(env.window.localStorage.getItem("ret-marker-pos"));
  assert.deepEqual(saved, { left: 3, top: 163 });

  // Double-click on .grip clears localStorage and restores base style
  const baseCorner = "top:12px;right:12px;";
  grip.ondblclick({ stopPropagation() {} });
  assert.equal(env.window.localStorage.getItem("ret-marker-pos"), null);
  assert.ok(host.getAttribute("style").includes(baseCorner));
});

test("tickPomo() formats M:SS, clamps at 0:00, and updates .pomo-arc stroke-dasharray", (t) => {
  const env = makeMarkerEnv();
  t.after(env.cleanup);

  const realNow = env.window.Date.now;
  env.window.Date.now = () => 100_000;
  t.after(() => { env.window.Date.now = realNow; });

  const pillHtml =
    '<span class="grp"><svg><circle class="pomo-arc" stroke-dasharray="50.27 50.27"></circle></svg>' +
    '<span class="pomo-t" data-end="225000" data-total="250"></span></span>';
  env.window.RTMarker.update(basePayload({ pill: pillHtml }));
  const root = env.document.querySelector("ret-marker").shadowRoot;
  const label = root.querySelector(".pomo-t");
  const arc = root.querySelector(".pomo-arc");

  // 125s remaining out of 250s -> 2:05 and half circumference (25.14 50.27)
  assert.equal(label.textContent, "2:05");
  assert.equal(arc.getAttribute("stroke-dasharray"), "25.14 50.27");

  // Past end time clamps at 0:00 and 0.00 dasharray
  env.window.Date.now = () => 300_000;
  env.window.RTMarker.update(basePayload({ pill: pillHtml }));
  assert.equal(label.textContent, "0:00");
  assert.equal(arc.getAttribute("stroke-dasharray"), "0.00 50.27");
});

test("playRing() deduplicates by ring.id, anchors box vs notch, scales DPR, and replaces/removes canvas", (t) => {
  const env = makeMarkerEnv({ dpr: 2 });
  t.after(env.cleanup);

  // Non-notch anchoring
  env.window.RTMarker.update(basePayload({
    notch: false,
    ring: { id: "r1", kind: "focus", style: "fade" },
  }));
  const host = env.document.querySelector("ret-marker");
  const hud = host.shadowRoot.querySelector(".hud");
  const pill = host.shadowRoot.querySelector(".pill");
  const cv1 = hud.querySelector("canvas.ring");
  assert.ok(cv1, "first ring canvas should be created");
  assert.equal(cv1.style.left, "-3px");
  assert.equal(cv1.style.top, "-3px");
  assert.equal(cv1.style.width, "calc(100% + 6px)");
  assert.equal(cv1.style.height, "calc(100% + 6px)");

  // Same ring.id must NOT create or replace the canvas
  env.window.RTMarker.update(basePayload({
    notch: false,
    ring: { id: "r1", kind: "focus", style: "fade" },
  }));
  assert.equal(hud.querySelector("canvas.ring"), cv1);

  // Replacing with a new ring.id in notch mode cancels previous canvas and uses rect / cssZoom
  env.setRect(hud, { left: 100, top: 20, width: 200, height: 40 });
  env.setRect(pill, { left: 140, top: 25, width: 100, height: 30 });
  Object.defineProperty(pill, "offsetWidth", { configurable: true, value: 100 });
  Object.defineProperty(pill, "offsetHeight", { configurable: true, value: 30 });
  // Simulate CSS zoom = 2
  pill.currentCSSZoom = 2;

  env.window.RTMarker.update(basePayload({
    notch: true,
    ring: { id: "r2", kind: "slow", style: "fade" },
  }));
  const cv2 = hud.querySelector("canvas.ring");
  assert.ok(cv2 && cv2 !== cv1);
  assert.equal(cv1.isConnected, false, "prior ring canvas should be removed on replacement");
  assert.ok(env.pycmds.some((c) => c.startsWith("heatmap:ringlog:") && c.includes('"how":"replaced"')));
  // pl = (140 - 100) / 2 = 20 -> 20 - 3 = 17px
  assert.equal(cv2.style.left, "17px");
  assert.equal(cv2.style.width, "56px"); // (100/2) + 6

  // Finish removes canvas
  cv2.finish("timeout");
  assert.equal(cv2.isConnected, false);
  assert.ok(env.pycmds.some((c) => c.startsWith("heatmap:ringlog:") && c.includes('"how":"timeout"')));
});

test("checkFit() toggles .noxt and emits heatmap:ls:fit:0/1 only on state change", (t) => {
  const env = makeMarkerEnv();
  t.after(env.cleanup);

  const tb = env.document.createElement("div");
  tb.className = "toolbar";
  env.document.body.appendChild(tb);
  env.setRect(tb, { left: 100, top: 0, width: 400, height: 36 });

  env.window.RTMarker.update(basePayload({
    mode: "bar",
    pill: '<span>10</span><span class="xt">extra</span>',
  }));
  const host = env.document.querySelector("ret-marker");
  const pill = host.shadowRoot.querySelector(".pill");
  const xt = pill.querySelector(".xt");

  // Initial update() emitted fit:1 (default 0x0 pill rect doesn't overlap); reset to test transitions.
  env.pycmds.length = 0;

  // Overlapping toolbar -> fit:0 and .noxt
  env.setRect(pill, { left: 200, top: 0, width: 100, height: 34 });
  env.window.dispatchEvent(new env.window.Event("resize"));
  assert.ok(pill.classList.contains("noxt"));
  const fitEvents1 = env.pycmds.filter((c) => c.startsWith("heatmap:ls:fit:"));
  assert.deepEqual(fitEvents1, ["heatmap:ls:fit:0"]);

  // Repeat resize with no state change -> no duplicate event
  env.window.dispatchEvent(new env.window.Event("resize"));
  assert.equal(env.pycmds.filter((c) => c.startsWith("heatmap:ls:fit:")).length, 1);

  // Move pill clear of toolbar -> fit:1 and removes .noxt
  env.setRect(pill, { left: 600, top: 0, width: 100, height: 34 });
  env.window.dispatchEvent(new env.window.Event("resize"));
  assert.equal(pill.classList.contains("noxt"), false);
  assert.deepEqual(env.pycmds.filter((c) => c.startsWith("heatmap:ls:fit:")), [
    "heatmap:ls:fit:0",
    "heatmap:ls:fit:1",
  ]);
  assert.ok(xt);
});

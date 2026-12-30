import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..", "..");

function runPython(code) {
  let lastErr = null;
  for (const bin of ["python", "python3"]) {
    try {
      return execFileSync(bin, ["-c", code], {
        cwd: ROOT,
        encoding: "utf-8",
        maxBuffer: 20 * 1024 * 1024,
      });
    } catch (err) {
      if (err && err.code === "ENOENT") {
        lastErr = err;
        continue;
      }
      throw err;
    }
  }
  throw lastErr || new Error("Neither python nor python3 was found on PATH");
}

const STATS_JS_TEMPLATE = runPython(String.raw`
import ast, importlib.util, pathlib

lang_spec = importlib.util.spec_from_file_location("lang", "addon/lang.py")
lang = importlib.util.module_from_spec(lang_spec)
lang_spec.loader.exec_module(lang)
lang.use("en")

src = pathlib.Path("addon/stats_view.py").read_text(encoding="utf-8")
tree = ast.parse(src, filename="addon/stats_view.py")
raw_js = None
for node in tree.body:
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "_JS":
                raw_js = node.value.value
                break
if raw_js is None:
    raise RuntimeError("Could not extract _JS from addon/stats_view.py")

print(lang.js(raw_js))
`);

function makePayload({ step, buckets, can_zoom_out = false, zoom_out_label = "", growth = null }) {
  const zeros7x24 = () => Array.from({ length: 7 }, () => Array.from({ length: 24 }, () => [0, 0, 0, 0]));
  const zeros7x24Pair = () => Array.from({ length: 7 }, () => Array.from({ length: 24 }, () => [0, 0]));
  const nulls7x24 = () => Array.from({ length: 7 }, () => Array(24).fill(null));

  return {
    rng: step === 1 ? "month" : "year",
    step,
    bridge: step === 1 ? 3 : 1,
    mode: "deck",
    lo: buckets[0].s,
    hi: buckets[buckets.length - 1].e,
    has_focus: false,
    can_zoom_out,
    zoom_out_label,
    ro: 4,
    punch_mode: "cards",
    punch: zeros7x24(),
    punch_f: zeros7x24Pair(),
    punch_fc: nulls7x24(),
    gaps: [{ short: "1d", long: "1 day", n: 0, ret: null }],
    growth: growth || buckets.map((_, i) => ({ learning: 0, young: 2, mature: 5 + i })),
    topics: [],
    solo: true,
    mem_kind: "Stability",
    topic_word: "Deck",
    topic_one: "Deck",
    topics_shown: 7,
    hard: [],
    hard_shown: 8,
    tiles: { ret: 0.9, n: 100, span: buckets.length },
    colors: {
      reviews: "#4fb3fb",
      new: "#99d0f8",
      forgot: "#e74c3c",
      base: "#4fb3fb",
      empty: "#ebedf0",
      glow: ["#ebedf0", "#4fb3fb"],
      fg: "#1d2733",
      page: "#ffffff",
      weak_bg: "#e74c3c30",
      weak_text: "#8a2218",
      strong_bg: "#4fb3fb30",
      strong_text: "#1a568a",
    },
    buckets,
  };
}

function mountStatsView(payload) {
  const zoutLabel = payload.zoom_out_label || "Zoom out";
  const zoutBtn = payload.can_zoom_out ? `<button class="btn zout" id="zout">← ${zoutLabel}</button>` : "";
  const html = `<!doctype html><html><head></head><body>
    <div class="head">
      <button id="hm-scope">All decks</button>
      <div class="seg"><button data-r="month">30 days</button><button data-r="active">Active Range</button></div>
      <div class="dates"><button id="hm-from"></button><button id="hm-to"></button></div>
    </div>
    <div><div class="title">${zoutBtn}</div><svg id="buckets"></svg></div>
    <div><span id="punchnote"></span><span id="pmode"><button data-m="cards">Cards</button></span><svg id="punch"></svg></div>
    <div><svg id="gaps"></svg></div>
    <div><span id="growthnote"></span><svg id="growth"></svg></div>
    <div><div id="topics"></div><button id="moret"></button></div>
    <div><div id="hard"></div><button id="morehard"></button><button id="openhard"></button></div>
    <div id="tip"></div>
    <div id="ctx" role="menu" aria-hidden="true"></div>
  </body></html>`;

  const dom = new JSDOM(html, {
    url: "http://localhost/",
    pretendToBeVisual: true,
    runScripts: "dangerously",
  });
  const { window } = dom;
  const pycmds = [];
  window.pycmd = (cmd) => pycmds.push(cmd);

  Object.defineProperty(window, "innerWidth", { configurable: true, value: 1000 });
  Object.defineProperty(window, "innerHeight", { configurable: true, value: 800 });

  const ctx = window.document.getElementById("ctx");
  Object.defineProperty(ctx, "offsetWidth", { configurable: true, get: () => 210 });
  Object.defineProperty(ctx, "offsetHeight", { configurable: true, get: () => 180 });

  const tip = window.document.getElementById("tip");
  Object.defineProperty(tip, "offsetWidth", { configurable: true, get: () => 180 });
  Object.defineProperty(tip, "offsetHeight", { configurable: true, get: () => 90 });

  const script = STATS_JS_TEMPLATE.replace("%DATA%", JSON.stringify(payload).replace(/<\//g, "<\\/"));
  window.eval(script);

  return {
    dom,
    window,
    document: window.document,
    pycmds,
    svg: window.document.getElementById("buckets"),
    ctx,
    tip,
    cleanup() {
      dom.window.close();
    },
  };
}

function menuButtons(ctx) {
  return [...ctx.querySelectorAll("button.ctx-it")];
}

// ---------------------------------------------------------------------------
// Daily bars (step === 1)
// ---------------------------------------------------------------------------

test("daily bar dblclick emits stats:day for both non-empty and empty bars", (t) => {
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: "Mon, Jan 6", tick: "", s: "2025-01-06", e: "2025-01-06", rev: 12, new: 3, bad: 1, ret: 0.9, focus: null, spc: 4.5, hours: 0.1, nw: 3 },
      { name: "Tue, Jan 7", tick: "", s: "2025-01-07", e: "2025-01-07", rev: 0, new: 0, bad: 0, ret: null, focus: null, spc: null, hours: 0, nw: 0 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const nonEmptyBar = env.svg.querySelector('rect[data-i="0"]');
  const emptyBar = env.svg.querySelector('rect[data-i="1"]');

  nonEmptyBar.dispatchEvent(new env.window.MouseEvent("dblclick", { bubbles: true }));
  emptyBar.dispatchEvent(new env.window.MouseEvent("dblclick", { bubbles: true }));

  assert.deepEqual(env.pycmds, ["stats:day:2025-01-06", "stats:day:2025-01-07"]);
});

test("daily bar contextmenu shows daily actions, disables browser on empty bar, and escapes HTML caption", (t) => {
  const maliciousName = 'Wed, Jan 8 <script>alert(1)</script> & <b>tag</b>';
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: maliciousName, tick: "", s: "2025-01-08", e: "2025-01-08", rev: 10, new: 2, bad: 0, ret: 1.0, focus: null, spc: 3.0, hours: 0.05, nw: 2 },
      { name: "Thu, Jan 9", tick: "", s: "2025-01-09", e: "2025-01-09", rev: 0, new: 0, bad: 0, ret: null, focus: null, spc: null, hours: 0, nw: 0 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  // Non-empty bar with HTML characters in caption
  const bar0 = env.svg.querySelector('rect[data-i="0"]');
  const ev0 = new env.window.MouseEvent("contextmenu", {
    bubbles: true,
    cancelable: true,
    clientX: 950,
    clientY: 760,
  });
  bar0.dispatchEvent(ev0);

  assert.equal(ev0.defaultPrevented, true);
  assert.equal(env.ctx.style.display, "block");
  assert.equal(env.ctx.getAttribute("aria-hidden"), "false");

  const cap = env.ctx.querySelector(".ctx-cap");
  assert.equal(cap.textContent, maliciousName);
  assert.equal(cap.children.length, 0);

  // Position clamped inside viewport (innerWidth 1000 - offsetWidth 210 - 8 = 782; y flipped above cursor)
  assert.equal(env.ctx.style.left, "782px");
  assert.equal(env.ctx.style.top, "580px");

  const items0 = menuButtons(env.ctx);
  assert.deepEqual(
    items0.map((b) => b.textContent),
    [
      "Open Daily Details",
      "Set as start date",
      "Set as end date",
      "Open reviewed cards in Browser",
      "Edit day note",
    ]
  );
  assert.equal(items0.some((b) => b.textContent === "Zoom to this period"), false);
  assert.equal(items0[3].disabled, false);

  // Empty bar disables "Open reviewed cards in Browser"
  const bar1 = env.svg.querySelector('rect[data-i="1"]');
  bar1.dispatchEvent(
    new env.window.MouseEvent("contextmenu", {
      bubbles: true,
      cancelable: true,
      clientX: 100,
      clientY: 100,
    })
  );
  const items1 = menuButtons(env.ctx);
  assert.equal(items1[3].textContent, "Open reviewed cards in Browser");
  assert.equal(items1[3].disabled, true);
});

// ---------------------------------------------------------------------------
// Multi-day bars (step === 7)
// ---------------------------------------------------------------------------

test("multi-day bar dblclick emits stats:zoom and contextmenu omits daily-only actions", (t) => {
  const payload = makePayload({
    step: 7,
    buckets: [
      { name: "Jan 1 – 7", tick: "Jan", s: "2025-01-01", e: "2025-01-07", rev: 40, new: 10, bad: 4, ret: 0.9, focus: null, spc: 5.0, hours: 0.4, nw: 10 },
      { name: "Jan 8 – 14", tick: "", s: "2025-01-08", e: "2025-01-14", rev: 0, new: 0, bad: 0, ret: null, focus: null, spc: null, hours: 0, nw: 0 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const bar0 = env.svg.querySelector('rect[data-i="0"]');
  bar0.dispatchEvent(new env.window.MouseEvent("dblclick", { bubbles: true }));
  assert.deepEqual(env.pycmds, ["stats:zoom:2025-01-01:2025-01-07"]);

  bar0.dispatchEvent(
    new env.window.MouseEvent("contextmenu", {
      bubbles: true,
      cancelable: true,
      clientX: 120,
      clientY: 140,
    })
  );
  assert.equal(env.ctx.style.display, "block");
  const items = menuButtons(env.ctx);
  assert.deepEqual(
    items.map((b) => b.textContent),
    [
      "Zoom to this period",
      "Set as start date",
      "Set as end date",
      "Open reviewed cards in Browser",
    ]
  );
  assert.equal(items.some((b) => b.textContent === "Open Daily Details"), false);
  assert.equal(items.some((b) => b.textContent === "Edit day note"), false);
});

// ---------------------------------------------------------------------------
// Menu item clicks, Escape handling, outside mousedown, and tooltip hints
// ---------------------------------------------------------------------------

test("clicking menu items emits expected pycmd and closes #ctx", (t) => {
  const daily = makePayload({
    step: 1,
    buckets: [
      { name: "Jan 10", tick: "", s: "2025-01-10", e: "2025-01-10", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(daily);
  t.after(env.cleanup);

  const bar = env.svg.querySelector('rect[data-i="0"]');
  const expectedByLabel = [
    ["Open Daily Details", "stats:day:2025-01-10"],
    ["Set as start date", "stats:from:2025-01-10"],
    ["Set as end date", "stats:to:2025-01-10"],
    ["Open reviewed cards in Browser", "stats:browse_span:2025-01-10:2025-01-10"],
    ["Edit day note", "stats:note:2025-01-10"],
  ];

  for (const [label, expectedCmd] of expectedByLabel) {
    bar.dispatchEvent(
      new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
    );
    const btn = menuButtons(env.ctx).find((b) => b.textContent === label);
    assert.ok(btn, `missing menu item: ${label}`);
    btn.click();
    assert.equal(env.ctx.style.display, "none");
    assert.equal(env.ctx.getAttribute("aria-hidden"), "true");
    assert.equal(env.pycmds[env.pycmds.length - 1], expectedCmd);
  }

  // Also check "Zoom to this period" on multi-day bar
  const weekly = makePayload({
    step: 7,
    buckets: [
      { name: "Jan 1 – 7", tick: "", s: "2025-01-01", e: "2025-01-07", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const envW = mountStatsView(weekly);
  t.after(envW.cleanup);
  envW.svg.querySelector('rect[data-i="0"]').dispatchEvent(
    new envW.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
  );
  const zoomBtn = menuButtons(envW.ctx).find((b) => b.textContent === "Zoom to this period");
  zoomBtn.click();
  assert.equal(envW.ctx.style.display, "none");
  assert.deepEqual(envW.pycmds, ["stats:zoom:2025-01-01:2025-01-07"]);
});

test("Escape closes #ctx first without stats:close, then emits stats:close on second Escape", (t) => {
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: "Jan 10", tick: "", s: "2025-01-10", e: "2025-01-10", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  env.svg.querySelector('rect[data-i="0"]').dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
  );
  assert.equal(env.ctx.style.display, "block");

  env.document.dispatchEvent(new env.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.equal(env.ctx.style.display, "none");
  assert.equal(env.ctx.getAttribute("aria-hidden"), "true");
  assert.deepEqual(env.pycmds, []);

  env.document.dispatchEvent(new env.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.deepEqual(env.pycmds, ["stats:close"]);
});

test("mousedown outside #ctx closes #ctx while mousedown inside keeps it open", (t) => {
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: "Jan 10", tick: "", s: "2025-01-10", e: "2025-01-10", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  env.svg.querySelector('rect[data-i="0"]').dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
  );
  assert.equal(env.ctx.style.display, "block");

  env.ctx.querySelector(".ctx-cap").dispatchEvent(new env.window.MouseEvent("mousedown", { bubbles: true }));
  assert.equal(env.ctx.style.display, "block");

  env.document.body.dispatchEvent(new env.window.MouseEvent("mousedown", { bubbles: true }));
  assert.equal(env.ctx.style.display, "none");
  assert.equal(env.ctx.getAttribute("aria-hidden"), "true");
});

test("tooltip hover hint differs for daily vs multi-day bars", (t) => {
  const daily = makePayload({
    step: 1,
    buckets: [
      { name: "Jan 10", tick: "", s: "2025-01-10", e: "2025-01-10", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const envD = mountStatsView(daily);
  t.after(envD.cleanup);

  envD.svg.querySelector('rect[data-i="0"]').dispatchEvent(
    new envD.window.MouseEvent("mousemove", { bubbles: true, clientX: 80, clientY: 80 })
  );
  assert.equal(envD.tip.style.display, "block");
  assert.match(envD.tip.innerHTML, /Double-click for details · Right-click for options/);

  const weekly = makePayload({
    step: 7,
    buckets: [
      { name: "Jan 1 – 7", tick: "", s: "2025-01-01", e: "2025-01-07", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const envW = mountStatsView(weekly);
  t.after(envW.cleanup);

  envW.svg.querySelector('rect[data-i="0"]').dispatchEvent(
    new envW.window.MouseEvent("mousemove", { bubbles: true, clientX: 80, clientY: 80 })
  );
  assert.equal(envW.tip.style.display, "block");
  assert.match(envW.tip.innerHTML, /Double-click to zoom · Right-click for options/);
});

// ---------------------------------------------------------------------------
// Narrow 2-day bars, clipped 1-day bars, and zoom-out controls
// ---------------------------------------------------------------------------

test("narrow 2-day bar shows 'Zoom to daily view' and emits stats:zoom on dblclick", (t) => {
  const payload = makePayload({
    step: 2,
    buckets: [
      { name: "Mar 10 – 11", tick: "Mar 10", s: "2026-03-10", e: "2026-03-11", rev: 8, new: 2, bad: 1, ret: 0.88, focus: null, spc: 4.0, hours: 0.1, nw: 2 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const bar = env.svg.querySelector('rect[data-i="0"]');
  bar.dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 100, clientY: 100 })
  );
  const items = menuButtons(env.ctx);
  assert.deepEqual(
    items.map((b) => b.textContent),
    [
      "Zoom to daily view",
      "Set as start date",
      "Set as end date",
      "Open reviewed cards in Browser",
    ]
  );
  assert.equal(items.some((b) => b.textContent === "Zoom to this period"), false);

  bar.dispatchEvent(new env.window.MouseEvent("dblclick", { bubbles: true }));
  assert.deepEqual(env.pycmds, ["stats:zoom:2026-03-10:2026-03-11"]);
});

test("clipped 1-day edge bar on monthly chart is treated as a single day", (t) => {
  const payload = makePayload({
    step: 0,
    buckets: [
      { name: "Sun, Mar 1", tick: "Mar", s: "2026-03-01", e: "2026-03-01", rev: 6, new: 1, bad: 0, ret: 1.0, focus: null, spc: 3.5, hours: 0.05, nw: 1 },
      { name: "Mar 2 – 31", tick: "", s: "2026-03-02", e: "2026-03-31", rev: 30, new: 5, bad: 2, ret: 0.93, focus: null, spc: 4.0, hours: 0.3, nw: 5 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const edgeBar = env.svg.querySelector('rect[data-i="0"]');
  edgeBar.dispatchEvent(new env.window.MouseEvent("dblclick", { bubbles: true }));
  assert.deepEqual(env.pycmds, ["stats:day:2026-03-01"]);

  edgeBar.dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 80, clientY: 80 })
  );
  const labels = menuButtons(env.ctx).map((b) => b.textContent);
  assert.ok(labels.includes("Open Daily Details"));
  assert.ok(labels.includes("Edit day note"));
  assert.equal(labels.includes("Zoom to daily view"), false);
  assert.equal(labels.includes("Zoom to this period"), false);

  env.document.dispatchEvent(new env.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.equal(env.ctx.style.display, "none");

  edgeBar.dispatchEvent(
    new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 80, clientY: 80 })
  );
  assert.equal(env.tip.style.display, "block");
  assert.match(env.tip.innerHTML, /Double-click for details · Right-click for options/);
});

test("can_zoom_out=true enables #zout button, contextmenu item, Escape, Backspace, and Alt+ArrowLeft", (t) => {
  const payload = makePayload({
    step: 1,
    can_zoom_out: true,
    buckets: [
      { name: "Mar 10", tick: "", s: "2026-03-10", e: "2026-03-10", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  // #zout button click emits stats:zoom_out
  const zoutBtn = env.document.getElementById("zout");
  assert.ok(zoutBtn);
  zoutBtn.click();
  assert.deepEqual(env.pycmds, ["stats:zoom_out"]);

  // contextmenu includes "Zoom out" and clicking it emits stats:zoom_out
  const bar = env.svg.querySelector('rect[data-i="0"]');
  bar.dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
  );
  const zoomOutItem = menuButtons(env.ctx).find((b) => b.textContent === "Zoom out");
  assert.ok(zoomOutItem);
  zoomOutItem.click();
  assert.equal(env.ctx.style.display, "none");
  assert.deepEqual(env.pycmds, ["stats:zoom_out", "stats:zoom_out"]);

  // Escape closes #ctx first, then next Escape emits stats:zoom_out (NOT stats:close)
  bar.dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
  );
  assert.equal(env.ctx.style.display, "block");
  env.document.dispatchEvent(new env.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.equal(env.ctx.style.display, "none");
  assert.deepEqual(env.pycmds, ["stats:zoom_out", "stats:zoom_out"]);

  env.document.dispatchEvent(new env.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.deepEqual(env.pycmds, ["stats:zoom_out", "stats:zoom_out", "stats:zoom_out"]);
  assert.equal(env.pycmds.includes("stats:close"), false);

  // Backspace and Alt+ArrowLeft emit stats:zoom_out
  const bsEv = new env.window.KeyboardEvent("keydown", { key: "Backspace", bubbles: true, cancelable: true });
  env.document.dispatchEvent(bsEv);
  assert.equal(bsEv.defaultPrevented, true);

  const altLeftEv = new env.window.KeyboardEvent("keydown", { key: "ArrowLeft", altKey: true, bubbles: true, cancelable: true });
  env.document.dispatchEvent(altLeftEv);
  assert.equal(altLeftEv.defaultPrevented, true);

  assert.deepEqual(env.pycmds, [
    "stats:zoom_out",
    "stats:zoom_out",
    "stats:zoom_out",
    "stats:zoom_out",
    "stats:zoom_out",
  ]);
});

test("can_zoom_out=false omits #zout and Backspace / Alt+ArrowLeft do not emit stats:zoom_out", (t) => {
  const payload = makePayload({
    step: 1,
    can_zoom_out: false,
    buckets: [
      { name: "Mar 10", tick: "", s: "2026-03-10", e: "2026-03-10", rev: 5, new: 1, bad: 0, ret: null, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  assert.equal(env.document.getElementById("zout"), null);

  env.svg.querySelector('rect[data-i="0"]').dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
  );
  assert.equal(menuButtons(env.ctx).some((b) => b.textContent === "Zoom out"), false);

  const bsEv = new env.window.KeyboardEvent("keydown", { key: "Backspace", bubbles: true, cancelable: true });
  env.document.dispatchEvent(bsEv);
  assert.equal(bsEv.defaultPrevented, false);

  const altLeftEv = new env.window.KeyboardEvent("keydown", { key: "ArrowLeft", altKey: true, bubbles: true, cancelable: true });
  env.document.dispatchEvent(altLeftEv);
  assert.equal(altLeftEv.defaultPrevented, false);

  assert.deepEqual(env.pycmds, []);
});

// ---------------------------------------------------------------------------
// Context menu hover guard, scroll/resize closing, brush drag, scope, zoom_out_label, single-day growth
// ---------------------------------------------------------------------------

test("hovering another bar while #ctx is open does not show #tip", (t) => {
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: "Mar 10", tick: "", s: "2026-03-10", e: "2026-03-10", rev: 5, new: 1, bad: 0, ret: 1.0, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
      { name: "Mar 11", tick: "", s: "2026-03-11", e: "2026-03-11", rev: 8, new: 2, bad: 1, ret: 0.88, focus: null, spc: 5.0, hours: 0.1, nw: 2 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const bar0 = env.svg.querySelector('rect[data-i="0"]');
  const bar1 = env.svg.querySelector('rect[data-i="1"]');

  bar0.dispatchEvent(new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 60, clientY: 60 }));
  assert.equal(env.ctx.style.display, "block");
  assert.equal(env.tip.style.display, "none");

  bar1.dispatchEvent(new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 120, clientY: 60 }));
  assert.equal(env.ctx.style.display, "block");
  assert.equal(env.tip.style.display, "none");

  // Once #ctx closes, hovering bar1 shows #tip again
  env.document.dispatchEvent(new env.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.equal(env.ctx.style.display, "none");
  bar1.dispatchEvent(new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 120, clientY: 60 }));
  assert.equal(env.tip.style.display, "block");
  assert.match(env.tip.innerHTML, /Mar 11/);
});

test("scroll and resize events close #ctx", (t) => {
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: "Mar 10", tick: "", s: "2026-03-10", e: "2026-03-10", rev: 5, new: 1, bad: 0, ret: 1.0, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const bar = env.svg.querySelector('rect[data-i="0"]');

  bar.dispatchEvent(new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 60, clientY: 60 }));
  assert.equal(env.ctx.style.display, "block");
  env.window.dispatchEvent(new env.window.Event("scroll"));
  assert.equal(env.ctx.style.display, "none");
  assert.equal(env.ctx.getAttribute("aria-hidden"), "true");

  bar.dispatchEvent(new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 60, clientY: 60 }));
  assert.equal(env.ctx.style.display, "block");
  env.window.dispatchEvent(new env.window.Event("resize"));
  assert.equal(env.ctx.style.display, "none");
  assert.equal(env.ctx.getAttribute("aria-hidden"), "true");
});

test("drag-to-zoom brush selection on #buckets supports L-to-R, R-to-L, single-bar click, and Escape cancel", (t) => {
  const buckets = [
    { name: "Mar 1", tick: "Mar 1", s: "2026-03-01", e: "2026-03-01", rev: 4, new: 1, bad: 0, ret: 1.0, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    { name: "Mar 2", tick: "", s: "2026-03-02", e: "2026-03-02", rev: 6, new: 2, bad: 0, ret: 1.0, focus: null, spc: 4.0, hours: 0.06, nw: 2 },
    { name: "Mar 3", tick: "", s: "2026-03-03", e: "2026-03-03", rev: 9, new: 3, bad: 1, ret: 0.89, focus: null, spc: 4.5, hours: 0.1, nw: 3 },
  ];

  // Left-to-right drag across bars 0..2
  {
    const env = mountStatsView(makePayload({ step: 1, buckets }));
    t.after(env.cleanup);

    const brush = env.svg.querySelector("#brush");
    const bar0 = env.svg.querySelector('rect[data-i="0"]');
    const bar1 = env.svg.querySelector('rect[data-i="1"]');
    const bar2 = env.svg.querySelector('rect[data-i="2"]');

    bar0.dispatchEvent(new env.window.MouseEvent("mousedown", { button: 0, bubbles: true, clientX: 60, clientY: 60 }));
    bar1.dispatchEvent(new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 120, clientY: 60 }));
    assert.notEqual(brush.style.display, "none");
    assert.ok(Number(brush.getAttribute("width")) > 0);
    assert.equal(env.tip.style.display, "block");
    assert.equal(env.tip.innerHTML, "<b>Mar 1 – Mar 2</b>");

    bar2.dispatchEvent(new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 180, clientY: 60 }));
    assert.equal(env.tip.innerHTML, "<b>Mar 1 – Mar 3</b>");

    env.window.dispatchEvent(new env.window.MouseEvent("mouseup", { button: 0, bubbles: true }));
    assert.equal(brush.style.display, "none");
    assert.equal(env.tip.style.display, "none");
    assert.deepEqual(env.pycmds, ["stats:brush:2026-03-01:2026-03-03"]);
  }

  // Right-to-left drag across bars 2..0 normalizes bounds
  {
    const env = mountStatsView(makePayload({ step: 1, buckets }));
    t.after(env.cleanup);

    const brush = env.svg.querySelector("#brush");
    const bar0 = env.svg.querySelector('rect[data-i="0"]');
    const bar2 = env.svg.querySelector('rect[data-i="2"]');

    bar2.dispatchEvent(new env.window.MouseEvent("mousedown", { button: 0, bubbles: true, clientX: 180, clientY: 60 }));
    bar0.dispatchEvent(new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 60, clientY: 60 }));
    assert.notEqual(brush.style.display, "none");
    assert.equal(env.tip.innerHTML, "<b>Mar 1 – Mar 3</b>");

    env.window.dispatchEvent(new env.window.MouseEvent("mouseup", { button: 0, bubbles: true }));
    assert.equal(brush.style.display, "none");
    assert.deepEqual(env.pycmds, ["stats:brush:2026-03-01:2026-03-03"]);
  }

  // Single-bar mousedown + mouseup does not emit stats:brush:
  {
    const env = mountStatsView(makePayload({ step: 1, buckets }));
    t.after(env.cleanup);

    const brush = env.svg.querySelector("#brush");
    const bar1 = env.svg.querySelector('rect[data-i="1"]');

    bar1.dispatchEvent(new env.window.MouseEvent("mousedown", { button: 0, bubbles: true, clientX: 120, clientY: 60 }));
    bar1.dispatchEvent(new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 122, clientY: 60 }));
    bar1.dispatchEvent(new env.window.MouseEvent("mouseup", { button: 0, bubbles: true }));
    assert.equal(brush.style.display, "none");
    assert.deepEqual(env.pycmds, []);
  }

  // Escape mid-drag cancels brush without emitting stats:brush: or stats:close
  {
    const env = mountStatsView(makePayload({ step: 1, buckets }));
    t.after(env.cleanup);

    const brush = env.svg.querySelector("#brush");
    const bar0 = env.svg.querySelector('rect[data-i="0"]');
    const bar2 = env.svg.querySelector('rect[data-i="2"]');

    bar0.dispatchEvent(new env.window.MouseEvent("mousedown", { button: 0, bubbles: true, clientX: 60, clientY: 60 }));
    bar2.dispatchEvent(new env.window.MouseEvent("mousemove", { bubbles: true, clientX: 180, clientY: 60 }));
    assert.notEqual(brush.style.display, "none");

    env.document.dispatchEvent(new env.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    assert.equal(brush.style.display, "none");
    assert.equal(env.tip.style.display, "none");
    assert.deepEqual(env.pycmds, []);

    env.window.dispatchEvent(new env.window.MouseEvent("mouseup", { button: 0, bubbles: true }));
    assert.deepEqual(env.pycmds, []);
  }
});

test("#hm-scope click emits stats:pick:scope", (t) => {
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: "Mar 10", tick: "", s: "2026-03-10", e: "2026-03-10", rev: 5, new: 1, bad: 0, ret: 1.0, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const scopeBtn = env.document.getElementById("hm-scope");
  assert.ok(scopeBtn);
  scopeBtn.click();
  assert.deepEqual(env.pycmds, ["stats:pick:scope"]);
});

test("descriptive zoom_out_label renders in #zout button and #ctx menu item", (t) => {
  const payload = makePayload({
    step: 1,
    can_zoom_out: true,
    zoom_out_label: "Back to Active Range",
    buckets: [
      { name: "Mar 10", tick: "", s: "2026-03-10", e: "2026-03-10", rev: 5, new: 1, bad: 0, ret: 1.0, focus: null, spc: 4.0, hours: 0.05, nw: 1 },
    ],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const zoutBtn = env.document.getElementById("zout");
  assert.ok(zoutBtn);
  assert.equal(zoutBtn.textContent, "← Back to Active Range");

  env.svg.querySelector('rect[data-i="0"]').dispatchEvent(
    new env.window.MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 50, clientY: 50 })
  );
  const zoomOutItem = menuButtons(env.ctx).find((b) => b.textContent === "Back to Active Range");
  assert.ok(zoomOutItem);
  zoomOutItem.click();
  assert.deepEqual(env.pycmds, ["stats:zoom_out"]);
});

test("single-day Growth chart renders visible <rect> bars inside #growth", (t) => {
  const payload = makePayload({
    step: 1,
    buckets: [
      { name: "Mar 10", tick: "Mar 10", s: "2026-03-10", e: "2026-03-10", rev: 8, new: 3, bad: 0, ret: 1.0, focus: null, spc: 4.0, hours: 0.1, nw: 3 },
    ],
    growth: [{ learning: 1, young: 2, mature: 5 }],
  });
  const env = mountStatsView(payload);
  t.after(env.cleanup);

  const growthSvg = env.document.getElementById("growth");
  const visibleRects = [...growthSvg.querySelectorAll('rect:not([fill="transparent"])')];
  assert.equal(visibleRects.length, 2);
  for (const rect of visibleRects) {
    assert.equal(rect.getAttribute("fill"), payload.colors.base);
    assert.ok(Number(rect.getAttribute("width")) > 0);
    assert.ok(Number(rect.getAttribute("height")) > 0);
  }
  assert.equal(visibleRects[1].getAttribute("fill-opacity"), ".38");
  assert.equal(growthSvg.querySelectorAll("path").length, 0);
});

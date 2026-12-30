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

// Extract real JS snippets directly from Python source files via AST (no aqt needed!).
const SNIPPETS = JSON.parse(
  runPython(String.raw`
import ast, json, pathlib, re

def load_module_consts(rel):
    src = pathlib.Path(rel).read_text(encoding="utf-8")
    tree = ast.parse(src, filename=rel)
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    consts[t.id] = node.value.value
    return src, tree, consts

def eval_func_source(rel, func_name, extra_globals=None):
    src, tree, consts = load_module_consts(rel)
    ns = {"__name__": "extract", "json": json, "re": re}
    ns.update(consts)
    if extra_globals:
        ns.update(extra_globals)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            mod = ast.Module(body=[node], type_ignores=[])
            exec(compile(mod, rel, "exec"), ns)
            return ns[func_name]
    raise KeyError(f"{func_name} not found in {rel}")

def strip_script_tag(s):
    m = re.search(r"<script\b[^>]*>(.*)</script>", s, re.S | re.I)
    return m.group(1) if m else s

# calm_home.py
_, _, calm_consts = load_module_consts("addon/calm_home.py")
safe_json = eval_func_source("addon/calm_home.py", "_safe_json")
opts_fn = eval_func_source("addon/calm_home.py", "opts")
early_body_js = eval_func_source("addon/calm_home.py", "early_body_js", {"_safe_json": safe_json, "opts": opts_fn})
toolbar_state_js = eval_func_source("addon/calm_home.py", "toolbar_state_js", {
    "_BAR_IDS": {"decks": "decks", "add": "add", "browse": "browse", "stats": "stats", "sync": "sync"}
})
card_bg_watch = eval_func_source("addon/calm_home.py", "card_bg_watch")

# session_wrap.py
_, _, wrap_consts = load_module_consts("addon/session_wrap.py")

# transitions.py
_, _, tx_consts = load_module_consts("addon/transitions.py")

# card_milestones.py
_, _, cm_consts = load_module_consts("addon/card_milestones.py")
def _ring(pct):
    return f'<svg data-pct="{int(pct)}"></svg>'
def _tx(s, **kw):
    for k, v in kw.items():
        s = s.replace("{" + k + "}", str(v))
    return s
chip_js = eval_func_source("addon/card_milestones.py", "chip_js", {
    "_CHIP_JS": cm_consts["_CHIP_JS"],
    "_ring": _ring,
    "_fmt": lambda n: f"{n:,}",
    "tx": _tx,
    "icon": lambda name, size, sw: f'<svg data-icon="{name}"></svg>',
})

# __init__.py enhanceDeckRows function extracted from its f-string template
init_src = pathlib.Path("addon/__init__.py").read_text(encoding="utf-8")
init_tree = ast.parse(init_src, filename="addon/__init__.py")
enhance_js = None
for node in ast.walk(init_tree):
    if isinstance(node, ast.JoinedStr):
        parts = [v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "PLACEHOLDER" for v in node.values]
        joined = "".join(parts)
        if "function enhanceDeckRows(table)" in joined:
            start = joined.index("function enhanceDeckRows(table)")
            end = joined.index("function cleanStats()", start) if "function cleanStats()" in joined[start:] else len(joined)
            chunk = joined[start:end]
            chunk = chunk.replace("PLACEHOLDER", "#4a90e2")
            enhance_js = chunk
            break
if not enhance_js:
    raise RuntimeError("Could not extract enhanceDeckRows from addon/__init__.py")

out = {
    "calm_js": calm_consts["JS"],
    "ov_layer_js": calm_consts["OV_LAYER_JS"],
    "calm_done_js": strip_script_tag(calm_consts["DONE_JS"]),
    "early_body_default": strip_script_tag(early_body_js({"base_color": "#336699"})),
    "early_body_no_greet_rings": strip_script_tag(early_body_js({"home_greeting": False, "show_deck_ratio": False, "base_color": "#112233"}, greet=True)),
    "toolbar_home": toolbar_state_js("deckBrowser", gone=True, instant=False, blur=False),
    "toolbar_review_blur": toolbar_state_js("review", gone=False, instant=False, blur=True),
    "toolbar_instant": toolbar_state_js("overview", gone=False, instant=True, blur=False),
    "card_bg_watch": strip_script_tag(card_bg_watch(7)),
    "wrap_inject_tpl": wrap_consts["_INJECT_JS"],
    "tx_ready_tpl": tx_consts["READY_JS"],
    "tx_bottom_ready_tpl": tx_consts["BOTTOM_READY_JS"],
    "chip_prog_75": chip_js({"kind": "prog", "pct": 75, "left": 5}, "full"),
    "chip_prog_25_system": chip_js({"kind": "prog", "pct": 25, "left": 15}, "system"),
    "chip_step_500": chip_js({"kind": "step", "n": 500}, "full"),
    "chip_best": chip_js({"kind": "best", "n": 210, "prev": 180}, "full"),
    "enhance_js": enhance_js,
}
print(json.dumps(out))
`)
);

function makeDom(html = "<!doctype html><html><head></head><body></body></html>") {
  const dom = new JSDOM(html, {
    url: "http://localhost/",
    pretendToBeVisual: true,
    runScripts: "dangerously",
  });
  const { window } = dom;
  const pycmds = [];
  window.pycmd = (m) => pycmds.push(m);
  window.TX = (s) => s;
  window.matchMedia = () => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
  });

  let rafId = 0;
  const rafs = new Map();
  window.requestAnimationFrame = (cb) => {
    const id = ++rafId;
    rafs.set(id, cb);
    return id;
  };
  window.cancelAnimationFrame = (id) => rafs.delete(id);
  function flushRaf(now = 0) {
    const batch = [...rafs.entries()];
    rafs.clear();
    for (const [, cb] of batch) cb(now);
  }

  // Controllable timeouts
  const timers = [];
  const origSetTimeout = window.setTimeout.bind(window);
  const origClearTimeout = window.clearTimeout.bind(window);
  function useFakeTimers() {
    let tid = 1;
    window.setTimeout = (fn, ms = 0) => {
      const entry = { id: tid++, fn, ms, cleared: false };
      timers.push(entry);
      return entry.id;
    };
    window.clearTimeout = (id) => {
      const e = timers.find((x) => x.id === id);
      if (e) e.cleared = true;
    };
  }
  function fireTimers(maxMs = Infinity) {
    const due = timers.filter((e) => !e.cleared && e.ms <= maxMs).sort((a, b) => a.ms - b.ms);
    for (const e of due) {
      if (e.cleared) continue;
      e.cleared = true;
      e.fn();
    }
  }
  function restoreTimers() {
    window.setTimeout = origSetTimeout;
    window.clearTimeout = origClearTimeout;
  }

  if (!window.Element.prototype.animate) {
    window.Element.prototype.animate = function (frames, opts) {
      const anim = { frames, opts, onfinish: null, cancel() {} };
      return anim;
    };
  }

  return {
    dom,
    window,
    document: window.document,
    pycmds,
    flushRaf,
    timers,
    useFakeTimers,
    fireTimers,
    restoreTimers,
    cleanup() {
      try {
        window.clearInterval(window.hmDoneT);
      } catch (_) {}
      restoreTimers();
      dom.window.close();
    },
  };
}

// ---------------------------------------------------------------------------
// calm_home.py
// ---------------------------------------------------------------------------

test("calm_home.early_body_js guards null body and applies calm / calm-no* / --acc", (t) => {
  const env = makeDom();
  t.after(env.cleanup);

  // Null document.body guard must not throw
  Object.defineProperty(env.document, "body", { configurable: true, get: () => null });
  assert.doesNotThrow(() => env.window.eval(SNIPPETS.early_body_default));

  // Restore real body
  delete env.document.body;
  env.window.eval(SNIPPETS.early_body_no_greet_rings);
  assert.ok(env.document.body.classList.contains("calm"));
  assert.ok(env.document.body.classList.contains("calm-nogreet"));
  assert.ok(env.document.body.classList.contains("calm-norings"));
  assert.equal(env.document.body.classList.contains("calm-notrend"), false);
  assert.equal(env.document.body.style.getPropertyValue("--acc"), "#112233");
});

test("calm_home.toolbar_state_js toggles classes, hm-noblur, and instant double-rAF hm-notx", (t) => {
  const env = makeDom(
    '<!doctype html><html><head></head><body><a id="decks"></a><a id="add"></a></body></html>'
  );
  t.after(env.cleanup);

  env.window.eval(SNIPPETS.toolbar_home);
  assert.ok(env.document.body.classList.contains("hm-home"));
  assert.ok(env.document.documentElement.classList.contains("hm-gone"));
  assert.ok(env.document.documentElement.classList.contains("hm-noblur"));
  assert.ok(env.document.getElementById("decks").classList.contains("hm-on"));
  assert.ok(env.document.getElementById("decks").classList.contains("hm-ic"));
  assert.ok(env.document.getElementById("add").classList.contains("hm-ic"));

  env.window.eval(SNIPPETS.toolbar_review_blur);
  assert.equal(env.document.body.classList.contains("hm-home"), false);
  assert.equal(env.document.documentElement.classList.contains("hm-gone"), false);
  assert.equal(env.document.documentElement.classList.contains("hm-noblur"), false);
  assert.equal(env.document.getElementById("decks").classList.contains("hm-on"), false);

  env.window.eval(SNIPPETS.toolbar_instant);
  assert.ok(env.document.documentElement.classList.contains("hm-notx"));
  env.flushRaf();
  assert.ok(env.document.documentElement.classList.contains("hm-notx"), "stays set after 1st rAF");
  env.flushRaf();
  assert.equal(env.document.documentElement.classList.contains("hm-notx"), false, "cleared after 2nd rAF");
});

test("calm_home hmDeckToggle handles depth hide/show, nested collapsed preservation, missing children, and hmStill", (t) => {
  const env = makeDom(`<!doctype html><html><body>
    <table><tbody>
      <tr class="deck" id="1"><td class="decktd"><a class="collapse">\u2212</a><a class="deck">Parent</a></td><td><span class="stat-badge">1</span></td><td></td><td></td><td></td></tr>
      <tr class="deck" id="2"><td class="decktd">\u00a0\u00a0\u00a0<a class="collapse">+</a><a class="deck">ChildCollapsed</a></td><td><span class="stat-badge">0</span></td><td></td><td></td><td></td></tr>
      <tr class="deck" id="3" style="display:none"><td class="decktd">\u00a0\u00a0\u00a0\u00a0\u00a0\u00a0<a class="deck">Grandchild</a></td><td><span class="stat-badge">2</span></td><td></td><td></td><td></td></tr>
      <tr class="deck" id="4"><td class="decktd"><a class="collapse">+</a><a class="deck">EmptyParent</a></td><td><span class="stat-badge">0</span></td><td></td><td></td><td></td></tr>
    </tbody></table>
  </body></html>`);
  t.after(env.cleanup);

  let animCalls = 0;
  env.window.Element.prototype.animate = function () { animCalls++; return {}; };
  env.window.hmStill = () => true;
  env.window.eval(SNIPPETS.calm_js);

  // Run fix/markRow via collapse chevron on id=2 (closed) & id=1 (open)
  env.document.getElementById("1").querySelector("a.collapse").classList.add("open");

  // Collapse parent 1 -> hides child 2 and grandchild 3, sets chevron to '+'
  assert.equal(env.window.hmDeckToggle(1, true), true);
  assert.equal(env.document.getElementById("2").style.display, "none");
  assert.equal(env.document.getElementById("3").style.display, "none");
  assert.equal(env.document.getElementById("1").querySelector("a.collapse").textContent, "+");
  assert.equal(env.document.getElementById("1").querySelector("a.collapse").classList.contains("open"), false);

  // Expand parent 1 -> shows child 2, preserves grandchild 3 hidden (nested collapsed), skips animation (hmStill=true)
  assert.equal(env.window.hmDeckToggle(1, false), true);
  assert.equal(env.document.getElementById("2").style.display, "");
  assert.equal(env.document.getElementById("3").style.display, "none");
  assert.equal(env.document.getElementById("1").querySelector("a.collapse").textContent, "\u2212");
  assert.equal(animCalls, 0);

  // Expanding parent 4 with no children in DOM returns false
  assert.equal(env.window.hmDeckToggle(4, false), false);
});

test("calm_home hmDeckInsert inserts rows, invokes hmFillRows + markRow, and rejects mismatches or foreign children", (t) => {
  const env = makeDom(`<!doctype html><html><body>
    <table><tbody>
      <tr class="deck" id="10"><td class="decktd"><a class="collapse">+</a><a class="deck">Parent</a></td><td><span class="stat-badge">0</span></td><td></td><td></td><td></td></tr>
    </tbody></table>
  </body></html>`);
  t.after(env.cleanup);

  let filledRows = null;
  env.window.hmFillRows = (rows) => { filledRows = rows; };
  env.window.hmStill = () => true;
  env.window.eval(SNIPPETS.calm_js);

  // Column count mismatch returns false
  assert.equal(
    env.window.hmDeckInsert(10, '<tr class="deck" id="11"><td class="decktd">\u00a0\u00a0<a class="deck">Sub</a></td><td>1</td></tr>'),
    false
  );

  // Valid row insert calls hmFillRows and markRow (calm-quiet for 0 badge)
  const validHtml =
    '<tr class="deck" id="11"><td class="decktd">\u00a0\u00a0<a class="deck">Sub</a></td><td><span class="stat-badge">0</span></td><td></td><td></td><td></td></tr>';
  assert.equal(env.window.hmDeckInsert(10, validHtml), true);
  assert.equal(filledRows.length, 1);
  assert.equal(filledRows[0].id, "11");
  assert.ok(filledRows[0].classList.contains("calm-quiet"));
  assert.equal(env.document.getElementById("10").querySelector("a.collapse").textContent, "\u2212");

  // Foreign child inside td.decktd causes hmDeckInsert to bail out (false)
  const parentTd = env.document.getElementById("10").querySelector("td.decktd");
  const foreign = env.document.createElement("div");
  foreign.className = "other-addon-badge";
  parentTd.appendChild(foreign);
  assert.equal(env.window.hmDeckInsert(11, validHtml.replace('id="11"', 'id="12"')), false);
});

test("calm_home hiLines checks fits(), link click -> pycmd('heatmap:thumb:up'), and count() animation", (t) => {
  const env = makeDom(`<!doctype html><html><body>
    <div class="glass-deck-container"></div>
  </body></html>`);
  t.after(env.cleanup);

  env.useFakeTimers();
  Object.defineProperty(env.document, "visibilityState", { configurable: true, value: "visible" });
  env.window.hmStill = () => false;
  env.window.hmCalm = {
    greet: '<div class="calm-hi"><b>Hi</b><div class="calm-line"></div></div>',
    opts: { greet: true, rings: true, notes: true, trend: true },
    hi: {
      at: Date.now() - 1000,
      stay: 5000,
      msg: ["k1", "Like Elemental? Give a thumbs up"],
      link: ["Like Elemental?", "Give a thumbs up"],
      fx: "none",
    },
  };
  env.window.eval(SNIPPETS.calm_js);
  env.fireTimers(0);    // run scheduled fix()
  env.fireTimers(2000); // run scheduled show()

  const line = env.document.querySelector(".calm-line");
  assert.ok(line, "hi line element should be inserted");
  assert.ok(line.classList.contains("lnk"));
  const u = line.querySelector("u");
  assert.equal(u.textContent, "Give a thumbs up");
  u.click();
  assert.ok(env.pycmds.includes("heatmap:thumb:up"));

  // Test count() animation path
  const env2 = makeDom(`<!doctype html><html><body><div class="glass-deck-container"></div></body></html>`);
  t.after(env2.cleanup);
  env2.useFakeTimers();
  Object.defineProperty(env2.document, "visibilityState", { configurable: true, value: "visible" });
  env2.window.hmStill = () => false;
  env2.window.hmCalm = {
    greet: '<div class="calm-hi"><b>Hi</b><div class="calm-line"></div></div>',
    opts: { greet: true, rings: true, notes: true, trend: true },
    hi: {
      at: Date.now() - 1000,
      stay: 8000,
      msg: ["k2", "A year ago 1,000 cards, today 2,000 cards"],
      fx: "count",
    },
  };
  env2.window.eval(SNIPPETS.calm_js);
  env2.fireTimers(0);    // run scheduled fix()
  env2.fireTimers(1500); // run scheduled show()
  const line2 = env2.document.querySelector(".calm-line");
  // At start (t=0), bigger number starts at smaller number (1,000)
  assert.ok(line2.textContent.includes("1,000"));
  env2.fireTimers(1000); // start count() rAF loop
  env2.flushRaf(1000);
  env2.flushRaf(2200);
  assert.ok(line2.textContent.includes("2,000"));
});

test("calm_home DONE_JS formats countdown and shows Study link only inside learn_ahead", (t) => {
  const base = 1_000_000_000;

  // Outside learn-ahead: Study link hidden, countdown shows "in 20 minutes"
  const env = makeDom(`<!doctype html><html><body>
    <div class="calm-ov">
      <div class="dlearn" data-n="2" data-due="${base + 20 * 60_000}" data-ahead="600">
        <span></span><a href="#">Study</a>
      </div>
    </div>
  </body></html>`);
  t.after(env.cleanup);
  env.window.Date.now = () => base;
  env.window.eval(SNIPPETS.calm_done_js);
  assert.equal(env.document.querySelector(".dlearn span").textContent, "2 learning cards are due again, the first in 20 minutes.");
  assert.equal(env.document.querySelector(".dlearn a").style.display, "none");

  // Inside learn-ahead (5 minutes <= 600s): Study link visible
  const env2 = makeDom(`<!doctype html><html><body>
    <div class="calm-ov">
      <div class="dlearn" data-n="1" data-due="${base + 5 * 60_000}" data-ahead="600">
        <span></span><a href="#">Study</a>
      </div>
    </div>
  </body></html>`);
  t.after(env2.cleanup);
  env2.window.Date.now = () => base;
  env2.window.eval(SNIPPETS.calm_done_js);
  assert.equal(env2.document.querySelector(".dlearn span").textContent, "1 learning card is due again in 5 minutes.");
  assert.equal(env2.document.querySelector(".dlearn a").style.display, "");
});

test("calm_home card_bg_watch sends heatmap:rvbase once per change and fires give-up when #qa stays empty", (t) => {
  const env = makeDom(`<!doctype html><html><body style="background-color: rgb(10, 20, 30)"><div id="qa"></div></body></html>`);
  t.after(env.cleanup);

  env.useFakeTimers();
  env.window.eval(SNIPPETS.card_bg_watch);
  // Empty #qa: nothing sent immediately
  assert.equal(env.pycmds.length, 0);
  // Give-up timer fires at 1500ms with empty color
  env.fireTimers(1500);
  assert.deepEqual(env.pycmds, ["heatmap:rvbase:7:"]);

  // Reset and populate #qa with real background color
  env.pycmds.length = 0;
  env.document.getElementById("qa").textContent = "Card front";
  env.window.hmCardBgRefresh(8);
  assert.deepEqual(env.pycmds, ["heatmap:rvbase:8:rgb(10, 20, 30)"]);

  // Repeating refresh with unchanged color shouldn't duplicate within same token
  env.fireTimers(400);
  assert.equal(env.pycmds.length, 1);
});

// ---------------------------------------------------------------------------
// session_wrap._INJECT_JS
// ---------------------------------------------------------------------------

test("session_wrap._INJECT_JS stashes pending, skips populated/mismatched gen, and fades in", (t) => {
  const env = makeDom("<!doctype html><html><body></body></html>");
  t.after(env.cleanup);

  function inject(html, fade, gen) {
    const code = SNIPPETS.wrap_inject_tpl
      .replace("%s", JSON.stringify(html))
      .replace("%s", fade ? "true" : "false")
      .replace("%d", String(gen));
    env.window.eval(code);
  }

  // Missing slot -> stashes __hmWrapPending
  inject('<div id="hm-wrap">Summary</div>', true, 3);
  assert.deepEqual({ ...env.window.__hmWrapPending }, { html: '<div id="hm-wrap">Summary</div>', fade: true, gen: 3 });

  // Add slot with mismatched gen -> ignored
  const slot = env.document.createElement("div");
  slot.id = "hm-wrap-slot";
  slot.dataset.hmWrapGen = "99";
  env.document.body.appendChild(slot);
  inject('<div id="hm-wrap">Wrong</div>', false, 3);
  assert.equal(slot.innerHTML, "");

  // Matching gen -> populates & fades in
  slot.dataset.hmWrapGen = "3";
  inject('<div id="hm-wrap">Good</div>', true, 3);
  assert.equal(env.window.__hmWrapPending, null);
  const w = slot.querySelector("#hm-wrap");
  assert.ok(w);
  assert.equal(w.style.opacity, "0");
  env.flushRaf();
  env.flushRaf();
  assert.equal(w.style.opacity, "1");

  // Already populated slot -> skipped
  inject('<div id="hm-wrap">Overwrite</div>', false, 3);
  assert.equal(slot.querySelector("#hm-wrap").textContent, "Good");
});

// ---------------------------------------------------------------------------
// transitions.READY_JS
// ---------------------------------------------------------------------------

test("transitions.READY_JS waits for #qa children on review and decodes body::before image", async (t) => {
  const env = makeDom('<!doctype html><html><body><div id="qa"></div></body></html>');
  t.after(env.cleanup);

  env.useFakeTimers();
  let decodeResolve = null;
  const origGetCS = env.window.getComputedStyle;
  env.window.getComputedStyle = (el, pseudo) => {
    if (el === env.document.body && pseudo === "::before") {
      return { backgroundImage: 'url("http://localhost/bg.jpg")' };
    }
    return origGetCS.call(env.window, el, pseudo);
  };
  env.window.Image = class {
    set src(v) { this._src = v; }
    decode() { return new Promise((resolve) => { decodeResolve = resolve; }); }
  };

  const code = SNIPPETS.tx_ready_tpl
    .replace("%d", "250")
    .replace("%d", "42")
    .replace("%s", "true");
  env.window.eval(code);

  // #qa is empty -> not ready yet
  assert.equal(env.pycmds.length, 0);

  // Add child to #qa -> MutationObserver triggers ready() -> waits for image decode / timeout
  const child = env.document.createElement("span");
  child.textContent = "Q";
  env.document.getElementById("qa").appendChild(child);
  await Promise.resolve();
  assert.ok(decodeResolve, "should start decoding body::before background image");
  assert.equal(env.pycmds.length, 0, "waits until decode or PHOTO_WAIT_MS");

  // PHOTO_WAIT_MS timeout releases ready
  env.fireTimers(250);
  env.flushRaf();
  assert.deepEqual(env.pycmds, ["hmtx:ready:42"]);
});

// ---------------------------------------------------------------------------
// card_milestones.chip_js
// ---------------------------------------------------------------------------

test("card_milestones.chip_js renders prog/step/best chip, gold styling, and reduced-motion fade", (t) => {
  const env = makeDom("<!doctype html><html><body></body></html>");
  t.after(env.cleanup);

  const anims = [];
  env.window.Element.prototype.animate = function (frames, opts) {
    const a = { frames, opts, onfinish: null, cancel() {} };
    anims.push(a);
    return a;
  };

  // prog 75% -> gold background
  env.window.eval(SNIPPETS.chip_prog_75);
  const chip75 = env.document.getElementById("hm-cm-chip");
  assert.ok(chip75);
  assert.ok(chip75.textContent.includes("75%"));
  assert.ok(chip75.style.background.includes("rgb(248, 236, 200)") || chip75.style.background.includes("#f8ecc8"));

  // step 500 -> replaces existing chip
  env.window.eval(SNIPPETS.chip_step_500);
  assert.equal(env.document.querySelectorAll("#hm-cm-chip").length, 1);
  assert.ok(env.document.getElementById("hm-cm-chip").textContent.includes("500"));

  // best -> trophy icon
  env.window.eval(SNIPPETS.chip_best);
  assert.ok(env.document.getElementById("hm-cm-chip").querySelector('svg[data-icon="trophy"]'));

  // Reduced motion with mode='system' -> single opacity-only fade animation
  anims.length = 0;
  env.window.matchMedia = () => ({ matches: true });
  env.window.eval(SNIPPETS.chip_prog_25_system);
  assert.equal(anims.length, 1, "still mode should run only the chip fade animation");
  assert.ok("opacity" in anims[0].frames[0] && !("transform" in anims[0].frames[0]));
});

// ---------------------------------------------------------------------------
// __init__.py enhanceDeckRows
// ---------------------------------------------------------------------------

test("__init__.py enhanceDeckRows preserves data-hm-ring='1', animates hmPrevCounts, and exposes hmFillRows", (t) => {
  const env = makeDom(`<!doctype html><html><body>
    <table>
      <tr><th>Deck</th><th>New</th><th>Learn</th><th>Due</th><th></th></tr>
      <tr class="deck" id="1">
        <td><a class="deck">Math</a></td>
        <td>2</td><td>0</td><td>3</td>
        <td class="heatmap-ring-cell" data-hm-ring="1"><svg id="prerendered"></svg></td>
        <td></td>
      </tr>
      <tr class="deck" id="2">
        <td><a class="deck">Bio</a></td>
        <td>1</td><td>0</td><td>2</td>
        <td></td>
      </tr>
    </table>
  </body></html>`);
  t.after(env.cleanup);

  env.useFakeTimers();
  env.window.showRatio = true;
  env.window.fullDeckStats = {
    "1": { n: 2, l: 0, d: 3, done: 5 },
    "2": { n: 1, l: 0, d: 2, done: 4 },
  };
  env.window.hmDeckCounts = { "1": [2, 0, 3], "2": [1, 0, 2] };
  // Deck 1 unchanged; Deck 2 dropped from [3, 0, 4] -> [1, 0, 2] (should drain + grow)
  env.window.hmPrevCounts = { "2": [3, 0, 4] };
  env.window.hmStill = () => false;

  env.window.eval(`
    const showRatio = true;
    const fullDeckStats = window.fullDeckStats;
    ${SNIPPETS.enhance_js}
    window._enhanceDeckRows = enhanceDeckRows;
  `);

  const table = env.document.querySelector("table");
  env.window._enhanceDeckRows(table);

  // Deck 1 pre-rendered ring with data-hm-ring="1" MUST NOT be overwritten
  const ring1 = env.document.getElementById("1").querySelector(".heatmap-ring-cell");
  assert.ok(ring1.querySelector("#prerendered"), "pre-rendered ring should be preserved");

  // Deck 2 starts draining from previous count (3) toward current count (1)
  const bioNewBadge = env.document.getElementById("2").querySelectorAll("td")[1].querySelector(".stat-badge");
  assert.equal(bioNewBadge.innerText, 3);
  env.fireTimers(400);
  env.flushRaf(0);
  env.flushRaf(800);
  assert.equal(bioNewBadge.innerText, 1);

  // hmFillRows works on dynamically inserted subdeck rows without re-animating
  const sub = env.document.createElement("tr");
  sub.className = "deck";
  sub.id = "3";
  sub.innerHTML = '<td><a class="deck">Bio::Cells</a></td><td>4</td><td>0</td><td>0</td><td></td>';
  table.querySelector("tbody").appendChild(sub);
  env.window.hmFillRows([sub]);
  assert.equal(sub.querySelectorAll("td")[1].querySelector(".stat-badge").innerText, 4);
  assert.ok(sub.querySelector(".heatmap-ring-cell"));
});

// ---------------------------------------------------------------------------
// calm_home.OV_LAYER_JS
// ---------------------------------------------------------------------------

test("calm_home.OV_LAYER_JS sets classes, clones gear, sentence-cases months, and omits deck helpers", (t) => {
  const env = makeDom(`<!doctype html><html><body>
    <div id="heatmap-root">
      <div class="hud">
        <div class="top"><span class="sets">G</span></div>
        <div class="toggle-wrapper"><a class="stats-link">Stats</a></div>
        <div id="hm-months"><div>JAN</div></div>
      </div>
    </div>
  </body></html>`);
  t.after(env.cleanup);

  env.useFakeTimers();
  env.window.hmCalm = { acc: "#445566", opts: { greet: false, rings: true, notes: true, trend: false } };
  env.window.eval(SNIPPETS.ov_layer_js);
  env.fireTimers(0);

  assert.ok(env.document.body.classList.contains("calm"));
  assert.ok(env.document.body.classList.contains("calm-nogreet"));
  assert.ok(env.document.body.classList.contains("calm-notrend"));
  assert.equal(env.document.body.style.getPropertyValue("--acc"), "#445566");
  assert.ok(env.document.querySelector(".calm-gear"));
  assert.equal(env.document.querySelector("#hm-months div").textContent, "Jan");
  assert.equal(env.window.hmDeckToggle, undefined);
  assert.equal(env.window.hmDeckInsert, undefined);
  assert.equal(env.window.hmCalmSync, undefined);
});

// ---------------------------------------------------------------------------
// transitions.BOTTOM_READY_JS
// ---------------------------------------------------------------------------

test("transitions.BOTTOM_READY_JS sends hmtx:bottom immediately without bg and waits with #hm-background", async (t) => {
  const env = makeDom("<!doctype html><html><body></body></html>");
  t.after(env.cleanup);

  const codeNoBg = SNIPPETS.tx_bottom_ready_tpl.replace("%d", "250").replace("%d", "19");
  env.window.eval(codeNoBg);
  env.flushRaf();
  assert.deepEqual(env.pycmds, ["hmtx:bottom:19"]);

  const env2 = makeDom('<!doctype html><html><head><style id="hm-background"></style></head><body></body></html>');
  t.after(env2.cleanup);
  env2.useFakeTimers();
  let decodeResolve = null;
  const origGetCS = env2.window.getComputedStyle;
  env2.window.getComputedStyle = (el, pseudo) => {
    if (el === env2.document.body && pseudo === "::before") {
      return { backgroundImage: 'url("http://localhost/bg.jpg")' };
    }
    return origGetCS.call(env2.window, el, pseudo);
  };
  env2.window.Image = class {
    set src(v) { this._src = v; }
    decode() { return new Promise((resolve) => { decodeResolve = resolve; }); }
  };

  const codeBg = SNIPPETS.tx_bottom_ready_tpl.replace("%d", "250").replace("%d", "20");
  env2.window.eval(codeBg);
  await Promise.resolve();
  assert.ok(decodeResolve);
  assert.equal(env2.pycmds.length, 0);
  decodeResolve();
  await Promise.resolve();
  await Promise.resolve();
  env2.flushRaf();
  assert.deepEqual(env2.pycmds, ["hmtx:bottom:20"]);
});

// ---------------------------------------------------------------------------
// Delegated cell click + compact data-bgs handling
// ---------------------------------------------------------------------------

test("delegated #heatmap-scroll click handles normal and ctrl/meta clicks and skips empty cells on mode switch", (t) => {
  const env = makeDom(`<!doctype html><html><body>
    <div id="heatmap-root">
      <div id="heatmap-scroll">
        <div class="grid">
          <div class="cell" id="c-empty" data-day="2026-12-01"></div>
          <div class="cell" id="c-active" data-day="2026-12-02" data-bgs="#8e44ad;#00cc33"></div>
        </div>
      </div>
    </div>
  </body></html>`);
  t.after(env.cleanup);

  env.window.hmDay = (e, el) => env.pycmds.push((e.ctrlKey || e.metaKey ? "heatmap:browse:" : "heatmap:note:") + el.getAttribute("data-day"));
  env.window.eval(`
    const scrollBox = document.getElementById('heatmap-scroll');
    scrollBox.onclick = function(e) {
      const cell = e.target.closest('.cell');
      if (cell) window.hmDay(e, cell);
    };
    window.hmSetModeIdx = function(i) {
      document.querySelectorAll('#heatmap-root .cell[data-bgs]').forEach(function(cell) {
        const bg = cell.getAttribute('data-bgs').split(';')[i];
        if (bg) cell.style.background = bg;
      });
    };
  `);

  env.document.getElementById("c-empty").dispatchEvent(new env.window.MouseEvent("click", { bubbles: true }));
  env.document.getElementById("c-active").dispatchEvent(new env.window.MouseEvent("click", { bubbles: true, ctrlKey: true }));
  assert.deepEqual(env.pycmds, ["heatmap:note:2026-12-01", "heatmap:browse:2026-12-02"]);

  env.window.hmSetModeIdx(1);
  assert.equal(env.document.getElementById("c-empty").style.background, "");
  assert.equal(env.document.getElementById("c-active").style.background, "rgb(0, 204, 51)");
});

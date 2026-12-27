"""
AnKing card styling — the add-on author's styling for AnKingOverhaul cards, which anyone can
add to their own AnKing note types from Settings → AnKing Cards:

- Clean Reading Theme: the Styling (CSS) plus the Reading Layout script in the front and
  back templates that it relies on (Extra under the answer, centered stacks, cloze pills).
- Beautify Text Dashes: a script that turns dash lines into bullets.

Everything goes below AnkiHub's ANKIHUB_END comment, which AnkiHub and the AnKing add-ons
promise not to touch, so AnKing updates keep it. Each piece is wrapped in its own START/END
markers, so applying again replaces it and Remove takes out exactly what was added. A copy of
each note type is saved to user_files/anking_backups before the first change.

The shared copy lives in anking_style/ (refreshed from the author's own cards with
refresh_bundle, which only shows up for a collection whose cards carry the original).
"""

from __future__ import annotations

import copy
import json
import os
import re
import time

_dir = os.path.dirname(__file__)
BUNDLE = os.path.join(_dir, "anking_style")
BACKUPS = os.path.join(_dir, "user_files", "anking_backups")
MARKER = "ANKIHUB_END"

# key: name, its files (CSS / front template / back template), and text that identifies the
# original in the author's own cards (outside our markers)
PARTS = {
    "theme": {"name": "Clean Reading Theme", "css": "clean_reading.css",
              "front": "reading_layout_front.html", "back": "reading_layout_back.html",
              "signature": "CLEAN READING THEME", "front_signature": "<!-- READING LAYOUT -->"},
    "beautify": {"name": "Beautify Text Dashes", "css": None,
                 "front": "beautify_front.html", "back": "beautify_back.html",
                 "signature": "BEAUTIFY TEXT DASHES", "front_signature": "BEAUTIFY TEXT DASHES"},
}
ORDER = ("theme", "beautify")       # top to bottom below the marker


def _start(key):
    return f"INTERACTIVE HEATMAP {key.upper()} START"


def _end(key):
    return f"INTERACTIVE HEATMAP {key.upper()} END"


def _read(name):
    with open(os.path.join(BUNDLE, name), encoding="utf-8") as f:
        return f.read().strip("\n")


def available() -> bool:
    return all(os.path.exists(os.path.join(BUNDLE, p[f])) for p in PARTS.values()
               for f in ("css", "front", "back") if p[f])


# ──────────────────────────────────────────────────────────────
# Which note types
# ──────────────────────────────────────────────────────────────
def _has_marker(nt) -> bool:
    return MARKER in nt["css"] and all(MARKER in t["qfmt"] and MARKER in t["afmt"] for t in nt["tmpls"])


def is_anking(nt) -> bool:
    """Any AnKingOverhaul note type, from AnkiHub or not."""
    return "AnKingOverhaul" in nt["name"] or "ANKINGOVERHAUL" in nt["css"][:400]


def is_target(nt) -> bool:
    """AnKingOverhaul note types (the theme is written for their fields and layout) that
    carry AnkiHub's protected section."""
    return is_anking(nt) and _has_marker(nt)


def targets(col) -> list:
    """[(note type, note count)] for every AnKingOverhaul note type that has notes."""
    out = []
    for nt in col.models.all():
        if is_target(nt):
            n = col.models.use_count(nt)
            if n:
                out.append((nt, n))
    return out


# ──────────────────────────────────────────────────────────────
# Reading and changing the protected section
# ──────────────────────────────────────────────────────────────
def _split(text: str, css: bool) -> tuple[str, str]:
    """(everything up to and including the ANKIHUB_END comment, everything after it)."""
    i = text.find(MARKER)
    if i < 0:
        return text, ""
    close = text.find("*/" if css else "-->", i)
    if close < 0:
        return text, ""
    close += 2 if css else 3
    return text[:close], text[close:]


def _block_re(key, css):
    if css:
        return re.compile(r"\n?/\* " + re.escape(_start(key)) + r".*?" + re.escape(_end(key)) + r" \*/\n?", re.S)
    return re.compile(r"\n?<!-- " + re.escape(_start(key)) + r".*?" + re.escape(_end(key)) + r" -->\n?", re.S)


def _wrap(key, body, css):
    note = "added by Elemental (Settings > AnKing Cards); remove it there"
    if css:
        return f"/* {_start(key)}: {note} */\n{body}\n/* {_end(key)} */"
    return f"<!-- {_start(key)}: {note} -->\n{body}\n<!-- {_end(key)} -->"


def status(nt, key) -> str:
    """"applied" (ours, in markers), "original" (the author's own, outside markers), or "none"."""
    css_part = _split(nt["css"], True)[1]
    front = _split(nt["tmpls"][0]["qfmt"], False)[1] if nt["tmpls"] else ""
    if _block_re(key, True).search(css_part) or _block_re(key, False).search(front):
        return "applied"
    sig, fsig = PARTS[key]["signature"], PARTS[key]["front_signature"]
    if (PARTS[key]["css"] and sig in css_part) or fsig in front:
        return "original"
    return "none"


def _without(text, keys, css):
    head, tail = _split(text, css)
    before = tail
    for k in keys:
        tail = _block_re(k, css).sub("\n", tail)
    if tail != before:      # one blank line between the marker and what follows, as AnKing ships it
        tail = ("\n\n" + tail.lstrip("\n")) if tail.strip() else "\n"
    return head + tail


def _with(text, keys, css, side=None):
    """Our blocks for keys right under the marker, in ORDER, above whatever else is there."""
    text = _without(text, keys, css)
    head, tail = _split(text, css)
    blocks = []
    for k in ORDER:
        if k not in keys:
            continue
        name = PARTS[k]["css"] if css else PARTS[k][side]
        if name:
            blocks.append(_wrap(k, _read(name), css))
    if not blocks:
        return text
    rest = tail.lstrip("\n")
    return head + "\n\n" + "\n\n".join(blocks) + ("\n\n" + rest if rest.strip() else "\n")


def applied(nt, keys) -> dict:
    """A copy of the note type with keys added (or brought up to date); others untouched."""
    nt = copy.deepcopy(nt)
    keys = [k for k in keys if status(nt, k) != "original"]
    nt["css"] = _with(nt["css"], keys, True)
    for t in nt["tmpls"]:
        t["qfmt"] = _with(t["qfmt"], keys, False, "front")
        t["afmt"] = _with(t["afmt"], keys, False, "back")
    return nt


def removed(nt, keys) -> dict:
    nt = copy.deepcopy(nt)
    nt["css"] = _without(nt["css"], keys, True)
    for t in nt["tmpls"]:
        t["qfmt"] = _without(t["qfmt"], keys, False)
        t["afmt"] = _without(t["afmt"], keys, False)
    return nt


def backup(nt) -> str:
    os.makedirs(BACKUPS, exist_ok=True)
    path = os.path.join(BACKUPS, f"{nt['id']}_{time.strftime('%Y%m%d-%H%M%S')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"name": nt["name"], "css": nt["css"],
                   "tmpls": [{"name": t["name"], "qfmt": t["qfmt"], "afmt": t["afmt"]} for t in nt["tmpls"]]},
                  f, ensure_ascii=False)
    return path


def save(col, notetypes: list, label: str):
    """Write the note types as one undoable step (Edit → Undo)."""
    pos = col.add_custom_undo_entry(label)
    for nt in notetypes:
        col.models.update_dict(nt)
    return col.merge_undo_entries(pos)


# ──────────────────────────────────────────────────────────────
# Preview
# ──────────────────────────────────────────────────────────────
# the beautify script's own test for a dash line (at the start or after a line break)
_DASH_LINE = re.compile(r"(?:^|<br\s*/?>|</?(?:div|p)[^>]*>)(?:&nbsp;|\s)*-(?:&nbsp;|\s)", re.I)


def _field(note, name, fallback):
    try:
        return note[name]
    except KeyError:
        return note.fields[fallback] if len(note.fields) > fallback else ""


def sample_note(col, nt):
    """A note of this type to preview both changes on: a plain-text cloze (no images or
    audio) whose Extra has a few dash lines for Beautify Text Dashes to turn into bullets.
    Falls back to any plain cloze, then any note."""
    name = nt["name"].replace('"', '\\"')
    plain = lambda t: "<img" not in t and "[sound:" not in t
    fallback = None
    for query in (f'"note:{name}" Extra:*-* -is:suspended', f'"note:{name}" -is:suspended', f'"note:{name}"'):
        try:
            nids = col.find_notes(query)
        except Exception:
            nids = []
        step = max(1, len(nids) // 600)
        for nid in nids[::step][:600]:
            note = col.get_note(nid)
            text, extra = _field(note, "Text", 0), _field(note, "Extra", 1)
            if not ("{{c" in text and 40 < len(text) < 400 and plain(text)):
                continue
            if len(_DASH_LINE.findall(extra)) >= 2 and plain(extra) and len(extra) < 900:
                return note
            if fallback is None and plain("".join(note.fields)):
                fallback = note
        if fallback is not None:
            return fallback
        if nids and query.endswith('"'):
            return col.get_note(nids[0])
    return fallback


def render(col, note, nt, back: bool) -> tuple[str, str]:
    """(card HTML, CSS) for the note's first card as if its note type were nt (unsaved)."""
    from anki.template import TemplateRenderContext
    card = note.cards()[0] if note.cards() else note.ephemeral_card()
    ctx = TemplateRenderContext.from_card_layout(note, card, notetype=nt, template=nt["tmpls"][card.ord],
                                                 fill_empty=False)
    out = ctx.render()
    html = out.answer_text if back else out.question_text
    # audio only becomes a play button in the reviewer; show a small symbol instead of the raw tag
    html = re.sub(r"\[anki:play:[^\]]*\]", "<span style='opacity:.5'>&#9654;</span>", html)
    return html, out.css


# ──────────────────────────────────────────────────────────────
# Text size: a desktop-only override of the theme's --size, added when a card shows
# (the note type isn't changed, so phones keep the size in the CSS)
# ──────────────────────────────────────────────────────────────
SIZE_MIN, SIZE_MAX = 24, 72
COLUMN_MIN, COLUMN_MAX, COLUMN_STEP = 560, 1400, 20
CARD_MARGIN = 120       # the theme's card is this much wider than its reading column (880 vs 760)


def has_theme(css: str) -> bool:
    return "CLEAN READING THEME" in css


def _theme_px(css: str, var: str, default: int) -> int:
    i = css.find("CLEAN READING THEME")
    m = re.search(var + r":\s*(\d+)px", css[i:]) if i >= 0 else None
    return int(m.group(1)) if m else default


def theme_size(css: str) -> int:
    """The theme's own desktop text size (its --size), 36 if it can't be read."""
    return _theme_px(css, "--size", 36)


def theme_column(css: str) -> int:
    """The theme's own reading column width (its --column), 760 if it can't be read."""
    return _theme_px(css, "--column", 760)


def layout_style(size: int = 0, column: int = 0) -> str:
    """CSS that overrides the theme's text size and/or column width (0 = leave it).
    .card.card.card outranks the theme's .card.nightMode rules."""
    rules = []
    if size:
        rules.append(f"--size: {int(size)}px !important;")
    if column:
        rules.append(f"--column: {int(column)}px !important; max-width: {int(column) + CARD_MARGIN}px !important;")
    return f"<style>.card.card.card {{ {' '.join(rules)} }}</style>" if rules else ""


# The boxes under the answer (Extra, Personal Notes, opened hints) as glass over the
# background photo in review, instead of the theme's solid panel. Text in them is brighter
# (darker in light mode) and a little heavier than the theme's, since the photo's colors show
# behind it. Personal Notes joined to Extra is one pane: Extra's ::after, stretched up over both
# (a pane each would blur and shade differently and meet in a visible seam). Nothing here sets
# display: the hint buttons rely on inline display:none.
_BOXES = ("#extra", ".hints")
_NOTES = "body.card.card #hint-ln:has(.expanded-button):has(+ #extra:not(.hidden)) #notes"
_JOINED = "body.card.card #hint-ln:has(.expanded-button) + #extra:not(.hidden)"
_BLUR_MIN = 28          # with less, the photo shows as smudges behind the text


def _boxes(cond: str = "", after: str = "") -> str:
    return ", ".join(f"body.card.card{cond} {b}{after}" for b in _BOXES)


def glass_style(blur: bool = True, px: int = 12) -> str:
    """px: the Glass blur setting; at least _BLUR_MIN unless it's 0. blur=False (low-power
    mode): more solid, nothing blurred."""
    dark, light = ":is(.nightMode, .night_mode)", ":not(.nightMode):not(.night_mode)"
    under_d, under_l = ("rgba(12,12,16,.30)", "rgba(255,255,255,.42)") if blur else ("rgba(22,22,26,.80)", "rgba(255,255,255,.80)")
    see = f"blur({max(_BLUR_MIN, int(px)) if px else 0}px) saturate(1.8)"
    see_d, see_l = (f"{see} brightness(1.2)", see) if blur else ("none", "none")
    return f"""<style id="hm-extra-glass">
{_boxes()} {{ --e: .5px; --in: 1.1em; position: relative; border: 0; border-radius: 20px; padding-left: var(--in); padding-right: var(--in); font-weight: 450;
  background: var(--pane); box-shadow: inset 0 0 0 var(--e) var(--edge), inset 0 var(--e) 0 var(--e) var(--top), var(--drop);
  -webkit-backdrop-filter: var(--see); backdrop-filter: var(--see); }}
{_boxes(dark)} {{ --ink-2: #f1f1f4; --muted: #b0b0ba; --edge: rgba(255,255,255,.15); --top: rgba(255,255,255,.13); --line: rgba(255,255,255,.10);
  --pane: linear-gradient(180deg, rgba(255,255,255,.05), rgba(255,255,255,.025)), {under_d}; --drop: 0 12px 32px rgba(0,0,0,.24); --see: {see_d}; }}
{_boxes(light)} {{ --ink-2: #242427; --muted: #6a6a70; --edge: rgba(255,255,255,.95); --top: #fff; --line: rgba(0,0,0,.09);
  --pane: linear-gradient({under_l}, {under_l}); --drop: 0 0 0 .5px rgba(0,0,0,.07), 0 12px 32px rgba(0,0,0,.08); --see: {see_l}; }}
@media (max-resolution: 1.4dppx) {{ {_boxes()} {{ --e: 1px; }} }}
{_boxes().replace("body", "html.mobile body")} {{ --in: .95em; }}
/* Personal Notes joined to Extra: no edge between them */
{_NOTES} {{ border-bottom-left-radius: 0; border-bottom-right-radius: 0;
  box-shadow: inset var(--e) 0 var(--edge), inset calc(-1 * var(--e)) 0 var(--edge), inset 0 var(--e) var(--edge); }}
{_JOINED} {{ border-top: 1px solid var(--line); border-top-left-radius: 0; border-top-right-radius: 0;
  box-shadow: inset var(--e) 0 var(--edge), inset calc(-1 * var(--e)) 0 var(--edge), inset 0 calc(-1 * var(--e)) var(--edge); }}
/* and drawn as one pane where the browser can measure across both */
@supports (anchor-name: --a) and (top: anchor(--a top)) {{
{_NOTES}, {_JOINED} {{ background: none; box-shadow: none; -webkit-backdrop-filter: none; backdrop-filter: none; }}
{_NOTES} {{ anchor-name: --hm-notes; }}
{_JOINED} {{ anchor-name: --hm-extra; position: static; border-top: 0; }}
{_JOINED}::before, {_JOINED}::after {{ content: ""; position: absolute; left: anchor(--hm-extra left); right: anchor(--hm-extra right); pointer-events: none; }}
{_JOINED}::after {{ z-index: -1; top: anchor(--hm-notes top); bottom: anchor(--hm-extra bottom); border-radius: 20px;
  background: var(--pane); box-shadow: inset 0 0 0 var(--e) var(--edge), inset 0 var(--e) 0 var(--e) var(--top), var(--drop);
  -webkit-backdrop-filter: var(--see); backdrop-filter: var(--see); }}
{_JOINED}::before {{ top: anchor(--hm-extra top); height: 1px; margin: 0 var(--in); background: var(--line); }}
}}
{_once_css() if blur and px else ""}</style>"""


# The blur above is worked out again for every frame while a card scrolls. The photo behind it
# doesn't move, so the page makes one small blurred picture of it (GLASS_ONCE) and each box shows
# its part of that: a picture that stays still, cut to the box's outline as the box moves over it.
# It looks the same, for less than half the work. Until the picture is ready, and wherever this
# can't be used, the blur above shows.
_ONCE = "html.hmg-on:not(.hm-tx) "


def _once_css() -> str:
    def part(name): return ", ".join(_ONCE + b for b in _boxes(after=f"::part({name})").split(", "))
    return f"""{", ".join(_ONCE + b for b in _boxes().split(", "))} {{ -webkit-backdrop-filter: none; backdrop-filter: none; isolation: isolate; }}
{part("hmg")} {{ display: block; position: absolute; inset: 0; z-index: -1; pointer-events: none; clip-path: inset(0 round 20px); }}
{part("hmg-photo")} {{ display: block; position: fixed; left: 0; top: var(--hm-ph-top, 0px); width: var(--hmg-w); height: var(--hm-ph-h, 100%); }}
{part("hmg-pane")} {{ display: block; position: absolute; inset: 0; border-radius: 20px; background: var(--pane); box-shadow: inset 0 0 0 var(--e) var(--edge), inset 0 var(--e) 0 var(--e) var(--top); }}
{_ONCE}{_NOTES}::part(hmg) {{ display: none; }}
{_ONCE}{_JOINED} {{ isolation: auto; }}
{_ONCE}{_JOINED}::after {{ display: none; }}
{_ONCE}{_JOINED}::part(hmg) {{ inset: auto; left: anchor(--hm-extra left); right: anchor(--hm-extra right); top: anchor(--hm-notes top); bottom: anchor(--hm-extra bottom); }}
"""


# On the review page, once. Boxes get their picture before the card is first painted when there's
# one that fits (the same photo, window size, card color); otherwise it's made (about 60 ms, mostly
# waiting for the photo) and the boxes change over. The picture sits in the box's shadow root, not
# beside the note's own text: AnKing's bullet script rewrites the box from its innerHTML, and left a
# copy of the picture there as a tall empty space.
GLASS_ONCE = r"""<script>(function () {
  var qa = document.getElementById('qa'), D = document.documentElement, B = document.body;
  if (!qa || window.hmGlass || !window.CSS || !CSS.supports('top', 'anchor(--a top)')) return;
  var made = [], making = '', failed = '', wait = 0, SEL = '#extra, .hints';
  function none(c) { return !c || c === 'transparent' || /,\s*0\)$/.test(c); }
  function boxes() { return document.getElementById('hm-extra-glass') ? [].slice.call(qa.querySelectorAll(SEL)) : []; }
  // what the picture depends on
  function now(b) {
    var ph = getComputedStyle(B, '::before'), u = (ph.backgroundImage.match(/url\("[^"]+"\)/g) || []).map(function (x) { return x.slice(5, -2); });
    var see = getComputedStyle(b).getPropertyValue('--see').trim(), bg = getComputedStyle(B).backgroundColor, at = (ph.backgroundPosition.match(/^([\d.]+)%\s+([\d.]+)%$/) || []).slice(1).map(Number);
    if (none(bg)) bg = getComputedStyle(D).backgroundColor;
    var mix = u.length > 1 ? parseFloat((ph.backgroundImage.match(/([\d.]+)%?\)$/) || [0, NaN])[1]) / (/%\)$/.test(ph.backgroundImage) ? 100 : 1) : 0;
    var w = { u: u, see: see, bg: bg, at: at, mix: mix, o: +ph.opacity, w: D.clientWidth, h: Math.round(parseFloat(ph.height)) };
    w.ok = u.length && u.length < 3 && at.length === 2 && !none(bg) && /^blur\([1-9]/.test(see) && w.w > 0 && w.h > 0 && mix >= 0 && mix <= 1;
    w.size = w.w + 'x' + w.h; w.key = JSON.stringify([u, see, bg, at, mix, w.o, w.size]);
    return w;
  }
  // somewhere to put the picture (false: this kind of element can't have one)
  function room(b) {
    if (b.shadowRoot) return !!b.shadowRoot.hmGlass;
    try { var r = b.attachShadow({ mode: 'open' }); r.innerHTML = '<style>div { display: none; }</style><slot></slot>'; return r.hmGlass = true; } catch (e) { return false; }
  }
  function put(p, all) {
    if (D.style.getPropertyValue('--hmg-w') !== p.w + 'px') D.style.setProperty('--hmg-w', p.w + 'px');       // (this page watches its own style)
    all.forEach(function (b) {
      var r = b.shadowRoot, g = r.querySelector('div');
      if (g && g.hmKey === p.key) return;
      if (g) g.remove();
      g = document.createElement('div'); g.setAttribute('part', 'hmg'); g.hmKey = p.key; g.setAttribute('aria-hidden', 'true');
      var c = document.createElement('canvas'), i = document.createElement('i'); c.setAttribute('part', 'hmg-photo'); i.setAttribute('part', 'hmg-pane');
      c.width = p.c.width; c.height = p.c.height; c.getContext('2d').drawImage(p.c, 0, 0);
      g.appendChild(c); g.appendChild(i); r.appendChild(g);
    });
    D.classList.add('hmg-on'); shown = p;
  }
  var shown = null;
  function make(w) {
    making = w.key;
    var pics = w.u.map(function (u) { var i = new Image(); i.src = u; return i; });
    Promise.all(pics.map(function (i) { return i.decode(); })).then(function () {
      var px = parseFloat(w.see.slice(5)), s = Math.min(1, Math.max(.2, 5 / px)), pad = Math.ceil(px * 3 * s), cw = Math.round(w.w * s), ch = Math.round(w.h * s);
      function fresh(a, b) { var c = document.createElement('canvas'); c.width = a; c.height = b; return c; }
      function cover(x, i) {
        var k = Math.max(w.w / i.naturalWidth, w.h / i.naturalHeight) * s, a = i.naturalWidth * k, b = i.naturalHeight * k;
        x.imageSmoothingQuality = 'high'; x.drawImage(i, pad + (w.w * s - a) * w.at[0] / 100, pad + (w.h * s - b) * w.at[1] / 100, a, b);
      }
      var a = fresh(cw + 2 * pad, ch + 2 * pad), x = a.getContext('2d'), c = fresh(cw, ch), y = c.getContext('2d'), m = a;
      cover(x, pics[0]);
      if (pics[1]) { x.globalAlpha = w.mix; cover(x, pics[1]); }
      m = fresh(a.width, a.height); x = m.getContext('2d'); x.fillStyle = w.bg; x.fillRect(0, 0, m.width, m.height); x.globalAlpha = w.o; x.drawImage(a, 0, 0);
      y.filter = w.see.replace(/^blur\([\d.]+px\)/, 'blur(' + px * s + 'px)'); y.drawImage(m, -pad, -pad);
      made.unshift({ key: w.key, w: w.w, size: w.size, c: c }); made.length = Math.min(made.length, 4);
    }).catch(function () { failed = w.key; }).then(function () { making = ''; look(); });
  }
  function look() {
    var all = boxes(); if (!all.length) return;
    var w = now(all[0]); w.ok = w.ok && all.every(room);
    var p = w.ok && made.filter(function (m) { return m.key === w.key; })[0];
    if (p) return put(p, all);
    if (!w.ok || !shown || shown.size !== w.size || w.key === failed) { D.classList.remove('hmg-on'); shown = null; }      // the live blur
    else put(shown, all);                       // the photo moved on a little: until the next picture
    if (!w.ok || making || w.key === failed) return;
    clearTimeout(wait); wait = setTimeout(function () { var a = boxes(); if (a.length && !making) { var n = now(a[0]); if (n.ok && n.key !== failed) make(n); } }, 150);
  }
  window.hmGlass = look;
  new MutationObserver(look).observe(qa, { childList: true });
  new MutationObserver(look).observe(B, { attributes: true, attributeFilter: ['class'] });
  new MutationObserver(look).observe(D, { attributes: true, attributeFilter: ['style'] });
  new ResizeObserver(look).observe(D);
  addEventListener('resize', look);
  look();
})();</script>"""


# A table wider than its box ran out over the side of it. It's drawn smaller, just enough to fit; where
# that would make its text too small to read (a phone), it scrolls sideways inside the box instead.
# Looked at again when its size changes: a box opens, a picture in it loads, the window is resized.
TABLES = r"""<script>(function () {
  if (window.hmTables) window.hmTables.disconnect();
  var SMALLEST = 13, due = 0, qa = document.getElementById('qa') || document.body, all = [].slice.call(qa.querySelectorAll('table'));
  all = all.filter(function (t) { return !t.parentElement.closest('table'); });
  if (!all.length || !window.ResizeObserver) return;
  function inside(e) {
    var r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return [r.left + parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth), r.right - parseFloat(s.paddingRight) - parseFloat(s.borderRightWidth)];
  }
  function fit(t) {
    var w = t.parentElement;
    if (!t.offsetWidth) return;
    if (!w.classList.contains('hm-tw')) {
      var box = w;
      while (box !== qa && /^(inline|contents)$/.test(getComputedStyle(box).display)) box = box.parentElement;
      var b = inside(box), p = inside(t.closest('#extra, .hints, #notes, #text') || qa), r = t.getBoundingClientRect();
      var right = Math.min(b[1], p[1], document.documentElement.clientWidth);
      if (r.width <= right - b[0] + 1 && r.right <= right + 1) return;
      w = document.createElement('div'); w.className = 'hm-tw';
      w.style.cssText = 'display:block;overflow:hidden;margin:0 auto';
      t.parentElement.insertBefore(w, t); w.appendChild(t);
      w.hmRoom = function () { var b = inside(box), p = inside(t.closest('#extra, .hints, #notes, #text') || qa); return Math.min(b[1], p[1], document.documentElement.clientWidth) - b[0]; };
    }
    t.style.zoom = ''; w.style.width = '';
    w.style.width = Math.max(40, Math.floor(w.hmRoom())) + 'px';
    var size = parseFloat(getComputedStyle(t.querySelector('td, th') || t).fontSize) || 16, least = Math.min(.8, Math.max(.4, SMALLEST / size)), z = 1;
    for (var i = 0; i < 4 && w.scrollWidth > w.clientWidth + 1 && z > least; i++) {
      z = Math.max(least, Math.floor(z * w.clientWidth / w.scrollWidth * 1000) / 1000); t.style.zoom = z;
    }
    w.style.overflowX = w.scrollWidth > w.clientWidth + 1 ? 'auto' : 'hidden';
  }
  var ro = window.hmTables = new ResizeObserver(function () {
    if (!due) due = requestAnimationFrame(function () { due = 0; all.forEach(function (t) { if (t.isConnected) fit(t); }); });
  });
  all.forEach(function (t) { fit(t); ro.observe(t); });
  ro.observe(qa);
})();</script>"""


def fit_tables(text: str) -> str:
    """The card with TABLES at its end, if it has any."""
    return text + TABLES if "<table" in text.lower() else text


# ──────────────────────────────────────────────────────────────
# Author tool: refresh the shared copy from your own cards
# ──────────────────────────────────────────────────────────────
def _original_parts(nt) -> dict:
    """{bundle file: text} cut from the author's own (unmarked) styling."""
    out = {}
    css_tail = _split(nt["css"], True)[1]
    i = css_tail.find("CLEAN READING THEME")
    if i >= 0:
        out["clean_reading.css"] = css_tail[css_tail.rfind("/*", 0, i):].strip("\n")
    t = nt["tmpls"][0]
    for side, html in (("front", t["qfmt"]), ("back", t["afmt"])):
        tail = _split(html, False)[1]
        r = tail.find("<!-- READING LAYOUT -->")
        b = tail.rfind("<script", 0, tail.find("BEAUTIFY TEXT DASHES"))
        if r >= 0 and b > r:
            out[f"reading_layout_{side}.html"] = tail[r:b].strip("\n")
        if b >= 0:
            end = tail.find("</script>", b) + len("</script>")
            out[f"beautify_{side}.html"] = tail[b:end].strip("\n")
    return out


def refresh_bundle(nt) -> list:
    """Write the author's current styling into anking_style/; returns the files written."""
    parts = _original_parts(nt)
    os.makedirs(BUNDLE, exist_ok=True)
    for name, text in parts.items():
        with open(os.path.join(BUNDLE, name), "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return sorted(parts)

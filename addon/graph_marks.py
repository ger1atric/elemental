"""Exam dates on the heatmap card's graph: a thin line with a dot on each exam day, and
the next exam's name over its dot. Pointing at another dot raises it and shows its name.

Drawn as HTML over the graph, not inside it: the graph's SVG is stretched to the card's
width, which would squash the dots."""

from . import lang
from .lang import num, tx, txn

HTML = '<div class="gx"><div class="gx-name"><b></b><span></span></div></div>'

CSS = """
.svg-container.gx-on { margin-top: 24px; }
body:not(.calm) .svg-container.gx-on { margin-top: 35px; }    /* the classic card has no divider above the graph */
.gx { position: absolute; inset: 0; pointer-events: none; --d: 7px; }
.gx-m { position: absolute; top: 0; width: 0; height: 50px; transition: transform .16s ease-out, opacity .16s; }
.gx-m i { position: absolute; left: -.75px; top: 3px; width: 1.5px; height: 47px; transition: height .16s ease-out;
  -webkit-mask-image: linear-gradient(#000, rgba(0,0,0,.2)); }
.gx-m u { position: absolute; left: calc(var(--d) / -2); top: calc(3.5px - var(--d) / 2); width: var(--d); height: var(--d); border-radius: 50%; }
.gx-m.up { transform: translateY(-4px); }
.gx-m.up i { height: 51px; }
.gx-name { position: absolute; top: -23px; left: 0; display: none; gap: 4px; box-sizing: border-box; max-width: calc(100% + 16px);
  font-size: 11px; line-height: 14px; white-space: nowrap; color: var(--txt); }
.gx-name b { font-weight: 600; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.gx-name span { opacity: .65; flex: none; }
#heatmap-legend.gx-under { margin: 10px 0 0; }
@media (prefers-reduced-motion: reduce) { .gx-m, .gx-m i { transition: none; } }
"""

# window.hmExams(box, meta, today) -> {at(x): day under the pointer or -1, show(day)}
JS = r"""window.hmExams = function (box, meta, today) {
  var root = box && box.querySelector('.gx');
  if (!root) return null;
  var name = root.querySelector('.gx-name'), marks = [], next = null, shown = -1, last = meta.length - 1;
  root.querySelectorAll('.gx-m').forEach(function (e) { e.remove(); });
  meta.forEach(function (d, i) {
    if (!d.exams || !d.exams.length) return;
    var m = document.createElement('div'), c = d.exams[0].color || '#e74c3c';
    m.className = 'gx-m'; m.style.left = (i / last * 100) + '%';
    ['i', 'u'].forEach(function (t) { m.appendChild(document.createElement(t)).style.background = c; });
    root.insertBefore(m, name);
    var k = { i: i, el: m, names: d.exams.map(function (x) { return (x.label || '').trim() || TX("Exam"); }) };
    marks.push(k);
    if (!next && i >= today) next = k;
  });
  function when(n) {
    return n === 0 ? TX("today") : n === 1 ? TX("tomorrow") : n === -1 ? TX("yesterday") : (n > 0 ? TX("{n} days") : TX("{n} days ago")).replace('{n}', Math.abs(n));
  }
  function draw() {
    var w = root.clientWidth, on = null;
    if (!w) return;
    root.style.setProperty('--d', Math.max(4, Math.min(7, w / last * .8)) + 'px');   // back-to-back dots never touch
    marks.forEach(function (k) { if (k.i === shown) on = k; });
    marks.forEach(function (k) {
      k.el.classList.toggle('up', k === on);
      k.el.style.opacity = k === (on || next) ? 1 : k.i < today ? .4 : .5;
    });
    var k = on || next;
    name.style.display = k ? 'flex' : 'none';
    if (!k) return;
    var more = on ? 0 : k.names.length - 1;
    name.firstChild.textContent = on ? k.names.join(', ') : k.names[0];
    name.lastChild.textContent = (more ? TX("+{n} more").replace('{n}', more) + ' · ' : '') + when(k.i - today);
    var nw = name.offsetWidth;                                    // centered on the dot, kept inside the card
    name.style.left = Math.max(-8, Math.min(k.i / last * w - nw / 2, w + 8 - nw)) + 'px';
  }
  draw();
  if (window.ResizeObserver) new ResizeObserver(draw).observe(root);
  return {
    at: function (x) {
      var step = root.clientWidth / last, best = -1, far = Math.max(4, Math.min(9, step * .6));
      marks.forEach(function (k) { var d = Math.abs(k.i * step - x); if (d <= far) { far = d; best = k.i; } });
      return best;
    },
    show: function (i) { if (i !== shown) { shown = i; draw(); } }
  };
};"""

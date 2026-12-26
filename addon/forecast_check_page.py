"""The Forecast check page (HTML, CSS and script), filled by forecast_check.ForecastCheckDialog
through pycmd('fc:…') requests and FC.data replies. Same look as the Elemental Browser."""

from . import lang
from .lang import num, tx, txn

PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
:root {
  --bg: #eef0f4; --panel: #ffffff; --sunk: #f6f7f9; --line: #e2e5eb; --line2: #cfd4dc;
  --fg: #1a1e26; --fg2: #555d6b; --fg3: #8a919d; --accent: #3657d6; --accent-soft: #e9eefc;
  --st-y: #35a77f; --st-l: #d98b13;
  --shadow: 0 10px 30px rgba(20, 26, 40, .14), 0 2px 6px rgba(20, 26, 40, .08);
  --font: -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif;
}
:root[data-theme="dark"] {
  --bg: #060708; --panel: #0e1013; --sunk: #121418; --line: #1d2026; --line2: #272b33;
  --fg: #e4e6eb; --fg2: #9aa0ab; --fg3: #626873; --accent: #8199f7; --accent-soft: #18203a;
  --st-y: #4fc597; --st-l: #f0a93a;
  --shadow: 0 12px 34px rgba(0, 0, 0, .5), 0 2px 6px rgba(0, 0, 0, .4);
  color-scheme: dark;
}
/* the chart takes the Elemental Browser's colors (its theme, when one is picked) */
:root { --c-rev: color-mix(in srgb, var(--fg) 20%, var(--panel)); --c-learn: color-mix(in srgb, var(--st-y) 55%, var(--panel)); --c-pred: var(--accent); --c-saved: var(--st-l); }
html, body { margin: 0; }
body { background: var(--panel); color: var(--fg); font: 13px/1.45 var(--font); }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button { font: inherit; color: inherit; background: none; border: 0; cursor: pointer; }
.wrap { padding: 18px 22px 22px; max-width: 1100px; margin: 0 auto; }
.top { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.top h1 { margin: 0; font-size: 16px; font-weight: 600; }
.top .sub { color: var(--fg3); font-size: 12px; }
.grow { flex: 1; }
.seg { display: inline-flex; background: var(--sunk); border: 1px solid var(--line); border-radius: 8px; padding: 2px; }
.seg button { padding: 3px 10px; border-radius: 6px; font-size: 12px; color: var(--fg2); }
.seg button:hover { color: var(--fg); }
.seg button.on { background: var(--panel); color: var(--fg); box-shadow: 0 1px 2px rgba(0,0,0,.12); }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; margin-bottom: 18px; }
.tile { background: var(--sunk); border-radius: 10px; padding: 12px 14px; min-width: 0; }
.tile .k { font-size: 11.5px; color: var(--fg2); }
.tile .v { font-size: 22px; font-weight: 600; margin: 2px 0 1px; font-variant-numeric: tabular-nums; }
.tile .v small { font-size: 12px; font-weight: 500; color: var(--fg2); margin-left: 4px; }
.tile .s { font-size: 11.5px; color: var(--fg3); }
.legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--fg2); margin: 0 0 8px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; }
.legend i.line { height: 2px; width: 14px; border-radius: 1px; }
.legend i.dot { width: 8px; height: 8px; border-radius: 50%; border: 2px solid var(--c-saved); background: var(--panel); }
.chart { position: relative; }
.chart svg { display: block; width: 100%; }
.chart text { fill: var(--fg3); font-size: 10.5px; font-variant-numeric: tabular-nums; }
.tip { position: absolute; z-index: 5; pointer-events: none; background: var(--panel); border: 1px solid var(--line); border-radius: 9px; box-shadow: var(--shadow); padding: 8px 10px; font-size: 12px; min-width: 180px; }
.tip .d { font-weight: 600; margin-bottom: 4px; }
.tip .r { display: flex; align-items: center; gap: 6px; }
.tip .r b { margin-left: auto; padding-left: 12px; font-weight: 600; font-variant-numeric: tabular-nums; }
.tip .r i { width: 8px; height: 8px; border-radius: 2px; display: inline-block; }
.tip .p { color: var(--fg3); font-size: 11px; margin: 1px 0 3px 14px; }
.note { color: var(--fg3); font-size: 11.5px; margin-top: 10px; }
.empty { color: var(--fg3); padding: 60px 0; text-align: center; }
details { margin-top: 16px; border-top: 1px solid var(--line); padding-top: 10px; }
summary { cursor: pointer; color: var(--fg2); font-size: 12.5px; list-style: none; display: inline-flex; align-items: center; gap: 6px; }
summary::-webkit-details-marker { display: none; }
summary::before { content: '›'; display: inline-block; transition: transform .12s; color: var(--fg3); }
details[open] summary::before { transform: rotate(90deg); }
table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12px; font-variant-numeric: tabular-nums; }
th { text-align: right; font-weight: 500; color: var(--fg3); padding: 5px 8px; border-bottom: 1px solid var(--line); }
td { text-align: right; padding: 4px 8px; border-bottom: 1px solid var(--line); color: var(--fg2); }
th:first-child, td:first-child { text-align: left; }
tr.nc td:first-child::after { content: ''; display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: var(--c-learn); margin-left: 6px; vertical-align: 1px; }
td.big { color: var(--fg); font-weight: 600; }
</style></head>
<body>
<div class="wrap">
 <div class="top">
  <div><h1>⟦Forecast check⟧</h1><div class="sub" id="sub"></div></div>
  <span class="grow"></span>
  <div class="seg" id="seg" role="tablist"></div>
 </div>
 <div id="main"><div class="empty">⟦Working…⟧</div></div>
</div>
<script>
(function () {
const INIT = __INIT__;
if (INIT.night) document.documentElement.setAttribute('data-theme', 'dark');
if (INIT.tokens) Object.keys(INIT.tokens).forEach((k) => document.documentElement.style.setProperty('--' + k, INIT.tokens[k]));
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (n) => Math.round(n).toLocaleString(__NL__ || 'en-US');
const pct = (x) => (x * 100 < 9.95 ? (x * 100).toFixed(1).replace('.', __DP__) : Math.round(x * 100)) + '%';
const DL = __DL__;
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const dt = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const short = (s) => { const d = dt(s); return DL ? d.toLocaleDateString(DL, { month: 'short', day: 'numeric' }) : MON[d.getMonth()] + ' ' + d.getDate(); };
const long = (s) => { const d = dt(s); return DL ? d.toLocaleDateString(DL, { weekday: 'short', month: 'short', day: 'numeric' }) : WD[d.getDay()] + ', ' + MON[d.getMonth()] + ' ' + d.getDate(); };
let W = INIT.window, R = null, busy = false;

function send(c) { if (typeof window.pycmd === 'function') window.pycmd(c); else setTimeout(() => send(c), 50); }
function ask(w) { W = w; busy = true; renderSeg(); $('main').innerHTML = '<div class="empty">⟦Working…⟧</div>'; send('fc:window:' + w); }
function renderSeg() {
  $('sub').textContent = INIT.deck || '⟦All decks⟧';
  $('seg').innerHTML = INIT.windows.map((w) => '<button role="tab" aria-selected="' + (w === W) + '" class="' + (w === W ? 'on' : '') + '" data-w="' + w + '">' + w + ' ⟦days⟧</button>').join('');
}

function tile(k, s, sub) {
  if (!s) return '<div class="tile"><div class="k">' + k + '</div><div class="v">–</div><div class="s">' + (sub || '⟦No days yet⟧') + '</div></div>';
  return '<div class="tile"><div class="k">' + k + '</div><div class="v">' + pct(s.miss) + '<small>⟦typical miss⟧</small></div><div class="s">'
    + (sub || (Math.round(s.within10 * 100) + '% ⟦of⟧ ' + s.n + ' ⟦days within 10%⟧')) + '</div></div>';
}
function lean(s, days) {
  if (!s) return '<div class="tile"><div class="k">⟦Leans⟧</div><div class="v">–</div><div class="s">⟦No days yet⟧</div></div>';
  const mean = days.filter((d) => !d.new && d.actual).reduce((a, d) => a + d.actual, 0) / Math.max(1, s.n);
  const b = s.bias, small = Math.abs(b) < 0.015 * mean;
  return '<div class="tile"><div class="k">⟦Leans⟧</div><div class="v">' + (small ? '⟦On target⟧' : fmt(Math.abs(b)) + '<small>' + (b < 0 ? '⟦high a day⟧' : '⟦low a day⟧') + '</small>')
    + '</div><div class="s">⟦Days without new cards⟧</div></div>';
}

function render() {
  renderSeg();
  const days = R.days, st = R.stats;
  if (!days.some((d) => d.actual)) { $('main').innerHTML = '<div class="empty">⟦No reviews in these days.⟧</div>'; return; }
  const sv = st.saved.plain, svn = st.saved.new;
  const nSaved = days.filter((d) => d.saved != null).length;
  let h = '<div class="tiles">'
    + tile('⟦Days without new cards⟧', st.rebuilt.plain)
    + tile('⟦Days with new cards⟧', st.rebuilt.new)
    + lean(st.rebuilt.plain, days)
    + tile('⟦Saved forecasts⟧', sv, nSaved ? '⟦Days without new cards⟧' + (svn ? ' · ' + pct(svn.miss) + ' ⟦with new⟧' : '') : '⟦None saved in these days⟧')
    + '</div>';
  h += '<div class="legend"><span><i style="background:var(--c-rev)"></i>⟦Reviews⟧</span><span><i style="background:var(--c-learn)"></i>⟦Learning⟧</span>'
    + '<span><i class="line" style="background:var(--c-pred)"></i>⟦Rebuilt forecast⟧</span>' + (nSaved ? '<span><i class="dot"></i>⟦Saved forecast⟧</span>' : '') + '</div>';
  h += '<div class="chart" id="chart"></div>';
  h += '<div class="note">⟦Rebuilt: what the forecast would have said the night before, with the new cards you actually added. Saved: what the heatmap showed the day before.⟧</div>';
  h += '<details id="tbl"><summary>⟦Day by day⟧</summary><table><thead><tr><th>⟦Date⟧</th><th>⟦New⟧</th><th>⟦Actual⟧</th><th>⟦Rebuilt⟧</th><th>⟦Miss⟧</th><th>⟦Saved⟧</th></tr></thead><tbody>'
    + days.slice().reverse().map((d) => {
      const miss = d.actual ? (d.pred - d.actual) / d.actual : null;
      return '<tr class="' + (d.new ? 'nc' : '') + '"><td>' + long(d.date) + '</td><td>' + (d.new || '') + '</td><td class="big">' + fmt(d.actual) + '</td><td>' + fmt(d.pred)
        + '</td><td>' + (miss == null ? '' : (miss > 0 ? '+' : '') + Math.round(miss * 100) + '%') + '</td><td>' + (d.saved == null ? '' : fmt(d.saved)) + '</td></tr>';
    }).join('') + '</tbody></table></details>';
  $('main').innerHTML = h;
  chart();
}

function nice(max) {
  const raw = max / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  return { step, top: Math.ceil(max / step) * step };
}
let G = null;
function chart() {
  const el = $('chart'); if (!el || !R) return;
  const days = R.days, n = days.length;
  const Wd = el.clientWidth, H = 270, L = 40, Rm = 8, T = 8, B = 22;
  const pw = Wd - L - Rm, ph = H - T - B;
  const max = Math.max(1, ...days.map((d) => Math.max(d.actual, d.pred, d.saved || 0)));
  const { step, top } = nice(max * 1.04);
  const bw = pw / n, gap = n > 120 ? 1 : 2, barw = Math.max(1, bw - gap);
  const y = (v) => T + ph - (v / top) * ph, x = (i) => L + i * bw;
  let s = '<svg viewBox="0 0 ' + Wd + ' ' + H + '" height="' + H + '">';
  for (let v = 0; v <= top + 1e-9; v += step) {
    s += '<line x1="' + L + '" x2="' + (Wd - Rm) + '" y1="' + y(v) + '" y2="' + y(v) + '" stroke="var(--line)" stroke-width="1"/>';
    s += '<text x="' + (L - 6) + '" y="' + (y(v) + 3.5) + '" text-anchor="end">' + (v >= 1000 ? (v / 1000) + 'k' : v) + '</text>';
  }
  days.forEach((d, i) => {
    const rv = Math.max(0, d.actual - d.learn), x0 = x(i) + gap / 2;
    if (rv) s += '<rect x="' + x0 + '" y="' + y(rv) + '" width="' + barw + '" height="' + (y(0) - y(rv)) + '" fill="var(--c-rev)"/>';
    if (d.learn) s += '<rect x="' + x0 + '" y="' + y(d.actual) + '" width="' + barw + '" height="' + (y(rv) - y(d.actual)) + '" fill="var(--c-learn)"/>';
  });
  const cx = (i) => x(i) + bw / 2;
  s += '<path d="' + days.map((d, i) => (i ? 'L' : 'M') + cx(i).toFixed(1) + ' ' + y(d.pred).toFixed(1)).join('') + '" fill="none" stroke="var(--c-pred)" stroke-width="2" stroke-linejoin="round"/>';
  const r = n > 120 ? 2.5 : 3.5;
  days.forEach((d, i) => { if (d.saved != null) s += '<circle cx="' + cx(i) + '" cy="' + y(d.saved) + '" r="' + r + '" fill="var(--panel)" stroke="var(--c-saved)" stroke-width="2"/>'; });
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(pw / 70))));
  for (let i = n - 1; i >= 0; i -= every) s += '<text x="' + cx(i) + '" y="' + (H - 6) + '" text-anchor="middle">' + short(days[i].date) + '</text>';
  s += '<line id="xh" y1="' + T + '" y2="' + (T + ph) + '" stroke="var(--fg3)" stroke-width="1" stroke-dasharray="3 3" visibility="hidden"/>';
  s += '</svg><div class="tip" id="tip" hidden></div>';
  el.innerHTML = s;
  G = { L, bw, n, cx, el, Wd };
}
function tipFor(d) {
  const rows = [
    '<div class="r"><i style="background:var(--c-rev)"></i>⟦Actual⟧<b>' + fmt(d.actual) + '</b></div>' + (d.learn ? '<div class="p">' + fmt(d.learn) + ' ⟦learning⟧</div>' : ''),
    '<div class="r"><i style="background:var(--c-pred);height:2px"></i>⟦Rebuilt⟧<b>' + fmt(d.pred) + '</b></div><div class="p">' + fmt(d.due) + ' ⟦due|forecast⟧'
      + (d.fromBacklog >= 1 ? ' · ' + fmt(d.fromBacklog) + ' ⟦overdue⟧' : '') + ' · ' + fmt(d.relearn) + ' ⟦relearning⟧' + (d.predLearn >= 1 ? ' · ' + fmt(d.predLearn) + ' ⟦learning⟧' : '') + '</div>',
  ];
  if (d.saved != null) rows.push('<div class="r"><i style="border:2px solid var(--c-saved);border-radius:50%;width:8px;height:8px"></i>⟦Saved⟧<b>' + fmt(d.saved) + '</b></div>');
  if (d.new) rows.push('<div class="r" style="color:var(--fg3)">⟦New cards⟧<b style="color:var(--fg2)">' + fmt(d.new) + '</b></div>');
  return '<div class="d">' + long(d.date) + '</div>' + rows.join('');
}
document.addEventListener('mousemove', (e) => {
  if (!G || !R) return;
  const svg = G.el.querySelector('svg'); if (!svg) return;
  const b = svg.getBoundingClientRect(), tip = $('tip'), xh = $('xh');
  const px = (e.clientX - b.left) * (G.Wd / b.width);
  const i = Math.floor((px - G.L) / G.bw);
  if (e.clientY < b.top || e.clientY > b.bottom || i < 0 || i >= G.n) { tip.hidden = true; xh.setAttribute('visibility', 'hidden'); return; }
  const cx = G.cx(i);
  xh.setAttribute('x1', cx); xh.setAttribute('x2', cx); xh.setAttribute('visibility', 'visible');
  tip.innerHTML = tipFor(R.days[i]); tip.hidden = false;
  const sx = cx * (b.width / G.Wd), w = tip.offsetWidth;
  tip.style.left = (sx + 14 + w > b.width ? sx - w - 14 : sx + 14) + 'px';
  tip.style.top = '10px';
});
document.addEventListener('click', (e) => { const b = e.target.closest('[data-w]'); if (b && !busy) ask(+b.dataset.w); });
let rz = null;
window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(chart, 120); });
window.FC = {
  data(d) { busy = false; R = d; render(); },
  error(msg) { busy = false; $('main').innerHTML = '<div class="empty">⟦Couldn’t check the forecast:⟧ ' + esc(msg) + '</div>'; },
};
renderSeg();
send('fc:window:' + W);
})();
</script>
</body></html>
"""

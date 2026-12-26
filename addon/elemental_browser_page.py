"""The Elemental Browser's page (HTML, CSS and script), filled with live data by
elemental_browser.py through send('eb:…') requests and EB.data / EB.card replies."""

from . import lang
from .lang import num, tx, txn

PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
:root {
  --mk1: #1d9e75; --mk2: #7f77dd;
  --bg: #eef0f4; --panel: #ffffff; --sunk: #f6f7f9; --line: #e2e5eb; --line2: #cfd4dc;
  --fg: #1a1e26; --fg2: #555d6b; --fg3: #8a919d;
  --accent: #3657d6; --accent-soft: #e9eefc; --accent-fg: #ffffff;
  --st-n: #3a78d4; --st-l: #d98b13; --st-y: #35a77f; --st-m: #1c7356; --st-e: #d6453c; --st-s: #d9a21b; --st-b: #8a919d;
  --susp-bg: #fff1bd; --susp-hover: #ffe9a3; --susp-sel: #fde08a; --susp-line: #dca81f; --susp-chip: #fde298; --susp-fg: #b08306; --susp-icon: #cf9a0a;
  --scroll: #c9ced6; --scroll-hover: #9aa1ad;
  --ok: #1f8a5f; --bad: #d6453c; --warn: #b26a00;
  --shadow: 0 10px 30px rgba(20, 26, 40, .14), 0 2px 6px rgba(20, 26, 40, .08);
  --font: -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif;
  --mono: ui-monospace, Menlo, Consolas, monospace;
}
:root[data-theme="dark"] {
  --mk1: #2fb487; --mk2: #9a93ea;
  --bg: #060708; --panel: #0e1013; --sunk: #121418; --line: #1d2026; --line2: #272b33;
  --fg: #e4e6eb; --fg2: #9aa0ab; --fg3: #626873;
  --accent: #8199f7; --accent-soft: #18203a; --accent-fg: #0b0c10;
  --st-n: #6a9cf0; --st-l: #f0a93a; --st-y: #4fc597; --st-m: #2f9a74; --st-e: #f06a60; --st-s: #ffb547; --st-b: #6e7581;
  /* suspended: a honey bar and a glow that fades across the whole row (a flat yellow fill turns olive on a dark background) */
  --susp-rgb: 255, 181, 71; --susp-line: #ffb547; --susp-chip: #3e311d; --susp-fg: #ffb547; --susp-icon: #ffb547;
  --susp-bg: linear-gradient(90deg, rgba(var(--susp-rgb), .22), rgba(var(--susp-rgb), .12) 45%, rgba(var(--susp-rgb), .06)), var(--panel);
  --susp-hover: linear-gradient(90deg, rgba(var(--susp-rgb), .28), rgba(var(--susp-rgb), .16) 45%, rgba(var(--susp-rgb), .09)), var(--panel);
  --susp-sel: linear-gradient(90deg, rgba(var(--susp-rgb), .34), rgba(var(--susp-rgb), .22) 45%, rgba(var(--susp-rgb), .14)), var(--panel);
  --scroll: #272b33; --scroll-hover: #3c424c;
  --ok: #4fc597; --bad: #f06a60; --warn: #f0a93a;
  --shadow: 0 12px 34px rgba(0, 0, 0, .5), 0 2px 6px rgba(0, 0, 0, .4);
  color-scheme: dark;
}
html, body { height: 100%; margin: 0; }
body { background: var(--panel); color: var(--fg); font: 13px/1.4 var(--font); }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button { font: inherit; color: inherit; background: none; border: 0; cursor: pointer; }
input, textarea { font: inherit; color: inherit; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; border-radius: 6px; }
.list:focus, .list:focus-visible, .rail:focus-visible, .preview:focus-visible { outline: none; }
.rail, .list, .preview, .pop { scrollbar-width: thin; scrollbar-color: var(--scroll) transparent; }
::-webkit-scrollbar { width: 12px; height: 12px; }
::-webkit-scrollbar-track, ::-webkit-scrollbar-corner { background: transparent; }
::-webkit-scrollbar-thumb { background-color: var(--scroll); border-radius: 12px; border: 3px solid transparent; background-clip: content-box; min-height: 40px; }
::-webkit-scrollbar-thumb:hover { background-color: var(--scroll-hover); }
svg.i { width: 14px; height: 14px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; flex: none; }
kbd { font: 500 10.5px/1 var(--mono); color: var(--fg3); border: 1px solid var(--line2); border-bottom-width: 2px; border-radius: 4px; padding: 2px 5px; background: var(--panel); }

.app { height: 100%; display: flex; flex-direction: column; position: relative; }
.top { display: flex; align-items: center; gap: 8px; padding: 6px 10px; border-bottom: 1px solid var(--line); }
.btn { display: inline-flex; align-items: center; gap: 5px; height: 27px; padding: 0 9px; border: 1px solid var(--line2); border-radius: 7px; white-space: nowrap; font-size: 12px; background: var(--panel); }
.btn:hover { background: var(--sunk); }
.btn.primary { background: var(--fg); color: var(--panel); border-color: var(--fg); }
.btn.primary:hover { background: var(--fg2); border-color: var(--fg2); }
.btn.ghost { border-color: transparent; }
.btn.ghost:hover { background: var(--sunk); }
.btn.danger { color: var(--bad); }
.iconbtn { display: inline-flex; align-items: center; justify-content: center; width: 27px; height: 27px; border-radius: 8px; color: var(--fg2); }
.iconbtn:hover { background: var(--sunk); color: var(--fg); }
.search { flex: 1; min-width: 0; display: flex; align-items: center; gap: 7px; height: 29px; padding: 0 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--sunk); color: var(--fg3); }
.search:focus-within { border-color: color-mix(in srgb, var(--fg) 32%, var(--panel)); background: var(--panel); }
.search input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: var(--fg); font-size: 12.5px; }
.search input::placeholder { color: var(--fg3); }
.aibtn { flex: none; display: inline-flex; align-items: center; gap: 4px; height: 21px; padding: 0 7px; border-radius: 6px; font-size: 11px; font-weight: 600; color: var(--fg3); background: none; cursor: pointer; transition: background .12s, color .12s; }
.aibtn svg.i { width: 12px; height: 12px; }
.aibtn:hover { color: var(--fg); background: var(--sunk); }
.aibtn.on { color: var(--fg); background: var(--line); }
.wrap { position: relative; }
.pop { position: absolute; top: calc(100% + 6px); left: 0; z-index: 40; min-width: 240px; max-height: 360px; overflow: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; box-shadow: var(--shadow); padding: 6px; }
.pop.right { left: auto; right: 0; }
.pop .find { display: flex; align-items: center; gap: 6px; border: 1px solid var(--line); border-radius: 7px; padding: 0 8px; height: 30px; margin-bottom: 6px; color: var(--fg3); }
.pop .find input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: var(--fg); font-size: 13px; }
.pop .cap { font-size: 11px; color: var(--fg3); padding: 4px 8px 2px; }
/* tag color popover: opens where you right-click a tag */
.aipop { position: fixed; top: 0; left: 0; z-index: 70; width: 300px; min-width: 0; max-height: none; overflow: visible; padding: 12px 14px; font-size: 12.5px; }
.aipop h4 { display: flex; align-items: center; gap: 6px; margin: 0 0 6px; font-size: 13px; font-weight: 600; }
.aipop h4 svg.i { width: 14px; height: 14px; color: var(--accent); }
.aipop p { margin: 0 0 8px; color: var(--fg2); line-height: 1.45; white-space: normal; }
.aipop p.bad { color: var(--bad); margin-bottom: 4px; }
.aipop .ex { border: 1px solid var(--line); background: var(--sunk); border-radius: 8px; padding: 7px 9px; margin: 0 0 9px; font-size: 12px; }
.aipop .ex .a { color: var(--fg2); margin-top: 3px; }
.aipop .ex .a b { color: var(--fg); font-weight: 600; }
.aipop .meta { color: var(--fg3); font-size: 11.5px; margin: 0 0 10px; overflow-wrap: anywhere; }
.aipop .steps { display: grid; gap: 7px; margin: 0 0 9px; }
.aipop .step { display: grid; grid-template-columns: 18px 1fr; gap: 0 7px; font-size: 12px; }
.aipop .step .n { width: 18px; height: 18px; border-radius: 9px; background: var(--sunk); border: 1px solid var(--line); display: grid; place-items: center; font-size: 10.5px; color: var(--fg2); }
.aipop .step b { font-weight: 600; color: var(--fg); }
.aipop .step .s { color: var(--fg3); font-size: 11.5px; font-variant-numeric: tabular-nums; }
.aipop .step .d { grid-column: 2; color: var(--fg2); font-size: 11.5px; line-height: 1.4; margin-top: 2px; }
.aipop .aiacts { display: flex; gap: 6px; justify-content: flex-end; align-items: center; margin-top: 2px; }
.aipop .aiacts .sp { flex: 1; }
.aipop .bar { height: 5px; border-radius: 3px; background: var(--line); overflow: hidden; margin: 2px 0 6px; }
.aipop .bar i { display: block; height: 100%; background: var(--accent); border-radius: 3px; }
.aipop .num { display: flex; justify-content: space-between; color: var(--fg3); font-size: 11.5px; margin-bottom: 8px; font-variant-numeric: tabular-nums; }
.aipop .aisec { font-size: 11px; color: var(--fg3); margin: 8px 0 4px; }
.aipop .seg { margin: 0 0 4px; }
.aipop .seg button.pend { box-shadow: inset 0 0 0 1px var(--line2); color: var(--fg); }
.aipop .pendbox { border: 1px solid var(--line); border-radius: 8px; padding: 8px 9px 7px; margin: 0 0 8px; }
.aipop .pendbox .ph { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; font-size: 11.5px; color: var(--fg3); margin-bottom: 5px; font-variant-numeric: tabular-nums; }
.aipop .pendbox .ph b { color: var(--fg); font-weight: 600; }
.aipop .pendbox .lk { color: var(--fg2); font-size: 11.5px; flex: none; }
.aipop .pendbox .lk:hover { color: var(--fg); text-decoration: underline; }
.aipop .pendbox p { margin: 0; font-size: 11.5px; }
.aipop .pendbox p.bad { margin-bottom: 3px; }
.aipop .pendbox .aiacts { margin: 0; }
.aipop .askbox { padding: 12px; margin: 10px 0 14px; }
.aipop .askbox .ex { margin-bottom: 14px; }
.aipop .askbox .steps { gap: 10px; margin: 0 0 14px; padding: 0 2px; }
.aipop .askbox p { padding: 0 2px; line-height: 1.5; }
.aipop .askbox .aiacts { margin-top: 14px; gap: 8px; }
.aipop .chips { display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 10px; }
.aipop .chipx { display: inline-flex; align-items: center; gap: 4px; height: 22px; max-width: 100%; padding: 0 4px 0 8px; border: 1px solid var(--line2); border-radius: 11px; font-size: 11.5px; color: var(--fg2); }
.aipop .chipx span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.aipop .chipx button { display: inline-grid; place-items: center; color: var(--fg3); }
.aipop .chipx button:hover { color: var(--fg); }
.aipop .chipx svg.i { width: 11px; height: 11px; }
.aipop .addk { height: 22px; padding: 0 8px; border: 1px dashed var(--line2); border-radius: 11px; color: var(--fg3); font-size: 11.5px; }
.aipop .addk:hover, .aipop .addk.on { color: var(--fg); border-color: var(--fg3); }
.aipop .pick { margin: -4px 0 10px; }
.aipop .pick .find { height: 28px; margin-bottom: 4px; }
.aipop .pick .find input { font-size: 12px; }
.aipop .pick .find svg.i { width: 13px; height: 13px; }
.aipop .picks { max-height: 170px; overflow-y: auto; }
.aipop .picks .it { padding: 3px 7px; }
.aipop .picks .none { padding: 6px 8px; color: var(--fg3); font-size: 11.5px; }
.aibtn .pct { font-weight: 500; color: var(--fg3); font-variant-numeric: tabular-nums; }
.tcpop { position: fixed; top: 0; left: 0; z-index: 70; width: 196px; min-width: 0; max-height: none; overflow: visible; padding: 10px 10px 6px; }
.tcpop .cap { padding: 0 2px 8px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tcsw { display: grid; grid-template-columns: repeat(5, 24px); justify-content: space-between; row-gap: 9px; padding: 0 2px 10px; }
.tcsw button { width: 24px; height: 24px; border-radius: 50%; background: var(--c); cursor: pointer; transition: transform .1s; }
.tcsw button:hover { transform: scale(1.12); }
.tcsw button.on { box-shadow: 0 0 0 2px var(--panel), 0 0 0 4px var(--c); }
.tcpop .acts { border-top: 1px solid var(--line); margin: 0 -4px; padding-top: 6px; }
.tcpop .acts .it { padding: 5px 8px; }
.sw { display: inline-flex; gap: 2px; flex: none; }
.sw i { width: 10px; height: 10px; border-radius: 50%; border: 1px solid var(--line2); display: inline-block; }

.it { display: flex; align-items: center; gap: 7px; width: 100%; padding: 3px 7px; border-radius: 6px; font-size: 12.5px; color: var(--fg2); text-align: left; white-space: nowrap; min-width: 0; }
.it:hover { background: var(--sunk); color: var(--fg); }
.it.on { background: var(--accent-soft); color: var(--fg); }
.it.zero { opacity: .45; }
.it.nottag .lbl { text-decoration: line-through; color: var(--fg3); }
.tpill { display: inline-flex; align-items: center; gap: 6px; height: 22px; padding: 0 6px 0 8px; border-radius: 999px; background: var(--accent-soft); border: 1px solid color-mix(in srgb, var(--accent) 35%, transparent); font-size: 12px; color: var(--fg); white-space: nowrap; max-width: 320px; }
.tpill .tn { overflow: hidden; text-overflow: ellipsis; }
.tpill .up { color: var(--fg3); }
.tpill .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--c, var(--fg3)); flex: none; }
.tpill button { display: inline-flex; color: var(--fg3); } .tpill button:hover { color: var(--fg); }
.tpill svg.i { width: 12px; height: 12px; }
.tpill.not { background: var(--panel); border-color: var(--line); color: var(--fg2); }
.tpill.not .nw { color: var(--fg3); font-style: italic; }
.tpill.not .dot { background: none; border: 1.5px solid var(--c, var(--fg3)); width: 5px; height: 5px; }
.tjoin { font-size: 11.5px; color: var(--fg2); padding: 1px 6px; border-radius: 5px; border: 1px dashed var(--line); }
.tjoin:hover { border-style: solid; color: var(--fg); background: var(--panel); }
.tgrp { display: inline-flex; align-items: center; gap: 4px; padding: 2px; border-radius: 999px; border: 1px solid color-mix(in srgb, var(--accent) 50%, transparent); background: color-mix(in srgb, var(--accent) 8%, transparent); max-width: 100%; flex-wrap: wrap; }
.tgrp .tjoin { border: 0; padding: 1px 3px; color: var(--fg3); }
.tand { font-size: 11.5px; color: var(--fg3); padding: 1px 3px; }
.tgrp .tjoin:hover { color: var(--fg); background: var(--panel); }
.tpill[data-g], .tgrp .tpill { cursor: grab; }
.tpill.dragging { opacity: .35; }
.tpill.lift { position: fixed; z-index: 99; pointer-events: none; transform: rotate(-2deg); box-shadow: 0 8px 22px rgba(0, 0, 0, .35); margin: 0; }
.tgrp.drop, .tpill.drop { border-color: var(--accent); box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent); }
.tgrp.drop { background: color-mix(in srgb, var(--accent) 16%, transparent); }
.dropbar { position: fixed; z-index: 98; width: 2px; height: 22px; border-radius: 2px; background: var(--accent); pointer-events: none; }
.droptip { position: fixed; z-index: 99; padding: 4px 8px; border-radius: 6px; font-size: 11.5px; background: var(--fg); color: var(--bg); white-space: nowrap; pointer-events: none; }
.it .lbl { overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.it .n { margin-left: auto; font-size: 11px; color: var(--fg3); font-variant-numeric: tabular-nums; padding-left: 8px; }
.it .sub { color: var(--fg3); }
.it .cnt { margin-left: auto; display: inline-flex; align-items: center; gap: 6px; padding-left: 6px; }
.it .cnt .n { margin-left: 0; padding-left: 0; }
.it .off { display: inline-flex; align-items: center; gap: 1px; font-size: 11px; color: var(--susp-fg); font-variant-numeric: tabular-nums; }
.it .off svg.i { width: 11px; height: 11px; color: var(--susp-icon, var(--susp-fg)); }
.it { position: relative; }
.it .pinmark { display: inline-flex; color: var(--accent); }
.it .pinmark svg.i { width: 11px; height: 11px; }
/* hover actions float over the row's right edge, so showing them never moves or re-wraps the name */
.it .hov { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); display: none; align-items: center; gap: 1px;
  padding-left: 14px; background: linear-gradient(to right, transparent, var(--sunk) 12px); }
.it.on .hov { background: linear-gradient(to right, transparent, var(--accent-soft) 12px); }
.it:hover .hov { display: flex; }
.it .hov span { display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 5px; color: var(--fg3); }
.it .hov span:hover { color: var(--fg); background: rgba(127, 127, 127, .18); }
.it .hov .pin.on { color: var(--accent); }
.it .hov .tadd[data-tadd]:hover { color: var(--accent); }
.it .hov svg.i { width: 13px; height: 13px; }
.dot { width: 8px; height: 8px; border-radius: 50%; flex: none; display: inline-block; }
.dot.sm { width: 6px; height: 6px; }

.pathbar { display: flex; align-items: center; gap: 8px; padding: 4px 12px; border-bottom: 1px solid var(--line); background: var(--sunk); min-height: 30px; flex-wrap: nowrap; }
.pathbar > * { flex: none; }
.crumbs { display: flex; align-items: center; gap: 2px; font-size: 12.5px; flex-wrap: wrap; min-width: 0; }
.pathbar > .crumbs { max-width: 45%; }
.pathbar > .crumbs button { white-space: nowrap; }
/* the filters: one row; names shorten to fit (fitBar), then it scrolls sideways */
.fwrap { flex: 0 100 auto; min-width: 0; display: flex; align-items: center; gap: 8px; overflow-x: auto; overflow-y: hidden; scrollbar-width: none; padding: 4px 2px; margin: -4px 0; }
.fwrap::-webkit-scrollbar { display: none; }
.fwrap:empty { display: none; }
.fwrap > *, .fwrap .tgrp > * { flex: none; }
.fwrap .tgrp { flex-wrap: nowrap; max-width: none; }
.pathbar.noup .tpill .up { display: none; }
.fwrap.fr { -webkit-mask-image: linear-gradient(90deg, #000 calc(100% - 32px), transparent); mask-image: linear-gradient(90deg, #000 calc(100% - 32px), transparent); }
.fwrap.fl { -webkit-mask-image: linear-gradient(90deg, transparent, #000 32px); mask-image: linear-gradient(90deg, transparent, #000 32px); }
.fwrap.fl.fr { -webkit-mask-image: linear-gradient(90deg, transparent, #000 32px, #000 calc(100% - 32px), transparent); mask-image: linear-gradient(90deg, transparent, #000 32px, #000 calc(100% - 32px), transparent); }
.crumbs button { padding: 2px 5px; border-radius: 5px; color: var(--fg2); }
.crumbs button:hover { background: var(--panel); color: var(--fg); }
.crumbs button:last-of-type { color: var(--fg); font-weight: 500; }
.crumbs svg.i { width: 13px; height: 13px; color: var(--fg3); }
.chip { display: inline-flex; align-items: center; gap: 5px; height: 22px; padding: 0 8px; border-radius: 999px; background: var(--panel); border: 1px solid var(--line); font-size: 12px; color: var(--fg2); white-space: nowrap; }
.chip button { display: inline-flex; color: var(--fg3); }
.chip button:hover { color: var(--fg); }
.chip svg.i { width: 12px; height: 12px; }
.pathbar .note { margin-left: auto; font-size: 11.5px; color: var(--fg3); }
.busy .pathbar .note::after { content: " · loading"; }

.body { flex: 1; min-height: 0; display: grid; grid-template-columns: var(--railw, 248px) minmax(0, 1fr) var(--pvw, 360px); position: relative; }
.gut { position: absolute; top: 0; bottom: 0; width: 7px; z-index: 20; cursor: col-resize; }
.gut::after { content: ''; position: absolute; top: 0; bottom: 0; left: 3px; width: 1px; background: transparent; transition: background .12s; }
.gut:hover::after, .gut.on::after { background: var(--accent); width: 2px; left: 2.5px; }
.app.resizing, .app.resizing * { cursor: col-resize !important; user-select: none !important; }
.rail { overflow: auto; border-right: 1px solid var(--line); padding: 6px 6px 14px; background: var(--panel); }
.hd { display: flex; align-items: center; justify-content: space-between; font-size: 10.5px; color: var(--fg3); padding: 9px 7px 3px; letter-spacing: .03em; text-transform: uppercase; }
.hd:first-child { padding-top: 2px; }
.hd label { display: flex; align-items: center; gap: 5px; text-transform: none; letter-spacing: 0; font-size: 11.5px; cursor: pointer; }
.hd input { accent-color: var(--accent); margin: 0; }
.seg { display: flex; gap: 2px; padding: 2px; background: var(--sunk); border: 1px solid var(--line); border-radius: 8px; margin: 2px 0 8px; }
.seg button { flex: 1; font-size: 11.5px; padding: 2px 0; border-radius: 6px; color: var(--fg2); }
.seg button.on { background: var(--panel); color: var(--fg); box-shadow: 0 1px 2px rgba(0,0,0,.08); font-weight: 500; }
.tfind { display: flex; align-items: center; gap: 6px; height: 26px; padding: 0 8px; border: 1px solid var(--line); border-radius: 7px; margin-bottom: 6px; color: var(--fg3); }
.tfind:focus-within { border-color: color-mix(in srgb, var(--fg) 32%, var(--panel)); }
.tfind input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; font-size: 12.5px; color: var(--fg); }
.tfcol { display: inline-grid; place-items: center; width: 20px; height: 20px; margin-right: -4px; border-radius: 5px; color: var(--fg3); flex: none; }
.tfcol:hover { background: var(--sunk); color: var(--fg); }
.tfcol[hidden] { display: none; }
.tree .it { gap: 6px; }
.tw { display: inline-flex; width: 16px; justify-content: center; color: var(--fg3); flex: none; }
.tw svg.i { width: 13px; height: 13px; }
.kids { margin-left: 10px; border-left: 1px solid var(--line2); padding-left: 2px; }
.tree .it .lbl { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.25; overflow-wrap: anywhere; }
.fhead { display: flex; align-items: center; flex-wrap: wrap; gap: 1px; padding: 2px 4px 6px; font-size: 11.5px; color: var(--fg3); }
.fhead button { padding: 1px 4px; border-radius: 5px; color: var(--fg2); }
.fhead button:hover { background: var(--sunk); color: var(--fg); }
.fhead button:last-of-type { color: var(--fg); font-weight: 500; }
.fhead svg.i { width: 11px; height: 11px; }
.hint { font-size: 11.5px; color: var(--fg3); padding: 4px 8px; white-space: normal; }

.listpane { display: flex; flex-direction: column; min-height: 0; min-width: 0; }
.listhead { display: flex; align-items: center; gap: 6px; padding: 4px 12px; border-bottom: 1px solid var(--line); min-height: 36px; flex-wrap: wrap; }
.listhead .ttl { font-weight: 500; }
.listhead .sp { flex: 1; }
.listhead.bulk { background: var(--accent-soft); }
.listhead .seg { margin: 0; }
.listhead .seg button { padding: 2px 9px; flex: none; }
.listhead .seg .c { color: var(--fg3); font-variant-numeric: tabular-nums; margin-left: 4px; }
.listhead .seg [data-status="susp"] .c, .listhead .seg [data-status="susp"].on { color: var(--susp-fg); }
.list { flex: 1; overflow: auto; }
.row { display: grid; grid-template-columns: minmax(0, 1fr) auto 24px; gap: 10px; align-items: center; padding: 3px 12px; min-height: 31px; border-bottom: 1px solid var(--line); cursor: pointer; user-select: none; }
.list { overflow-anchor: none; }      /* drawNear keeps the place itself */
.blk { display: flow-root; contain: layout style; }
.row:hover { background: var(--sunk); }
.row.sel { background: var(--accent-soft); }
.list.multi .row.cur:not(.susp) { background: color-mix(in srgb, var(--accent-soft), var(--fg) 7%); }
.row.susp { background: var(--susp-bg); }
.row.susp:hover { background: var(--susp-hover); }
.row.susp.sel { background: var(--susp-sel); }
.row.mk1 { box-shadow: inset 3px 0 0 var(--mk1); }
.row.mk2 { box-shadow: inset 3px 0 0 var(--mk2); }
/* suspended: a yellow bar on the left (beside the tag marker when there is one) */
.row.susp { box-shadow: inset 3px 0 0 var(--susp-line); }
.row.susp.mk1 { box-shadow: inset 3px 0 0 var(--mk1), inset 6px 0 0 var(--susp-line); }
.row.susp.mk2 { box-shadow: inset 3px 0 0 var(--mk2), inset 6px 0 0 var(--susp-line); }
.row .q { display: flex; align-items: center; gap: 7px; min-width: 0; }
.row .q .tx { flex: 1 1 auto; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: clip;
  -webkit-mask-image: linear-gradient(to right, #000 calc(100% - 40px), transparent); mask-image: linear-gradient(to right, #000 calc(100% - 40px), transparent); }
.row .czr { display: inline-block; vertical-align: bottom; max-width: 45%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  color: var(--fg); font-weight: 500; font-size: .95em; line-height: 1.35; padding: 0 6px; margin: 0 1px; border-radius: 6px;
  background: color-mix(in srgb, var(--czc) 16%, var(--panel)); border: 1px solid color-mix(in srgb, var(--czc) 48%, transparent); }
.row .meta { display: flex; align-items: center; gap: 6px; margin-top: 1px; font-size: 11.5px; color: var(--fg3); min-width: 0; flex-wrap: wrap; }
.row .rt { display: flex; align-items: center; justify-content: flex-end; gap: 6px; font-size: 11.5px; color: var(--fg3); font-variant-numeric: tabular-nums; white-space: nowrap; }
.row .rt .due { min-width: 64px; text-align: right; }
.row .rt .due { color: var(--fg2); }
.row .rt .due.over { color: var(--bad); }
.row .rt .due.today { color: var(--warn); }
.row .flag { color: var(--bad); display: inline-flex; }
.row .flag svg.i { width: 13px; height: 13px; }
.rs { width: 24px; height: 24px; border-radius: 6px; display: inline-flex; align-items: center; justify-content: center; color: var(--fg3); border: 1px solid transparent; }
.row:hover .rs, .row.cur .rs { color: var(--fg2); background: rgba(127, 127, 127, .12); }
.rs:hover { color: var(--fg) !important; background: rgba(127, 127, 127, .24) !important; }
.rs.on { color: var(--accent) !important; }
.lchip { display: inline-flex; align-items: center; height: 16px; padding: 0 6px; border-radius: 999px; border: 1px solid var(--bad); color: var(--bad); font-size: 10.5px; font-weight: 500; }
.pill.leech { border-color: var(--bad); color: var(--bad); }
.tagchip { display: inline-flex; align-items: center; gap: 5px; max-width: 260px; color: var(--fg2); font-size: 11.5px; }
.tagchip span:last-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.more { display: flex; justify-content: center; padding: 14px; }
/* columns: quiet card details on the right of each row, with a label row above */
.list.cols .row, .colhead { grid-template-columns: minmax(0, 1fr) var(--bandw, max-content) 24px; }
.mcs { display: flex; min-width: 0; overflow: hidden; font-size: 11.5px; color: var(--fg3); font-variant-numeric: tabular-nums; }
.mcs > span { flex: none; width: __COL__px; padding-left: 8px; text-align: right; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mcs > span.w { width: calc(124px * var(--colf, 1)); text-align: left; padding-left: 14px; }
.mcs > span.w2 { width: calc(170px * var(--colf, 1)); }
.mcs > span.dc { width: __DUE__px; }
.mcs .dv { color: var(--fg2); }
.mcs .dv.over { color: var(--bad); }
.mcs .dv.today { color: var(--warn); }
.mcs .tmore { color: var(--fg3); opacity: .75; }
.mcs > span { transform: translateX(calc(-1px * var(--colx, 0))); }
.app.colscr .list.cols .mcs, .app.colscr .colhead .mcs { -webkit-mask-image: linear-gradient(to right, transparent 0, #000 var(--colml, 0px), #000 calc(100% - var(--colmr, 0px)), transparent 100%); }
.mcs .dot { display: inline-block; width: 6px; height: 6px; border-radius: 3px; margin-right: 5px; vertical-align: 1px; }
.colhead { position: relative; display: grid; gap: 10px; align-items: center; padding: 0 12px; height: 24px; border-bottom: 1px solid var(--line); background: var(--panel); }
.colhead[hidden] { display: none; }
.colhead > span, .colhead .mcs > span { font-size: 10.5px; letter-spacing: .04em; text-transform: uppercase; color: var(--fg3); white-space: nowrap; }
.colhead .mcs > span { overflow: hidden; text-overflow: ellipsis; }
.colhead .due { text-align: right; }
.colhead [data-csort], .colhead [data-tmenu] { cursor: pointer; }
.colhead [data-csort]:hover, .colhead .mcs > span[data-csort]:hover, .colhead .mcs > span[data-tmenu]:hover { color: var(--fg2); }
/* more columns than fit: a quiet handle at the edge of the card column shows them all */
  border-radius: 9px; color: var(--fg3); font-size: 10.5px; font-variant-numeric: tabular-nums; }
/* the Tag column's menu: sort by it, or pick which tag it shows */
.tmpop { position: fixed; top: 0; left: 0; width: 300px; max-height: 440px; }
.tmpop .sep { height: 1px; background: var(--line); margin: 5px 4px; }
.tmpop .find { margin: 4px 0; }
.tmpop .src .rd { flex: none; width: 12px; height: 12px; border-radius: 50%; border: 1.5px solid var(--line2); }
.tmpop .src.on { background: none; color: var(--fg); }
.tmpop .src.on:hover { background: var(--sunk); }
.tmpop .src.on .rd { border: 4px solid var(--accent); }
.tmpop .res .pp { color: var(--fg3); overflow: hidden; text-overflow: ellipsis; flex: 0 1 auto; min-width: 0; }
.tmpop .res b { font-weight: 500; color: var(--fg); flex: none; max-width: 60%; overflow: hidden; text-overflow: ellipsis; }
.tmpop .res .n { margin-left: auto; padding-left: 10px; color: var(--fg3); font-size: 11px; font-variant-numeric: tabular-nums; flex: none; }
.tmpop .res.kb { background: var(--sunk); color: var(--fg); }
.colpop .it .from { margin-left: auto; padding: 0 4px; display: inline-flex; align-items: center; gap: 2px; font-size: 11.5px; color: var(--fg3); border-radius: 5px; max-width: 120px; overflow: hidden; text-overflow: ellipsis; }
.colpop .it .from:hover { color: var(--fg); background: var(--line); }
.colpop .it .from svg.i { width: 11px; height: 11px; flex: none; }
.colhead .on, .colhead .mcs > span.on { color: var(--fg); }
.colhead svg.i { width: 10px; height: 10px; vertical-align: -1px; margin-left: 2px; }
.colpop { min-width: 200px; }
.colpop .it .ck { flex: none; width: 15px; height: 15px; border-radius: 4px; border: 1.5px solid var(--line2, var(--line)); display: inline-flex; align-items: center; justify-content: center; color: #fff; }
.colpop .it .ck svg.i { width: 11px; height: 11px; stroke-width: 3; }
.colpop .it.on { background: none; }
.colpop .it.on:hover { background: var(--sunk); }
.colpop .it.on .ck { background: var(--accent); border-color: var(--accent); }
.err { margin: 10px 14px; padding: 8px 12px; border: 1px solid var(--bad); border-radius: 8px; color: var(--bad); font-size: 13px; }
.keys { display: flex; gap: 10px; flex-wrap: wrap; padding: 4px 12px; border-top: 1px solid var(--line); font-size: 11px; color: var(--fg3); }
.keys span { display: inline-flex; align-items: center; gap: 5px; }
.empty { padding: 48px 20px; text-align: center; color: var(--fg2); display: grid; gap: 10px; justify-items: center; }

.preview { overflow: auto; border-left: 1px solid var(--line); background: var(--sunk); padding: 10px 12px; display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.pv-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pv-head .deck { font-size: 12.5px; color: var(--fg2); }
.pv-head .grow { flex: 1; }
.pv-head .ibs { display: inline-flex; gap: 2px; }
.pv-head .ib { display: inline-flex; width: 28px; height: 28px; align-items: center; justify-content: center; border-radius: 7px; color: var(--fg2); flex: none; }
.pv-head .ib:hover { background: color-mix(in srgb, var(--fg) 8%, transparent); color: var(--fg); }
.pv-head .ib svg.i { width: 15px; height: 15px; }
.pv-head .ib.on { color: var(--bad); }
/* the top row stays one row: when narrow, "was …" goes, then Suspend keeps only its icon, then the
   Flagged pill goes (the flag icon shows it) and the gaps tighten */
.pv-head.top { flex-wrap: nowrap; }
.pv-head.top > * { flex: none; }
.pv-head.top .grow { flex: 1; min-width: 0; }
.pv-head.top.t1 .pill .sub { display: none; }
.pv-head.top.t2 #pvSusp { width: 28px; padding: 0; justify-content: center; }
.pv-head.top.t2 #pvSusp .lbl, .pv-head.top.t3 .pill.fl { display: none; }
.pv-head.top.t3 { gap: 4px; }
.pv-head.top.t3 > .pill:first-child { display: block; line-height: 18px; flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.pv-head.top.t3 .ibs { gap: 0; }
.pill { display: inline-flex; align-items: center; gap: 5px; height: 20px; padding: 0 8px; border-radius: 999px; font-size: 11.5px; font-weight: 500; background: var(--panel); border: 1px solid var(--line); }
.pill .sub { color: var(--fg3); font-weight: 400; }
.pill.susp { background: var(--susp-chip); border-color: var(--susp-line); color: var(--susp-fg); }
.face { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; display: grid; gap: 9px; overflow-wrap: anywhere; }
.face.susp { border-color: var(--susp-line); }
.face img { max-width: 100%; height: auto; border-radius: 6px; }
.face { position: relative; }
.pvpart { display: contents; }
.face .edgo { position: absolute; top: 7px; right: 8px; }
.mini { display: inline-flex; align-items: center; gap: 4px; height: 22px; padding: 0 7px; border-radius: 6px; font-size: 11.5px; color: var(--fg3); border: 1px solid transparent; }
.mini:hover { background: var(--sunk); color: var(--fg); border-color: var(--line); }
.mini svg.i { width: 13px; height: 13px; }
.edbar { display: flex; align-items: center; gap: 8px; }
.edbar .t { font-size: 12.5px; font-weight: 600; }
.edst { font-size: 11.5px; color: var(--fg3); }
.ed { font-size: 13.5px; line-height: 1.45; padding: 5px 8px; border: 1px solid var(--line2); border-radius: 7px; background: var(--panel); min-height: 30px; outline: none; overflow-wrap: anywhere; cursor: text; }
.ed:focus { border-color: var(--accent); }
.ed img { max-width: 100%; height: auto; }
.edhint { font-size: 11px; color: var(--fg3); }
.fld.hide { display: none; }
.addrow { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }
.addrow .k { font-size: 11px; color: var(--fg3); text-transform: uppercase; letter-spacing: .03em; margin-right: 2px; }
.addf { height: 22px; padding: 0 8px; border-radius: 999px; border: 1px dashed var(--line2); color: var(--fg2); font-size: 11.5px; }
.addf::before { content: '+ '; color: var(--fg3); }
.addf:hover { border-style: solid; color: var(--fg); background: var(--sunk); }
.face table { max-width: 100%; }
.fld { display: grid; gap: 4px; min-width: 0; }
.fld .k { font-size: 11px; color: var(--fg3); text-transform: uppercase; letter-spacing: .03em; }
.face .front { font-size: 14px; line-height: 1.45; }
.face .ans { font-size: 14px; font-weight: 600; color: var(--ok); }
.face .extra { font-size: 14px; line-height: 1.45; }
.face b, .face strong { font-weight: 600; }
.face u { text-decoration-thickness: 1px; text-underline-offset: 2px; }
.face .rule { height: 1px; background: var(--line); }
.k1 { --czc: var(--accent); } .k2 { --czc: #14b8a6; } .k3 { --czc: #a855f7; } .k4 { --czc: #f59e0b; } .k5 { --czc: #ec4899; }
.cz.on { color: var(--fg); font-weight: 500; border-radius: 4px; padding: 0 4px;
  background: color-mix(in srgb, var(--czc) 26%, transparent); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--czc) 45%, transparent); -webkit-box-decoration-break: clone; box-decoration-break: clone; }
.cz.hh { position: relative; cursor: help; }
.cz.hh::after { content: ''; display: inline-block; width: 5px; height: 5px; margin-left: 3px; border-radius: 50%; background: var(--czc); vertical-align: .55em; }
.cz.hh:hover::before { content: attr(data-hint); position: absolute; left: 0; bottom: calc(100% + 4px); z-index: 4; white-space: nowrap; max-width: 280px; overflow: hidden; text-overflow: ellipsis;
  padding: 2px 8px; border-radius: 6px; background: var(--fg); color: var(--panel); font-size: 12px; font-weight: 500; line-height: 1.5; pointer-events: none; }
details.others { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 8px 12px; }
details.others summary { cursor: pointer; font-size: 12.5px; color: var(--fg2); }
details.others .fld { margin-top: 10px; font-size: 13px; overflow-wrap: anywhere; }
details.others img { max-width: 100%; height: auto; }
.stats { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.stat { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 5px 9px; min-width: 0; }
.stat .k { font-size: 11px; color: var(--fg3); }
.stat .v { font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sect { display: grid; gap: 6px; }
.sect > .k { font-size: 11px; color: var(--fg3); text-transform: uppercase; letter-spacing: .03em; }
.hist { display: flex; gap: 3px; align-items: flex-end; height: 18px; }
.hist i { width: 12px; border-radius: 3px; display: block; }
.sgpath { font-size: 12.5px; line-height: 1.4; color: var(--fg); overflow-wrap: anywhere; }
.sgpath .sub { color: var(--fg3); }
.sgbtns { display: flex; gap: 6px; flex-wrap: wrap; }
.sect .sgh { padding: 0; }
.sgpick .tfind { margin: 0 0 4px; }
.sghead { display: flex; align-items: center; justify-content: space-between; gap: 6px; min-height: 22px; }
.sghead .k { font-size: 11px; color: var(--fg3); text-transform: uppercase; letter-spacing: .03em; }
.sgcrumb { display: flex; flex-wrap: wrap; align-items: center; gap: 2px; min-width: 0; font-size: 11.5px; margin: -2px 0 -3px -4px; }
.sgcrumb .sep { color: var(--fg3); }
.sgc { max-width: 100%; padding: 1px 4px; border-radius: 5px; color: var(--fg2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sgc:hover, .sgc.open { background: var(--sunk); color: var(--fg); }
.sgc.empty { color: var(--fg3); }
.sgc.free { color: var(--fg3); }
.sglec { display: flex; align-items: flex-start; gap: 6px; width: 100%; text-align: left; padding: 5px 8px; border: 1px solid var(--line2); border-radius: 7px; font-size: 13px; line-height: 1.35; color: var(--fg); background: var(--panel); }
.sglec .t { flex: 1; min-width: 0; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow-wrap: anywhere; }
.sglec svg.i { width: 12px; height: 12px; color: var(--fg3); margin-top: 3px; flex: none; }
.sglec:hover, .sglec.open { border-color: color-mix(in srgb, var(--fg) 32%, var(--panel)); }
.sglec.empty { border-style: dashed; color: var(--fg3); }
.sglec.free { border-style: dashed; }
/* the Stanford tag dock: pinned at the top of the card panel while the card scrolls under it */
.sgdock { position: sticky; top: -10px; z-index: 5; margin: -10px -12px -4px; padding: 8px 12px 6px; background: var(--sunk); }
.sgcard { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 5px 8px; padding: 5px 6px 5px 10px; border-radius: 10px; border: 1px solid var(--line); background: var(--panel); }
.sgcard.sug { background: color-mix(in srgb, var(--accent) 7%, var(--panel)); border-color: color-mix(in srgb, var(--accent) 26%, var(--panel)); }
.sgcard.lock { background: color-mix(in srgb, var(--warn) 7%, var(--panel)); border-color: color-mix(in srgb, var(--warn) 30%, var(--panel)); }
.sgl { flex: 4 1 190px; min-width: 0; display: flex; align-items: center; gap: 6px; height: 24px; }
.sgic { flex: none; display: inline-flex; color: var(--fg3); }
.sgic svg.i { width: 13px; height: 13px; }
.sgcard.sug .sgic { color: var(--accent); }
.sgname { flex: 0 1 auto; min-width: 0; padding: 0; font-size: 13px; font-weight: 600; color: var(--fg); text-align: left; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; border-radius: 4px; }
.sgname:hover { text-decoration: underline; text-decoration-color: var(--line2); text-underline-offset: 3px; }
.sgp { flex: 0 1000 auto; min-width: 0; font-size: 11.5px; color: var(--fg3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sgnone { font-size: 12.5px; color: var(--fg3); overflow-wrap: break-word; }
.sgl.pk { gap: 2px; flex-basis: 260px; }
.sgl.pk .sep { color: var(--fg3); font-size: 11.5px; }
.sgl.pk .sgc { flex: 0 1 auto; font-size: 12px; padding: 2px 5px; }
.sgl.pk .sglec { flex: 1 1 60px; width: auto; min-width: 60px; align-items: center; padding: 2px 7px; font-size: 12.5px; margin-left: 2px; }
.sgl.pk .sglec .t { -webkit-line-clamp: 1; }
.sgl.pk .sglec svg.i { margin-top: 0; }
.sgb { flex: 1 0 auto; max-width: 100%; display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.sgb .btn.ghost { background: transparent; }
.sgb .btn.ghost:hover { background: color-mix(in srgb, var(--fg) 7%, transparent); }
.sgon { display: inline-flex; align-items: center; gap: 3px; height: 24px; }
.sgon svg.i { width: 12px; height: 12px; }
.sgico { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 6px; color: var(--fg3); }
.sgico:hover { color: var(--fg); background: color-mix(in srgb, var(--fg) 7%, transparent); }
.sgico svg.i { width: 13px; height: 13px; }
.sgb .btn { height: 24px; padding: 0 8px; }
.sgb .btn.sgsub { border: 1px dashed var(--line2); }
.sgcard .sgdeep { flex-basis: 100%; margin: 0 0 -1px -4px; }      /* a deep tag's levels above the one being picked */
.sgb .btn svg.i { width: 12px; height: 12px; }
.sgsp { flex: 1; }
.sgl .sglock { height: 24px; margin-left: auto; }
.sgb .sglock { height: 24px; }
/* the lecture on its own line(s), Class › Exam under it, so neither gets cut short */
.sgl.st { height: auto; align-items: flex-start; }
/* the icon in its own column, so the buttons line up with the lecture text when they wrap under it */
.sgcard.hasic { flex-wrap: nowrap; align-items: flex-start; }
.sgcard.hasic > .sgic { margin-top: 3px; }
.sgmain { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 5px 8px; }
.sgmain .sgl.st { flex-basis: 300px; }       /* the buttons sit beside the text only when it still has room */
.sgtx { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 1px; }
.sgtx .sgname { max-width: 100%; white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; line-height: 1.3; overflow-wrap: anywhere; }
.sgtx .sgp { max-width: 100%; line-height: 1.35; white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.sgtx .sgnone { line-height: 24px; margin-top: -3px; }
.sgl.pk .sglock { margin-left: 4px; }
.sgon.open { color: var(--fg); background: var(--sunk); }
.sgmsg { flex-basis: 100%; font-size: 11.5px; color: var(--fg3); padding: 0 0 1px; }
.sgcard .sgpick, .sgcard .sgpop { position: absolute; z-index: 20; top: calc(100% + 4px); background: var(--panel); border: 1px solid var(--line2); border-radius: 9px; padding: 6px; box-shadow: var(--shadow); }
.sgcard .sgpick { left: 0; right: 0; }
.sgcard .sgpop { right: 0; width: min(340px, 100%); }
.sgpop .cap { font-size: 11px; color: var(--fg3); padding: 2px 4px 4px; }
.sghead .k { flex: 1; min-width: 0; }
.sgkey kbd { font-size: 10px; padding: 1px 4px; }
.sglock { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 22px; border: 1px solid transparent; border-radius: 6px; color: var(--fg3); }
.sglock:hover { color: var(--fg); background: var(--sunk); border-color: var(--line); }
.sglock.on { color: color-mix(in srgb, var(--warn) 80%, var(--fg)); }
.sglock.on:hover { background: color-mix(in srgb, var(--warn) 12%, var(--panel)); border-color: color-mix(in srgb, var(--warn) 30%, var(--panel)); }
.sgopt.cur { color: var(--fg); background: var(--sunk); }
.sgopt.clr { color: var(--fg3); }
.row .lkhit { color: var(--warn); display: inline-flex; }
.row .lkhit svg.i { width: 13px; height: 13px; stroke-width: 2.2; }
.sgres { display: grid; gap: 1px; max-height: 232px; overflow: auto; }
.sgopt { text-align: left; padding: 4px 6px; border-radius: 6px; font-size: 12.5px; line-height: 1.35; color: var(--fg); overflow-wrap: anywhere; }
.sgopt:hover, .sgopt.first { background: var(--sunk); }
.sgopt .sub { color: var(--fg3); }
.ptags { display: grid; gap: 2px; }
.ptagbox > summary { display: flex; align-items: center; gap: 6px; cursor: pointer; list-style: none; user-select: none; }
.ptagbox > summary::-webkit-details-marker { display: none; }
.ptagbox > summary .k { font-size: 11px; color: var(--fg3); text-transform: uppercase; letter-spacing: .03em; }
.ptagbox > summary .n { font-size: 11px; color: var(--fg3); font-variant-numeric: tabular-nums; }
.ptagbox > summary svg.i { width: 12px; height: 12px; color: var(--fg3); transition: transform .12s; }
.ptagbox[open] > summary svg.i { transform: rotate(90deg); }
.ptagbox > summary:hover .k, .ptagbox > summary:hover svg.i { color: var(--fg2); }
.ptagbox .ptags { margin-top: 6px; }
.ptags .it { white-space: normal; align-items: flex-start; font-size: 12px; padding-top: 2px; padding-bottom: 2px; }
.ptags .it .dot { margin-top: 5px; }
.ptags .uw { font-family: var(--mono); font-size: 12px; }
.ptags.tgs { gap: 4px; }
.ptg summary { display: flex; align-items: center; gap: 6px; padding: 3px 4px; border-radius: 6px; cursor: pointer; list-style: none; user-select: none; font-size: 12px; color: var(--fg2); }
.ptg summary::-webkit-details-marker { display: none; }
.ptg summary:hover { background: var(--sunk); color: var(--fg); }
.ptg summary svg.i { width: 11px; height: 11px; color: var(--fg3); transition: transform .12s; }
.ptg[open] > summary svg.i { transform: rotate(90deg); }
.ptg summary .n { margin-left: auto; font-size: 11px; color: var(--fg3); font-variant-numeric: tabular-nums; }
.ptg .ptags { margin: 2px 0 4px 10px; }
.smrow { position: relative; display: flex; align-items: center; min-width: 0; }
.smrow .it { white-space: nowrap; align-items: center; }
.smrow .it .dot { margin-top: 0; }
.smrow .lbl { overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.icchip { flex: none; margin-left: auto; display: inline-flex; align-items: center; height: 16px; padding: 0 6px; border-radius: 999px; border: 1px solid var(--line); color: var(--fg2); font-size: 10.5px; }
.smrow .icchip { margin-left: auto; }
.smrow .lbl { margin-right: 6px; }
.smact { position: absolute; right: 2px; top: 50%; transform: translateY(-50%); display: none; align-items: center; gap: 2px; padding-left: 10px; background: linear-gradient(to right, transparent, var(--sunk) 10px); border-radius: 0 6px 6px 0; }
.smrow:hover .smact { display: inline-flex; }
.smrow:hover .icchip { visibility: hidden; }
.smb { height: 20px; padding: 0 6px; border-radius: 5px; font-size: 11px; color: var(--fg2); display: inline-flex; align-items: center; }
.smb:hover { background: var(--panel); color: var(--fg); }
.smb.x { width: 20px; padding: 0; justify-content: center; color: var(--fg3); }
.smb.x:hover { color: var(--bad); }
.smb.x svg.i { width: 12px; height: 12px; }
.sgon { flex: none; font-size: 11px; color: var(--fg3); padding: 1px 6px; border-radius: 5px; font-variant-numeric: tabular-nums; }
.sgon:hover { color: var(--fg); background: var(--sunk); }
.actions { display: flex; gap: 6px; flex-wrap: wrap; }
.confirm { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; display: grid; gap: 8px; font-size: 13px; }

.toast { position: absolute; left: 50%; bottom: 16px; transform: translateX(-50%); z-index: 60; display: flex; align-items: center; gap: 12px; background: var(--fg); color: var(--panel); padding: 8px 8px 8px 14px; border-radius: 10px; box-shadow: var(--shadow); font-size: 13px; white-space: nowrap; }
.toast button { color: var(--panel); font-weight: 600; padding: 4px 8px; border-radius: 6px; }
.toast #toastAct { display: inline-flex; align-items: center; gap: 6px; }
.toast #toastAct svg.i { width: 13px; height: 13px; }
/* right-click a card: the menu, its Flag and AnkiHub submenus, and the deck and tag pickers */
.ctxpop { position: fixed; top: 0; left: 0; z-index: 72; width: 236px; min-width: 0; max-height: none; overflow: visible; padding: 5px; }
.ctxpop.pick { width: 360px; padding: 6px; }
.ctxpop .it { padding: 5px 8px; }
.ctxpop .it svg.i { color: var(--fg3); }
.ctxpop .it .k { margin-left: auto; padding-left: 12px; font-size: 11px; color: var(--fg3); display: inline-flex; }
.ctxpop .it .k svg.i { width: 12px; height: 12px; }
.ctxpop .it.on, .ctxpop .it.hi { background: var(--sunk); color: var(--fg); }
.ctxpop .hr { height: 1px; background: var(--line); margin: 4px 6px; }
.ctxpop .cap { padding: 4px 8px 4px; }
.ctxpop .fdot { width: 10px; height: 10px; border-radius: 50%; flex: none; margin: 0 2px; }
.ctxpop .cxlist { max-height: 320px; overflow: auto; }
.ctxpop .cxlist .it { align-items: flex-start; white-space: normal; }
.ctxpop .cxlist .it .lbl { overflow: visible; overflow-wrap: anywhere; line-height: 1.35; }
.ctxpop .cxlist .it > svg.i, .ctxpop .cxlist .it .n, .ctxpop .cxlist .it .rm, .ctxpop .cxlist .it .ck { margin-top: 1px; }
.ctxpop .cxlist .it .ck { margin-left: auto; color: var(--accent); display: inline-flex; }
.ctxpop .cxlist .it .n { margin-left: auto; flex: none; white-space: nowrap; }
.ctxpop .cxlist .it .rm { display: inline-flex; margin-left: 8px; color: var(--fg3); opacity: 0; }
.ctxpop .cxlist .it:hover .rm, .ctxpop .cxlist .it.hi .rm { opacity: 1; color: var(--fg); }
.ctxpop .cxlist .it .lbl b { font-weight: 600; color: var(--fg); }
.ctxpop .find:focus-within { border-color: var(--accent); }
.tcpop .tcren { width: 100%; height: 30px; border: 1px solid var(--accent); border-radius: 7px; padding: 0 8px; background: none; color: var(--fg); font-size: 13px; outline: 0; box-sizing: border-box; }
.tcpop .tcnote { font-size: 11.5px; color: var(--fg3); padding: 6px 2px 8px; white-space: normal; }
.tcpop .tcbtns { display: flex; gap: 6px; justify-content: flex-end; padding-bottom: 4px; }
.tcpop .tcsep { height: 1px; background: var(--line); margin: 4px 2px; }
.tcpop .it .k { margin-left: auto; padding-left: 12px; font-size: 11px; color: var(--fg3); }
.toast button:hover { background: rgba(127,127,127,.25); }
.toast.busy { gap: 10px; padding-left: 13px; z-index: 59; }
.toast.busy svg.i { width: 14px; height: 14px; opacity: .8; flex: none; }
.toast.busy .m { opacity: .7; }
.busyon #toast { bottom: 62px; }
.scrim { display: none; }
.only-narrow { display: none; }
@media (min-width: 901px) {
  .app.rail-hide .body { grid-template-columns: minmax(0, 1fr) var(--pvw, 360px); }
  .app.rail-hide .rail, .app.rail-hide #gutL { display: none; }
}
@media (max-width: 1150px) { .body { grid-template-columns: var(--railw, 240px) minmax(0, 1fr) var(--pvw, 320px); } }
/* lecture slides: a strip of slides above the list; a slide's cards are highlighted, the rest fade */
.slk { display: inline-flex; align-items: center; gap: 8px; height: 22px; padding: 0 10px; border-radius: 999px; background: var(--panel); border: 1px solid var(--line); font-size: 11.5px; color: var(--fg3); }
.slk input { -webkit-appearance: none; appearance: none; width: 84px; height: 14px; margin: 0; background: transparent; cursor: pointer; }
.slk input::-webkit-slider-runnable-track { height: 3px; border-radius: 2px; background: linear-gradient(to right, var(--accent) var(--p, 50%), color-mix(in srgb, var(--fg) 14%, transparent) var(--p, 50%)); }
.slk input::-webkit-slider-thumb { -webkit-appearance: none; width: 11px; height: 11px; margin-top: -4px; border-radius: 50%; background: var(--panel); border: 1.5px solid var(--accent); box-shadow: 0 1px 2px rgba(0, 0, 0, .18); }
.slk input:focus { outline: none; }
.slk input:focus-visible::-webkit-slider-thumb { box-shadow: 0 0 0 3px var(--accent-soft); }
.slstrip { display: flex; gap: 10px; overflow-x: auto; padding: 9px 12px 8px; border-bottom: 1px solid var(--line); background: var(--sunk); scrollbar-width: none; flex: none; }
.slstrip::-webkit-scrollbar { display: none; }
.slall { flex: none; display: flex; flex-direction: column; justify-content: center; align-items: center; gap: 2px; width: 74px; height: 58px; border-radius: 6px; border: 1px solid var(--line); background: var(--panel); font-size: 12px; font-weight: 500; color: var(--fg); cursor: pointer; }
.slall span { font-size: 10.5px; color: var(--fg3); font-weight: 400; }
.slall.on { outline: 2px solid var(--accent); outline-offset: 1px; color: var(--accent); }
.slt { flex: none; width: 96px; cursor: pointer; background: none; border: 0; padding: 0; font: inherit; text-align: center; }
.slt img, .slt .tx { width: 96px; height: 58px; object-fit: cover; object-position: top; border-radius: 5px; border: 1px solid var(--line); background: #fff; display: block; }
.slt .tx { box-sizing: border-box; padding: 5px 6px; font-size: 9.5px; line-height: 1.3; color: #333; text-align: left; overflow: hidden; }
.slt .m { font-size: 10.5px; color: var(--fg3); margin-top: 3px; }
.slt:hover img, .slt:hover .tx { border-color: var(--fg3); }
.slt.cur img, .slt.cur .tx { outline: 2px solid color-mix(in srgb, var(--accent) 45%, transparent); outline-offset: 1px; }
.slt.on img, .slt.on .tx { outline: 2px solid var(--accent); outline-offset: 1px; }
.slt.on .m { color: var(--accent); font-weight: 600; }
.slt.none { opacity: .6; }
.slnone { font-size: 12px; color: var(--fg3); margin-right: 4px; }
.row.hl { background: color-mix(in srgb, var(--accent-soft) 70%, transparent); }   /* no side bar: that spot shows the tag marker */
.row.hl.cur, .row.hl.sel { background: var(--accent-soft); }
.list.dimo .row:not(.hl) { opacity: .42; }
.list.dimo .row:not(.hl):hover { opacity: .8; }
.lecbox { border: 1px solid var(--line); border-radius: 10px; background: var(--panel); padding: 8px; margin: 0 0 10px; }
.lecbox .k { display: flex; align-items: center; gap: 6px; font-size: 11px; letter-spacing: .04em; text-transform: uppercase; color: var(--fg3); margin: 0 2px 6px; }
.lecbox .k svg.i { width: 13px; height: 13px; }
.lecbox img { width: 100%; max-height: 62vh; object-fit: contain; object-position: top; border-radius: 5px; border: 1px solid var(--line); display: block; background: #fff; }
.lecpic { position: relative; }
.lechl { position: absolute; pointer-events: none; }
.lechl i { position: absolute; border-radius: 3px; background: rgba(255, 196, 0, .36); mix-blend-mode: multiply; animation: hlin .35s ease-out; }
@keyframes hlin { from { opacity: 0; } }
.lecbox .tt { font-size: 12.5px; color: var(--fg2); margin: 2px 2px 0; line-height: 1.45; }
#tagPop.gtag { width: 360px; max-height: none; overflow: visible; padding: 10px; }
#tagPop .gcap { font-size: 12px; color: var(--fg2); margin: 0 2px 7px; font-weight: 500; }
#tagPop .gcap.sub { font-size: 11px; color: var(--fg3); font-weight: 400; margin: 7px 2px 0; }
.slibtn { display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px; border-radius: 999px; color: var(--fg3); }
.slibtn:hover, .slibtn.on { background: var(--panel); color: var(--fg); box-shadow: inset 0 0 0 1px var(--line); }
.slibtn svg.i { width: 14px; height: 14px; }
.slinfo { width: 300px; pointer-events: none; }
.slinfo .tip { margin: 2px 0 0; color: var(--fg3); font-size: 11.5px; line-height: 1.4; }
.lecpop { width: 320px; max-height: none; padding: 12px 14px; font-size: 12.5px; }
.lecpop h4 { display: flex; align-items: center; gap: 6px; margin: 0 0 8px; font-size: 13px; font-weight: 600; color: var(--fg); }
.lecpop h4 svg.i { width: 15px; height: 15px; color: var(--accent); }
.lecpop .drop { border: 1.5px dashed var(--line); border-radius: 10px; padding: 16px 10px; text-align: center; color: var(--fg2); background: var(--sunk); margin-bottom: 10px; }
.lecpop .drop b { display: block; color: var(--fg); font-weight: 600; margin-bottom: 2px; }
.lecpop .drop .btn { margin-top: 9px; }
.lecpop .drop.busy { color: var(--fg); }
.lecpop .slerr { color: var(--bad); margin: -4px 0 10px; }
.lecpop .rk { font-size: 11px; letter-spacing: .04em; text-transform: uppercase; color: var(--fg3); margin: 2px 0 4px; }
.lecpop .rec { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 8px; width: 100%; padding: 6px 8px; border-radius: 7px; color: var(--fg); text-align: left; cursor: pointer; }
.lecpop .rec:hover { background: var(--sunk); }
.lecpop .rec .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lecpop .rec span { color: var(--fg3); font-size: 12px; }
.lecpop .rec .x { display: inline-flex; color: var(--fg3); visibility: hidden; }
.lecpop .rec:hover .x { visibility: visible; }
.lecpop .rec .x:hover { color: var(--fg); }
.lecpop .rec .x svg.i { width: 12px; height: 12px; }
.lecpop .meta { margin-top: 8px; font-size: 11.5px; color: var(--fg3); }
@media (max-width: 900px) {
  .body { grid-template-columns: minmax(0, 1fr) var(--pvw, 300px); }
  #gutL { display: none; }
  .rail { position: absolute; inset: 0 auto 0 0; width: 270px; z-index: 30; transform: translateX(-104%); transition: transform .2s ease; box-shadow: var(--shadow); }
  .app.rail-open .rail { transform: none; }
  .scrim { display: block; position: absolute; inset: 0; z-index: 25; background: rgba(10, 12, 18, .25); opacity: 0; visibility: hidden; transition: opacity .2s ease, visibility 0s .2s; }
  .app.rail-open .scrim { opacity: 1; visibility: visible; transition: opacity .2s ease; }
  .only-narrow { display: inline-flex; }
}
@media (prefers-reduced-motion: reduce) { .rail, .scrim { transition: none !important; } .lechl i { animation: none; } }
/* first-open AI search welcome card, and the tips after setup */
.tut-dim { position: fixed; inset: 0; z-index: 69; background: rgba(20, 26, 40, .34); opacity: 0; transition: opacity .25s ease; }
:root[data-theme="dark"] .tut-dim { background: rgba(0, 0, 0, .62); }
.tut-dim.on { opacity: 1; }
.tut-dim.clear { background: transparent !important; }
.tut-spot { position: fixed; z-index: 199; pointer-events: none; border-radius: 10px; box-shadow: 0 0 0 9999px rgba(20, 26, 40, .34), 0 0 0 2px var(--accent); transition: left .3s ease, top .3s ease, width .3s ease, height .3s ease; }
:root[data-theme="dark"] .tut-spot { box-shadow: 0 0 0 9999px rgba(0, 0, 0, .62), 0 0 0 2px var(--accent); }
.tut-card, .tut-tip { position: fixed; z-index: 201; background: var(--panel); border: 1px solid var(--line2); box-shadow: var(--shadow); color: var(--fg2); font-size: 12.5px; line-height: 1.45; }
.tut-card { left: 50%; top: 50%; transform: translate(-50%, -48%); width: 500px; max-width: calc(100vw - 32px); max-height: calc(100vh - 32px); overflow: auto; border-radius: 14px; padding: 20px 22px 16px; opacity: 0; transition: opacity .25s ease, transform .25s ease; }
.tut-card.on { opacity: 1; transform: translate(-50%, -50%); }
.tut-k { display: flex; align-items: center; gap: 6px; color: var(--accent); font-size: 12px; font-weight: 600; }
.tut-k svg { width: 14px; height: 14px; }
.tut-card h3 { margin: 6px 0 2px; font-size: 18px; color: var(--fg); font-weight: 650; letter-spacing: -.01em; }
.tut-card > p { margin: 0 0 14px; }
.tut-demo { background: var(--sunk); border: 1px solid var(--line); border-radius: 10px; overflow: hidden; margin-bottom: 14px; }
.tut-demo .tq { display: flex; align-items: center; gap: 8px; padding: 9px 11px; color: var(--fg); font-size: 13px; border-bottom: 1px solid var(--line); }
.tut-demo .tq svg { width: 14px; height: 14px; color: var(--fg3); flex: none; }
.tut-demo .tq .x { flex: 1; min-height: 19px; }
.tut-demo .tq .ai { display: inline-flex; align-items: center; gap: 4px; color: var(--accent); font-size: 11.5px; }
.tut-demo .tq .ai svg { color: var(--accent); width: 12px; height: 12px; }
.tut-demo .r { padding: 7px 11px; font-size: 12.5px; color: var(--fg); line-height: 1.5; opacity: 0; transform: translateY(3px); transition: opacity .3s ease, transform .3s ease; }
.tut-demo .r + .r { border-top: 1px solid var(--line); }
.tut-demo .r.on { opacity: 1; transform: none; }
.tut-demo .czr { display: inline-block; vertical-align: bottom; color: var(--fg); font-weight: 500; font-size: .95em; line-height: 1.35; padding: 0 6px; margin: 0 1px; border-radius: 6px;
  background: color-mix(in srgb, var(--czc) 16%, var(--panel)); border: 1px solid color-mix(in srgb, var(--czc) 48%, transparent); }
.tut-demo .note { padding: 6px 11px 8px; font-size: 11.5px; color: var(--fg3); opacity: 0; transition: opacity .3s ease; }
.tut-demo .note.on { opacity: 1; }
.tut-facts { display: grid; gap: 5px; margin: 0 0 16px; padding: 0; list-style: none; }
.tut-facts li { display: flex; align-items: center; gap: 8px; color: var(--fg2); }
.tut-facts li svg { width: 14px; height: 14px; color: var(--ok); flex: none; }
.tut-btns { display: flex; align-items: center; gap: 8px; }
.tut-btns .sp { flex: 1; color: var(--fg3); font-size: 11.5px; }
.tut-tip { width: 270px; max-width: calc(100vw - 24px); border-radius: 12px; padding: 12px 14px; opacity: 0; transition: opacity .2s ease, left .3s ease, top .3s ease; }
.tut-tip.on { opacity: 1; }
.tut-tip b.t { display: block; color: var(--fg); font-size: 13px; margin-bottom: 3px; }
.tut-tip .tut-btns { margin-top: 11px; }
.tut-tip.wide { width: 320px; }
.tut-tip svg.i { width: 12px; height: 12px; vertical-align: -1px; color: var(--accent); }
.tut-tip .tut-k { margin-bottom: 4px; }
.tut-fd { position: relative; display: flex; flex-wrap: nowrap; align-items: center; gap: 3px; white-space: nowrap; padding: 20px 10px 9px; margin-top: 9px; background: var(--sunk); border: 1px solid var(--line); border-radius: 10px; }
.tut-fd > *, .tut-fd .tgrp > * { flex: none; }
.tut-fd .tgrp { flex-wrap: nowrap; }
.tut-fd > .tjoin { padding: 1px 4px; }
.tut-fd .tjoin { pointer-events: none; }
.tut-fd .tpill { padding-right: 8px; transition: box-shadow .2s ease, border-color .2s ease; }
.tut-fd .tpill.slot { background: none; border: 1.5px dashed color-mix(in srgb, var(--fg3) 60%, transparent); }
.tut-fd .tpill.slot > * { visibility: hidden; }
.tut-fd .tpill.lift { position: absolute; z-index: 2; transition: left .6s ease, top .6s ease; }
.it.tutx { background: rgba(127, 127, 127, .12); }
.it.tutx .hov { display: flex; }
.it.tutx .tadd { color: var(--accent) !important; background: rgba(127, 127, 127, .18); }
@media (prefers-reduced-motion: reduce) { .tut-dim, .tut-spot, .tut-card, .tut-tip, .tut-demo .r, .tut-demo .note, .tut-fd .tpill { transition: none !important; } }

/* ---------- phones (600px or narrower, e.g. Anki on iOS through Kioku): one pane at a time ---------- */
.pvtop, .pvact, .row .tgl, #backBtn { display: none; }
:root { --et: env(safe-area-inset-top, 0px); --eb: env(safe-area-inset-bottom, 0px); }      /* or set by EB.edges */
.touch, .touch body { -webkit-tap-highlight-color: transparent; }
.touch .list { overflow-x: hidden; }
.touch .app { overflow: hidden; overflow: clip; }
@media (hover: none) {
  .row:not(.sel):not(.susp):hover { background: transparent; }
  .row.susp:not(.sel):hover { background: var(--susp-bg); }
  .rs:hover { background: none !important; color: var(--fg3) !important; }
  .rs.on:hover { color: var(--accent) !important; }
}
/* swiping a row: the action shows from the side it uncovers */
.row.swl, .row.swr { position: relative; z-index: 2; }
.row.swl::after, .row.swr::before { position: absolute; top: 0; bottom: 0; width: 100vw; display: flex; align-items: center; font-weight: 650; font-size: 14px; }
.row.swl::after { content: '⟦Suspend⟧'; left: 100%; padding-left: 22px; background: var(--susp-line); color: #1a1205; }
.row.swr::before { content: '⟦Unsuspend⟧'; right: 100%; justify-content: flex-end; padding-right: 22px; background: var(--accent); color: var(--accent-fg); }
.row.swback { transition: transform .18s ease; }
@media (max-width: 600px) {
  .top { padding: 6px 8px; gap: 4px; }
  .top .iconbtn { width: 40px; height: 40px; border-radius: 10px; }
  .top .iconbtn svg.i { width: 19px; height: 19px; }
  .top .search { height: 40px; border-radius: 11px; }
  .top .search input { font-size: 16px; }       /* smaller and iOS zooms in on focus */
  .top .wrap:has(#colBtn) { display: none; }
  #sortBtn { width: 40px; height: 40px; padding: 0; justify-content: center; }
  #sortBtn span, #slidesBtn span { display: none; }
  #slidesBtn { width: 40px; height: 40px; padding: 0; justify-content: center; }
  .pathbar { padding: 6px 12px; min-height: 40px; }
  .crumbs { font-size: 15px; }
  .crumbs button { display: none; padding: 4px 4px; }
  .crumbs svg.i { display: none; }
  .crumbs button:last-of-type { display: inline-flex; align-items: center; gap: 3px; font-weight: 650; color: var(--fg); }
  .crumbs button:last-of-type::after { content: ''; width: 7px; height: 7px; margin: -3px 2px 0 4px; border: solid var(--fg3); border-width: 0 1.8px 1.8px 0; transform: rotate(45deg); }
  .pathbar .note { font-size: 12.5px; }
  .body { grid-template-columns: minmax(0, 1fr); }
  #gutL, #gutR, .keys, .colhead { display: none !important; }
  .rail { position: fixed; top: 0; bottom: 0; left: 0; width: min(86vw, 340px); z-index: 60; padding: max(10px, var(--et)) 8px 20px; border-radius: 0 16px 16px 0; }
  .scrim { position: fixed; z-index: 55; background: rgba(0, 0, 0, .5); }
  .rail .it { min-height: 42px; font-size: 15px; padding: 6px 10px; border-radius: 10px; gap: 10px; }
  .rail .seg button { font-size: 14px; padding: 7px 0; }
  .listhead { padding: 6px 12px; }
  .listhead .seg { flex: 1; }
  .listhead:not(.bulk) .sp { display: none; }
  .listhead .seg button { flex: 1; padding: 7px 0; font-size: 13.5px; }
  .row { position: relative; grid-template-columns: minmax(0, 1fr) 40px; grid-template-areas: "q rs" "rt rs"; row-gap: 3px; column-gap: 10px; padding: 9px 10px 9px 16px; min-height: 64px; }
  .row .q { grid-area: q; }
  .row .q .tx { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; -webkit-mask-image: none; mask-image: none; font-size: 15px; line-height: 1.36; }
  .row .rt { grid-area: rt; justify-content: flex-start; font-size: 12.5px; min-width: 0; overflow: hidden; }
  .row .rt .due { min-width: 0; text-align: left; }
  .row.susp .rt .due { color: var(--susp-fg); opacity: .9; }
  .row .tgl { display: inline; color: var(--fg3); overflow: hidden; text-overflow: ellipsis; }
  .row .rs { grid-area: rs; width: 40px; height: 40px; border-radius: 50%; border: 1px solid var(--line2); }
  .row .rs svg.i { width: 17px; height: 17px; }
  /* selecting several: long-press a card; taps then add or remove cards */
  .app.picking .row { padding-left: 46px; }
  .app.picking .row .rs { visibility: hidden; }
  .app.picking .row::before { content: ''; position: absolute; left: 13px; top: 50%; width: 22px; height: 22px; margin-top: -11px; border-radius: 50%; border: 1.8px solid var(--fg3); box-sizing: border-box; }
  .app.picking .row.sel::before { border-color: var(--accent); background: var(--accent) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%230b0c10' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m5 12.5 4.5 4.5L19 7.5'/%3E%3C/svg%3E") center / 14px no-repeat; }
  .listhead.bulk { position: fixed; left: 0; right: 0; bottom: 0; z-index: 40; gap: 8px; padding: 10px 12px max(12px, var(--eb)); background: var(--panel); border-top: 1px solid var(--line2); }
  .listhead.bulk .sp { flex-basis: 100%; height: 0; }       /* the buttons get a row of their own */
  .listhead.bulk .btn { flex: 1; justify-content: center; height: 44px; padding: 0 14px; font-size: 15px; border-radius: 12px; }
  .listhead.bulk .ttl { font-size: 15px; font-weight: 600; }
  .listhead.bulk [data-bulk="flag"], .listhead.bulk [data-bulk="edit"], .listhead.bulk [data-bulk="all"], .listhead.bulk .wrap { display: none; }
  .listpane:has(.listhead.bulk) .list { padding-bottom: 130px; }
  .toast { bottom: max(18px, var(--eb)); font-size: 14px; padding: 10px 10px 10px 16px; }
  /* a card opens over the list, with Back on top and its actions at the bottom */
  .preview, .pvtop, .pvact { position: fixed; left: 0; right: 0; transform: translateX(104%); transition: transform .22s ease; }
  .app.pv-open .preview, .app.pv-open .pvtop, .app.pv-open .pvact { transform: none; }
  .preview { top: 0; bottom: 0; z-index: 70; border-left: 0; padding: calc(56px + var(--et)) 14px calc(86px + var(--eb)); gap: 12px; }
  .touch .preview:not(.wide), .touch .pvtop, .touch .pvact, .touch .rail, .touch .scrim { touch-action: pan-y; }      /* sideways is a swipe (swipeAway) */
  .preview .pv-head #pvSusp, .preview #editBtn, .preview #flagBtn { display: none; }     /* in the bar at the bottom */
  .pvtop { display: flex; align-items: center; gap: 2px; top: 0; z-index: 71; height: calc(52px + var(--et)); padding: var(--et) 6px 0; background: var(--sunk); border-bottom: 1px solid var(--line); }
  .pvtop .pvback { display: inline-flex; align-items: center; gap: 2px; color: var(--accent); font-size: 16px; padding: 8px 6px; }
  .pvtop .pvback svg.i { width: 20px; height: 20px; }
  .pvtop .pvpos { flex: 1; text-align: center; color: var(--fg3); font-size: 14px; font-variant-numeric: tabular-nums; }
  .pvtop .iconbtn { width: 42px; height: 42px; }
  .pvtop .iconbtn svg.i { width: 20px; height: 20px; }
  .pvtop .iconbtn:disabled { opacity: .35; }
  .pvact { display: flex; gap: 8px; bottom: 0; z-index: 71; padding: 10px 14px max(14px, var(--eb)); background: var(--panel); border-top: 1px solid var(--line); }
  .pvact .big { flex: 1; height: 48px; border-radius: 13px; font-size: 16px; font-weight: 650; justify-content: center; gap: 8px; }
  .pvact .sq { width: 64px; height: 48px; border-radius: 13px; border: 1px solid var(--line2); background: var(--sunk); color: var(--fg2); font-size: 11px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; }
  .pvact .sq svg.i { width: 19px; height: 19px; }
  .pvact .sq.on { color: var(--bad); }
}
/* the whole screen is the page's (browser_phone.py): it has Back, and the list goes on to the bottom edge */
.edge .app { box-sizing: border-box; padding: var(--et) var(--er) 0 var(--el); }
.edge #backBtn { display: inline-flex; } .edge #backBtn:focus { outline: none; }
.edge .list { padding-bottom: var(--eb); }
.edge .list.uwl { padding-bottom: calc(8px + var(--eb)); }
.edge .rail { padding-bottom: calc(20px + var(--eb)); }
/* ...and the buttons sit beside the notch, with search under them */
@media (max-width: 600px) {
  .strip .app { padding-top: 0; }
  .strip header.top { display: grid; gap: 0; padding: 0 calc(var(--ns) * .04) 8px; grid-template: var(--nh) 40px / repeat(2, calc(var(--ns) * .46)) minmax(0, 1fr) repeat(2, calc(var(--ns) * .46)); }
  .strip header.top > * { grid-row: 1; justify-self: center; align-self: start; margin-top: calc(var(--ny) - 20px); }
  .strip #backBtn { grid-column: 1; } .strip #railBtn { grid-column: 2; }
  .strip header.top > .wrap:has(#themeBtn) { grid-column: 4; } .strip .top > .wrap:has(#sortBtn) { grid-column: 5; }
  .strip header.top > .search { grid-row: 2; grid-column: 1 / -1; justify-self: stretch; margin: 0 8px; }
  .strip .preview { padding-top: calc(var(--nh) + 10px); }
  .strip .pvtop { height: var(--nh); padding: 0 calc(var(--ns) * .04); align-items: flex-start; }
  .strip .pvtop > * { margin-top: calc(var(--ny) - 21px); }
  .strip .pvtop .pvback { height: 42px; box-sizing: border-box; padding: 0 4px 0 8px; } .strip .pvtop .pvback span { display: none; }
  .strip .pvtop .pvpos { line-height: 42px; text-align: left; font-size: 13px; }
  .strip.tightn .pvtop .pvpos { visibility: hidden; }
}
@media (max-width: 600px) and (prefers-reduced-motion: reduce) { .preview, .pvtop, .pvact { transition: none; } }
/* pasted UWorld question IDs: each question's cards in their own box */
.list.uwl { background: color-mix(in srgb, var(--fg) 4%, var(--panel)); padding: 0 8px 8px; }
.list.uwl > .uwmiss { margin: 0 -8px 8px; }
.list.uwl > .err { margin-left: 6px; margin-right: 6px; }
.list.uwl .row { border-left: 1px solid var(--line2); border-right: 1px solid var(--line2); }
.list.uwl .row:not(.susp):not(.sel):not(.hl):not(:hover) { background-color: var(--panel); }
#list.uwl.multi .row.cur:not(.susp) { background: color-mix(in srgb, var(--accent-soft), var(--fg) 7%); }
.list.uwl .row.ug { border-top: 1px solid var(--line2); border-top-left-radius: 8px; border-top-right-radius: 8px; }
.list.uwl .row.uf { margin-top: 8px; }
.list.uwl .row.ul { border-bottom-color: var(--line2); border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; }
.list.uwl > .blk:first-child > .row:first-child, .list.uwl > .uwmiss + .blk > .row:first-child { margin-top: 8px; }
.uwmiss { display: flex; align-items: center; gap: 8px; padding: 6px 12px; border-bottom: 1px solid var(--line); font-size: 12px; color: var(--fg2); background: var(--sunk); }
.uwmiss b { font-weight: 500; color: var(--fg); }
.uwmiss .ids { font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.uwmiss .sp { flex: 1; }
.uwmiss button { flex: none; font-size: 11.5px; color: var(--fg3); }
.uwmiss button:hover { color: var(--fg); }
.search { position: relative; }
.uwsug { position: absolute; left: -1px; right: -1px; top: calc(100% + 5px); z-index: 40; background: var(--panel); border: 1px solid var(--line); border-radius: 9px; box-shadow: 0 10px 28px rgba(0, 0, 0, .22); padding: 4px; }
.uwsug button { display: flex; align-items: center; gap: 8px; width: 100%; padding: 6px 9px; border-radius: 6px; text-align: left; font-size: 12.5px; color: var(--fg); background: var(--accent-soft); }
.uwsug .sub { margin-left: auto; color: var(--fg3); font-size: 11.5px; }
.uwsug kbd { font: 11px var(--font); color: var(--fg3); border: 1px solid var(--line2); border-radius: 4px; padding: 0 4px; }

.sspop { left: -1px; right: auto; width: min(620px, calc(100% + 2px)); min-width: 0; max-height: 420px; padding: 4px; color: var(--fg); }
.sspop .cap { padding: 6px 9px 3px; }
.sspop .it { display: flex; align-items: center; gap: 9px; width: 100%; height: 30px; padding: 0 9px; border-radius: 7px; text-align: left; font-size: 12.5px; color: var(--fg); cursor: default; }
.sspop .it > svg.i { width: 14px; height: 14px; color: var(--fg3); flex: none; }
.sspop .it.sv > svg.i { color: var(--accent); fill: currentColor; }
.sspop .it .t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sspop .it .t em { font-style: normal; color: var(--fg3); }
.sspop .it .w { color: var(--fg3); font-size: 11.5px; font-variant-numeric: tabular-nums; flex: none; max-width: 40%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sspop .it .act { display: none; gap: 2px; flex: none; }
.sspop .it:hover, .sspop .it.hi { background: color-mix(in srgb, var(--fg) 7%, transparent); }
.sspop .it:hover .w, .sspop .it.hi .w { display: none; }
.sspop .it:hover .act, .sspop .it.hi .act { display: flex; }
.sspop .act button { display: inline-flex; width: 22px; height: 22px; align-items: center; justify-content: center; border-radius: 5px; color: var(--fg3); }
.sspop .act button:hover { color: var(--fg); background: color-mix(in srgb, var(--fg) 9%, transparent); }
.sspop .act svg.i { width: 13px; height: 13px; }
.sspop .sep { height: 1px; background: var(--line); margin: 4px 6px; }
.sspop .foot { display: flex; gap: 12px; padding: 6px 9px 4px; font-size: 11px; color: var(--fg3); }
.sspop .foot kbd { font: 10.5px var(--font); border: 1px solid var(--line2); border-radius: 4px; padding: 0 4px; margin-right: 3px; }
.pathbar .ssbtn { display: inline-flex; align-items: center; gap: 5px; height: 22px; padding: 0 8px; margin-right: -4px; border-radius: 6px; font-size: 11.5px; color: var(--fg2); white-space: nowrap; }
.pathbar .ssbtn:hover, .pathbar .ssbtn.open { background: color-mix(in srgb, var(--fg) 8%, transparent); color: var(--fg); }
.pathbar .ssbtn svg.i { width: 13px; height: 13px; }
.pathbar .ssbtn.on { color: var(--fg); }
.pathbar .ssbtn.on svg.i { color: var(--accent); fill: currentColor; }
.sssave { position: fixed; z-index: 60; width: 270px; padding: 10px; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; box-shadow: var(--shadow); }
.sssave .lab { font-size: 11px; color: var(--fg3); margin: 0 0 5px 1px; }
.sssave input { width: 100%; height: 30px; border: 1px solid color-mix(in srgb, var(--fg) 32%, var(--panel)); border-radius: 7px; background: var(--sunk); color: var(--fg); padding: 0 9px; font-size: 12.5px; outline: 0; box-sizing: border-box; }
.sssave .what { font-size: 11.5px; color: var(--fg3); margin: 8px 1px 10px; line-height: 1.45; overflow-wrap: anywhere; }
.sssave .row2 { display: flex; gap: 6px; }
.sssave .row2 .sp { flex: 1; }
</style></head>
<body>
<div class="app" id="app">
 <header class="top">
  <button class="iconbtn" id="backBtn" aria-label="⟦Back⟧"></button>
  <button class="iconbtn" id="railBtn" aria-label="⟦Hide decks and tags⟧" title="⟦Hide decks and tags⟧"></button>
  <label class="search" for="q"><span id="qIcon"></span><input id="q" type="search" autocomplete="off" placeholder="⟦Search like Anki⟧"><button class="aibtn" id="aiBtn" type="button" hidden></button></label>
  <div class="wrap" id="slWrap" hidden>
   <button class="btn ghost" id="slidesBtn" aria-haspopup="true"></button>
   <div class="pop right lecpop" id="slidesPop" hidden></div>
  </div>
  <div class="wrap">
   <button class="iconbtn" id="themeBtn" aria-haspopup="true" aria-label="⟦Theme⟧" title="⟦Theme⟧"></button>
   <div class="pop right" id="themePop" hidden style="min-width:220px"></div>
  </div>
  <div class="wrap">
   <button class="iconbtn" id="colBtn" aria-haspopup="true" aria-label="⟦Columns⟧" title="⟦Columns⟧"></button>
   <div class="pop right colpop" id="colPop" hidden></div>
  </div>
  <div class="wrap">
   <button class="btn ghost" id="sortBtn" aria-haspopup="true"></button>
   <div class="pop right" id="sortPop" hidden style="min-width:190px"></div>
  </div>
 </header>
 <div class="pathbar" id="pathbar"></div>
 <div class="body">
  <div class="scrim" id="scrim"></div>
  <aside class="rail" id="rail" aria-label="⟦Views, decks and tags⟧"></aside>
  <section class="listpane">
   <div class="listhead" id="listhead"></div>
   <div class="slstrip" id="slStrip" hidden></div>
   <div class="colhead" id="colHead" hidden></div>
   <div class="pop tmpop" id="tmPop" hidden></div>
   <div class="list" id="list" role="listbox" aria-label="⟦Cards⟧" tabindex="0"></div>
   <div class="keys"><span><kbd>↑</kbd><kbd>↓</kbd> ⟦move⟧</span><span><kbd>S</kbd> ⟦suspend⟧</span><span><kbd>Shift</kbd> ⟦or⟧ <kbd>⌘</kbd> ⟦click to select more⟧</span><span><kbd>F</kbd> ⟦flag⟧</span><span><kbd>E</kbd> ⟦open in Anki⟧</span><span><kbd>M</kbd> ⟦similar⟧</span><span><kbd>/</kbd> ⟦search⟧</span></div>
  </section>
  <section class="preview" id="preview" aria-label="⟦Card⟧"></section>
 <div class="pvtop" id="pvTop"><button class="pvback" id="pvBack"></button><span class="pvpos" id="pvPos"></span><button class="iconbtn" id="pvPrev" aria-label="⟦Previous card⟧"></button><button class="iconbtn" id="pvNext" aria-label="⟦Next card⟧"></button></div>
 <div class="pvact" id="pvAct"><button class="btn primary big" id="pvActS"></button><button class="sq" id="pvActF"></button><button class="sq" id="pvActE"></button></div>
  <div class="gut" id="gutL" title="⟦Drag to resize · double-click to reset⟧"></div>
  <div class="gut" id="gutR" title="⟦Drag to resize · double-click to reset⟧"></div>
 </div>
 <div class="toast" id="toast" hidden></div>
 <div class="toast busy" id="busy" role="status" hidden></div>
 <div class="pop tcpop" id="tcPop" hidden></div>
 <div class="pop ctxpop" id="ctxPop" hidden></div>
 <div class="pop ctxpop" id="ctxSub" hidden></div>
 <div class="pop ctxpop pick" id="ctxPick" hidden></div>
 <div class="pop aipop" id="aiPop" hidden></div>
 <div class="pop aipop slinfo" id="slInfo" hidden></div>
</div>
<script>
(function () {
const INIT = __INIT__;
// an iPhone or iPad (Anki through Kioku and the like): WebKit says so even where Python says macOS.
// AI search can't run there (iOS won't load the libraries it downloads), so it and what needs it stay off.
const IOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
if (IOS) { INIT.ai = false; INIT.aiTags = false; INIT.slides = false; if (INIT.aiB) INIT.aiB.installed = false; }
const TOUCH = IOS || matchMedia('(pointer: coarse)').matches;
const PHONE_Q = matchMedia('(max-width: 600px)'), isPhone = () => PHONE_Q.matches;
document.documentElement.classList.toggle('touch', TOUCH);
// colors: Elemental's own (the CSS above), or a theme family's, set over it
const TOKEN_KEYS = ['bg', 'panel', 'sunk', 'line', 'line2', 'fg', 'fg2', 'fg3', 'accent', 'accent-soft', 'accent-fg', 'susp-bg', 'susp-hover',
  'susp-sel', 'susp-line', 'susp-chip', 'susp-fg', 'susp-icon', 'susp-rgb', 'ok', 'bad', 'warn', 'scroll', 'scroll-hover', 'st-y', 'st-e', 'st-l'];
let THEME = INIT.theme || 'elemental', THEMES = INIT.themes || [], MODE = INIT.mode || 'auto';
function themePopHTML() {
  return '<div class="seg" id="modeSeg">' + [['auto', '⟦Auto⟧'], ['light', '⟦Light⟧'], ['dark', '⟦Dark⟧']].map(([k, n]) => '<button class="' + (MODE === k ? 'on' : '') + '" data-mode="' + k + '"' + (k === 'auto' ? ' title="⟦Follow Anki⟧"' : '') + '>' + n + '</button>').join('') + '</div>'
    + THEMES.map((t) => '<button class="it' + (THEME === t.key ? ' on' : '') + '" data-theme-key="' + esc(t.key) + '"><span class="sw">' + t.sw.map((c) => '<i style="background:' + esc(c) + '"></i>').join('') + '</span><span class="lbl">' + esc(t.name) + '</span>' + (THEME === t.key ? '<span class="n">' + ic('check') + '</span>' : '') + '</button>').join('');
}
function applyTheme(night, tokens) {
  const r = document.documentElement;
  if (night) r.setAttribute('data-theme', 'dark'); else r.removeAttribute('data-theme');
  TOKEN_KEYS.forEach((k) => r.style.removeProperty('--' + k));
  if (tokens) Object.keys(tokens).forEach((k) => r.style.setProperty('--' + k, tokens[k]));
}
applyTheme(INIT.night, INIT.tokens);
const ICONS = {
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.5"/>',
  slides: '<path d="M13 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h3.5"/><path d="M13 3v4.5a1 1 0 0 0 1 1h4.5"/><path d="M13 3l5.5 5.5V11"/><circle cx="16" cy="16" r="3.2"/><path d="m18.4 18.4 2.6 2.6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  down: '<path d="m6 9 6 6 6-6"/>', left: '<path d="m15 6-6 6 6 6"/>', up: '<path d="m6 15 6-6 6 6"/>', right: '<path d="m9 6 6 6-6 6"/>',
  stack: '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>',
  all: '<rect x="4" y="6" width="13" height="15" rx="2"/><path d="M8 3h10a2 2 0 0 1 2 2v13"/>',
  cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  alert: '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/>',
  flag: '<path d="M5 21V4h11l-1.5 4L16 12H5"/>',
  spark: '<path d="M12 3v5M12 16v5M3 12h5M16 12h5"/><path d="m6.5 6.5 2.5 2.5M15 15l2.5 2.5M6.5 17.5 9 15M15 9l2.5-2.5"/>',
  pause: '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
  play: '<path d="M7 4.5v15l12-7.5z"/>',
  pin: '<path d="M9 4h6l-1 6 4 4H6l4-4-1-6z"/><path d="M12 14v7"/>',
  focus: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.5"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>', check: '<path d="m5 12 5 5 9-10"/>',
  filter: '<path d="M4 5h16l-6 8v6l-4-2v-4L4 5z"/>', menu: '<path d="M4 6h16M4 12h16M4 18h10"/>', side: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/>', cols: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9 4.5v15M15 4.5v15"/>',
  tag: '<path d="M3 12V4h8l10 10-8 8L3 12z"/><circle cx="7.5" cy="8.5" r="1.5"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/>', reset: '<path d="M4 9h11a5 5 0 0 1 0 10H8"/><path d="m8 5-4 4 4 4"/>',
  move: '<path d="M4 12h14m-4-4 4 4-4 4"/>', collapse: '<path d="m7 4 5 5 5-5M7 20l5-5 5 5"/>',
  out: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  unlock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.6-1.8"/>',
  sim: '<circle cx="9" cy="12" r="5.5"/><circle cx="15" cy="12" r="5.5"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.6-.9 1.2-1.8-.5-1.1.2-2.2 1.4-2.2H17a4 4 0 0 0 4-4c0-5.5-4-10-9-10z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="14.5" cy="7" r="1"/>', sort: '<path d="M7 4v16m0 0-3-3m3 3 3-3M17 20V4m0 0-3 3m3-3 3 3"/>',
  send: '<path d="M12 15V4.5M7.5 9 12 4.5 16.5 9"/><path d="M5 14v3.5A2.5 2.5 0 0 0 7.5 20h9a2.5 2.5 0 0 0 2.5-2.5V14"/>',
  replace: '<path d="M4 7h12l-3-3M20 17H8l3 3"/>',
  ntype: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M12 9v7"/>',
  shield: '<path d="M12 3.5 5 6v5.5c0 4.2 3 7.6 7 9 4-1.4 7-4.8 7-9V6z"/>',
  undo2: '<path d="M9 7 5 11l4 4"/><path d="M5 11h9a5 5 0 0 1 0 10h-2"/>',
  bookmark: '<path d="M7.5 3.5h9a1.5 1.5 0 0 1 1.5 1.5v15.5l-6-4.2-6 4.2V5a1.5 1.5 0 0 1 1.5-1.5z"/>',
  hash: '<path d="M5 9h14M5 15h14M10 4 8 20M16 4l-2 16"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6.5A2.5 2.5 0 0 0 13.5 4h-7A2.5 2.5 0 0 0 4 6.5v7A2.5 2.5 0 0 0 6.5 16H8"/>'
};
const ic = (n) => '<svg class="i" viewBox="0 0 24 24" aria-hidden="true">' + ICONS[n] + '</svg>';
const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const $ = (id) => document.getElementById(id);
const fmt = (n) => Number(n || 0).toLocaleString(__NL__);
const WORDS = { card: ['⟦card⟧', '⟦cards⟧'], note: ['⟦note⟧', '⟦notes⟧'], page: ['⟦page⟧', '⟦pages⟧'], question: ['⟦question⟧', '⟦questions⟧'], tag: ['⟦tag⟧', '⟦tags⟧'] };
const plural = (n, w) => fmt(n) + ' ' + WORDS[w][n === 1 ? 0 : 1];
const low = (s) => '__LANG__' === 'de' ? s : s.toLowerCase();       // German keeps its nouns' capitals
const short = (n) => { n = Number(n || 0); return n >= 1000 ? (n / 1000).toFixed(n >= 100000 ? 0 : 1).replace(/\.0$/, '').replace('.', __DP__) + 'k' : String(n); };

const ST = { n: '⟦New⟧', l: '⟦Learning⟧', y: '⟦Young⟧', m: '⟦Mature⟧', e: '⟦Leech⟧', s: '⟦Suspended⟧', b: '⟦Buried⟧' };
const ST1 = { n: '⟦New|one card⟧', l: '⟦Learning|one card⟧', y: '⟦Young|one card⟧', m: '⟦Mature|one card⟧', e: '⟦Leech|one card⟧', s: '⟦Suspended|one card⟧', b: '⟦Buried|one card⟧' };
const VIEWS = [
  { id: 'all', name: '⟦All cards⟧', icon: 'all' }, { id: 'today', name: '⟦Due today⟧', icon: 'clock' },
  { id: 'week', name: '⟦Due this week⟧', icon: 'cal' }, { id: 'leech', name: '⟦Leeches⟧', icon: 'alert' },
  { id: 'flag', name: '⟦Flagged⟧', icon: 'flag' }, { id: 'new', name: '⟦New⟧', icon: 'spark' }
];
const SORTS = { due: '⟦Due soonest⟧', lapses: '⟦Most lapses⟧', added: '⟦Recently added⟧', ivl: '⟦Shortest interval⟧', reps: '⟦Most reviews⟧',
  rec: '⟦Lowest recall⟧', diff: '⟦Hardest⟧', stab: '⟦Least stable⟧', deck: '⟦Deck⟧', nt: '⟦Note type⟧', tag: '⟦Tag, A to Z⟧' };
const RSORTS = { due: '⟦Due last⟧', lapses: '⟦Fewest lapses⟧', added: '⟦Oldest first⟧', ivl: '⟦Longest interval⟧', reps: '⟦Fewest reviews⟧',
  rec: '⟦Highest recall⟧', diff: '⟦Easiest⟧', stab: '⟦Most stable⟧', deck: '⟦Deck, Z to A⟧', nt: '⟦Note type, Z to A⟧', tag: '⟦Tag, Z to A⟧' };
const BASE_SORTS = ['due', 'lapses', 'added'];
const UP_SORTS = new Set(['due', 'ivl', 'rec', 'stab', 'deck', 'nt', 'tag']);     // these list low to high
const relName = () => S.set ? '⟦Original order⟧' : '⟦Best match⟧';
const sortName = (k) => k === 'rel' ? relName() : (S.rev ? RSORTS[k] : SORTS[k]);
// columns a person can show in the list: label, sort key, wide (text), value
const ago = (d) => d >= 365 ? (d / 365).toFixed(1).replace(/\.0$/, '').replace('.', __DP__) + '⟦y|years⟧' : d >= 30 ? Math.round(d / 30) + '⟦mo|months⟧' : Math.round(d) + '⟦d|days⟧';
const colW = (k) => COLS[k][2] === 3 ? __DUE__ : COLS[k][2] === 2 ? 170 : COLS[k][2] ? 124 : __COL__;
const COLS = {
  due: ['⟦Due⟧', 'due', 3, (r) => r.st === 's' ? ['<span class="dv">' + (r.prev && r.prev !== 'n' ? '⟦was⟧ ' + ST1[r.prev].toLowerCase() : '') + '</span>']
    : ['<span class="dv ' + r.dueCls + '">' + esc(r.due) + '</span>']],
  deck: ['⟦Deck⟧', 'deck', 1, (r) => { const f = r.dk || ''; return [esc(f.split('::').pop() || '—'), f.replace(/::/g, ' / ')]; }],
  tag: ['⟦Tag⟧', 'tag', 2, (r) => {
    if (r.tg) return r.tg.length ? [esc(r.tg[0]) + (r.tg.length > 1 ? '<span class="tmore"> +' + (r.tg.length - 1) + '</span>' : ''), r.tg.join('\n')] : ['—'];
    return r.tag ? [(r.tag.color ? '<i class="dot" style="background:' + esc(r.tag.color) + '"></i>' : '') + esc(r.tag.name.replace(/^\d+[\s_.-]+/, '').replace(/^\*+/, '')), r.tag.name + (r.more ? ' +' + r.more + ' ⟦tags⟧' : '')] : ['—']; }],
  nt: ['⟦Note type⟧', 'nt', 1, (r) => [esc(r.nt || '—'), r.nt]],
  ivl: ['⟦Interval⟧', 'ivl', 0, (r) => [r.ivl > 0 ? ago(r.ivl) : '—']],
  lapses: ['⟦Lapses⟧', 'lapses', 0, (r) => [r.lapses ? String(r.lapses) : '—']],
  reps: ['⟦Reviews⟧', 'reps', 0, (r) => [r.reps ? String(r.reps) : '—']],
  rec: ['⟦Recall⟧', 'rec', 0, (r) => [r.rec != null ? Math.min(r.rec >= 0.9995 ? 100 : 99, Math.round(r.rec * 100)) + '%' : '—']],
  diff: ['⟦Difficulty⟧', 'diff', 0, (r) => [r.diff != null ? Math.round(Math.max(0, Math.min(1, (r.diff - 1) / 9)) * 100) + '%' : '—']],
  stab: ['⟦Stability⟧', 'stab', 0, (r) => [r.stab == null ? '—' : r.stab < 1 ? '<1⟦d|days⟧' : ago(r.stab)]],
  added: ['⟦Added⟧', 'added', 0, (r) => { const d = new Date(r.id); return [d.toLocaleDateString(__DL__, { month: 'short', year: 'numeric' }), d.toLocaleDateString(__DL__)]; }]
};
// their names over the columns, where some languages need a shorter word
const HEAD = { lapses: '⟦Lapses|over a column⟧', reps: '⟦Reviews|over a column⟧', diff: '⟦Difficulty|over a column⟧', stab: '⟦Stability|over a column⟧', added: '⟦Added|over a column⟧' };

const P = INIT.prefs || {};
const S = {
  deck: P.deck || 'all', view: 'all', tag: null, more: [], q: '', sort: SORTS[P.sort] ? P.sort : 'due', rev: !!P.rev, status: 'all',
  // Due used to sit outside the columns; lists saved before then get it back as a column
  cols: Array.isArray(P.cols) ? Object.keys(COLS).filter((k) => P.cols.includes(k) || (k === 'due' && P.cols.length && P.colv !== 2)) : [],
  tsrc: typeof P.tsrc === 'string' ? P.tsrc : '',     // the tag the Tag column shows; '' = the one picked in the sidebar
  inView: P.inView !== false, tab: P.tab === 'tags' ? 'tags' : 'decks',
  expanded: P.expanded || {}, dexp: P.dexp || {}, pins: P.pins || {}, tfind: '', dfind: '', limit: 300,
  shut: [],       // branches above the chosen tag that were closed by hand (otherwise they stay open)
  railw: +P.railw || 0, pvw: +P.pvw || 0, railHide: !!P.railHide,
  ai: !!(INIT.ai && P.ai), tagsOpen: !!P.tagsOpen, tgOpen: (P.tgOpen && typeof P.tgOpen === 'object') ? P.tgOpen : {},
  tut: (P.tut && typeof P.tut === 'object') ? P.tut : {},    // tutorials already shown: g = tour, w = AI welcome, r = tips after setup, f = tag filter
  sim: null,      // Similar: {cid, label}
  lec: null,      // lecture slides: the lecture's key
  set: null       // cards opened from elsewhere in Elemental: {key, label, deck, at, prev}
};
S.baseSort = S.sort;                       // the sort to go back to after an AI search
let AIB = INIT.aiB || { state: 'none' };    // the AI search's status and settings
let aiConfirm = false;                      // the AI popover is asking "Remove?"
let aiPick = false, aiPickQ = '';           // its "Leave out" deck finder is open, and what's typed in it
let aiModelPick = null;                     // the model picked in the offer, before downloading
let aiAsk = null;                           // another model picked that needs a download: asks first
const MODEL_EX = {      // one search each model gets right (checked on real decks)
  medical: ['⟦“medication that causes gum overgrowth”⟧', '<b>⟦Phenytoin⟧</b> ⟦… gingival hyperplasia⟧', '⟦For medical decks⟧'],
  general: ['⟦“huge vulture of the Andes”⟧', '<b>⟦Andean Condor⟧</b>', '⟦For other English decks⟧'],
  multi: ['“肚子疼”', '<b>⟦Abdominal pain⟧</b>', '⟦For decks in other languages⟧']
};
const aiUsable = () => !!AIB.installed;
if (!aiUsable()) S.ai = false;
const aiOn = () => S.ai && !!S.q.trim();   // the list is an AI search
const ranked = () => aiOn() || !!S.sim || !!S.lec || (!!S.set && S.set.ordered);     // the list has a best-match order
const Q_HINT = { off: INIT.uw ? '⟦Search like Anki, or paste UWorld IDs⟧' : '⟦Search like Anki⟧', on: '⟦Describe a topic, then press Enter⟧' };
const PAGE = 300;
let tseq = 0, keepScroll = false, loadingMore = false;
let D = null, C = null, seq = 0, sel = new Set(), cur = null, curIdx = 0, anchor = null;
let editing = null, refreshLater = false;
let SG = null;          // the tag suggestion for the card in the panel ({cid, state, path, tag, confidence, stopped})
const SKIP = {};        // card id -> suggestions passed over with Next (lists of levels)
let LECT = null, LECT_ASKED = false;   // every tag under the parent tag, as lists of levels (parents included)
let TCC = !!INIT.tagCC; // the tags use the "::Class-Content" marker (the In-Class button)
let LOCK = null;        // the locked levels (a list); kept from card to card
let EDIT = null;        // levels picked by hand for the card in the panel ({cid, path})
let DD = null;          // the open level menu ({lv, q})
let SGMSG = '';         // a short note in the tag strip
let PICK = null;        // the card whose level pickers are open
let SMPOP = null;       // the card whose list of tags from the set is open
let SL = null;          // the open lecture: {key, name, kind, k, groups: [{i, n, page, ids, img, text}], total, tag}
let SLP = new Set();    // the slides picked in the strip (indexes into SL.groups); none for all slides
let SLG = new Map();    // card id -> its slide's index in SL.groups
let SLBUSY = null;      // reading or matching: {text} or {error}
let SLREC = [];         // recent lectures
const PICS = {};        // large slide pictures, by lecture key and slide
const HLS = {};         // the boxes around the line a card is about, by lecture key, page and card
let G = null;           // the slides' Tag popover with tag suggestions: {id, SG, EDIT, PICK, DD, SGMSG}, kept per lecture in GS
const GS = {};
let SELO = null, INSWAP = false;   // while the tagger draws or acts for the popover: the cards it tags
let confirmAll = null, confirmReset = false, qTimer = null, tTimer = null, prefTimer = null, toastTimer = null;
// Anki defines pycmd only once its web channel connects, a moment after the page loads:
// messages sent before then wait here
const outbox = [];
function send(cmd) {
  if (typeof window.pycmd === 'function') { window.pycmd(cmd); return; }
  outbox.push(cmd);
  if (outbox.length === 1) (function wait() {
    if (typeof window.pycmd === 'function') outbox.splice(0).forEach((c) => window.pycmd(c));
    else setTimeout(wait, 25);
  })();
}
const exp = () => (S.expanded[S.deck] = S.expanded[S.deck] || []);
const pins = () => (S.pins[S.deck] = S.pins[S.deck] || []);
S.focus = P.focus || {};
const focusKey = () => S.focus[S.deck] || null;

// the deck to come back to: not the one a list of cards was opened in
function homeDeck() { const s = S.set || (S.sim && S.sim.prev && S.sim.prev.set); return s && S.deck === s.deck ? s.prev.deck : S.deck; }
function savePrefs() {
  clearTimeout(prefTimer);
  prefTimer = setTimeout(() => send('eb:prefs:' + JSON.stringify({ deck: homeDeck(), sort: S.baseSort, rev: S.rev, cols: S.cols, colv: 2, tsrc: S.tsrc, ai: INIT.ai ? S.ai : !!P.ai, inView: S.inView, tab: S.tab, expanded: S.expanded, dexp: S.dexp, pins: S.pins, focus: S.focus, railw: S.railw, pvw: S.pvw, railHide: S.railHide, tagsOpen: S.tagsOpen, tgOpen: S.tgOpen, tut: S.tut, ss: SS })), 700);
}
// cards changed here (suspend, unsuspend, flag) stay in the list until the filters change
let KEEP = new Set(), keepSig = '';
const keepIds = (ids) => ids.forEach((id) => KEEP.add(id));
// keep: a refresh after a change keeps the list as long as it was, and where it was scrolled
function ask(keep) {
  seq++;
  const sig = JSON.stringify([S.deck, S.view, S.tag, S.more, S.q, S.ai, S.status, S.sim ? S.sim.cid : null, S.lec, S.set && S.set.key]);
  if (sig !== keepSig) { KEEP.clear(); keepSig = sig; }
  keepScroll = !!keep;
  S.limit = keep && D ? Math.max(PAGE, D.rows.length) : PAGE;
  if (S.lec && SL) S.limit = Math.max(S.limit, Math.min(SL.total, 5000));    // the whole lecture, so every slide's cards are there
  if (S.set && S.set.at >= 0) S.limit = Math.max(S.limit, S.set.at + 60);      // the list reaches the card it was opened on
  $('app').classList.add('busy');
  send('eb:query:' + JSON.stringify({ seq, first: !keep, at: curIdx, deck: S.deck, view: S.view, tag: S.tag, more: S.more, q: S.q, ai: S.ai, sort: S.sort, rev: S.rev, tsrc: S.tsrc, status: S.status,
    inView: S.inView, expanded: exp(), shut: S.shut, tfind: S.tfind, pins: pins(), focus: focusKey(), limit: S.limit, sim: S.sim ? S.sim.cid : null, lec: S.lec, set: S.set && S.set.key, keep: [...KEEP], uw: S.uw }));
}
// only the sidebar's tags (open a branch, pin, filter tags): the card list stays as it is
function askTree() {
  tseq++;
  send('eb:query:' + JSON.stringify({ tseq, treeOnly: true, deck: S.deck, view: S.view, tag: S.tag, more: S.more, q: S.q, ai: S.ai, status: S.status,
    inView: S.inView, expanded: exp(), shut: S.shut, tfind: S.tfind, pins: pins(), focus: focusKey(), sim: S.sim ? S.sim.cid : null, lec: S.lec, set: S.set && S.set.key }));
}
function loadCard() { if (cur != null) send('eb:card:' + cur); }
function askSugg(start) {
  if (INSWAP) { if (AIB.tagOK) { SG = { cid: cur, state: 'loading' }; renderSugg(); send('eb:slidesugg:' + JSON.stringify({ gid: cur, start, skip: SKIP[cur] || [] })); } return; }
  if (cur == null || !AIB.tagOK || (LOCK && isLeaf(LOCK))) return;
  send('eb:suggest:' + JSON.stringify({ cid: cur, start, skip: SKIP[cur] || [], lock: LOCK || null }));
}

function setEdges(d) {      // from browser_phone.py: how far to stay from each edge, and the room beside the notch
  if (!d) return;
  const h = document.documentElement, px = (k, v) => h.style.setProperty(k, (v || 0) + 'px');
  px('--et', d.top); px('--er', d.right); px('--eb', d.bottom); px('--el', d.left);
  px('--nh', d.strip); px('--ny', d.middle); px('--ns', d.side);
  h.classList.add('edge'); h.classList.toggle('strip', !!d.strip); h.classList.toggle('tightn', d.side < 120);
}
setEdges(INIT.edges);
window.EB = {
  edges: setEdges,
  data(d) {
    if (d.treeOnly) {
      if (d.tseq !== tseq || !D) return;
      D.tree = d.tree; D.pins = d.pins; D.hits = d.hits;
      renderRail(); return;
    }
    if (d.seq !== seq) return;
    $('app').classList.remove('busy');
    if (d.fatal) { BLKS = []; $('list').innerHTML = '<div class="err">⟦Couldn\'t load cards:⟧ ' + esc(d.fatal) + '</div>'; return; }
    const sameList = D && (keepScroll || (D.partial && D.seq === d.seq));     // or the rest of a list already showing
    D = d; loadingMore = false; TSRC = d.tagSrc || null;
    if (S.deck !== d.deck) S.deck = d.deck;
    if (S.tag !== d.tag) S.shut = [];
    S.tag = d.tag; S.more = d.more || [];
    const ids = new Set(D.rows.map((r) => r.id));
    sel = new Set([...sel].filter((id) => ids.has(id)));
    if (cur == null || !ids.has(cur)) { const r = D.rows[Math.min(curIdx, D.rows.length - 1)]; cur = r ? r.id : null; C = null; confirmReset = false; edLeave(); }
    if (d.card && d.card.id === cur && !C) C = d.card;
    if (!sel.size && cur != null) sel.add(cur);
    renderTop(); renderRail(); renderPath(); renderHead(); renderStrip(); renderRows(sameList); renderPreview(); uwSug(true);
    if (!sameList) ssNote();
    keepScroll = false;
    if (S.set && S.set.go) { S.set.go = false; showRow(cur, 'center'); }
    if (!d.partial) loadCard();
  },
  rows(d) {
    if (!D || d.seq !== seq || d.offset !== D.rows.length) return;
    if (!d.rows.length) return;     // the next answer starts over
    loadingMore = false;
    D.rows = D.rows.concat(d.rows);
    const more = $('moreRow');
    if (more) more.remove();
    addBlks(d.offset);
    $('list').insertAdjacentHTML('beforeend', moreHTML());
    drawNear();
    maybeLoadMore(); if (SL) renderStrip();
  },
  card(c) {
    if (c.id !== cur) return; if (editing && editing.nid !== c.nid) editing = null; C = c;
    if (INIT.aiTags && AIB.tagOK && !(SG && SG.cid === c.id && SG.state === 'loading')) {
      if (!SG || SG.cid !== c.id) SG = { cid: c.id, state: 'wait' };
      askSugg(false);
    }
    renderPreview();
  },
  ssCounts(d) {
    if (d.seq !== ssSeq) return;
    Object.keys(d.n || {}).forEach((i) => { const el = document.querySelector('#ssPop [data-sscnt="' + i + '"]'); if (el) el.textContent = fmt(d.n[i]); });
  },
  tagColor(d) { tcShow(d); },
  sugg(d) {
    if (typeof d.cid === 'string') { const g = GS[d.cid]; if (g) { g.SG = d; if (G === g) inG(renderSugg); } return; }
    if (d.cid !== cur) return; SG = d; renderSugg();
  },
  lectures(d) { LECT = d.list || []; TCC = !!d.cc; LIDX = null; renderSugg(); },
  saved(d) { if (!editing) { refreshLater = false; ask(true); return; } refreshLater = true; if (editing && editing.nid === d.nid && !Object.keys(editing.dirty).length) edStatus('⟦Saved⟧'); },
  toast(msg, undo, act) {
    const t = $('toast');
    t.innerHTML = '<span>' + esc(msg) + '</span>' + (act ? '<button id="toastAct" data-cmd="' + esc(act.cmd) + '">' + ic('send') + esc(act.label) + '</button>' : '') + (undo ? '<button id="undoBtn">⟦Undo⟧</button>' : '');
    t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, act ? 10000 : 5000);
  },
  cxDecks(d) { ctxDecks(d); },
  cxTags(d) { ctxTags(d); },
  cxOn(d) { ctxOn(d); },
  refresh() { if (editing) refreshLater = true; else ask(true); },     // not while typing: it re-draws the list
  aiLoading(d) { if (d.seq !== seq) return; BLKS = []; $('list').innerHTML = '<div class="empty"><div>⟦Loading AI…⟧</div></div>'; },
  aiStatus(d) {
    const wasOn = aiOn(), wasTag = !!AIB.tagOK;
    if (IOS) d.installed = false;
    AIB = d; renderAI(); $('slWrap').hidden = !aiUsable();
    if (INIT.aiTags && C && wasTag !== !!d.tagOK) { renderSugg(); if (d.tagOK) askSugg(false); }   // AI search just got set up
    const p = $('aiPop');
    if (!p.hidden && !aiPick) p.innerHTML = aiPopHTML();     // not while picking a deck (it would lose the typing)
    if (wasOn !== aiOn()) ask();
    tutAI();
  },
  slides(d) {
    const was = SL && SL.key === d.key ? new Set([...SLP].map((k) => SL.groups[k].i)) : new Set();
    SL = d; SLBUSY = null; SLG = new Map();
    d.groups.forEach((g, k) => g.ids.forEach((id) => SLG.set(id, k)));
    SLP = new Set(d.groups.map((g, k) => (was.has(g.i) ? k : -1)).filter((k) => k >= 0));
    if (d.new) {
      S.lec = d.key; S.sim = null; S.set = null; S.q = ''; $('q').value = ''; S.tag = null; S.more = []; S.view = 'all'; S.status = 'all';
      S.sort = 'rel'; confirmAll = null; sel.clear(); cur = null; curIdx = 0; C = null; edLeave();
      $('slidesPop').hidden = true;
    }
    renderStrip(); ask();
  },
  slidesBusy(d) {
    SLBUSY = d;
    const p = $('slidesPop');
    if (p.hidden) { closePops('slidesPop'); p.hidden = false; }
    p.innerHTML = slPopHTML();
  },
  slidesRecent(list) { SLREC = list || []; const p = $('slidesPop'); if (!p.hidden) p.innerHTML = slPopHTML(); },
  tagFind(d) { const p = $('tmPop'), f = $('tmFind'); if (p.hidden || !f || d.q !== f.value) return; $('tmRes').innerHTML = tmResHTML(d.items || []); },
  allIds(d) { if (d.seq !== seq || !D) return; (d.ids || []).forEach((id) => sel.add(id)); renderHead(); updateSel(); },
  slideHL(d) { HLS[d.key + ':' + d.i + ':' + d.cid] = d.boxes || []; drawHL(); },
  slidePic(d) { if (d.uri) PICS[d.key + ':' + d.i] = d.uri; const b = $('lecImg'); if (b && d.uri && b.dataset.k === d.key + ':' + d.i) b.src = d.uri; },
  theme(d) { THEME = d.key; THEMES = d.themes || THEMES; MODE = d.mode || MODE; applyTheme(d.night, d.tokens); renderTop(); if (!$('themePop').hidden) $('themePop').innerHTML = themePopHTML(); }
};

/* ---------- rendering ---------- */
function render() { renderTop(); renderRail(); renderPath(); renderHead(); renderRows(); renderPreview(); }
function renderTop() {
  $('sortBtn').innerHTML = ic('sort') + '<span>' + sortName(S.sort) + '</span>'; $('themeBtn').innerHTML = ic('palette'); $('colBtn').innerHTML = ic('cols'); syncCols();
  $('slWrap').hidden = !aiUsable(); $('slidesBtn').innerHTML = ic('slides') + '<span>⟦Search by file⟧</span>';
}
const offHTML = (n) => n ? '<span class="off" title="' + fmt(n) + ' ⟦suspended⟧">' + ic('pause') + short(n) + '</span>' : '';
const dotHTML = (c) => c ? '<span class="dot sm" style="background:' + esc(c) + '"></span>' : '';

function renderRail() {
  if (!D) return;
  let h = '<div class="hd">⟦Views⟧</div>';
  VIEWS.forEach((v) => { h += '<button class="it' + (S.view === v.id ? ' on' : '') + '" data-view="' + v.id + '">' + ic(v.icon) + '<span class="lbl">' + v.name + '</span><span class="n">' + (D.counts.views[v.id] == null ? '' : fmt(D.counts.views[v.id])) + '</span></button>'; });
  h += '<div class="hd">⟦Browse⟧' + '' + '</div>';
  h += '<div class="seg" role="tablist">' + [['decks', '⟦Decks⟧'], ['tags', '⟦Tags⟧']].map((t) => '<button role="tab" aria-selected="' + (S.tab === t[0]) + '" class="' + (S.tab === t[0] ? 'on' : '') + '" data-tab="' + t[0] + '">' + t[1] + '</button>').join('') + '</div>';
  const col = '<button class="tfcol" id="colAll" title="⟦Collapse all⟧"' + (canCollapse() ? '' : ' hidden') + '>' + ic('collapse') + '</button>';
  if (S.tab === 'decks') h += '<label class="tfind">' + ic('search') + '<input id="dfind" placeholder="⟦Find a deck⟧" autocomplete="off" value="' + esc(S.dfind) + '">' + col + '</label><div id="area">' + deckArea() + '</div>';
  else h += '<label class="tfind">' + ic('filter') + '<input id="tfind" placeholder="⟦Filter tags⟧" autocomplete="off" value="' + esc(S.tfind) + '">' + col + '</label><div id="area">' + tagArea() + '</div>';
  const rail = $('rail'), top = rail.scrollTop, focus = document.activeElement && document.activeElement.id;
  rail.innerHTML = h; rail.scrollTop = top;
  if (focus === 'tfind' || focus === 'dfind') { const f = $(focus); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); } }
  if (colScroll > 0) { colScroll--; const on = $('area').querySelectorAll('.it.on'); if (on.length) on[on.length - 1].scrollIntoView({ block: 'nearest' }); }
}
// Collapse all: shut every open branch but keep the way to the current deck or tag open
let colScroll = 0;
function deckKeep() {
  const by = {}, keep = {};
  D.decks.forEach((d) => { by[d.id] = d; });
  let d = by[S.deck]; d = d && d.parent ? by[d.parent] : null;
  while (d) { keep[d.id] = 1; d = d.parent ? by[d.parent] : null; }
  return { by, keep };
}
function canCollapse() {
  if (!D) return false;
  if (S.tab === 'decks') {
    if (S.dfind.trim()) return false;
    const k = deckKeep();
    return Object.keys(S.dexp).some((id) => k.by[id] && k.by[id].kids && !k.keep[id]);
  }
  if (S.tfind.trim()) return false;
  const path = new Set(S.tag && D.tagPath ? D.tagPath.map((p) => p.key) : []);
  return S.shut.length > 0 || exp().some((k) => !path.has(k));
}
function syncCol() { const b = $('colAll'); if (b) b.hidden = !canCollapse(); }
function collapseAll() {
  if (S.tab === 'decks') { S.dexp = deckKeep().keep; colScroll = 1; }
  else { S.expanded[S.deck] = []; S.shut = []; colScroll = 2; askTree(); }
  renderRail(); savePrefs();
}
function deckArea() {
  const f = S.dfind.trim().toLowerCase(), by = {};
  D.decks.forEach((d) => { by[d.id] = d; });
  const shown = new Set();
  if (f) D.decks.forEach((d) => { if (d.full.toLowerCase().indexOf(f) >= 0) { let x = d; while (x) { shown.add(x.id); x = x.parent ? by[x.parent] : null; } } });
  const visible = (d) => {
    if (f) return shown.has(d.id);
    let p = d.parent ? by[d.parent] : null;
    while (p) { if (!S.dexp[p.id]) return false; p = p.parent ? by[p.parent] : null; }
    return true;
  };
  const row = (id, name, icon, kids, open, st, depth) => '<button class="it' + (S.deck === id ? ' on' : '') + '" data-deck="' + id + '" title="' + fmt(st.d) + ' ⟦due today⟧" style="padding-left:' + (8 + depth * 14) + 'px"><span class="tw"' + (kids ? ' data-dtw="' + id + '"' : '') + '>' + (kids ? ic(open ? 'down' : 'right') : '') + '</span>' + (icon ? ic(icon) : '') + '<span class="lbl">' + esc(name) + '</span><span class="cnt">' + offHTML(st.s) + '<span class="n" title="' + fmt(st.n) + ' ⟦cards⟧">' + short(st.n) + '</span></span></button>';
  let h = '';
  if (!f || '⟦all decks⟧'.indexOf(f) >= 0) h += row('all', '⟦All decks⟧', 'layers', false, false, D.allDecks, 0);
  D.decks.forEach((d) => { if (visible(d)) h += row(d.id, d.name, d.depth ? null : 'stack', d.kids, !!S.dexp[d.id] || !!f, d, d.depth); });
  return h ? '<div class="tree">' + h + '</div>' : '<div class="hint">⟦No decks match.⟧</div>';
}
function tagArea() {
  if (!D.tree) return '<div class="hint">⟦Loading tags…⟧</div>';
  const isPinned = (k) => pins().indexOf(k) >= 0, active = (k) => inFilter(k) === 'in' ? ' on' : inFilter(k) === 'not' ? ' nottag' : '';
  const addB = (n) => isPhone() ? '' : inFilter(n.key) ? '<span class="tadd" data-trm="' + esc(n.key) + '" title="⟦Remove from filter⟧">' + ic('x') + '</span>'
    : '<span class="tadd" data-tadd="' + esc(n.key) + '" title="⟦Add to filter⟧' + (n.f != null ? ' · ' + plural(n.f, 'card') : '') + '">' + ic('plus') + '</span>';
  const cnt = (n) => '<span class="cnt">' + (isPinned(n.key) ? '<span class="pinmark" title="⟦Pinned⟧">' + ic('pin') + '</span>' : '') + offHTML(n.s) + '<span class="n" title="' + fmt(n.n) + ' ⟦cards⟧">' + short(n.n) + '</span></span>' +
    '<span class="hov">' + addB(n) + (n.kids ? '<span class="zoom" data-tfocus="' + esc(n.key) + '" title="⟦Show only this branch⟧">' + ic('focus') + '</span>' : '') + '<span class="pin' + (isPinned(n.key) ? ' on' : '') + '" data-pin="' + esc(n.key) + '" title="' + (isPinned(n.key) ? '⟦Unpin⟧' : '⟦Pin⟧') + '">' + ic('pin') + '</span></span>';
  const byKey = {};
  D.tree.nodes.concat(D.pins).forEach((n) => { byKey[n.key] = n; });
  (D.tree.focusPath || []).forEach((p) => { if (!byKey[p.key]) byKey[p.key] = { key: p.key, name: p.name, parent: null }; });
  const fullPath = (n) => { const out = []; let x = n, guard = 0; while (x && guard++ < 30) { out.unshift(x.name); x = x.parent ? byKey[x.parent] : null; } return out.join(' › '); };
  if (S.tfind.trim()) {
    if (!D.hits.length) return '<div class="hint">⟦No tags match "⟧' + esc(S.tfind) + '".</div>';
    return D.hits.map((n) => '<button class="it' + active(n.key) + (n.n ? '' : ' zero') + '" data-tag="' + esc(n.key) + '">' + dotHTML(n.color) + '<span class="lbl">' + (n.path.length ? '<span class="sub">' + esc(n.path.join(' › ')) + ' › </span>' : '') + esc(n.name) + '</span>' + cnt(n) + '</button>').join('');
  }
  const kids = {};
  D.tree.nodes.forEach((n) => { (kids[n.parent || ''] = kids[n.parent || ''] || []).push(n); });
  Object.values(kids).forEach((l) => l.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' })));
  const open = new Set(exp());
  forcedOpen().forEach((k) => open.add(k));
  const node = (n, pinned) => {
    const isOpen = open.has(n.key) && kids[n.key];
    let r = '<button class="it' + active(n.key) + (n.n ? '' : ' zero') + '" data-tag="' + esc(n.key) + '" title="' + esc(fullPath(n)) + (n.n ? '' : ' ⟦· no cards in this view⟧') + '"><span class="tw" data-tw="' + esc(n.key) + '">' + (n.kids ? ic(isOpen ? 'down' : 'right') : '') + '</span>' + dotHTML(n.color) + '<span class="lbl">' + esc(n.name) + (n.ids ? ' <span class="sub">' + fmt(n.ids) + ' ⟦IDs⟧</span>' : '') + '</span>' + cnt(n) + '</button>';
    if (isOpen) r += '<div class="kids">' + kids[n.key].map((k) => node(k)).join('') + '</div>';
    return r;
  };
  const pinned = D.pins.length ? '<div class="hint" style="padding-top:2px">⟦Pinned⟧</div><div class="tree">' + D.pins.map((n) => node(n, true)).join('') + '</div>' : '';
  const fk = D.tree.focus;
  const top = fk ? (kids[fk] || []) : (kids[''] || []);
  let tree = '';
  if (fk) tree += '<div class="fhead"><button data-tfocus="">⟦All tags⟧</button>' + D.tree.focusPath.map((p) => ic('right') + '<button data-tfocus="' + esc(p.key) + '">' + esc(p.name) + '</button>').join('') + '</div>';
  tree += top.length ? '<div class="tree">' + top.map((n) => node(n)).join('') + '</div>' : '<div class="hint">⟦No tags on cards in this view.⟧</div>';
  const sep = '<div style="height:1px;background:var(--line);margin:6px 4px"></div>';
  // a focused branch comes first; otherwise pinned tags sit above the full tree
  let h = fk ? tree + (pinned ? sep + pinned : '') : (pinned ? pinned + sep : '') + tree;
  return h;
}
function renderPath() {
  if (!D) return;
  let h = '<nav class="crumbs" aria-label="⟦Location⟧">';
  if (!D.deckPath.length) h += '<button data-deck="all">⟦All decks⟧</button>';
  D.deckPath.forEach((d, i) => { h += (i ? ic('right') : '') + '<button data-deck="' + d.id + '">' + esc(d.name) + '</button>'; });
  if (!multiTag()) D.tagPath.forEach((t) => { h += ic('right') + '<button data-tag="' + esc(t.key) + '" data-crumb="1">' + esc(t.name) + '</button>'; });
  h += '</nav><div class="fwrap" id="fwrap">';
  if (multiTag()) {
    const pill = (t, g) => '<span class="tpill' + (t.not ? ' not' : '') + '" data-k="' + esc(t.key) + '"' + (g != null ? ' data-g="' + g + '"' : '') + ' style="--c:' + esc(t.color || 'var(--fg3)') + '" title="' + esc((t.not ? '⟦Leaving out⟧ ' : '') + (t.up ? t.up + ' › ' : '') + t.name) + '"><span class="dot"></span>' +
      (t.not ? '<span class="nw">⟦not⟧</span>' : '') + '<span class="tn">' + (t.up ? '<span class="up">' + esc(t.up) + ' › </span>' : '') + esc(t.name) + '</span><button data-ftrm="' + esc(t.key) + '" aria-label="⟦Remove⟧">' + ic('x') + '</button></span>';
    // tags joined by "or" share an outline; the outlines are joined by "and"
    const out = D.ftags.filter((t) => t.not), gs = [];
    D.ftags.filter((t) => !t.not).forEach((t) => { if (t.or && gs.length) gs[gs.length - 1].push(t); else gs.push([t]); });
    const jw = (t, or) => '<button class="tjoin" data-j="' + esc(t.key) + '" title="⟦Switch to⟧ ' + (or ? 'and' : 'or') + '">' + (or ? 'or' : 'and') + '</button>';
    h += gs.map((g, i) => (i ? jw(g[0], false) : '') + (g.length > 1 ? '<span class="tgrp" data-g="' + i + '">' + g.map((t, j) => (j ? jw(t, true) : '') + pill(t)).join('') + '</span>' : pill(g[0], i))).join('')
      + out.map((t) => (gs.length ? '<span class="tand">⟦and⟧</span>' : '') + pill(t)).join('');
  }
  if (S.view !== 'all') h += '<span class="chip">' + VIEWS.find((v) => v.id === S.view).name + '<button data-clear="view" aria-label="⟦Remove filter⟧">' + ic('x') + '</button></span>';
  if (S.sim) h += '<span class="chip" title="' + esc(S.sim.label) + '">⟦Similar to "⟧' + esc(S.sim.label.length > 32 ? S.sim.label.slice(0, 31) + '…' : S.sim.label) + '"<button data-clear="sim" aria-label="⟦Clear similar⟧">' + ic('x') + '</button></span>';
  if (S.set) h += '<span class="chip">' + esc(S.set.label) + '<button data-clear="set" aria-label="⟦Close this list⟧">' + ic('x') + '</button></span>';
  if (S.q.trim() && D.uw) h += '<span class="chip" title="' + esc(D.uw.ids.join(', ')) + '">UWorld · ' + plural(D.uw.ids.length, 'question') + '<button data-clear="q" aria-label="⟦Clear search⟧">' + ic('x') + '</button></span>';
  else if (S.q.trim()) h += '<span class="chip">' + (S.ai ? 'AI · ' : '') + '"' + esc(S.q.trim()) + '"<button data-clear="q" aria-label="⟦Clear search⟧">' + ic('x') + '</button></span>';
  if (S.lec && SL) h += '<span class="chip" title="' + esc(SL.name) + '">' + ic('slides') + esc(SL.name.length > 40 ? SL.name.slice(0, 39) + '…' : SL.name) + '<button data-clear="lec" aria-label="⟦Close file⟧">' + ic('x') + '</button></span>';
  h += '</div><span class="note">' + plural(D.total, 'card') + (S.lec && SL ? ' ⟦from⟧ ' + plural(SL.groups.filter((g) => g.ids.length).length, 'page') : '') + '</span>' + ssBtnHTML();
  if (S.lec && SL) h += '<label class="slk" title="⟦How close a card has to be to its page⟧">⟦Broad⟧<input type="range" id="slZ" min="' + SL.zmin + '" max="' + SL.zmax + '" step="0.25" value="' + SL.z + '" style="--p:' + Math.round((SL.z - SL.zmin) / (SL.zmax - SL.zmin) * 100) + '%" aria-label="⟦Strictness⟧">⟦Strict⟧</label><button class="slibtn" id="slInfoBtn" aria-label="⟦How it works⟧">' + ic('info') + '</button>';
  const fw0 = $('fwrap'), left = fw0 ? fw0.scrollLeft : 0, n = D.ftags ? D.ftags.length : 0;
  $('pathbar').innerHTML = h;
  fitBar();
  const fw = $('fwrap');
  if (fw) fw.scrollLeft = n > fitBar.n ? fw.scrollWidth : left;      // a tag just added: show it
  fitBar.n = n; fitFade();
}
const FIT_MIN = 56;      // a shortened tag name keeps about 7 letters
function fitBar() {      // one row: parent names go first, then the longest names shorten; past that it scrolls
  const pb = $('pathbar'), fw = $('fwrap');
  if (!fw) return;
  pb.classList.remove('noup');
  const tns = [...fw.querySelectorAll('.tpill .tn')];
  tns.forEach((t) => { t.style.maxWidth = ''; });
  const over = () => fw.scrollWidth - fw.clientWidth;
  if (fw.clientWidth && tns.length && over() > 1) {
    pb.classList.add('noup');
    const ov = over();
    if (ov > 1) {
      const ws = tns.map((t) => t.getBoundingClientRect().width), cut = (L) => ws.reduce((a, w) => a + Math.max(0, w - L), 0);
      let L = FIT_MIN;
      if (cut(FIT_MIN) >= ov + 2) {
        let lo = FIT_MIN, hi = Math.max(...ws);
        while (hi - lo > 1) { const m = (lo + hi) / 2; if (cut(m) >= ov + 2) lo = m; else hi = m; }
        L = lo;
      }
      tns.forEach((t) => { t.style.maxWidth = Math.floor(L) + 'px'; });
    }
  }
  fitFade();
}
function fitFade() {      // fade the edge where more filters are scrolled out of view
  const fw = $('fwrap'); if (!fw) return;
  const o = fw.scrollWidth - fw.clientWidth;
  fw.classList.toggle('fl', o > 1 && fw.scrollLeft > 1);
  fw.classList.toggle('fr', o > 1 && fw.scrollLeft < o - 1);
}
$('pathbar').addEventListener('scroll', fitFade, true);
$('pathbar').addEventListener('wheel', (e) => {      // a mouse wheel scrolls the filters sideways
  const fw = e.target.closest && e.target.closest('#fwrap');
  if (!fw || fw.scrollWidth <= fw.clientWidth + 1 || Math.abs(e.deltaX) >= Math.abs(e.deltaY)) return;
  e.preventDefault(); fw.scrollLeft += e.deltaY; fitFade();
}, { passive: false });
let fitRaf = 0;
addEventListener('resize', () => { cancelAnimationFrame(fitRaf); fitRaf = requestAnimationFrame(fitBar); });
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitBar());
function whereLabel() {
  if (S.lec && SL) return SL.name;
  if (multiTag()) {
    const nm = {}; D.ftags.forEach((t) => { nm[t.key] = t.name; });
    const gs = fGroups().map((g) => g.length > 1 ? '(' + g.map((k) => nm[k] || k).join(' ⟦or⟧ ') + ')' : (nm[g[0]] || g[0]));
    return gs.concat(S.more.filter((m) => m.not).map((m) => '⟦not⟧ ' + (nm[m.key] || m.key))).join(' ⟦and⟧ ');
  }
  if (D.tagPath.length) return D.tagPath.map((t) => t.name).join(' › ');
  if (S.view !== 'all') return VIEWS.find((v) => v.id === S.view).name;
  return D.deckPath.length ? D.deckPath.map((d) => d.name).join(' › ') : '⟦All decks⟧';
}
function renderHead() {
  if (!D) return;
  $('list').classList.toggle('multi', sel.size > 1);
  const lh = $('listhead');
  if (sel.size > 1 || PICKING) {
    const rowsSel = D.rows.filter((r) => sel.has(r.id)), all = allSel();
    const sS = all ? D.counts.inS : rowsSel.filter((r) => r.st === 's').length, sA = all ? D.counts.inA : rowsSel.length - sS;
    lh.className = 'listhead bulk';
    lh.innerHTML = '<button class="iconbtn" data-bulk="clear" aria-label="⟦Clear selection⟧">' + ic('x') + '</button><span class="ttl">' + fmt(sel.size) + ' ⟦selected⟧</span>' +
      (sel.size < D.total ? '<button class="btn ghost" data-bulk="all">⟦Select all⟧ ' + fmt(D.total) + '</button>' : '') + '<span class="sp"></span>' +
      (sA ? '<button class="btn primary" data-bulk="susp">' + ic('pause') + '⟦Suspend⟧ ' + fmt(sA) + '</button>' : '') +
      (sS ? '<button class="btn primary" data-bulk="unsusp">' + ic('play') + '⟦Unsuspend⟧ ' + fmt(sS) + '</button>' : '') +
      '<button class="btn" data-bulk="flag">' + ic('flag') + '⟦Flag⟧</button>' +
      '<div class="wrap"><button class="btn" data-bulk="tag">' + ic('tag') + '⟦Add tag⟧</button><div class="pop right" id="tagPop" hidden></div></div>' +
      '<div class="wrap"><button class="btn" data-bulk="move">' + ic('move') + '⟦Move⟧</button><div class="pop right" id="movePop" hidden></div></div>' +
      '<button class="btn" data-bulk="edit">' + ic('out') + '⟦Open in Anki⟧</button>';
  } else if (confirmAll) {
    const on = confirmAll === 'on', n = on ? D.counts.inA : D.counts.inS;
    lh.className = 'listhead bulk';
    lh.innerHTML = '<span class="ttl">' + (on ? '⟦Suspend⟧ ' : '⟦Unsuspend⟧ ') + plural(n, 'card') + ' ⟦in⟧ ' + esc(whereLabel()) + '?</span><span class="sp"></span>' +
      '<button class="btn primary" id="allYes">' + ic(on ? 'pause' : 'play') + (on ? '⟦Suspend⟧ ' : '⟦Unsuspend⟧ ') + fmt(n) + '</button><button class="btn" id="allNo">⟦Cancel⟧</button>';
  } else {
    const c = D.counts.status;
    lh.className = 'listhead';
    if (S.lec && SL) { lh.innerHTML = slHeadHTML(c); return; }
    const uwUn = D.uw && D.counts.inS ? '<button class="btn primary" data-uwun>' + ic('play') + '⟦Unsuspend⟧ ' + fmt(D.counts.inS) + '</button>' : '';
    lh.innerHTML = '<div class="seg" role="tablist" aria-label="⟦Suspended or not⟧">' + [['all', '⟦All⟧', c.all], ['active', '⟦Active⟧', c.active], ['susp', '⟦Suspended⟧', c.susp]].map((s) =>
        '<button role="tab" aria-selected="' + (S.status === s[0]) + '" class="' + (S.status === s[0] ? 'on' : '') + '" data-status="' + s[0] + '">' + s[1] + '<span class="c" title="' + fmt(s[2]) + '">' + short(s[2]) + '</span></button>').join('') + '</div><span class="sp"></span>' + uwUn;
  }
}
function rowHTML(r) {
  const susp = r.st === 's';
  const tip = [r.uq ? '⟦Question⟧ ' + r.uq : '', susp ? '⟦Suspended⟧' : '', r.mk === 2 ? '⟦In-Class⟧' : '', r.tag ? r.tag.name + (r.more ? ' +' + r.more + ' ⟦tags⟧' : '') : '', r.ivl > 0 ? r.ivl + '⟦d interval⟧' : '', r.deck].filter(Boolean).join(' · ');
  const pills = (LOCK && lockHit(r) ? '<span class="lkhit" title="⟦Has the locked tag⟧">' + ic('check') + '</span>' : '') + (r.st === 'e' ? '<span class="lchip">⟦Leech⟧</span>' : '');
  const cols = isPhone() ? 0 : S.cols.length;
  return '<div class="row' + (r.ug ? ' ug' : '') + (r.uf ? ' uf' : '') + (r.ul ? ' ul' : '') + (SLP.size && SLP.has(SLG.get(r.id)) ? ' hl' : '') + (r.id === cur ? ' cur' : '') + (sel.has(r.id) ? ' sel' : '') + (susp ? ' susp' : '') + (r.mk ? ' mk' + r.mk : '') + '" data-id="' + r.id + '" role="option" aria-selected="' + sel.has(r.id) + '" title="' + esc(tip) + '">' +
    '<div class="q"><span class="tx">' + (r.q || '(empty)') + '</span>' + (r.flag ? '<span class="flag" title="⟦Flagged⟧">' + ic('flag') + '</span>' : '') + (cols ? pills : '') + '</div>' +
    (cols ? mcsHTML(r) : '<div class="rt">' + pills +
      (susp ? '<span class="due">' + (r.prev && r.prev !== 'n' ? '⟦was⟧ ' + ST1[r.prev].toLowerCase() : '') + '</span>' : '<span class="due ' + r.dueCls + '">' + esc(r.due) + '</span>') + (r.tag ? '<span class="tgl">· ' + esc(r.tag.name.replace(/^\*/, '')) + '</span>' : '') + '</div>') +
    '<button class="rs' + (susp ? ' on' : '') + '" data-rs="' + r.id + '" title="' + (susp ? '⟦Unsuspend⟧' : '⟦Suspend⟧') + '" aria-label="' + (susp ? '⟦Unsuspend⟧' : '⟦Suspend⟧') + ' ⟦card⟧">' + ic(susp ? 'play' : 'pause') + '</button></div>';
}
function mcsHTML(r) {
  return '<div class="mcs">' + S.cols.map((k) => { const c = COLS[k], v = c[3](r);
    return '<span' + (c[2] === 3 ? ' class="dc"' : c[2] === 2 ? ' class="w w2"' : c[2] ? ' class="w"' : '') + (v[1] ? ' title="' + esc(v[1]) + '"' : '') + '>' + v[0] + '</span>'; }).join('') + '</div>';
}
// the label row over the columns; a label sorts the list by it (the Tag label opens its menu)
let TSRC = null;
function syncCols() {
  const on = S.cols.length > 0 && !isPhone(), h = $('colHead');
  $('list').classList.toggle('cols', on);
  h.hidden = !on;
  if (!on) return;
  const lab = (k) => {
    const c = COLS[k], name = k === 'tag' && TSRC ? TSRC.name : HEAD[k] || c[0], cls = c[2] === 3 ? 'dc' : c[2] === 2 ? 'w w2' : c[2] ? 'w' : '';
    if (!c[1]) return '<span' + (cls ? ' class="' + cls + '"' : '') + '>' + esc(name) + '</span>';
    const act = S.sort === c[1], up = UP_SORTS.has(c[1]) !== S.rev;
    const attr = k === 'tag' ? ' data-tmenu="1" title="⟦Sort or change the tag⟧"' : ' data-csort="' + c[1] + '" title="⟦Sort by⟧ ' + esc(low(c[0])) + '"';
    return '<span class="' + cls + (act ? ' on' : '') + '"' + attr + '>' + esc(name) + (act ? ic(up ? 'up' : 'down') : '') + '</span>';
  };
  h.innerHTML = '<span>⟦Card⟧</span><div class="mcs">' + S.cols.map(lab).join('') + '</div><span></span>';
  padCols();
}
// the card gets the room: at rest only the first column peeks out at the right edge, fading out.
// A sideways swipe (or Shift + scroll wheel) pulls the columns out as far as your fingers go: the
// card narrows to about 60% of the list, then the rest scroll past, the last one again peeking out.
// On letting go they glide to a column's edge, or back to the peek. 0 = the peek, colG.E = open.
let colP = 0, colG = null, colRaf = 0, colAnim = 0;
function padCols() {
  if (isPhone()) return;
  const l = $('list'), h = $('colHead'), app = $('app');
  if (!h || h.hidden) return;
  const padr = 12 + l.offsetWidth - l.clientWidth;
  h.style.paddingRight = padr + 'px';
  app.style.setProperty('--padr', padr + 'px');
  const inner = l.clientWidth - 24, fixed = 20 + 24;
  const ws = S.cols.map(colW), all = ws.length, total = ws.reduce((a, w) => a + w, 0);
  // pulled out, the card keeps about 60% of the list, and never less than half
  const room = inner - fixed - Math.max(260, inner * 0.6), cap = inner - fixed - Math.max(220, inner * 0.5);
  // how much of a cut column shows: half of a text column; most of a right-aligned one, whose value sits at its right
  const txt = (i) => COLS[S.cols[i]][2] === 1 || COLS[S.cols[i]][2] === 2;
  const peek = (i) => txt(i) ? Math.round(ws[i] * 0.55) : ws[i] - 12;
  let bandX = total, max = 0;
  if (total > room) {
    // end where a column is cut so enough of it shows: right at the room's edge when that cuts a text
    // column well, otherwise at the nearest good cut that keeps the card at half the list or more
    const cuts = [];
    for (let i = 0, acc = 0; i < all; acc += ws[i], i++) {
      cuts.push(acc + peek(i));
      if (txt(i) && room - acc >= 40 && room - acc <= ws[i] - 24) cuts.push(Math.round(room));
    }
    const ok = cuts.filter((c) => c <= cap);
    bandX = (ok.length ? ok : [cuts[0]]).reduce((a, c) => Math.abs(c - room) < Math.abs(a - room) ? c : a);
    if (bandX >= total - 12) bandX = total;
    max = total - bandX;
  }
  let bandC = Math.min(bandX, peek(0)), E = bandX - bandC;
  if (E < 24) { bandC = bandX; E = 0; }
  const stops = [0];
  if (E) stops.push(E);
  for (let i = 1, x = 0; i < all; i++) { x += ws[i - 1]; const s = E + Math.min(max, x); if (!stops.includes(s)) stops.push(s); }
  if (!stops.includes(E + max)) stops.push(E + max);
  const old = colG;
  colG = { bandC, bandX, E, max, stops };
  if (old) colP = colP > old.E ? E + Math.min(max, colP - old.E) : (old.E ? colP * E / old.E : 0);
  app.classList.toggle('colscr', E + max > 0);
  applyColP();
}
function applyColP() {
  const g = colG, app = $('app');
  if (!g) return;
  colP = Math.max(0, Math.min(g.E + g.max, colP));
  const t = g.E ? Math.min(1, colP / g.E) : 1, x = Math.max(0, colP - g.E);
  app.style.setProperty('--bandw', (g.bandC + (g.bandX - g.bandC) * t).toFixed(1) + 'px');
  app.style.setProperty('--colx', x.toFixed(1));
  app.style.setProperty('--colml', x > 0.5 ? '24px' : '0px');
  app.style.setProperty('--colmr', colP < g.E + g.max - 0.5 ? '36px' : '0px');
}
// glide to a resting place; the motion always ends on its own
function animColP(to, ms) {
  cancelAnimationFrame(colAnim);
  const from = colP, t0 = performance.now();
  if (Math.abs(to - from) < 0.5 || matchMedia('(prefers-reduced-motion: reduce)').matches) { colP = to; applyColP(); return; }
  const step = (now) => {
    const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    colP = from + (to - from) * e; applyColP();
    if (k < 1) colAnim = requestAnimationFrame(step);
  };
  colAnim = requestAnimationFrame(step);
}
// re-measure when the list's width changes (window, side panels, or its scrollbar appearing)
if (window.ResizeObserver) new ResizeObserver(() => { padCols(); drawNear(); }).observe($('list'));
let swT = null, swP0 = 0, swDir = 0;
$('list').addEventListener('wheel', (e) => {
  if (!S.cols.length) return;
  const dx = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : (e.shiftKey ? e.deltaY : 0);
  if (!dx) return;
  e.preventDefault();
  const g = colG;
  if (!g || !(g.E + g.max)) return;
  if (!swT) { cancelAnimationFrame(colAnim); swP0 = colP; }
  clearTimeout(swT); swT = setTimeout(endSwipe, 160);
  swDir = Math.sign(dx);
  colP = Math.max(0, Math.min(g.E + g.max, colP + dx));
  if (!colRaf) colRaf = requestAnimationFrame(() => { colRaf = 0; applyColP(); });
}, { passive: false });
function endSwipe() {
  swT = null;
  const st = colG ? colG.stops : [0], p = colP;
  const near = st.reduce((a, s) => Math.abs(s - p) < Math.abs(a - p) ? s : a, st[0]);
  let to = near;
  if (Math.abs(near - p) > 6 && Math.abs(p - swP0) >= 24) {
    const fwd = swDir > 0 ? st.filter((s) => s > p).sort((a, b) => a - b)[0] : st.filter((s) => s < p).sort((a, b) => b - a)[0];
    if (fwd !== undefined) to = fwd;
  }
  animColP(to, 240);
}
// the Tag column's menu
function tmPopHTML() {
  let h = '';
  if (TSRC) h += '<button class="it' + (S.sort === 'tag' && !S.rev ? ' on' : '') + '" data-tsort="0"><span class="lbl">⟦Sort A to Z⟧</span></button>' +
    '<button class="it' + (S.sort === 'tag' && S.rev ? ' on' : '') + '" data-tsort="1"><span class="lbl">⟦Sort Z to A⟧</span></button><div class="sep"></div>';
  h += '<div class="cap">⟦Show the tag from⟧</div>' +
    '<button class="it src' + (!S.tsrc || !(TSRC && TSRC.pin) ? ' on' : '') + '" data-tsrc=""><span class="rd"></span><span class="lbl">⟦Tag you\'re browsing⟧</span></button>';
  if (S.tsrc && TSRC && TSRC.pin) h += '<button class="it src on" data-tsrc="' + esc(TSRC.key) + '"><span class="rd"></span><span class="lbl">' + esc(TSRC.name) + '</span></button>';
  return h + '<label class="find">' + ic('search') + '<input id="tmFind" placeholder="⟦Find any tag⟧" autocomplete="off"></label><div id="tmRes"></div>';
}
function tmResHTML(items) {
  if (!items.length) return '<div class="cap">⟦No tags match.⟧</div>';
  return items.map((t, i) => { const pp = t.path.slice(0, -1).join(' › ');
    return '<button class="it res' + (i === 0 ? ' kb' : '') + '" data-tsrc="' + esc(t.key) + '" title="' + esc(t.path.join(' › ')) + '"><span class="pp">' + (pp ? esc(pp) + ' › ' : '') + '</span><b>' + esc(t.path[t.path.length - 1]) + '</b><span class="n">' + short(t.n) + '</span></button>'; }).join('');
}
function openTm(anchor) {
  const p = $('tmPop'), r = anchor.getBoundingClientRect();
  closePops();
  p.innerHTML = tmPopHTML(); p.hidden = false;
  p.style.left = Math.max(8, Math.min(innerWidth - 308, r.left - 8)) + 'px';
  p.style.top = Math.min(r.bottom + 4, innerHeight - 200) + 'px';
  send('eb:tagfind:' + JSON.stringify({ q: '' }));
  setTimeout(() => { const f = $('tmFind'); if (f) f.focus(); }, 0);
}
let tmT = null;
document.addEventListener('input', (e) => {
  if (e.target.id !== 'tmFind') return;
  clearTimeout(tmT); tmT = setTimeout(() => send('eb:tagfind:' + JSON.stringify({ q: e.target.value })), 120);
});
function colPopHTML() {
  return '<div class="cap">⟦Show in the list⟧</div>' + Object.keys(COLS).map((k) => { const on = S.cols.includes(k);
    return '<button class="it' + (on ? ' on' : '') + '" data-col="' + k + '" role="menuitemcheckbox" aria-checked="' + on + '"><span class="ck">' + (on ? ic('check') : '') + '</span><span class="lbl">' + COLS[k][0] + '</span>' +
      (k === 'tag' ? '<span class="from" data-tmfrom="1" title="⟦Pick the tag⟧">' + esc(TSRC ? TSRC.name : '⟦Choose⟧') + ic('down') + '</span>' : '') + '</button>'; }).join('');
}
function moreHTML() {
  return D.total > D.rows.length ? '<div class="more" id="moreRow">' + fmt(D.rows.length) + ' ⟦of⟧ ' + fmt(D.total) + ' ⟦· loading more as you scroll⟧</div>' : '';
}
// one number typed (it could be "trisomy 21"): search as usual, and offer that UWorld question under the box
function uwSug(show) {
  const old = $('uwSug'); if (old) old.remove();
  const o = D && D.uwOne;
  if (!show || !o || !o.n || S.uw || S.q.trim() !== $('q').value.trim() || document.activeElement !== $('q')) return;
  document.querySelector('label.search').insertAdjacentHTML('beforeend', '<div class="uwsug" id="uwSug"><button type="button" data-uwpick>⟦UWorld question⟧ ' + esc(o.id) +
    '<span class="sub">' + plural(o.n, 'card') + '</span><kbd>↵</kbd></button></div>');
}
function uwPick() { uwSug(false); S.uw = true; setQ($('q').value, true); }

/* ---------- recent and saved searches ---------- */
// a search is everything that picks the cards: deck, text, tags, view and Active / Suspended
const SS = { recent: [], saved: [] };
(function () {
  const o = P.ss && typeof P.ss === 'object' ? P.ss : {}, ok = (x) => x && typeof x === 'object' && x.s && typeof x.s === 'object' && Array.isArray(x.lab);
  if (Array.isArray(o.recent)) SS.recent = o.recent.filter(ok).slice(0, 8);
  if (Array.isArray(o.saved)) SS.saved = o.saved.filter(ok).slice(0, 30);
})();
const SS_RECENT = 8, SS_SAVED = 30;
let ssTimer = null, ssHi = -1, ssSeq = 0, ssEdit = null;
function ssSpec() {
  return { deck: S.deck, view: S.view, tag: S.tag || null, more: S.more.map((m) => ({ key: m.key, not: !!m.not, or: !!m.or })),
    q: S.q.trim(), ai: !!(S.ai && S.q.trim()), status: S.status, uw: !!S.uw };
}
const ssKey = (s) => JSON.stringify([String(s.deck), s.view || 'all', s.tag || null, (s.more || []).map((m) => [m.key, !!m.not, !!m.or]), s.q || '', !!s.ai, s.status || 'all']);
const ssWorth = (s) => !!(s.q || s.tag || (s.more && s.more.length) || (s.view && s.view !== 'all'));
const ssCanSave = () => !!D && !S.sim && !S.lec && !S.set && ssWorth(ssSpec());
const ssFind = () => { const k = ssKey(ssSpec()); return SS.saved.findIndex((x) => ssKey(x.s) === k); };
const leafName = (k) => String(k).split('::').pop().replace(/_/g, ' ');
// how a search reads in the list: pieces of text, the joining words dimmed
function ssLabel() {
  const seg = [], add = (t, m) => seg.push([t, m ? 1 : 0]), sep = () => { if (seg.length) add(' · ', 1); };
  let icon = null;
  if (D.uw) { add('UWorld'); add(' · ' + plural(D.uw.ids.length, 'question'), 1); icon = 'hash'; }
  else if (S.q.trim()) { add(S.q.trim()); icon = S.ai ? 'spark' : 'search'; }
  if (S.view !== 'all') { const v = VIEWS.find((x) => x.id === S.view); if (v) { sep(); add(v.name); icon = icon || v.icon; } }
  const nm = {}; (D.ftags || []).forEach((t) => { nm[t.key] = t.name; });
  (D.tagPath || []).forEach((t) => { nm[t.key] = nm[t.key] || t.name; });
  const name = (k) => nm[k] || leafName(k), gs = fGroups(), outs = S.more.filter((m) => m.not);
  if (gs.length || outs.length) {
    sep(); let n = 0;
    gs.forEach((g) => { if (n++) add(' ⟦and⟧ ', 1); if (g.length > 1) add('('); g.forEach((k, j) => { if (j) add(' ⟦or⟧ ', 1); add(name(k)); }); if (g.length > 1) add(')'); });
    outs.forEach((m) => { if (n++) add(' ⟦and⟧ ', 1); add('⟦not⟧ ', 1); add(name(m.key)); });
    icon = icon || 'filter';
  }
  if (S.status !== 'all') { sep(); add(S.status === 'susp' ? '⟦Suspended⟧' : '⟦Active⟧'); }
  const dk = D.deckPath && D.deckPath.length ? D.deckPath[D.deckPath.length - 1].name : '⟦All decks⟧';
  return { seg, icon: icon || 'search', dk };
}
const ssText = (lab) => lab.map((x) => x[0]).join('');
const ssSegHTML = (lab) => lab.map((x) => x[1] ? '<em>' + esc(x[0]) + '</em>' : esc(x[0])).join('');
// note the search a moment after it settles, so each letter typed isn't kept
function ssNote() {
  clearTimeout(ssTimer);
  if (!D || D.error || S.sim || S.lec || S.set) return;
  const s = ssSpec(); if (!(s.q || s.tag || s.more.length)) return;     // a view alone is one click in the sidebar
  const lab = ssLabel();
  ssTimer = setTimeout(() => ssAdd(s, lab), 1500);
}
function ssAdd(s, lab) {
  const k = ssKey(s), now = Date.now(), top = SS.recent[0], bare = (x) => ssKey(Object.assign({}, x, { q: '' }));
  const list = SS.recent.filter((r) => ssKey(r.s) !== k);
  // the same search typed further (or trimmed back) within a minute: it replaces the one before
  if (top && list[0] === top && now - top.t < 60000 && !top.s.ai && !s.ai && top.s.q && s.q && bare(top.s) === bare(s) && (s.q.startsWith(top.s.q) || top.s.q.startsWith(s.q))) list.shift();
  list.unshift({ s, lab: lab.seg, ic: lab.icon, dk: lab.dk, t: now });
  SS.recent = list.slice(0, SS_RECENT); savePrefs();
}
function ssAgo(t) {
  const m = (Date.now() - t) / 60000;
  if (m < 1) return '⟦now|a moment ago⟧';
  if (m < 60) return Math.floor(m) + '⟦m|minutes⟧';
  const d0 = new Date(t), d1 = new Date(); d0.setHours(0, 0, 0, 0); d1.setHours(0, 0, 0, 0);
  const days = Math.round((d1 - d0) / 864e5);
  if (days === 0) return Math.floor(m / 60) + '⟦h|hours⟧';
  if (days === 1) return '⟦Yesterday⟧';
  return days < 60 ? days + '⟦d|days⟧' : Math.round(days / 30) + '⟦mo|months⟧';
}
const ssHere = (x) => String(x.s.deck) === String(S.deck);
function ssItem(x, kind, i) {
  const where = ssHere(x) ? '' : x.dk || '';
  const right = kind === 's' ? (where || '') : ssAgo(x.t);
  const acts = (kind === 'r' ? '<button type="button" data-sssave="' + i + '" title="⟦Save⟧">' + ic('bookmark') + '</button>' : '')
    + '<button type="button" data-ssdel="' + kind + i + '" title="⟦Remove⟧">' + ic('x') + '</button>';
  return '<div class="it' + (kind === 's' ? ' sv' : '') + '" data-ssopen="' + kind + i + '" title="' + esc((x.dk || '') + ' · ' + ssText(x.lab)) + '">'
    + ic(kind === 's' ? 'bookmark' : (ICONS[x.ic] ? x.ic : 'search')) + '<span class="t">' + (kind === 's' ? esc(x.name) : ssSegHTML(x.lab)) + '</span>'
    + '<span class="w"' + (kind === 's' ? ' data-sscnt="' + i + '"' : '') + '>' + esc(right) + '</span><span class="act">' + acts + '</span></div>';
}
// the list under an empty search box
function ssOpen(show) {
  const old = $('ssPop'); if (old) old.remove(); ssHi = -1;
  if (!show || $('q').value.trim() || $('uwSug') || document.activeElement !== $('q') || (!SS.saved.length && !SS.recent.length)) return;
  let h = '';
  if (SS.saved.length) h += '<div class="cap">⟦Saved⟧</div>' + SS.saved.map((x, i) => ssItem(x, 's', i)).join('');
  if (SS.saved.length && SS.recent.length) h += '<div class="sep"></div>';
  if (SS.recent.length) h += '<div class="cap">⟦Recent⟧</div>' + SS.recent.map((x, i) => ssItem(x, 'r', i)).join('');
  h += '<div class="foot"><span><kbd>↑</kbd><kbd>↓</kbd>⟦pick⟧</span><span><kbd>↵</kbd>⟦open⟧</span></div>';
  document.querySelector('label.search').insertAdjacentHTML('beforeend', '<div class="pop sspop" id="ssPop" role="listbox">' + h + '</div>');
  $('ssPop').addEventListener('mousedown', (e) => e.preventDefault());    // keep the box focused while picking
  // how many cards each saved search in this deck has now
  const specs = SS.saved.map((x, i) => Object.assign({ i }, x.s)).filter((s) => String(s.deck) === String(S.deck) && !s.ai);
  if (specs.length) send('eb:sscount:' + JSON.stringify({ seq: ++ssSeq, specs }));
}
function ssMove(d) {
  const its = [...document.querySelectorAll('#ssPop .it')]; if (!its.length) return;
  ssHi = ssHi < 0 ? (d > 0 ? 0 : its.length - 1) : (ssHi + d + its.length) % its.length;
  its.forEach((el, i) => el.classList.toggle('hi', i === ssHi));
  its[ssHi].scrollIntoView({ block: 'nearest' });
}
function ssGet(code) { const l = code[0] === 's' ? SS.saved : SS.recent; return l[+code.slice(1)]; }
function ssApply(s) {
  ssOpen(false); ssClose();
  const was = ranked();
  if (S.lec) closeLec();
  S.sim = null; S.set = null;
  if (String(s.deck) !== String(S.deck)) { S.deck = String(s.deck); S.tfind = ''; }
  S.view = VIEWS.some((v) => v.id === s.view) ? s.view : 'all';
  S.tag = s.tag || null;
  S.more = (Array.isArray(s.more) ? s.more : []).filter((m) => m && m.key).map((m) => ({ key: m.key, not: !!m.not, or: !!m.or && !m.not }));
  S.shut = []; S.status = ['all', 'active', 'susp'].includes(s.status) ? s.status : 'all';
  const ai = !!(s.ai && aiUsable());
  if (ai !== S.ai) { S.ai = ai; renderAI(); }
  edLeave(); sel.clear(); cur = null; curIdx = 0; C = null; confirmAll = null;
  $('q').value = s.q || ''; S.q = s.q || ''; S.uw = !!s.uw;
  $('q').blur();
  setQ(S.q, true, was); savePrefs();
}
function ssDel(code) {
  if (code[0] === 's') SS.saved.splice(+code.slice(1), 1); else SS.recent.splice(+code.slice(1), 1);
  savePrefs(); ssOpen(true); renderPath();
}
function ssSaveRecent(i) {
  const x = SS.recent[i]; if (!x) return;
  const k = ssKey(x.s);
  if (!SS.saved.some((y) => ssKey(y.s) === k)) SS.saved.push({ name: ssText(x.lab).slice(0, 60), s: x.s, lab: x.lab, ic: x.ic, dk: x.dk });
  SS.saved = SS.saved.slice(-SS_SAVED); savePrefs(); ssOpen(true); renderPath(); EB.toast('⟦Saved⟧');
}
function ssBtnHTML() {
  if (!ssCanSave()) return '';
  const on = ssFind() >= 0;
  return '<button class="ssbtn' + (on ? ' on' : '') + (ssEdit ? ' open' : '') + '" id="ssBtn" title="' + (on ? '⟦Rename or remove⟧' : '⟦Keep this search in the list under the search box⟧') + '">' + ic('bookmark') + (on ? '⟦Saved⟧' : '⟦Save search⟧') + '</button>';
}
// name a search to keep it
function ssSaveOpen() {
  ssClose();
  const b = $('ssBtn'); if (!b || !D) return;
  const i = ssFind(), lab = ssLabel();
  ssEdit = { i, s: ssSpec(), lab };
  const name = i >= 0 ? SS.saved[i].name : ssText(lab.seg).slice(0, 60);
  document.body.insertAdjacentHTML('beforeend', '<div class="sssave" id="ssSave"><div class="lab">⟦Name⟧</div><input id="ssName" maxlength="80" autocomplete="off" value="' + esc(name) + '">'
    + '<div class="what">' + esc(lab.dk) + ' · ' + ssSegHTML(lab.seg).replace(/<\/?em>/g, '') + '</div><div class="row2">'
    + (i >= 0 ? '<button class="btn ghost" id="ssRemove">⟦Remove⟧</button>' : '') + '<span class="sp"></span><button class="btn" id="ssCancel">⟦Cancel⟧</button><button class="btn primary" id="ssOk">⟦Save⟧</button></div></div>');
  const r = b.getBoundingClientRect(), p = $('ssSave');
  p.style.top = (r.bottom + 4) + 'px'; p.style.left = Math.max(8, Math.min(innerWidth - p.offsetWidth - 8, r.right - p.offsetWidth)) + 'px';
  b.classList.add('open');
  const n = $('ssName'); n.focus(); n.select();
}
function ssClose() { const p = $('ssSave'); if (p) p.remove(); ssEdit = null; const b = $('ssBtn'); if (b) b.classList.remove('open'); }
function ssSaveGo() {
  if (!ssEdit) return;
  const name = ($('ssName').value || '').trim() || ssText(ssEdit.lab.seg).slice(0, 60);
  const e = ssEdit, x = { name, s: e.s, lab: e.lab.seg, ic: e.lab.icon, dk: e.lab.dk };
  if (e.i >= 0 && SS.saved[e.i]) SS.saved[e.i] = x; else SS.saved.push(x);
  SS.saved = SS.saved.slice(-SS_SAVED);
  ssClose(); savePrefs(); renderPath(); EB.toast(e.i >= 0 ? '⟦Renamed⟧' : '⟦Saved⟧');
}
function ssRemoveGo() {
  if (!ssEdit) return;
  if (ssEdit.i >= 0) SS.saved.splice(ssEdit.i, 1);
  ssClose(); savePrefs(); renderPath(); EB.toast('⟦Removed⟧');
}
// The list is in blocks of BLK rows, and only the blocks near the screen hold their rows. The others
// are empty and keep their height, so a list of thousands scrolls like a short one.
const BLK = 25, NEAR = 1000;
let BLKS = [], blkAvg = 0;      // {el, hs: the markup of its rows as drawn (null: empty), h: its height in px}; a row's usual height
const blkRows = (i) => D.rows.slice(i * BLK, (i + 1) * BLK);
const blkH = (i) => BLKS[i].h || Math.round((blkAvg || (isPhone() ? 66 : 37)) * blkRows(i).length);
function rowEl(id) { return $('list').querySelector('.row[data-id="' + id + '"]'); }
function addBlks(from) {      // blocks for the rows from this one on (the last one may have been part full)
  const el = $('list'), b0 = Math.floor(from / BLK);
  BLKS.splice(b0).forEach((b) => b.el.remove());
  const f = document.createDocumentFragment();
  for (let i = b0; i * BLK < D.rows.length; i++) {
    const e = document.createElement('div'); e.className = 'blk'; e.setAttribute('role', 'presentation');
    BLKS.push({ el: e, hs: null, h: 0 }); e.style.height = blkH(i) + 'px'; f.appendChild(e);
  }
  el.appendChild(f);
}
function fillBlk(i) { const b = BLKS[i]; if (b.hs) return; b.hs = blkRows(i).map(rowHTML); b.el.innerHTML = b.hs.join(''); b.el.style.height = ''; }
function drawNear() {
  const el = $('list'), n = BLKS.length;
  if (!n) return;
  if (!el.clientHeight) { fillBlk(0); return; }
  for (let go = 0; go < 6; go++) {
    const top = el.getBoundingClientRect().top, bot = top + el.clientHeight, box = (i) => BLKS[i].el.getBoundingClientRect();
    let lo = 0, hi = n - 1;      // the first block that reaches the area near the screen
    while (lo < hi) { const m = (lo + hi) >> 1; if (box(m).bottom < top - NEAR) lo = m + 1; else hi = m; }
    let end = lo;
    while (end < n - 1 && box(end).bottom < bot + NEAR) end++;
    const add = [];
    for (let i = lo; i <= end; i++) if (!BLKS[i].hs) { const r = box(i); add.push([i, r.height, r.bottom <= top]); }
    if (!add.length) {
      // empty the ones well out of the way (not one next to them: a small scroll back would redraw it)
      const out = [];
      BLKS.forEach((b, i) => { if (b.hs && (i < lo - 1 || i > end + 1)) out.push([b, b.el.getBoundingClientRect().height]); });
      out.forEach(([b, h]) => { b.h = h; b.hs = null; b.el.style.height = h + 'px'; b.el.textContent = ''; });
      return;
    }
    add.forEach((x) => fillBlk(x[0]));
    let shift = 0;      // rows above the screen turned out taller or shorter than expected: keep the place
    add.forEach(([i, h0, above]) => { const h = box(i).height; BLKS[i].h = h; blkAvg = h / blkRows(i).length; if (above) shift += h - h0; });
    if (Math.abs(shift) >= 1) el.scrollTop += shift;
  }
}
function showRow(id, where) {      // scroll to a card, drawing it first if it isn't on the page
  let r = rowEl(id);
  if (!r) {
    const i = D ? D.rows.findIndex((x) => x.id === id) : -1;
    if (i < 0 || !BLKS[Math.floor(i / BLK)]) return;
    fillBlk(Math.floor(i / BLK)); r = rowEl(id);
  }
  if (r) { r.scrollIntoView({ block: where }); drawNear(); }
}
function redrawRows() {      // the rows on the page again, touching only the ones that changed
  BLKS.forEach((b, i) => {
    if (!b.hs) return;
    const hs = blkRows(i).map(rowHTML), els = b.el.children;
    if (hs.length !== b.hs.length) { b.hs = hs; b.el.innerHTML = hs.join(''); return; }
    for (let k = 0; k < hs.length; k++) if (hs[k] !== b.hs[k]) els[k].outerHTML = hs[k];
    b.hs = hs;
  });
}
function renderRows(keep) {
  const el = $('list'), top = el.scrollTop;
  el.classList.toggle('uwl', !!D.uw);
  let h = D.error ? '<div class="err">⟦Anki couldn\'t read that search:⟧ ' + esc(D.error) + '</div>' : '';
  if (D.aiError) h += '<div class="err">' + esc(D.aiError) + '</div>';
  if (D.uw && D.uw.miss.length) h += '<div class="uwmiss"><span><b>⟦No cards⟧' + (S.deck !== 'all' ? ' ⟦in this deck⟧' : '') + ' ⟦for⟧ ' + plural(D.uw.miss.length, 'question') + ':</b> <span class="ids">' +
    esc(D.uw.miss.join(', ')) + '</span></span><span class="sp"></span><button data-uwcopy>⟦Copy IDs⟧</button></div>';
  if (!D.rows.length) {
    BLKS = [];
    el.innerHTML = h + '<div class="empty"><div>' + (S.status === 'susp' ? '⟦No suspended cards here.⟧' : S.status === 'active' ? '⟦Every card here is suspended.⟧' : '⟦No cards match.⟧') + '</div><button class="btn" id="clearAll">⟦Clear filters⟧</button></div>';
    return;
  }
  // a refresh after a change usually leaves the list as long as it was: redraw only what differs
  if (keep && !h && BLKS.length === Math.ceil(D.rows.length / BLK) && el.firstElementChild === BLKS[0].el) {
    redrawRows();
    const more = $('moreRow'); if (more) more.remove();
    el.insertAdjacentHTML('beforeend', moreHTML());
  } else {
    const hts = keep ? BLKS.map((b) => b.hs ? b.el.getBoundingClientRect().height : b.h) : [];
    BLKS = [];
    el.innerHTML = h; addBlks(0);
    BLKS.forEach((b, i) => { if (hts[i] && blkRows(i).length === BLK) { b.h = hts[i]; b.el.style.height = hts[i] + 'px'; } });
    el.insertAdjacentHTML('beforeend', moreHTML());
    el.scrollTop = keep ? top : 0;
  }
  drawNear();
  maybeLoadMore();
}
function maybeLoadMore() {
  const el = $('list');
  if (!D || D.partial || loadingMore || D.rows.length >= D.total) return;
  if (el.scrollTop + el.clientHeight < el.scrollHeight - 900) return;
  loadingMore = true;
  send('eb:rows:' + JSON.stringify({ seq, offset: D.rows.length }));
}
function updateSel() {
  const multi = sel.size > 1;
  $('list').classList.toggle('multi', multi);
  $('list').querySelectorAll('.row').forEach((el) => {
    const id = +el.dataset.id, s = sel.has(id);
    el.classList.toggle('sel', s); el.classList.toggle('cur', id === cur);
    el.setAttribute('aria-selected', s);
  });
  renderSugg();
}
function pvIcon(id, icon, tip, on) {
  return '<button class="ib' + (on ? ' on' : '') + '" id="' + id + '" title="' + tip + '" aria-label="' + tip + '">' + ic(icon) + '</button>';
}
// Similar: cards like this one (from the preview, the M key or the right-click menu)
function simGo(id) {
  if (id == null) return;
  const t = document.createElement('div');
  const row = D && D.rows.find((r) => r.id === id);
  t.innerHTML = C && C.id === id ? C.front : (row ? row.q || '' : '');
  if (S.lec) closeLec();
  // the whole deck, not just the tags or view in use; clearing Similar brings them back
  const prev = S.sim ? S.sim.prev : { tag: S.tag, more: S.more, shut: S.shut, view: S.view, status: S.status, set: S.set };
  S.set = null;
  S.sim = { cid: id, label: (t.textContent || '').replace(/\s+/g, ' ').trim() || '⟦this card⟧', prev };
  S.tag = null; S.more = []; S.shut = []; S.view = 'all'; S.status = 'all';
  $('q').value = ''; S.q = ''; S.sort = 'rel'; S.limit = 1000; confirmAll = null; ask();
}
// clearing Similar: back to the filters from before, unless others were picked since
function simClear() {
  const p = S.sim && S.sim.prev;
  S.sim = null;
  if (p && !S.tag && !S.more.length && S.view === 'all' && S.status === 'all') {
    S.tag = p.tag; S.more = p.more || []; S.shut = p.shut || []; S.view = p.view || 'all'; S.status = p.status || 'all'; S.set = p.set || null;
  }
}
// a list of cards opened from elsewhere in Elemental (missed cards, a day's cards)
function setGo(o) {
  if (editing) edClose(); edLeave(); tutEnd(); closePops(); ctxClose();
  if (S.lec) closeLec();
  const was = S.set || (S.sim && S.sim.prev.set), from = S.sim ? S.sim.prev : S;
  const prev = was ? was.prev : { deck: S.deck, tag: from.tag, more: from.more, shut: from.shut, view: from.view, status: from.status, q: S.sim ? '' : S.q };
  S.sim = null; S.set = { key: o.key, label: o.label, deck: o.deck, at: o.at, ordered: o.ordered, go: true, prev };
  if (S.deck !== o.deck) { S.deck = o.deck; S.tfind = ''; }
  S.tag = null; S.more = []; S.shut = []; S.view = 'all'; S.status = 'all'; S.q = ''; $('q').value = ''; S.uw = false;
  S.sort = o.ordered ? 'rel' : S.baseSort; confirmAll = null; sel.clear(); curIdx = 0; C = null; cur = o.focus || null; if (cur) sel.add(cur);
  ask();
}
// closing it: back to the deck, search and filters from before, unless others were picked since
function setClear() {
  const s = S.set, p = s.prev, same = S.deck === s.deck && !S.tag && !S.more.length && S.view === 'all' && S.status === 'all';
  S.set = null;
  if (same) { S.deck = p.deck; S.tag = p.tag; S.more = p.more || []; S.shut = p.shut || []; S.view = p.view || 'all'; S.status = p.status || 'all'; S.q = p.q || ''; $('q').value = S.q; }
  S.sort = ranked() ? 'rel' : S.sort === 'rel' ? S.baseSort : S.sort;
}
function fitPvHead() {
  const hd = $('preview').querySelector('.pv-head.top');
  if (!hd) return;
  hd.classList.remove('t1', 't2', 't3');
  for (const t of ['t1', 't2', 't3']) { if (hd.scrollWidth <= hd.clientWidth) break; hd.classList.add(t); }
}
if (window.ResizeObserver) new ResizeObserver(() => fitPvHead()).observe($('preview'));
function renderPreview() {
  syncCardBars();
  const p = $('preview');
  if (!D) { p.innerHTML = '<div class="empty">⟦Loading…⟧</div>'; return; }
  if (cur == null) { p.innerHTML = '<div class="empty">⟦Pick a card to see it here.⟧</div>'; return; }
  if (!C || C.id !== cur) { const top = p.querySelector('.face'); if (!top) p.innerHTML = '<div class="empty">⟦Loading…⟧</div>'; return; }
  const c = C, susp = c.st === 's', s = c.stats;
  const keepEd = editing && editing.nid === c.nid && $('edBox');
  let h = '<div class="pv-head top"><span class="pill' + (susp ? ' susp' : c.st === 'e' ? ' leech' : '') + '">' + ST1[c.st] + (c.prev && c.prev !== 'n' ? ' <span class="sub">⟦was⟧ ' + ST1[c.prev].toLowerCase() + '</span>' : '') + '</span>' + (c.flag ? '<span class="pill fl" style="color:var(--bad)" title="⟦Flagged⟧">' + ic('flag') + '<span class="lbl">⟦Flagged⟧</span></span>' : '') + '<span class="grow"></span><span class="ibs">' + pvIcon('editBtn', 'out', '⟦Open in Anki (E)⟧') + pvIcon('simBtn', 'sim', '⟦Similar cards (M)⟧') + pvIcon('flagBtn', 'flag', c.flag ? '⟦Unflag (F)⟧' : '⟦Flag (F)⟧', c.flag) + pvIcon('resetBtn', 'reset', '⟦Reset⟧') + '</span><button class="btn" id="pvSusp" title="' + (susp ? '⟦Unsuspend⟧' : '⟦Suspend⟧') + ' (S)">' + ic(susp ? 'play' : 'pause') + '<span class="lbl">' + (susp ? '⟦Unsuspend⟧' : '⟦Suspend⟧') + '</span></button></div>';
  h += '<div class="pv-head"><span class="deck">' + esc(c.deck.split('::').join(' › ')) + '</span></div>';
  h += lecBoxHTML(c);
  const head = h; h = '';
  if (editing && editing.nid === c.nid) h += editorHTML(c);
  else {
  h += '<div class="face' + (susp ? ' susp' : '') + '"><button class="mini edgo" id="edOpen" title="⟦Edit fields (or double-click the card)⟧">' + ic('edit') + '⟦Edit⟧</button><div class="fld"><span class="k">⟦Front⟧</span><div class="front">' + c.front + '</div></div><div class="rule"></div>' +
    (c.cloze ? '' : '<div class="fld"><span class="k">⟦Back⟧</span><div class="ans">' + (c.back || '<span style="color:var(--fg3);font-weight:400">⟦Empty⟧</span>') + '</div></div><div class="rule"></div>') +
    '<div class="fld"><span class="k">⟦Extra⟧</span><div class="extra">' + (c.extra || '<span style="color:var(--fg3)">⟦Empty⟧</span>') + '</div></div></div>';
  if (c.others.length) h += '<details class="others"><summary>' + c.others.length + ' ' + (c.others.length === 1 ? '⟦more field⟧' : '⟦more fields⟧') + ': ' + esc(c.others.map((o) => o[0]).join(', ')) + '</summary>' + c.others.map((o) => '<div class="fld"><span class="k">' + esc(o[0]) + '</span><div>' + o[1] + '</div></div>').join('') + '</details>';
  }
  const face = h; h = '';
  h += '<div class="stats"><div class="stat"><div class="k">⟦Recall⟧</div><div class="v">' + (s.recall == null ? '–' : s.recall + '%') + '</div></div><div class="stat"><div class="k">⟦Stability⟧</div><div class="v">' + (s.stab == null ? '–' : s.stab + '⟦d|days⟧') + '</div></div><div class="stat"><div class="k">⟦Next|review date⟧</div><div class="v">' + esc(s.next || '–') + '</div></div><div class="stat"><div class="k">⟦Reviews⟧</div><div class="v">' + fmt(s.reviews) + (s.lapses ? ' <span style="color:var(--fg3);font-weight:400">· ' + s.lapses + ' ⟦lapses⟧</span>' : '') + '</div></div></div>';
  h += '<div class="sect"><span class="k">⟦Recent reviews⟧</span>' + (c.hist.length ? '<div class="hist">' + c.hist.map((x) => '<i style="height:' + (x ? 18 : 10) + 'px;background:' + (x ? 'var(--st-y)' : 'var(--bad)') + '" title="' + (x ? '⟦Remembered⟧' : '⟦Forgot⟧') + '"></i>').join('') + '</div>' : '<span class="hint" style="padding:0">⟦Not studied yet⟧</span>') + '</div>';
  if (c.tags.length) h += ptagHTML(c);
  if (confirmReset) h += '<div class="confirm"><div>⟦Reset this card to new? Its review history is kept, but it starts over.⟧</div><div class="actions"><button class="btn danger" id="resetYes">⟦Reset card⟧</button><button class="btn" id="resetNo">⟦Keep it⟧</button></div></div>';
  if (keepEd) { $('pvA').innerHTML = head; $('pvB').innerHTML = h; fitPvHead(); renderSugg(); return; }
  const top = p.scrollTop;
  const dock = INIT.aiTags ? '<div id="sugg" class="sgdock">' + suggHTML() + '</div>' : '';
  p.innerHTML = '<div id="pvA" class="pvpart">' + head + '</div>' + dock + face + '<div id="pvB" class="pvpart">' + h + '</div>';
  fitPvHead();
  p.scrollTop = top;
}

// the tag suggestions' buttons, in the card panel or (inside inG) the slides' Tag popover
function sgClick(q) {
  if (q('#sgOn')) { SMPOP = SMPOP === cur ? null : cur; DD = null; renderSugg(); return true; }
  if (q('#sgChange') || q('#sgChange2')) { PICK = cur; SMPOP = null; SGMSG = ''; renderSugg(); return true; }
  if (q('#sgClose')) { PICK = null; DD = null; renderSugg(); return true; }
  if (q('#sgGo')) { SGMSG = ''; DD = null; if (EDIT && EDIT.cid === cur) { EDIT = null; if (tagPath().src === 'sugg') { renderSugg(); return true; } } suggWait(); askSugg(true); return true; }
  if (q('#sgNext') && SG && SG.state === 'ok') { (SKIP[cur] = SKIP[cur] || []).push(canon(SG.path || [])); DD = null; suggWait(); askSugg(true); return true; }
  if (q('#sgSub')) { const P = tagPath(); PICK = cur; SMPOP = null; EDIT = { cid: cur, path: P.path.slice() }; DD = null; ddOpen(P.path.length); return true; }
  if (q('#sgSetup')) { hideTP(); G = null; aiOpen(); return true; }
  if (q('[data-dd]')) { ddOpen(+q('[data-dd]').dataset.dd); return true; }
  if (q('[data-ddpick]')) { ddSet(DD.lv, JSON.parse(q('[data-ddpick]').dataset.ddpick)); return true; }
  if (q('[data-ddclear]')) { ddSet(+q('[data-ddclear]').dataset.ddclear, null); return true; }
  if (q('#sgLock')) { lockToggle(); return true; }
  if (q('#sgReset')) { delete SKIP[cur]; suggWait(); askSugg(true); return true; }
  if (q('#sgTag') || q('#sgIn')) { tagNow(!!q('#sgIn')); return true; }
  return false;
}
/* ---------- lecture slides ---------- */
function slPopHTML() {
  let h = '<h4>' + ic('slides') + '⟦Search by file⟧</h4>';
  if (SLBUSY && SLBUSY.text) h += '<div class="drop busy"><b>' + esc(SLBUSY.text) + '</b>' + '⟦This takes a moment the first time.⟧</div>';
  else h += '<div class="drop"><b>⟦Drop a file here⟧</b>⟦PDF or PowerPoint⟧<br><button class="btn primary" id="slPick">⟦Choose file⟧</button></div>';
  if (SLBUSY && SLBUSY.error) h += '<div class="slerr">' + esc(SLBUSY.error) + '</div>';
  if (SLREC.length) h += '<div class="rk">⟦Recent⟧</div>' + SLREC.map((r) => '<div class="rec" data-slrec="' + esc(r.key) + '" role="button"><span class="nm" style="color:var(--fg);font-size:12.5px">' + esc(r.name) + '</span><span>' + plural(r.slides, 'page') + '</span><button class="x" data-slforget="' + esc(r.key) + '" title="⟦Remove from Recent⟧" aria-label="⟦Remove from Recent⟧">' + ic('x') + '</button></div>').join('');
  return h + '<div class="meta">⟦Read on this computer with AI search.⟧</div>';
}
function slInfoHTML() {
  const step = (n, t, d) => '<div class="step"><span class="n">' + n + '</span><b>' + t + '</b><div class="d">' + d + '</div></div>';
  return '<h4>' + ic('slides') + '⟦Search by file⟧</h4><div class="steps">' +
    step(1, '⟦Reading⟧', '⟦Each page’s text, and the speaker notes in PowerPoint, go through your AI search model, the same way a search does.⟧') +
    step(2, '⟦Matching⟧', '⟦Every card is scored against each page. A card is kept if it scores well above that page’s average across your collection, up to 10 per page. Each card is listed under its best page.⟧') +
    step(3, '⟦Broad to Strict⟧', '⟦Sets how far above average a card has to score.⟧') +
    (smartTag() ? step(4, '⟦Tagging⟧', '⟦Suggests the tag most of the file’s cards point to.⟧') : '') +
    '</div><p class="tip">⟦Wordy pages match best. Pages that are mostly images find fewer cards.⟧</p>';
}
// shown while the info button is hovered or focused
function slInfoShow(btn) {
  const p = $('slInfo');
  if (!p.hidden && p._b === btn) return;
  p.innerHTML = slInfoHTML(); p.hidden = false; p._b = btn;
  const r = btn.getBoundingClientRect(), w = p.offsetWidth, top = r.bottom + 6, left = r.right - w;
  p.style.top = Math.round(Math.max(8, top)) + 'px';
  p.style.left = Math.round(Math.max(8, Math.min(innerWidth - w - 8, left))) + 'px';
}
function slInfoHide() { const p = $('slInfo'); if (p && !p.hidden) { p.hidden = true; p._b = null; } }
document.addEventListener('mouseover', (e) => { const b = e.target.closest ? e.target.closest('#slInfoBtn') : null; if (b) slInfoShow(b); else slInfoHide(); });
document.documentElement.addEventListener('mouseleave', slInfoHide);
document.addEventListener('focusin', (e) => { const b = e.target.closest ? e.target.closest('#slInfoBtn') : null; if (b) slInfoShow(b); else slInfoHide(); });
function slSel() { return SLP.size && D ? D.rows.filter((r) => SLP.has(SLG.get(r.id))) : null; }
function slHeadHTML(c) {
  const rs = slSel(), on = rs ? rs.filter((r) => r.st !== 's') : null, off = rs ? rs.filter((r) => r.st === 's') : null;
  let h = '<div class="seg" role="tablist" aria-label="⟦Suspended or not⟧">' + [['all', '⟦All⟧', c.all], ['active', '⟦Active⟧', c.active], ['susp', '⟦Suspended⟧', c.susp]].map((s) =>
      '<button role="tab" aria-selected="' + (S.status === s[0]) + '" class="' + (S.status === s[0] ? 'on' : '') + '" data-status="' + s[0] + '">' + s[1] + '<span class="c" title="' + fmt(s[2]) + '">' + short(s[2]) + '</span></button>').join('') + '</div>';
  h += '<span class="sp"></span>';
  if (rs) {
    if (off.length) h += '<button class="btn" data-slsusp="off">' + ic('play') + '⟦Unsuspend⟧ ' + off.length + '</button>';
    if (on.length) h += '<button class="btn" data-slsusp="on">' + ic('pause') + '⟦Suspend⟧ ' + on.length + '</button>';
  }
  if (rs && !rs.length) h += '<span class="slnone">⟦No cards at this strictness⟧</span>';
  const n = rs ? rs.length : D.rows.length;
  if (n) h += '<div class="wrap"><button class="btn" id="slTag">' + ic('tag') + (rs ? '⟦Tag⟧ ' + n : '⟦Tag all⟧') + '</button><div class="pop right" id="tagPop" hidden></div></div>';
  return h;
}
function renderStrip() {
  const el = $('slStrip');
  if (!(S.lec && SL && D)) { el.hidden = true; el.innerHTML = ''; $('list').classList.remove('dimo'); return; }
  const cnt = SL.groups.map(() => 0);
  D.rows.forEach((r) => { const k = SLG.get(r.id); if (k != null) cnt[k]++; });
  const curK = cur != null ? SLG.get(cur) : undefined;
  el.innerHTML = '<div class="slall' + (SLP.size ? '' : ' on') + '" data-slide="-1" role="button">⟦All pages⟧<span>' + plural(D.rows.length, 'card') + '</span></div>' +
    SL.groups.map((g, k) => '<button class="slt' + (SLP.has(k) ? ' on' : '') + (k === curK && !SLP.has(k) ? ' cur' : '') + (cnt[k] ? '' : ' none') + '" data-slide="' + k + '" title="⟦Page⟧ ' + g.page + '">' +
      (g.img ? '<img src="' + g.img + '" alt="⟦Page⟧ ' + g.page + '">' : '<div class="tx">' + esc(g.text.slice(0, 80)) + '</div>') +
      '<div class="m">' + plural(cnt[k], 'card') + '</div></button>').join('');
  el.hidden = false;
  $('list').classList.toggle('dimo', SLP.size > 0);
  const t = el.querySelector('.slt.on') || el.querySelector('.slt.cur');
  if (t) { const L = t.offsetLeft - el.offsetLeft, R = L + t.offsetWidth; if (L < el.scrollLeft || R > el.scrollLeft + el.clientWidth) el.scrollLeft = L - 40; }
}
// the picked slides' cards are highlighted and the rest fade
function applySL() {
  confirmAll = null; G = null; hideTP();
  redrawRows();
  renderStrip(); renderHead();
}
// pick a slide (⌘ or Shift adds or removes one); the first of its cards opens
function pickSlide(k, add) {
  if (k < 0) SLP = new Set();
  else if (add) { if (SLP.has(k)) SLP.delete(k); else SLP.add(k); }
  else SLP = SLP.size === 1 && SLP.has(k) ? new Set() : new Set([k]);
  applySL();
  if (k >= 0 && SLP.has(k)) { const r = D.rows.find((x) => SLG.get(x.id) === k); if (r) setCur(r.id); }
}
// picking faded cards picks their slides too: a click moves to the card's slide, Shift or ⌘ adds it
function followSel(add) {
  if (!(S.lec && SL) || !SLP.size) return;
  const ks = [...sel].map((id) => SLG.get(id)).filter((k) => k != null);
  if (!ks.length || ks.every((k) => SLP.has(k))) return;
  if (add) ks.forEach((k) => SLP.add(k)); else SLP = new Set(ks);
  applySL();
}
function lecBoxHTML(c) {
  if (!(S.lec && SL)) return '';
  const k = SLG.get(c.id); if (k == null) return '';
  const g = SL.groups[k], key = SL.key + ':' + g.i;
  let body;
  if (SL.kind === 'pdf') {
    if (!PICS[key]) send('eb:slides:' + JSON.stringify({ act: 'pic', i: g.i }));
    if (!HLS[key + ':' + c.id]) send('eb:slides:' + JSON.stringify({ act: 'hl', i: g.i, cid: c.id }));
    body = '<div class="lecpic"><img id="lecImg" data-k="' + esc(key) + '" data-hl="' + esc(key + ':' + c.id) + '" src="' + (PICS[key] || g.img || '') + '" alt="⟦Page⟧ ' + g.page + '"><div class="lechl" id="lecHL"></div></div>';
  } else body = '<div class="tt">' + esc(g.text) + '…</div>';
  return '<div class="lecbox"><div class="k">' + ic('slides') + '⟦Matched page⟧ ' + g.page + '</div>' + body + '</div>';
}
// the line(s) the card is about, drawn over the page where the picture shows it (it keeps its shape, top-aligned)
function drawHL() {
  const img = $('lecImg'), box = $('lecHL');
  if (!img || !box) return;
  const bx = HLS[img.dataset.hl];
  if (!bx || !bx.length || !img.naturalWidth) { box.innerHTML = ''; return; }
  const W = img.clientWidth, H = img.clientHeight, k = Math.min(W / img.naturalWidth, H / img.naturalHeight);
  const cw = img.naturalWidth * k, ch = img.naturalHeight * k;
  Object.assign(box.style, { left: (img.offsetLeft + (W - cw) / 2) + 'px', top: img.offsetTop + 'px', width: cw + 'px', height: ch + 'px' });
  const html = bx.map((b) => '<i style="left:' + (b[0] * 100) + '%;top:' + (b[1] * 100) + '%;width:' + (b[2] * 100) + '%;height:' + (b[3] * 100) + '%"></i>').join('');
  if (box.dataset.k !== img.dataset.hl || box.innerHTML !== html) { box.innerHTML = html; box.dataset.k = img.dataset.hl; }
}
document.addEventListener('load', (e) => { if (e.target && e.target.id === 'lecImg') drawHL(); }, true);
window.addEventListener('resize', drawHL);
function closeLec() {
  const was = ranked();
  S.lec = null; SL = null; SLP = new Set(); SLG = new Map(); G = null;
  send('eb:slides:' + JSON.stringify({ act: 'clear' }));
  if (was && !ranked() && S.sort === 'rel') S.sort = S.baseSort;
  renderStrip();
}
// the strictness slider: the list follows once it's let go (or after each arrow key)
document.addEventListener('input', (e) => { const t = e.target; if (t.id === 'slZ') t.style.setProperty('--p', Math.round((t.value - t.min) / (t.max - t.min) * 100) + '%'); });
document.addEventListener('change', (e) => { if (e.target.id === 'slZ' && SL) send('eb:slides:' + JSON.stringify({ act: 'z', v: +e.target.value })); });
$('slStrip').addEventListener('wheel', (e) => {     // a mouse wheel scrolls the strip sideways
  const el = e.currentTarget;
  if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { el.scrollLeft += e.deltaY; e.preventDefault(); }
}, { passive: false });

/* ---------- the card's tags, grouped: the suggestions' set, AnKing, the rest ---------- */
const TG = [['sm', INIT.tagBase ? INIT.tagBase.split('::').pop().replace(/[-_]+/g, ' ') : '⟦Tagged⟧'], ['ak', 'AnKing'], ['o', '⟦Other⟧']];
const tgOpen = (g) => (g in S.tgOpen ? !!S.tgOpen[g] : g === 'sm');
const smTags = (c) => (c && c.tags ? c.tags.filter((t) => t.grp === 'sm') : []);
function tagRow(t) {
  const k = t.keys.length ? t.keys[t.keys.length - 1] : '';
  return '<button class="it"' + (k ? ' data-tag="' + esc(k) + '" data-anc="' + esc(JSON.stringify(t.keys.slice(0, -1))) + '"' : ' disabled') + '>' + dotHTML(t.color) + '<span>' + (t.path.length > 1 ? '<span class="sub">' + esc(t.path.slice(0, -1).join(' › ')) + ' › </span>' : '') + esc(t.path[t.path.length - 1]) + (t.id ? ' <span class="uw">' + esc(t.id) + '</span>' : '') + '</span></button>';
}
function smRows(list) {
  const leaf = (t) => t.path[t.path.length - 1], seen = {};
  list.forEach((t) => { seen[leaf(t)] = (seen[leaf(t)] || 0) + 1; });
  return list.map((t) => {
    const k = t.keys.length ? t.keys[t.keys.length - 1] : '', p = t.path.slice(t.depth).map(disp), up = p.length > 1 && seen[leaf(t)] > 1 ? p[p.length - 2] : '';
    return '<div class="smrow"><button class="it"' + (k ? ' data-tag="' + esc(k) + '" data-anc="' + esc(JSON.stringify(t.keys.slice(0, -1))) + '"' : ' disabled') + ' title="' + esc(p.join(' › ')) + '">' + dotHTML(t.color) +
      '<span class="lbl">' + (up ? '<span class="sub">' + esc(up) + ' › </span>' : '') + esc(p[p.length - 1]) + '</span>' + (t.inc ? '<span class="icchip">⟦In-Class⟧</span>' : '') + '</button>' +
      '<span class="smact">' + (t.inc || !TCC ? '' : '<button class="smb" data-tagin="' + esc(t.raw) + '" title="⟦Make In-Class⟧">⟦+ In-Class⟧</button>') +
      '<button class="smb x" data-tagrm="' + esc(t.raw) + '" title="⟦Remove from this card⟧" aria-label="⟦Remove⟧">' + ic('x') + '</button></span></div>';
  }).join('');
}
function ptagHTML(c) {
  const groups = TG.map(([g, name]) => [g, name, c.tags.filter((t) => (t.grp || 'o') === g)]).filter((x) => x[2].length);
  const body = groups.length === 1 && groups[0][0] !== 'sm' ? groups[0][2].map(tagRow).join('')
    : groups.map(([g, name, list]) => '<details class="ptg" data-tg="' + g + '"' + (tgOpen(g) ? ' open' : '') + '><summary>' + ic('right') + '<span class="nm">' + name + '</span><span class="n">' + list.length + '</span></summary><div class="ptags">' +
      (g === 'sm' ? smRows(list) : list.map(tagRow).join('')) + '</div></details>').join('');
  return '<details class="ptagbox" id="ptagBox"' + (S.tagsOpen ? ' open' : '') + '><summary>' + ic('right') + '<span class="k">⟦Tags⟧</span><span class="n">' + c.tags.length + '</span></summary><div class="ptags tgs">' + body + '</div></details>';
}
function showSmTags() {
  const box = $('ptagBox'); if (!box) return;
  S.tgOpen.sm = 1; S.tagsOpen = true; box.open = true;
  const g = box.querySelector('[data-tg="sm"]'); if (g) g.open = true;
  savePrefs(); (g || box).scrollIntoView({ block: 'nearest' });
}

/* ---------- tag suggestions: the suggested tag, the level menus (any depth), and the lock ---------- */
const disp = (s) => String(s || '').replace(/[-_]+/g, ' ').replace(/\s+/g, ' ').trim();   // names read with spaces; tags keep their dashes and underscores
const tnorm = (s) => String(s || '').trim().replace(/\s+/g, '-').toLowerCase();
const pkey = (p) => p.map(tnorm).join('::');
let LIDX = null;        // LECT by key, and the keys that have subtags
function lidx() {
  if (!LECT) return null;
  if (!LIDX) { const by = new Map(), kids = new Set(); LECT.forEach((p) => { by.set(pkey(p), p); if (p.length > 1) kids.add(pkey(p.slice(0, -1))); }); LIDX = { by, kids }; }
  return LIDX;
}
function canon(path) {               // a suggestion's names, spelled as the tags spell them
  const X = lidx(); if (!X) return path.slice();
  return path.map((v, i) => { const hit = X.by.get(pkey(path.slice(0, i + 1))); return hit ? hit[i] : v; });
}
const isLeaf = (path) => { const X = lidx(); return path.length > 0 && (!X || !X.kids.has(pkey(path))); };
// the tag shown for the card in the panel
function tagPath() {
  if (EDIT && EDIT.cid === cur) return { path: EDIT.path, src: 'edit' };
  const K = LOCK || [];
  if (LOCK && isLeaf(LOCK)) return { path: LOCK, src: 'lock' };
  const g = SG && SG.cid === cur && SG.state === 'ok' ? SG : null;
  if (g) {
    const c = canon(g.path || []);
    if (K.every((v, i) => tnorm(c[i]) === tnorm(v))) return { path: c, src: 'sugg' };
  }
  return { path: K.slice(), src: LOCK ? 'lock' : 'none' };
}
const canTag = (P) => P.path.length > 0 && (isLeaf(P.path) || P.src === 'sugg');    // a suggestion may stop above the last level
function tagOf(P) { return INIT.tagBase ? INIT.tagBase + '::' + P.path.join('::') : ''; }
function lockKey() { return LOCK ? pkey(LOCK) : ''; }
function lockHit(r) { const k = lockKey(); return !!(k && r.sb && r.sb.some((s) => s === k || s.startsWith(k + '::'))); }
function needLect() { if (!LECT && !LECT_ASKED) { LECT_ASKED = true; send('eb:lectures'); } }
const lockBtn = () => INSWAP ? '' : '<button class="sglock' + (LOCK ? ' on' : '') + '" id="sgLock" title="' + (LOCK ? '⟦Unlock⟧' : '⟦Keep this tag for the next cards⟧') + '" aria-pressed="' + !!LOCK + '">' + ic(LOCK ? 'lock' : 'unlock') + '</button>';

function suggHTML() {
  if (!INIT.aiTags || !C) return '';
  if (!AIB.tagOK) return '<div class="sgcard hasic"><span class="sgic">' + ic('tag') + '</span><div class="sgmain"><div class="sgl st"><div class="sgtx"><span class="sgnone">⟦Tag suggestions need AI search.⟧</span></div></div>'
    + '<div class="sgb"><span class="sgsp"></span><button class="btn" id="sgSetup">⟦Set up⟧</button></div></div></div>';
  needLect();
  const g = SG && SG.cid === C.id ? SG : { state: 'wait' }, skipped = (SKIP[C.id] || []).length;
  const P = tagPath(), full = canTag(P), fixed = !!(LOCK && isLeaf(LOCK));
  const n = selected().length, x = n > 1 ? ' ×' + n : '';
  const auto = !full && (g.state === 'none' || g.state === 'error') && P.src !== 'edit';   // nothing to show: the pickers open by themselves
  const pick = PICK === C.id || auto;
  const kind = LOCK ? 'lock' : P.src === 'sugg' ? 'sug' : P.src === 'edit' ? 'edit' : 'idle';
  const on = smTags(C).length;
  let h = '<div class="sgcard ' + kind + (pick ? '' : ' hasic') + '">';
  if (pick) {
    const slots = P.path.slice();
    if (!slots.length || !isLeaf(slots)) slots.push('');          // the next level to pick
    const last = slots.length - 1;
    const cls = (i) => (slots[i] ? '' : ' empty') + (LOCK && i >= LOCK.length ? ' free' : '') + (DD && DD.lv === i ? ' open' : '');
    const crumbs = slots.slice(0, last).map((v, i) => '<button class="sgc' + cls(i) + '" data-dd="' + i + '" title="' + esc(slots.slice(0, i + 1).map(disp).join(' › ')) + '">' + esc(disp(v)) + '</button><span class="sep">›</span>').join('');
    const lastB = '<button class="sglec' + cls(last) + '" data-dd="' + last + '" title="' + esc(slots[last] ? slots.map(disp).join(' › ') : '⟦Pick a tag⟧') + '"><span class="t">' + esc(disp(slots[last]) || '⟦Pick⟧') + '</span>' + ic('down') + '</button>';
    if (slots.length > 3) h += '<div class="sgcrumb sgdeep">' + crumbs + '</div><div class="sgl pk">' + lastB + lockBtn() + '</div>';   // deep: the levels above on their own line
    else h += '<div class="sgl pk">' + crumbs + lastB + lockBtn() + '</div>';
  } else {
    const icn = LOCK ? 'tag' : P.src === 'sugg' ? 'spark' : P.src === 'edit' ? 'edit' : 'tag';
    const leafName = P.path.length ? P.path[P.path.length - 1] : '';
    const path = P.path.slice(0, -1).map(disp).join(' › ');
    let name;
    if (leafName) name = '<button class="sgname" id="sgChange" title="' + esc(P.path.map(disp).join(' › ') + (P.src === 'sugg' && g.confidence ? ' · ' + Math.round(g.confidence * 100) + '% ⟦sure⟧' : '')) + '">' + esc(disp(leafName)) + '</button>';
    else name = '<span class="sgnone">' + (g.state === 'loading' ? '⟦Finding a tag…⟧' : fixed ? '' : '⟦No tag picked⟧') + '</span>';
    h += '<span class="sgic">' + ic(icn) + '</span><div class="sgmain"><div class="sgl st"><div class="sgtx">' + name + (path ? '<div class="sgp" title="' + esc(path) + '">' + esc(path) + '</div>' : '') + '</div></div>';
  }
  const b = [];
  if (full) {
    b.push('<button class="btn primary" id="sgTag" title="⟦Add this tag and unsuspend (T)⟧">⟦Tag⟧' + x + '</button>');
    if (TCC) b.push('<button class="btn" id="sgIn" title="⟦Add as Class-Content and unsuspend (Shift-T)⟧">⟦In-Class⟧' + x + '</button>');
  }
  if (!pick && P.path.length && LECT && !isLeaf(P.path)) b.push('<button class="btn ghost sgsub" id="sgSub" title="⟦Pick one of its subtags⟧">⟦Subtag⟧' + ic('down') + '</button>');
  if (!fixed) {
    if (P.src === 'sugg' && !pick) b.push('<button class="btn ghost" id="sgNext" title="⟦Next suggestion⟧">⟦Next⟧' + ic('right') + '</button>');
    else if (g.state === 'none' && skipped && P.src !== 'edit') b.push('<button class="btn ghost" id="sgReset">⟦Start over⟧</button>');
    else if (g.state !== 'loading' && (g.state !== 'wait' || P.src === 'edit' || LOCK)) b.push('<button class="btn ghost" id="sgGo" title="⟦Suggest a tag⟧">' + ic('spark') + '⟦Suggest⟧</button>');
  }
  h += '<div class="sgb">' + b.join('') + '<span class="sgsp"></span>' + (pick ? '' : lockBtn()) +      // the lock sits with the icon buttons, not after the name
    (on ? '<button class="sgon' + (SMPOP === C.id ? ' open' : '') + '" id="sgOn" title="' + esc(plural(on, 'tag') + ' ⟦from⟧ ' + TG[0][1] + ' ⟦on this card⟧') + '">' + ic('tag') + on + '</button>' : '') +
    (pick && !auto ? '<button class="sgico" id="sgClose" title="⟦Close the pickers⟧" aria-label="⟦Close the pickers⟧">' + ic('x') + '</button>' : (!pick ? '<button class="sgico" id="sgChange2" title="⟦Change⟧" aria-label="⟦Change⟧">' + ic('edit') + '</button>' : '')) + '</div>';
  if (SGMSG) h += '<div class="sgmsg">' + esc(SGMSG) + '</div>';
  else if (pick && g.state === 'error') h += '<div class="sgmsg">' + esc(g.msg || '⟦Something went wrong⟧') + '</div>';
  if (!pick) h += '</div>';             // the icon's column ends: the text and buttons share one left edge
  if (DD) h += ddHTML();
  if (SMPOP === C.id && on) h += '<div class="sgpop"><div class="cap">⟦On this card⟧</div><div class="ptags tgs">' + smRows(smTags(C)) + '</div></div>';
  return h + '</div>';
}
// a menu's choices: the tags right under the levels above it; typing searches every level below them
function ddOpts() {
  const P = tagPath(), lv = DD.lv, above = P.path.slice(0, lv), ak = pkey(above), toks = tnorm(DD.q).replace(/[-_:›]+/g, ' ').split(' ').filter(Boolean), out = [];
  for (const L of LECT || []) {
    if (L.length <= lv || (lv && pkey(L.slice(0, lv)) !== ak)) continue;
    if (!toks.length) { if (L.length === lv + 1) out.push(L); }
    else {
      const hay = L.slice(lv).join(' ').toLowerCase().replace(/[-_]+/g, ' ');
      if (toks.every((t) => hay.includes(t))) out.push(L);
    }
    if (out.length >= 80) break;
  }
  return out;
}
function ddRes() {
  if (!LECT) return '<span class="hint sgh">⟦Loading…⟧</span>';
  if (!LECT.length) return '<span class="hint sgh">⟦No tags found⟧</span>';
  const P = tagPath(), lv = DD.lv, opts = ddOpts();
  let h = P.path[lv] && !DD.q ? '<button class="sgopt clr" data-ddclear="' + lv + '">⟦Clear⟧</button>' : '';
  if (!opts.length) return h + '<span class="hint sgh">⟦No match⟧</span>';
  return h + opts.map((L, k) => {
    const sub = L.slice(lv, -1);
    return '<button class="sgopt' + (k ? '' : ' first') + (pkey(L) === pkey(P.path.slice(0, L.length)) && P.path.length >= L.length ? ' cur' : '') + '" data-ddpick="' + esc(JSON.stringify(L)) + '" title="' + esc(L.map(disp).join(' › ')) + '">' + (sub.length ? '<span class="sub">' + esc(sub.map(disp).join(' › ')) + ' › </span>' : '') + esc(disp(L[L.length - 1])) + '</button>';
  }).join('');
}
function ddHTML() {
  return '<div class="sgpick"><div class="tfind">' + ic('search') + '<input id="sgFind" placeholder="⟦Filter⟧" autocomplete="off" value="' + esc(DD.q) + '"></div><div class="sgres" id="sgRes">' + ddRes() + '</div></div>';
}
function ddOpen(lv) {
  DD = DD && DD.lv === lv ? null : { lv, q: '' };
  SGMSG = '';
  needLect(); renderSugg();
  if (DD) setTimeout(() => { const e = $('sgFind'); if (e) e.focus(); }, 0);
}
// pick a tag at some level (its whole path), or clear a level and everything under it
function ddSet(lv, vals) {
  const P = tagPath(), np = vals ? vals.slice() : P.path.slice(0, lv);
  if (LOCK) {
    const was = lockKey();
    LOCK = np.slice(0, Math.min(LOCK.length, np.length));
    if (!LOCK.length) LOCK = null;
    if (lockKey() !== was) renderRows(true);
  }
  EDIT = { cid: cur, path: np };
  DD = null; SGMSG = '';
  if (vals && isLeaf(np)) PICK = null;      // a tag with no subtags: back to the one-line view
  renderSugg();
}
function lockToggle() {
  SGMSG = ''; DD = null;
  if (LOCK) { LOCK = null; renderSugg(); renderRows(true); return; }
  const P = tagPath();
  if (!P.path.length) { SGMSG = '⟦Pick a tag first, then lock it⟧'; renderSugg(); return; }
  LOCK = P.path.slice(); EDIT = null;
  if (!isLeaf(LOCK)) { delete SKIP[cur]; suggWait(); askSugg(true); }
  else renderSugg();
  renderRows(true);
}
function tagNow(inClass) {
  const P = tagPath();
  if (!canTag(P)) { EB.toast('⟦Pick a tag first⟧'); return; }
  const tag = tagOf(P);
  if (!tag) return;
  keepIds(selected());    // tagging unsuspends: the cards stay in the list like any other change
  send('eb:aitag:' + JSON.stringify({ ids: selected(), tag: tag + (inClass && TCC ? '::Class-Content' : '') }));
  if (INSWAP) { EDIT = null; PICK = null; DD = null; hideTP(); setTimeout(() => { G = null; }, 0); return; }
  if (EDIT && EDIT.cid === cur && !(LOCK && isLeaf(LOCK))) EDIT = null;
  if (LOCK && isLeaf(LOCK)) renderSugg(); else suggWait();
}
function inG(fn) {
  const g = G; if (!g || INSWAP) return fn();
  const save = { cur, C, SG, EDIT, PICK, DD, SGMSG, SMPOP, LOCK };
  cur = g.id; C = { id: g.id, tags: [] }; SG = g.SG; EDIT = g.EDIT; PICK = g.PICK; DD = g.DD; SGMSG = g.SGMSG; SMPOP = null; LOCK = null;
  SELO = (slSel() || (D ? D.rows : [])).map((r) => r.id); INSWAP = true;
  try { return fn(); } finally {
    g.SG = SG; g.EDIT = EDIT; g.PICK = PICK; g.DD = DD; g.SGMSG = SGMSG;
    ({ cur, C, SG, EDIT, PICK, DD, SGMSG, SMPOP, LOCK } = save); SELO = null; INSWAP = false;
  }
}
const smartTag = () => !!(INIT.aiTags && INIT.tagBase && AIB.tagOK);
function renderSugg() {
  if (INSWAP) {
    const p = $('tagPop'); if (!p || p.hidden) return;
    const f = p.querySelector('#sgFind'), had = f && document.activeElement === f, n = SELO.length;
    p.innerHTML = '<div class="gcap">' + (slSel() ? '⟦Tag⟧ ' + plural(n, 'card') + ' ⟦from⟧ ' + (SLP.size > 1 ? plural(SLP.size, 'page') : '⟦this page⟧') : '⟦Tag all⟧ ' + plural(n, 'card')) + '</div>' + suggHTML() + '<div class="gcap sub">⟦Tagging also unsuspends them.⟧</div>';
    const nf = p.querySelector('#sgFind'); if (had && nf) { nf.focus(); nf.setSelectionRange(nf.value.length, nf.value.length); }
    return;
  }
  const e = $('sugg'); if (!e) return;
  const f = $('sgFind'), had = f && document.activeElement === f;
  e.innerHTML = suggHTML();
  if (had && $('sgFind')) { const n = $('sgFind'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }
}
function suggWait() { SG = { cid: cur, state: 'wait' }; renderSugg(); }

/* ---------- editing fields ---------- */
function editorHTML(c) {
  return '<div class="face editing" id="edBox"><div class="edbar"><span class="t">⟦Edit fields⟧</span><span class="edst" id="edSt"></span><span class="grow" style="flex:1"></span><button class="btn primary" id="edDone">⟦Done⟧</button></div>' +
    c.fields.map((f, i) => edLocked(f) ? '' : '<div class="fld' + (edEmpty(f, c) ? ' hide' : '') + '" data-fw="' + i + '"><span class="k">' + esc(f[0]) + '</span><div class="ed" contenteditable="true" spellcheck="true" data-fi="' + i + '">' + f[1] + '</div></div>').join('') +
    (c.fields.some((f) => edEmpty(f, c) && !edLocked(f)) ? '<div class="addrow"><span class="k">⟦Add⟧</span>' + c.fields.map((f, i) => edEmpty(f, c) && !edLocked(f) ? '<button class="addf" data-addf="' + i + '">' + esc(f[0]) + '</button>' : '').join('') + '</div>' : '') +
    '<div class="edhint">⟦Saves as you type⟧' + (c.cloze ? ' ⟦· ⌘⇧C new cloze · ⌥⌘⇧C same cloze⟧' : '') + ' ⟦· Esc done⟧</div></div>';
}
function edLocked(f) { return /(^|_)id$|guid/i.test(f[0]); }     // AnkiHub and other sync IDs stay as they are
function edEmpty(f, c) { return f[0] !== c.frontName && !/<img/i.test(f[1]) && !f[1].replace(/<[^>]*>|&nbsp;|\s/g, ''); }
function edStatus(t) { const e = $('edSt'); if (e) e.textContent = t; }
function edOpen(focusName) {
  if (!C) return;
  editing = { nid: C.nid, cid: C.id, dirty: {}, timer: null };
  renderPreview();
  const eds = [...document.querySelectorAll('#edBox .ed')];
  let el = eds[0];
  if (focusName) { const i = C.fields.findIndex((f) => f[0] === focusName); if (i >= 0) el = eds[i]; }
  if (el) { el.focus(); const r = document.createRange(); r.selectNodeContents(el); r.collapse(false); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
}
function edSave() {
  if (!editing) return;
  clearTimeout(editing.timer);
  const keys = Object.keys(editing.dirty);
  if (!keys.length) return false;
  const out = {};
  keys.forEach((k) => {
    const el = document.querySelector('#edBox .ed[data-fi="' + k + '"]');
    if (el) out[k] = el.innerHTML === '<br>' ? '' : el.innerHTML;
  });
  editing.dirty = {};
  edStatus('⟦Saving…⟧');
  send('eb:save:' + JSON.stringify({ nid: editing.nid, cid: editing.cid, fields: out }));
  return true;
}
function edClose() { if (!editing) return; const sent = edSave(); editing = null; renderPreview(); if (!sent) catchUp(); }
function edLeave() { if (editing) { const sent = edSave(); editing = null; if (!sent) catchUp(); } }
function catchUp() { if (refreshLater) { refreshLater = false; ask(true); } }     // a save still on its way asks once it lands
function edCloze(same) {
  let n = 0;
  document.querySelectorAll('#edBox .ed').forEach((el) => { el.textContent.replace(/\{\{c(\d+)::/g, (m, d) => { n = Math.max(n, +d); }); });
  if (!same || !n) n += 1;
  const s = getSelection(), t = s.toString();
  document.execCommand('insertText', false, '{{c' + n + '::' + t + '}}');
  if (!t) { s.modify('move', 'backward', 'character'); s.modify('move', 'backward', 'character'); }
}
document.addEventListener('input', (e) => {
  const el = e.target.closest && e.target.closest('#edBox .ed');
  if (!el || !editing) return;
  editing.dirty[el.dataset.fi] = 1; edStatus('');
  clearTimeout(editing.timer); editing.timer = setTimeout(edSave, 900);
});
document.addEventListener('focusout', (e) => { if (e.target.closest && e.target.closest('#edBox .ed')) edSave(); });
document.addEventListener('focusout', (e) => { if (e.target.id === 'q') setTimeout(() => { if (document.activeElement !== $('q')) { uwSug(false); ssOpen(false); } }, 200); });
document.addEventListener('focusin', (e) => { if (e.target.id === 'q' && !$('ssPop')) ssOpen(true); });
$('q').addEventListener('mousedown', () => { if (document.activeElement === $('q') && !$('ssPop')) setTimeout(() => ssOpen(true), 0); });
document.addEventListener('paste', (e) => {
  if (!(e.target.closest && e.target.closest('#edBox .ed'))) return;
  const html = e.clipboardData.getData('text/html');
  if (html && /<img/i.test(html)) return;      // keep pasted pictures as they are
  e.preventDefault();
  document.execCommand('insertText', false, e.clipboardData.getData('text/plain'));
});
// right-click a tag (sidebar, search hits, path, card panel): its color popover
let TC = null, tcAt = null;
document.addEventListener('contextmenu', (e) => {
  if (e.target.closest && e.target.closest('#aiBtn')) { e.preventDefault(); aiOpen(); return; }
  if (e.target.closest && e.target.closest('.ctxpop')) { e.preventDefault(); return; }
  const b = e.target.closest && e.target.closest('[data-tag]');
  if (!b) { ctxOpen(e); return; }
  e.preventDefault();
  ctxClose();
  tcAt = { x: e.clientX, y: e.clientY, key: b.dataset.tag };
  send('eb:tagmenu:' + JSON.stringify({ key: b.dataset.tag }));
});
function tcShow(d) {
  if (!tcAt || d.key !== tcAt.key) return;
  TC = d;
  const p = $('tcPop');
  closePops('tcPop');
  const f = inFilter(d.key), fl = isPhone() ? '' : '<div class="acts">' + (f ? '<button class="it" id="tcFrm">' + ic('x') + '<span class="lbl">⟦Remove from filter⟧</span></button>'
    : '<button class="it" id="tcFadd">' + ic('plus') + '<span class="lbl">⟦Add to filter⟧</span><span class="k">' + (MAC ? '⌘' : 'Ctrl') + ' ⟦click⟧</span></button>'
      + (fGroups().length ? '<button class="it" id="tcFor">' + ic('plus') + '<span class="lbl">⟦Add with “or”⟧</span>' + (fGroups().length > 1 ? '<span class="k">' + ic('right') + '</span>' : '') + '</button>' : '') + '<button class="it" id="tcFnot">' + ic('minus') + '<span class="lbl">⟦Exclude⟧</span><span class="k">' + (MAC ? '⌥' : 'Alt') + ' ⟦click⟧</span></button>') + '</div><div class="tcsep"></div>';
  p.innerHTML = '<div class="cap" title="' + esc(d.name) + '">' + esc(d.name) + '</div>' + fl + '<div class="tcsw">'
    + d.presets.map((c) => '<button style="--c:' + esc(c[0]) + '" class="' + (d.color && d.color.toLowerCase() === c[0] ? 'on' : '') + '" data-tcc="' + esc(c[0]) + '" title="' + esc(c[1]) + '" aria-label="' + esc(c[1]) + '"></button>').join('')
    + '</div><div class="acts"><button class="it" id="tcCustom">' + ic('palette') + '<span class="lbl">⟦Custom⟧</span></button>'
    + (d.color ? '<button class="it" id="tcClear">' + ic('x') + '<span class="lbl">' + (d.own ? '⟦Clear⟧' : '⟦Clear from⟧ ' + esc(d.srcName || '')) + '</span></button>' : '')
    + (d.raw ? '<div class="tcsep"></div><button class="it" id="tcRen">' + ic('edit') + '<span class="lbl">⟦Rename…⟧</span></button><button class="it" id="tcDel">' + ic('x') + '<span class="lbl">⟦Delete tag…⟧</span></button>' : '')
    + '</div>';
  p.style.width = '';
  p.hidden = false;
  const w = p.offsetWidth, h = p.offsetHeight;
  p.style.left = Math.max(8, Math.min(tcAt.x, innerWidth - w - 8)) + 'px';
  p.style.top = (tcAt.y + 4 + h > innerHeight - 8 ? Math.max(8, tcAt.y - h - 4) : tcAt.y + 4) + 'px';
}
document.addEventListener('scroll', (e) => { if (!$('tcPop').hidden && !(e.target.closest && e.target.closest('#tcPop'))) $('tcPop').hidden = true; }, true);
// "Add with or" when there's more than one group: pick the one to join
function tcOrList() {
  const p = $('tcPop'), r = p.getBoundingClientRect(), nm = {};
  (D.ftags || []).forEach((t) => { nm[t.key] = t.name; });
  if (D.tagPath && D.tagPath.length) nm[S.tag] = nm[S.tag] || D.tagPath[D.tagPath.length - 1].name;
  p.innerHTML = '<div class="cap">⟦Add it as “or” with⟧</div><div class="acts">' + fGroups().map((g, i) => '<button class="it" data-tcor="' + i + '"><span class="lbl">' +
    g.map((k) => esc(nm[k] || k)).join('<span style="color:var(--fg3);padding:0 4px">⟦or⟧</span>') + '</span></button>').join('') + '</div>';
  p.style.left = Math.max(8, Math.min(r.left, innerWidth - p.offsetWidth - 8)) + 'px';
  p.style.top = Math.max(8, Math.min(r.top, innerHeight - p.offsetHeight - 8)) + 'px';
}
function tcRename() {
  const p = $('tcPop'), r = p.getBoundingClientRect();
  p.innerHTML = '<div class="cap">⟦Rename tag⟧</div><input id="tcRenIn" class="tcren" autocomplete="off" spellcheck="false" value="' + esc(TC.raw) + '"><div class="tcnote">' +
    (TC.n ? '⟦Changes it on⟧ ' + plural(TC.n, 'note') + '. ' : '') + '⟦Subtags move with it.⟧</div><div class="tcbtns"><button class="btn" id="tcRenNo">⟦Cancel⟧</button><button class="btn primary" id="tcRenOk">⟦Rename⟧</button></div>';
  p.style.width = '300px';
  p.style.left = Math.max(8, Math.min(r.left, innerWidth - p.offsetWidth - 8)) + 'px';
  p.style.top = Math.max(8, Math.min(r.top, innerHeight - p.offsetHeight - 8)) + 'px';
  const i = $('tcRenIn'); i.focus(); i.select();
}
function tcRenameGo() {
  const v = ($('tcRenIn') || {}).value; const t = (v || '').trim();
  if (TC && t && t !== TC.raw) send('eb:tagrename:' + JSON.stringify({ key: TC.key, name: t }));
  $('tcPop').hidden = true; TC = null;
}

/* ---------- right-click a card: its menu, and the deck and tag pickers it opens ---------- */
let CX = null;          // { ids, n, x, y, pick, q, hi, ... } while the menu or a picker is open
const CX_FLAGS = [[1, '⟦Red⟧', '#e5484d'], [2, '⟦Orange⟧', '#f76b15'], [3, '⟦Green⟧', '#30a46c'], [4, '⟦Blue⟧', '#3e8ed0'], [5, '⟦Pink⟧', '#d6409f'], [6, '⟦Turquoise⟧', '#12a594'], [7, '⟦Purple⟧', '#8e4ec6']];
const tagParts = (t) => String(t).split('::').map((p) => disp(p.replace(/^#/, '')));
function tagLabel(t) { const p = tagParts(t); return (p.length > 1 ? '<span class="sub">' + esc(p.slice(0, -1).join(' › ')) + ' › </span>' : '') + esc(p[p.length - 1]); }
function ctxItem(k, icon, label, key, sub) {
  return '<button class="it" ' + (sub ? 'data-cxsub="' + k + '"' : 'data-cx="' + k + '"') + '>' + ic(icon) + '<span class="lbl">' + label + '</span>' +
    (sub ? '<span class="k">' + ic('right') + '</span>' : key ? '<span class="k">' + key + '</span>' : '') + '</button>';
}
function ctxPlace(p, html, x, y) {
  p.innerHTML = html; p.hidden = false;
  const pw = p.offsetWidth, ph = p.offsetHeight;
  p.style.left = Math.max(8, Math.min(x, innerWidth - pw - 8)) + 'px';
  p.style.top = Math.max(8, Math.min(y, innerHeight - ph - 8)) + 'px';
}
function ctxClose() {
  ['ctxPop', 'ctxSub', 'ctxPick'].forEach((id) => { const e = $(id); if (e) e.hidden = true; });
  CX = null;
}
function ctxOpen(e) {
  const row = e.target.closest && e.target.closest('#list .row');
  if (!row || !D || isPhone() || editing) return;
  e.preventDefault();
  const id = +row.dataset.id;
  if (!(sel.size > 1 && sel.has(id))) setCur(id);
  const ids = sel.size > 1 ? selected() : [id];
  closePops(); ctxClose();
  CX = { ids, n: ids.length, x: e.clientX, y: e.clientY, t: Date.now() };
  ctxMenu();
}
function ctxMenu() {
  const { ids, n } = CX, many = n > 1, set = new Set(ids);
  const rs = D.rows.filter((r) => set.has(r.id)), allS = rs.length > 0 && rs.every((r) => r.st === 's');
  const N = many ? ' ' + fmt(n) : '';
  const h = (many ? '<div class="cap">' + fmt(n) + ' ⟦cards⟧</div>' : '') +
    ctxItem('susp', allS ? 'play' : 'pause', (allS ? '⟦Unsuspend⟧' : '⟦Suspend⟧') + N, 'S') + ctxItem('flag', 'flag', '⟦Flag⟧', '', 1) + ctxItem('edit', 'out', '⟦Open in Anki⟧', 'E') + (many ? '' : ctxItem('sim', 'sim', '⟦Similar cards⟧', 'M')) +
    '<div class="hr"></div>' + ctxItem('move', 'move', '⟦Move to deck…⟧') + ctxItem('addtag', 'tag', '⟦Add tag…⟧') + ctxItem('rmtag', 'x', '⟦Remove tag…⟧') +
    '<div class="hr"></div>' + ctxItem('reset', 'reset', '⟦Reset…⟧') + ctxItem('due', 'cal', '⟦Set due date…⟧') + ctxItem('replace', 'replace', '⟦Find and replace…⟧') +
    ctxItem('ntype', 'ntype', '⟦Change note type…⟧') + (many ? '' : ctxItem('info', 'info', '⟦Card info⟧')) +
    (INIT.ankihub && !IOS ? '<div class="hr"></div>' + ctxItem('ah', 'send', 'AnkiHub', '', 1) : '');
  ctxPlace($('ctxPop'), h, CX.x, CX.y);
}
function ctxSub(k, btn) {
  if (!CX) return;
  const p = $('ctxSub');
  document.querySelectorAll('#ctxPop [data-cxsub]').forEach((b) => b.classList.toggle('on', b === btn));
  if (p.dataset.k === k && !p.hidden) return;
  const many = CX.n > 1;
  p.dataset.k = k;
  p.innerHTML = k === 'flag'
    ? CX_FLAGS.map(([f, name, c]) => '<button class="it" data-cxflag="' + f + '"><i class="fdot" style="background:' + c + '"></i><span class="lbl">' + name + '</span></button>').join('') +
      '<div class="hr"></div><button class="it" data-cxflag="0">' + ic('x') + '<span class="lbl">⟦No flag⟧</span></button>'
    : ctxItem('ah:suggest', 'send', many ? '⟦Suggest changes to⟧ ' + fmt(CX.n) + ' ⟦notes…⟧' : '⟦Suggest a change…⟧') + ctxItem('ah:opt', 'tag', '⟦Suggest optional tags…⟧') +
      ctxItem('ah:protect', 'shield', '⟦Protect fields…⟧') + ctxItem('ah:reset', 'undo2', '⟦Reset local changes…⟧') +
      (many ? '' : '<div class="hr"></div>' + ctxItem('ah:copy', 'copy', '⟦Copy AnkiHub ID⟧'));
  p.hidden = false;
  const r = btn.getBoundingClientRect(), m = $('ctxPop').getBoundingClientRect(), pw = p.offsetWidth, ph = p.offsetHeight;
  let x = m.right + 2; if (x + pw > innerWidth - 8) x = m.left - pw - 2;
  p.style.left = Math.max(8, x) + 'px';
  p.style.top = Math.max(8, Math.min(r.top - 6, innerHeight - ph - 8)) + 'px';
}
function ctxSubHide() { const p = $('ctxSub'); p.hidden = true; p.dataset.k = ''; document.querySelectorAll('#ctxPop [data-cxsub]').forEach((b) => b.classList.remove('on')); }
function ctxDo(k) {
  const ids = CX.ids;
  if (k === 'susp') { toggleSusp(ids); ctxClose(); return; }
  if (k === 'edit') { send('eb:edit:' + JSON.stringify({ ids })); ctxClose(); return; }
  if (k === 'sim') { ctxClose(); simGo(ids[0]); return; }
  if (k === 'move' || k === 'addtag' || k === 'rmtag') { ctxPick(k); return; }
  if (k === 'reset') { keepIds(ids); send('eb:cxreset:' + JSON.stringify({ ids })); ctxClose(); return; }
  if (k === 'due' || k === 'replace' || k === 'ntype' || k === 'info') { if (k === 'due') keepIds(ids); send('eb:anki:' + JSON.stringify({ act: k, ids })); ctxClose(); return; }
  if (k.startsWith('ah:')) { send('eb:ankihub:' + JSON.stringify({ act: k.slice(3), ids })); ctxClose(); }
}
function ctxPick(k) {
  const p = $('ctxPick');
  $('ctxPop').hidden = true; ctxSubHide();
  Object.assign(CX, { pick: k, q: '', hi: 0, items: null });
  const cards = plural(CX.n, 'card');
  const head = k === 'move' ? '<div class="cap">⟦Move⟧ ' + cards + ' ⟦to⟧</div><div class="find">' + ic('search') + '<input id="cxFind" placeholder="⟦Find a deck⟧" autocomplete="off" spellcheck="false"></div>'
    : k === 'addtag' ? '<div class="cap">' + (CX.n > 1 ? '⟦Add a tag to⟧ ' + cards : '⟦Add a tag⟧') + '</div><div class="find">' + ic('tag') + '<input id="cxFind" placeholder="⟦Tag name⟧" autocomplete="off" spellcheck="false"></div>'
    : '<div class="cap" id="cxCap">⟦Remove tags⟧</div><div class="find">' + ic('search') + '<input id="cxFind" placeholder="⟦Find a tag⟧" autocomplete="off" spellcheck="false"></div>';
  const foot = k === 'addtag' ? '<div class="cap">⟦Use :: for a subtag⟧</div>' : '';
  ctxPlace(p, head + '<div class="cxlist" id="cxList"><div class="cap">' + (k === 'addtag' ? '⟦Type to find a tag⟧' : '⟦Loading…⟧') + '</div></div>' + foot, CX.x, CX.y);
  if (k === 'move') send('eb:cxdecks');
  if (k === 'rmtag') send('eb:cxtagson:' + JSON.stringify({ ids: CX.ids }));
  setTimeout(() => { const i = $('cxFind'); if (i) i.focus(); }, 0);
}
function ctxRefit() {     // keep the picker on screen as its list grows
  const p = $('ctxPick'); if (p.hidden) return;
  const r = p.getBoundingClientRect();
  if (r.bottom > innerHeight - 8) p.style.top = Math.max(8, innerHeight - r.height - 8) + 'px';
}
function ctxDecks(list) {
  if (!CX || CX.pick !== 'move') return;
  CX.decks = list; ctxList();
}
function ctxTags(d) {
  if (!CX || CX.pick !== 'addtag' || d.q !== CX.q) return;
  CX.items = d.items; CX.hi = 0; ctxList();
}
function ctxOn(d) {
  if (!CX || CX.pick !== 'rmtag') return;
  CX.on = d.items; CX.nn = d.n;
  const c = $('cxCap'); if (c) c.textContent = '⟦Remove tags from⟧ ' + plural(d.n, 'note');
  ctxList();
}
function ctxRows() {     // what the picker lists now: [key, html]
  const q = (CX.q || '').trim(), lo = q.toLowerCase();
  if (CX.pick === 'move') {
    if (!CX.decks) return null;
    const here = CX.n === 1 && C && C.id === CX.ids[0] ? C.deck : null;     // one card: its deck gets a check
    const words = lo.split(/\s+/).filter(Boolean);
    const list = words.length ? CX.decks.filter((d) => words.every((w) => d.full.toLowerCase().includes(w))) : CX.decks;
    return list.slice(0, 400).map((d) => [d.id, '<span class="lbl"' + (words.length ? '' : ' style="padding-left:' + d.depth * 14 + 'px"') + '>' +
      (words.length && d.depth ? '<span class="sub">' + esc(d.full.split('::').slice(0, -1).join(' › ')) + ' › </span>' : '') + esc(d.name) + '</span>' +
      (d.full === here ? '<span class="ck">' + ic('check') + '</span>' : '')]);
  }
  if (CX.pick === 'addtag') {
    if (!q) return [];
    const items = (CX.items || []).map((t) => [t, ic('tag') + '<span class="lbl">' + tagLabel(t) + '</span>']);
    const norm = q.replace(/\s+/g, '_').replace(/›/g, '::');
    if (!(CX.items || []).some((t) => t.toLowerCase() === norm.toLowerCase())) items.push([' ' + norm, ic('tag') + '<span class="lbl">⟦New tag⟧ <b>' + esc(norm) + '</b></span>']);
    return items;
  }
  if (!CX.on) return null;
  const words = lo.split(/\s+/).filter(Boolean);
  return CX.on.filter(([t]) => words.every((w) => t.toLowerCase().replace(/[_-]/g, ' ').includes(w))).map(([t, c]) => [t, '<span class="lbl" title="' + esc(t) + '">' + tagLabel(t) + '</span><span class="n">' +
    (c >= CX.nn ? '⟦All⟧' : fmt(c) + ' ⟦of⟧ ' + fmt(CX.nn)) + '</span><span class="rm">' + ic('x') + '</span>']);
}
function ctxList() {
  const el = $('cxList'); if (!el || !CX) return;
  const rows = ctxRows();
  CX.rows = rows || [];
  if (rows == null) { el.innerHTML = '<div class="cap">⟦Loading…⟧</div>'; return; }
  if (CX.hi >= rows.length) CX.hi = Math.max(0, rows.length - 1);
  const attr = CX.pick === 'move' ? 'data-cxdeck' : CX.pick === 'addtag' ? 'data-cxadd' : 'data-cxrm';
  el.innerHTML = rows.length ? rows.map(([k, h], i) => '<button class="it' + (i === CX.hi && (CX.q || CX.pick !== 'move') ? ' hi' : '') + '" ' + attr + '="' + esc(k) + '">' + h + '</button>').join('')
    : '<div class="cap">' + (CX.pick === 'addtag' ? '⟦Type to find a tag⟧' : CX.pick === 'move' ? '⟦No decks match⟧' : CX.q ? '⟦No tags match⟧' : '⟦No tags⟧') + '</div>';
  ctxRefit();
  const h = el.querySelector('.it.hi'); if (h) h.scrollIntoView({ block: 'nearest' });
}
let cxTimer = null;
function ctxInput(v) {
  if (!CX) return;
  CX.q = v; CX.hi = 0;
  if (CX.pick === 'addtag') {
    clearTimeout(cxTimer);
    if (!v.trim()) { CX.items = []; ctxList(); return; }
    ctxList();
    cxTimer = setTimeout(() => { if (CX && CX.q === v) send('eb:cxtagq:' + JSON.stringify({ q: v })); }, 120);
    return;
  }
  ctxList();
}
// a new tag's key starts with a space (a tag can't have one)
function ctxChoose(k) {
  if (!CX) return;
  const ids = CX.ids;
  if (CX.pick === 'move') { keepIds(ids); send('eb:move:' + JSON.stringify({ ids, did: k })); ctxClose(); return; }
  if (CX.pick === 'addtag') { const tag = k.charAt(0) === ' ' ? k.slice(1) : k; if (tag) { keepIds(ids); send('eb:addtag:' + JSON.stringify({ ids, tag })); } ctxClose(); return; }
  if (CX.pick === 'rmtag') {
    keepIds(ids); send('eb:rmtag:' + JSON.stringify({ ids, tag: k }));
    CX.on = CX.on.filter(([t]) => t !== k); ctxList();
  }
}
function ctxClick(q) {
  if (!q('.ctxpop')) { ctxClose(); return false; }
  const s = q('[data-cxsub]'); if (s) { ctxSub(s.dataset.cxsub, s); return true; }
  const b = q('[data-cx]'); if (b) { ctxDo(b.dataset.cx); return true; }
  const f = q('[data-cxflag]'); if (f) { keepIds(CX.ids); send('eb:flag:' + JSON.stringify({ ids: CX.ids, flag: +f.dataset.cxflag })); ctxClose(); return true; }
  const c = q('[data-cxdeck]') || q('[data-cxadd]') || q('[data-cxrm]');
  if (c) { ctxChoose(c.dataset.cxdeck || c.dataset.cxadd || c.dataset.cxrm); return true; }
  return true;
}
function ctxKey(e) {     // keys while the menu or a picker is open; true when handled
  if (!CX) return false;
  if (e.key === 'Escape') { e.preventDefault(); ctxClose(); return true; }
  if (e.target.id !== 'cxFind') return false;
  const n = (CX.rows || []).length;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (n) { CX.hi = (CX.hi + (e.key === 'ArrowDown' ? 1 : n - 1)) % n; if (CX.pick === 'move' && !CX.q) CX.q = ' '; ctxList(); } return true; }
  if (e.key === 'Enter') { e.preventDefault(); if (CX.pick === 'move' && !CX.q) return true; const r = (CX.rows || [])[CX.hi]; if (r) ctxChoose(r[0]); return true; }
  return true;
}
document.addEventListener('input', (e) => { if (e.target.id === 'cxFind') ctxInput(e.target.value); });
document.addEventListener('mouseover', (e) => {
  if (!CX || $('ctxPop').hidden) return;
  const it = e.target.closest && e.target.closest('#ctxPop .it');
  if (!it) return;
  if (it.dataset.cxsub) ctxSub(it.dataset.cxsub, it); else ctxSubHide();
});
// scrolling closes it, but not the scroll that brings the right-clicked card into view
document.addEventListener('scroll', (e) => { if (CX && Date.now() - CX.t > 400 && !(e.target.closest && e.target.closest('.ctxpop'))) ctxClose(); }, true);
addEventListener('resize', () => { if (CX) ctxClose(); });

document.addEventListener('dblclick', (e) => {
  if (editing || !C || !e.target.closest('.face') || e.target.closest('button')) return;
  const f = e.target.closest('.front, .ans') ? C.frontName : e.target.closest('.extra') ? (C.fields.find((x) => /extra/i.test(x[0])) || [])[0] : null;
  getSelection().removeAllRanges();
  edOpen(f);
});

/* ---------- actions ---------- */
function setSusp(ids, on) { keepIds(ids); if (ids.length) send('eb:susp:' + JSON.stringify({ ids, on })); }
function toggleSusp(ids) { const on = new Set(ids), rs = D.rows.filter((r) => on.has(r.id)); setSusp(ids, !rs.every((r) => r.st === 's')); }
function flag(ids) { keepIds(ids); const on = new Set(ids), rs = D.rows.filter((r) => on.has(r.id)); send('eb:flag:' + JSON.stringify({ ids, flag: rs.every((r) => r.flag) ? 0 : 1 })); }
// every card in the list is selected, some of them not loaded yet
const allSel = () => D && D.total > D.rows.length && sel.size >= D.total;
function selectAll() {
  if (!D) return;
  D.rows.forEach((r) => sel.add(r.id)); renderHead(); updateSel();
  if (D.total > D.rows.length) send('eb:allids:' + JSON.stringify({ seq }));
}
function selected() { return SELO ? SELO.slice() : [...sel]; }
function setCur(id, extend) {
  const wasMulti = sel.size > 1;
  if (cur !== id) { confirmReset = false; C = null; edLeave(); }
  cur = id; curIdx = Math.max(0, D.rows.findIndex((r) => r.id === id));
  if (!extend) { sel = new Set([id]); anchor = id; } else sel.add(id);
  if (wasMulti || sel.size > 1) renderHead();
  updateSel(); renderPreview(); loadCard();
  if (S.lec && SL) { followSel(extend); renderStrip(); }
  showRow(cur, 'nearest');
}
function selectRange(id) {
  const a = D.rows.findIndex((r) => r.id === (anchor == null ? cur : anchor)), b = D.rows.findIndex((r) => r.id === id);
  sel = new Set(); for (let i = Math.min(a, b); i <= Math.max(a, b); i++) sel.add(D.rows[i].id);
  if (cur !== id) edLeave();
  cur = id; C = null; renderHead(); updateSel(); renderPreview(); loadCard();
  followSel(true);
}
function toggleOne(id) {
  if (sel.has(id) && sel.size > 1) { sel.delete(id); if (cur === id) cur = [...sel].pop(); } else { sel.add(id); cur = id; }
  edLeave(); anchor = id; C = null; renderHead(); updateSel(); renderPreview(); loadCard();
  followSel(true);
}
// the Tag menu sits beside the Tag button, which isn't there when no cards are shown
function hideTP() { const p = $('tagPop'); if (p) p.hidden = true; }
function closePops(except) { ['sortPop', 'colPop', 'tmPop', 'themePop', 'tagPop', 'movePop', 'tcPop', 'aiPop', 'slidesPop'].forEach((id) => { const e = $(id); if (e && id !== except) e.hidden = true; }); if (CX) ctxClose(); }
// the chosen tag's branches stay open unless closed by hand
function forcedOpen() { return S.tag && D && D.tagPath ? D.tagPath.slice(0, -1).map((p) => p.key).filter((k) => S.shut.indexOf(k) < 0) : []; }
function setTag(key, anc) {
  S.tag = key; S.more = []; S.shut = []; S.limit = 1000; confirmAll = null;
  if (key) { S.tab = 'tags'; (anc || []).forEach((a) => { if (exp().indexOf(a) < 0) exp().push(a); }); }
  $('app').classList.remove('rail-open'); ask(); savePrefs();
}
// filter by more than one tag: each added tag narrows the cards (or widens them with "or");
// an excluded tag leaves its cards out
function inFilter(k) { if (k && k === S.tag) return 'in'; const m = S.more.find((x) => x.key === k); return m ? (m.not ? 'not' : 'in') : null; }
// the tags shown, as "or" groups: [[a, b], [c]] is (a or b) and c
function fGroups() {
  const gs = S.tag ? [[S.tag]] : [];
  S.more.forEach((m) => { if (m.not) return; if (m.or && gs.length) gs[gs.length - 1].push(m.key); else gs.push([m.key]); });
  return gs;
}
function fSet(gs, out) {
  gs = gs.map((g) => g.filter(Boolean)).filter((g) => g.length);
  const was = S.tag, flat = [];
  gs.forEach((g) => g.forEach((k, j) => flat.push({ key: k, not: false, or: j > 0 })));
  S.tag = flat.length ? flat.shift().key : null;
  S.more = flat.concat(out.map((k) => ({ key: k, not: true, or: false })));
  if (S.tag !== was) S.shut = [];
  S.tab = 'tags'; S.limit = 1000; confirmAll = null; ask();
}
const fOut = () => S.more.filter((m) => m.not).map((m) => m.key);
function addFilter(k, neg) {
  if (!k) return;
  const gs = fGroups().map((g) => g.filter((x) => x !== k)), out = fOut().filter((x) => x !== k);
  if (neg) out.push(k); else gs.push([k]);
  fSet(gs, out);
}
function addOr(k, gi) {
  const gs = fGroups(), tgt = gs[gi]; if (!tgt) return;
  fSet(gs.map((g) => g === tgt ? g.filter((x) => x !== k).concat([k]) : g.filter((x) => x !== k)), fOut().filter((x) => x !== k));
}
function dropFilter(k) { fSet(fGroups().map((g) => g.filter((x) => x !== k)), fOut().filter((x) => x !== k)); }
// the word before tag k: "and" starts a new group with it, "or" joins it to the group before
function flipJoin(k) {
  const m = S.more.find((x) => x.key === k && !x.not); if (!m) return;
  m.or = !m.or; S.limit = 1000; confirmAll = null; ask();
}
// drag a pill onto another tag or group to join it with "or", or between groups to stand alone
let FD = null;
function fdTarget(x, y) {
  const bar = $('pathbar'), el = document.elementFromPoint(x, y);
  document.querySelectorAll('#pathbar .drop').forEach((e) => e.classList.remove('drop'));
  if (!el || !bar.contains(el)) return null;
  const gs = fGroups(), mine = gs.findIndex((g) => g.indexOf(FD.key) >= 0);
  const hit = el.closest('#pathbar [data-g]');
  if (hit) {
    const gi = +hit.dataset.g;
    if (gi !== mine) { hit.classList.add('drop'); return { join: gi, el: hit }; }
  }
  const fw = $('fwrap');
  if (fw && fw.scrollWidth > fw.clientWidth + 1) {      // near an edge of a scrolled row: it scrolls along
    const r = fw.getBoundingClientRect();
    if (x < r.left + 28) fw.scrollLeft -= 14; else if (x > r.right - 28) fw.scrollLeft += 14;
    fitFade();
  }
  const els = fw ? [...fw.querySelectorAll(':scope > [data-g]')] : [];
  let pos = els.length;
  for (let i = 0; i < els.length; i++) { const r = els[i].getBoundingClientRect(); if (x < r.left + r.width / 2) { pos = i; break; } }
  return { pos, els };
}
function fdShow(t) {
  let bar = document.querySelector('.dropbar'), tip = document.querySelector('.droptip');
  if (bar) bar.remove(); if (tip) tip.remove();
  if (!t) return;
  if (t.join != null) {
    const r = t.el.getBoundingClientRect(); tip = document.createElement('div'); tip.className = 'droptip'; tip.textContent = '⟦Drop to add with or⟧';
    document.body.appendChild(tip); tip.style.left = Math.max(8, r.left + r.width / 2 - tip.offsetWidth / 2) + 'px'; tip.style.top = (r.bottom + 7) + 'px';
  } else if (t.els.length) {
    const e = t.els[Math.min(t.pos, t.els.length - 1)], r = e.getBoundingClientRect();
    bar = document.createElement('div'); bar.className = 'dropbar'; document.body.appendChild(bar);
    bar.style.left = (t.pos < t.els.length ? r.left - 5 : r.right + 4) + 'px'; bar.style.top = (r.top + r.height / 2 - 11) + 'px';
  }
}
function fdEnd(apply) {
  const f = FD; FD = null;
  if (!f || !f.on) return;
  f.ghost.remove(); if (f.el) f.el.classList.remove('dragging'); fdShow(null);
  document.querySelectorAll('#pathbar .drop').forEach((e) => e.classList.remove('drop'));
  const t = f.t; if (!apply || !t) return;
  const gs = fGroups();
  if (t.join != null) { addOr(f.key, t.join); return; }
  const ng = gs.map((g) => g.slice()); ng.splice(t.pos, 0, [' new']);
  fSet(ng.map((g) => g[0] === ' new' ? [f.key] : g.filter((x) => x !== f.key)), fOut());
}
$('pathbar').addEventListener('mousedown', (e) => {
  const p = e.target.closest('.tpill'); if (e.button !== 0 || !p || p.classList.contains('not') || e.target.closest('button') || isPhone()) return;
  if (fGroups().reduce((n, g) => n + g.length, 0) < 2) return;
  e.preventDefault();
  FD = { key: p.dataset.k, el: p, x: e.clientX, y: e.clientY, on: false };
});
document.addEventListener('mousemove', (e) => {
  if (!FD) return;
  if (!FD.on) {
    if (Math.abs(e.clientX - FD.x) + Math.abs(e.clientY - FD.y) < 5) return;
    const r = FD.el.getBoundingClientRect();
    FD.on = true; FD.dx = FD.x - r.left; FD.dy = FD.y - r.top;
    FD.ghost = FD.el.cloneNode(true); FD.ghost.classList.add('lift'); document.body.appendChild(FD.ghost); FD.el.classList.add('dragging');
  }
  FD.ghost.style.left = (e.clientX - FD.dx) + 'px'; FD.ghost.style.top = (e.clientY - FD.dy) + 'px';
  FD.t = fdTarget(e.clientX, e.clientY); fdShow(FD.t);
});
document.addEventListener('mouseup', () => { if (FD) fdEnd(true); });
document.addEventListener('keydown', (e) => { if (FD && e.key === 'Escape') fdEnd(false); }, true);
function multiTag() { return S.more.length > 0 && D && D.ftags && D.ftags.length > 0; }
const MAC = /Mac|iPhone|iPad/.test(navigator.platform || '');
function setDeck(id) {
  S.deck = id; S.tag = null; S.more = []; S.shut = []; S.tfind = ''; S.limit = 1000; confirmAll = null;
  edLeave(); sel.clear(); cur = null; curIdx = 0; C = null;
  $('app').classList.remove('rail-open'); ask(); savePrefs();
}

$('railBtn').innerHTML = ic('side');
$('backBtn').innerHTML = ic('left'); $('backBtn').onclick = () => send('eb:close:');
// the left column: hidden or shown in a wide window, a slide-out panel in a narrow one
function syncRail() {
  $('app').classList.toggle('rail-hide', S.railHide);
  const t = (innerWidth > 900 && !S.railHide) ? '⟦Hide decks and tags⟧' : '⟦Show decks and tags⟧';
  $('railBtn').setAttribute('aria-label', t); $('railBtn').title = t;
}
syncRail();
$('qIcon').innerHTML = ic('search');
// run a search. An AI search sorts by best match; leaving one goes back to the old sort
function setQ(v, force, was) {
  if (was === undefined) was = ranked();
  if (!force && v === S.q) return;
  if (v.trim() !== S.q.trim()) S.uw = false;
  S.q = v; S.limit = 1000; confirmAll = null;
  if (v.trim()) { if (S.set) { S.deck = homeDeck(); S.set = null; was = false; if (S.sort === 'rel') S.sort = S.baseSort; } S.sim = null; if (S.lec) { S.lec = null; SL = null; SLP = new Set(); SLG = new Map(); G = null; send('eb:slides:' + JSON.stringify({ act: 'clear' })); renderStrip(); was = ranked() || was; } }
  if (ranked() && !was) S.sort = 'rel';
  else if (!ranked() && S.sort === 'rel') S.sort = S.baseSort;
  ask();
}
const mbOf = (b) => Math.round((b || 0) / 1e6);
// the two steps in the offer: download, then index (size ~400 bytes a note; time guessed at 100 notes a second)
function aiSteps(dl, short) {
  const n = AIB.notes, step = (i, b, s, d) => '<div class="step"><span class="n">' + i + '</span><div><b>' + b + '</b> <span class="s">· ' + s + '</span></div>' + (d ? '<div class="d">' + d + '</div>' : '') + '</div>';
  let idx = '';
  if (n) {
    const mb = n * 400 / 1e6, min = n / 100 / 60;
    idx = (mb < 1 ? '<1 MB' : '~' + Math.round(mb) + ' MB') + ' · ' + (min < 1 ? '<1 min' : '~' + Math.round(min) + ' min');
  }
  return '<div class="steps">' + step(1, '⟦Download the model⟧', dl + ' MB')
    + step(2, '⟦Index your notes⟧', idx || '⟦a few minutes⟧', short ? '' : '⟦The AI reads each note once and saves its meaning. Searches use this, so they’re instant. Runs in the background.⟧') + '</div>';
}
function aiPopHTML() {
  let st = AIB.state;
  const h = '<h4>' + ic('spark') + '⟦AI search⟧</h4>';
  const bar = (f) => '<div class="bar"><i style="width:' + Math.max(0, Math.min(100, Math.round(100 * f))) + '%"></i></div>';
  const num = (a, b) => '<div class="num"><span>' + a + '</span><span>' + b + '</span></div>';
  if (st === 'get') return h + bar(AIB.size ? AIB.got / AIB.size : 0) + num('⟦Downloading⟧', mbOf(AIB.got) + ' ⟦of⟧ ' + mbOf(AIB.size) + ' MB')
    + '<p>⟦Next it indexes your cards.⟧</p><div class="aiacts"><button class="btn ghost" data-ai="cancel">⟦Cancel⟧</button></div>';
  const models = AIB.models || [];
  const mseg = (sel, attr) => models.length ? '<div class="aisec">⟦Model⟧</div><div class="seg">' + models.map((m) => '<button data-' + attr + '="' + m.key + '" class="' + (m.key === sel ? 'on' : m.key === aiAsk ? 'pend' : m.key === AIB.pend && AIB.pstate && AIB.pstate !== 'error' ? 'pend' : '') + '" title="' + (MODEL_EX[m.key] ? MODEL_EX[m.key][2] : '') + (m.dl ? ' · ' + m.dl + ' MB ⟦download⟧' : '') + '">' + esc(m.name) + '</button>').join('') + '</div>' : '';
  if (!AIB.installed) {
    if (st === 'error') return h + '<p class="bad">⟦Couldn’t set up AI search.⟧</p><div class="meta">' + esc(AIB.err) + '</div>'
      + '<div class="aiacts"><button class="btn ghost" data-ai="close">⟦Not now⟧</button><button class="btn primary" data-ai="retry">⟦Try again⟧</button></div>';
    const sel = aiModelPick || AIB.model || 'medical', ex = MODEL_EX[sel] || MODEL_EX.medical;
    const dl = (models.find((m) => m.key === sel) || {}).dl || 70;
    return h + '<p>⟦Finds cards by meaning, even without the exact words.⟧</p>'
      + mseg(sel, 'aimpick') + '<div class="ex" style="margin-top:8px"><div>' + ex[0] + '</div><div class="a">→ ' + ex[1] + '</div></div>'
      + aiSteps(dl) + '<div class="meta">' + ex[2] + ' ⟦· free · stays on this computer⟧</div>'
      + '<div class="aiacts"><button class="btn ghost" data-ai="close">⟦Not now⟧</button><button class="btn primary" data-ai="install">⟦Download⟧</button></div>';
  }
  let body;
  if (st === 'index' && AIB.pstate && AIB.pstate !== 'error') st = 'ready';     // the indexer is on the pending model
  if (st === 'index') {
    const left = AIB.eta == null ? '' : AIB.eta < 60 ? ' ⟦Less than a minute left.⟧' : ' ' + '⟦About {n} min left.⟧'.replace('{n}', Math.round(AIB.eta / 60));
    body = bar(AIB.total ? AIB.done / AIB.total : 0) + num(AIB.paused ? '⟦Paused⟧' : '⟦Indexing your cards⟧', fmt(AIB.done) + ' ⟦of⟧ ' + fmt(AIB.total))
      + '<p>' + (AIB.paused ? '⟦Search works on indexed cards.⟧' : '⟦Search works on indexed cards now.⟧' + left) + '</p>';
  } else if (st === 'error') {
    body = '<p class="bad">⟦Indexing stopped.⟧</p><div class="meta">' + esc(AIB.err) + '</div>';
  } else {
    body = '<div class="meta" style="margin-bottom:4px">' + (AIB.total ? fmt(AIB.total) + ' ⟦notes indexed ·⟧ ' : '') + (AIB.mb || 0) + ' MB</div>';
  }
  const names = {};
  (D && D.decks || []).forEach((d) => { names[d.id] = d; });
  const skip = (AIB.skip || []).map(String);
  const chips = skip.map((id) => '<span class="chipx" title="' + esc(names[id] ? names[id].full : id) + '"><span>' + esc(names[id] ? names[id].name : '⟦Deck⟧') + '</span><button data-unskip="' + esc(id) + '" aria-label="⟦Include again⟧">' + ic('x') + '</button></span>').join('');
  const acts = '<div class="aiacts">' + (aiConfirm ? '<button class="btn danger" data-ai="remove">⟦Remove⟧ ' + (AIB.mb || '') + ' MB?</button>' : '<button class="btn danger ghost" data-ai="askremove">⟦Remove⟧</button>')
    + '<span class="sp"></span>' + (st === 'index' ? (AIB.paused ? '<button class="btn" data-ai="resume">⟦Resume⟧</button>' : '<button class="btn ghost" data-ai="pause">⟦Pause⟧</button>')
      : st === 'error' ? '<button class="btn" data-ai="retry">⟦Try again⟧</button>' : '<button class="btn" data-ai="reindex">⟦Reindex⟧</button>') + '</div>';
  const pick = aiPick ? '<div class="pick"><label class="find">' + ic('search') + '<input id="aiDeckQ" placeholder="⟦Find a deck⟧" autocomplete="off" value="' + esc(aiPickQ) + '"></label><div class="picks" id="aiPicks">' + aiPicksHTML() + '</div></div>' : '';
  return h + body + mseg(AIB.model, 'aimodel') + (aiAsk ? aiAskHTML() : aiPendHTML(bar, num)) + '<div class="aisec">⟦Leave out⟧</div><div class="chips">' + chips + '<button class="addk' + (aiPick ? ' on' : '') + '" data-aipick>⟦+ Deck⟧</button></div>' + pick + acts;
}
// another model that isn't downloaded: what it takes, before anything starts
function aiAskHTML() {
  const models = AIB.models || [], m = models.find((x) => x.key === aiAsk) || {}, ex = MODEL_EX[aiAsk] || MODEL_EX.medical;
  const cur = esc((models.find((x) => x.key === AIB.model) || {}).name || '');
  return '<div class="pendbox askbox"><div class="ex"><div>' + ex[0] + '</div><div class="a">→ ' + ex[1] + '</div></div>' + aiSteps(m.dl || 70, true)
    + '<p>⟦Search keeps using⟧ ' + cur + ' ⟦until it’s ready.⟧</p>'
    + '<div class="aiacts"><button class="btn ghost" data-ai="askno">⟦Cancel⟧</button><button class="btn primary" data-aimodel="' + esc(aiAsk) + '" data-now>⟦Download⟧ ' + esc(m.name || '') + '</button></div></div>';
}
// another model getting ready: searches keep the current one until it's done
function aiPendHTML(bar, num) {
  const ps = AIB.pstate, models = AIB.models || [];
  if (!AIB.pend || !ps) return '';
  const nm = (k) => esc((models.find((m) => m.key === k) || {}).name || k), name = nm(AIB.pend);
  if (ps === 'error') return '<div class="pendbox"><p class="bad">⟦Couldn’t set up⟧ ' + name + '.</p><div class="meta" style="margin-bottom:6px">' + esc(AIB.perr) + '</div>'
    + '<div class="aiacts"><button class="btn ghost" data-ai="pcancel">OK</button><button class="btn" data-aimodel="' + esc(AIB.pend) + '" data-now>⟦Try again⟧</button></div></div>';
  const f = ps === 'get' ? (AIB.psize ? AIB.pgot / AIB.psize : 0) : (AIB.ptotal ? AIB.pdone / AIB.ptotal : 0);
  const what = (ps === 'get' ? 'downloading' : 'indexing') + ((ps === 'get' ? AIB.psize : AIB.ptotal) ? ' · ' + Math.floor(100 * f) + '%' : '');
  const left = ps === 'index' && AIB.peta != null ? (AIB.peta < 60 ? ' ⟦Less than a minute left.⟧' : ' ⟦About⟧ ' + Math.round(AIB.peta / 60) + ' min left.') : '';
  return '<div class="pendbox"><div class="ph"><span><b>' + name + '</b> ' + what + '</span><button class="lk" data-ai="pcancel">⟦Cancel⟧</button></div>' + bar(f)
    + '<p>⟦Search uses⟧ ' + nm(AIB.model) + ' ⟦until it’s done.⟧' + left + '</p></div>';
}
function aiPicksHTML() {
  const skip = (AIB.skip || []).map(String), f = aiPickQ.trim().toLowerCase();
  const list = (D && D.decks || []).filter((d) => skip.indexOf(String(d.id)) < 0 && (!f || d.full.toLowerCase().indexOf(f) >= 0));
  if (!list.length) return '<div class="none">⟦No decks⟧</div>';
  return list.slice(0, 200).map((d) => '<button class="it" data-aiskip="' + esc(d.id) + '" title="' + esc(d.full) + '" style="padding-left:' + (7 + (f ? 0 : d.depth * 14)) + 'px"><span class="lbl">' + esc(f ? d.full.split('::').join(' › ') : d.name) + '</span></button>').join('');
}
function aiOpen() {
  const p = $('aiPop');
  closePops('aiPop'); aiConfirm = false; aiPick = false; aiPickQ = ''; aiModelPick = null; aiAsk = null;
  p.innerHTML = aiPopHTML(); p.hidden = false;
  const r = $('aiBtn').getBoundingClientRect(), top = document.querySelector('.top').getBoundingClientRect();
  p.style.top = (top.bottom + 6) + 'px';
  p.style.left = Math.max(8, Math.min(innerWidth - 308, r.right - 270)) + 'px';
}
function aiSkip(list) { send('eb:ai:' + JSON.stringify({ do: 'skip', v: list.map(Number) })); if (aiOn()) ask(); }
function renderAI() {
  const b = $('aiBtn');
  b.hidden = !INIT.ai;
  if (S.ai && !aiUsable()) S.ai = false;
  b.classList.toggle('on', S.ai);
  const pct = AIB.installed && AIB.state === 'index' && !(AIB.pstate && AIB.pstate !== 'error') && AIB.total ? ' <span class="pct">' + Math.floor(100 * AIB.done / AIB.total) + '%</span>' : '';
  b.innerHTML = ic('spark') + '⟦AI⟧' + pct;
  b.title = !aiUsable() ? '⟦Set up AI search⟧' : (S.ai ? '⟦AI search is on⟧' : '⟦Search by meaning⟧') + ' ⟦· right-click for settings⟧';
  b.setAttribute('aria-pressed', S.ai ? 'true' : 'false');
  $('q').placeholder = isPhone() ? '⟦Search cards⟧' : Q_HINT[S.ai ? 'on' : 'off'];
  renderBusy();
}
const BUSY_MIN = 300;
let busyOff = false;      // "Not now" was clicked for the tag suggestions
function renderBusy() {      // heavy AI work: say Anki may be slow
  const b = $('busy'); if (!b) return;
  const pc = (d, n) => Math.max(0, Math.min(99, Math.floor(100 * d / n))) + '%';
  let h = '';
  if (AIB.installed && AIB.state === 'index' && !AIB.paused && AIB.run >= BUSY_MIN && !(AIB.pstate && AIB.pstate !== 'error'))
    h = ic('spark') + '<span>⟦Updating AI search⟧ <span class="m">⟦· Anki may be slow ·⟧ ' + pc(AIB.done - (AIB.run0 || 0), AIB.run) + '</span></span><button data-ai="pause">⟦Pause⟧</button>';
  else if (AIB.tagw && AIB.tagw.todo && !busyOff)
    h = ic('spark') + '<span>⟦Getting tag suggestions ready⟧ <span class="m">⟦· Anki may be slow ·⟧ ' + pc(AIB.tagw.done, AIB.tagw.todo) + '</span></span><button id="busyTag">⟦Not now⟧</button>';
  if (!AIB.tagw) busyOff = false;
  const show = !!h && !document.querySelector('.tut-card, .tut-tip');
  if (h !== b._h) { b.innerHTML = h; b._h = h; }
  b.hidden = !show; document.body.classList.toggle('busyon', show);
}
renderAI();
document.addEventListener('click', (e) => {
  const q = (s) => e.target.closest(s);
  if (CX && ctxClick(q)) return;
  if ($('ssSave') && !q('#ssSave') && !q('#ssBtn')) ssClose();
  if (q('#ssPop')) {
    if (q('[data-sssave]')) { ssSaveRecent(+q('[data-sssave]').dataset.sssave); return; }
    if (q('[data-ssdel]')) { ssDel(q('[data-ssdel]').dataset.ssdel); return; }
    if (q('[data-ssopen]')) { const x = ssGet(q('[data-ssopen]').dataset.ssopen); if (x) ssApply(x.s); return; }
    return;
  }
  if (q('#ssBtn')) { if ($('ssSave')) ssClose(); else ssSaveOpen(); return; }
  if (q('#ssSave')) { if (q('#ssOk')) ssSaveGo(); else if (q('#ssCancel')) ssClose(); else if (q('#ssRemove')) ssRemoveGo(); return; }
  if (G && $('tagPop') && !$('tagPop').hidden) {
    if (q('#tagPop')) { if (inG(() => sgClick(q))) return; }
    else if (!q('#slTag')) { hideTP(); G = null; }
  }
  if (!$('aiPop').hidden && !q('#aiPop') && !q('#aiBtn')) $('aiPop').hidden = true;     // any click outside closes it
  if ((DD || SMPOP != null) && !q('#sugg')) { DD = null; SMPOP = null; renderSugg(); }   // a click elsewhere closes the tag menus
  if (TC && q('#tcPop')) {
    if (q('[data-tcc]')) send('eb:tagcolor:' + JSON.stringify({ key: TC.key, color: q('[data-tcc]').dataset.tcc }));
    else if (q('#tcCustom')) send('eb:tagpick:' + JSON.stringify({ key: TC.key }));
    else if (q('#tcClear')) send('eb:tagcolor:' + JSON.stringify({ key: TC.key, color: null, inherited: !TC.own }));
    else if (q('#tcRen')) { tcRename(); return; }
    else if (q('#tcFadd') || q('#tcFnot')) addFilter(TC.key, !!q('#tcFnot'));
    else if (q('#tcFrm')) dropFilter(TC.key);
    else if (q('#tcFor')) { if (fGroups().length === 1) addOr(TC.key, 0); else { tcOrList(); return; } }
    else if (q('[data-tcor]')) addOr(TC.key, +q('[data-tcor]').dataset.tcor);
    else if (q('#tcDel')) send('eb:tagdel:' + JSON.stringify({ key: TC.key }));
    else if (q('#tcRenOk')) { tcRenameGo(); return; }
    else if (q('#tcRenNo')) { /* closes below */ }
    else return;
    $('tcPop').hidden = true; TC = null;
    return;
  }
  if (!$('tcPop').hidden) $('tcPop').hidden = true;       // any click elsewhere closes it
  if (q('#undoBtn')) { $('toast').hidden = true; send('eb:undo'); return; }
  if (q('#toastAct')) { $('toast').hidden = true; send(q('#toastAct').dataset.cmd); return; }
  if (q('#busyTag')) { busyOff = true; renderBusy(); send('eb:tagwait'); return; }
  if (q('#themeBtn')) {
    const p = $('themePop'), open = p.hidden; closePops();
    if (open) {
      p.innerHTML = themePopHTML();
      p.hidden = false;
    }
    return;
  }
  if (q('[data-mode]')) { send('eb:mode:' + q('[data-mode]').dataset.mode); return; }
  if (q('[data-theme-key]')) { send('eb:theme:' + q('[data-theme-key]').dataset.themeKey); closePops(); return; }
  if (q('[data-tmenu]') || q('[data-tmfrom]')) { openTm(q('[data-tmenu]') || q('[data-tmfrom]')); return; }
  if (q('[data-tsort]')) { S.sort = 'tag'; S.rev = q('[data-tsort]').dataset.tsort === '1'; S.baseSort = 'tag'; closePops(); renderTop(); ask(); savePrefs(); return; }
  if (q('[data-tsrc]')) { S.tsrc = q('[data-tsrc]').dataset.tsrc; closePops(); ask(true); savePrefs(); return; }
  if (q('#colBtn')) { const p = $('colPop'), open = p.hidden; closePops(); if (open) { p.innerHTML = colPopHTML(); p.hidden = false; } return; }
  if (q('[data-col]')) { const k = q('[data-col]').dataset.col, was = S.cols.length; S.cols = S.cols.includes(k) ? S.cols.filter((x) => x !== k) : Object.keys(COLS).filter((x) => x === k || S.cols.includes(x) || (!was && x === 'due'));
    $('colPop').innerHTML = colPopHTML(); syncCols(); renderRows(true); savePrefs(); return; }
  if (q('[data-csort]')) { const k = q('[data-csort]').dataset.csort; if (S.sort === k) S.rev = !S.rev; else { S.sort = k; S.rev = false; } S.baseSort = k; renderTop(); ask(); savePrefs(); return; }
  if (q('#sortBtn')) { const p = $('sortPop'), open = p.hidden; closePops(); if (open) { const ks = BASE_SORTS.concat(S.cols.map((c) => COLS[c][1]).filter((k) => k && !BASE_SORTS.includes(k) && (k !== 'tag' || TSRC))); if (SORTS[S.sort] && !ks.includes(S.sort)) ks.push(S.sort);
    p.innerHTML = (ranked() ? ['rel'] : []).concat(ks).map((k) => '<button class="it' + (S.sort === k ? ' on' : '') + '" data-sort="' + k + '"><span class="lbl">' + (k === S.sort ? sortName(k) : k === 'rel' ? relName() : SORTS[k]) + '</span></button>').join(''); p.hidden = false; } return; }
  if (q('[data-sort]')) { const k = q('[data-sort]').dataset.sort; if (k !== S.sort && k !== 'rel') S.rev = false; S.sort = k; if (S.sort !== 'rel') S.baseSort = S.sort; closePops(); ask(); savePrefs(); return; }
  if (q('#aiBtn')) {
    e.preventDefault();
    if (!aiUsable()) { if ($('aiPop').hidden) aiOpen(); else $('aiPop').hidden = true; return; }
    $('aiPop').hidden = true;
    const was = ranked(), v = $('q').value;
    S.ai = !S.ai; renderAI(); savePrefs();
    if (v.trim() || S.q.trim()) setQ(v, true, was);
    $('q').focus(); return;
  }
  if (q('[data-ai]')) {
    const d = q('[data-ai]').dataset.ai;
    if (d === 'close') { $('aiPop').hidden = true; return; }
    if (d === 'askremove') { aiConfirm = true; $('aiPop').innerHTML = aiPopHTML(); return; }
    if (d === 'askno') { aiAsk = null; $('aiPop').innerHTML = aiPopHTML(); return; }
    aiConfirm = false; send('eb:ai:' + JSON.stringify(d === 'install' ? { do: d, model: aiModelPick || AIB.model } : { do: d })); return;
  }
  if (q('[data-aimpick]')) { aiModelPick = q('[data-aimpick]').dataset.aimpick; $('aiPop').innerHTML = aiPopHTML(); return; }
  if (q('[data-aimodel]')) {
    const b = q('[data-aimodel]'), k = b.dataset.aimodel, m = (AIB.models || []).find((x) => x.key === k) || {};
    if (k === AIB.model) { if (aiAsk) { aiAsk = null; $('aiPop').innerHTML = aiPopHTML(); } return; }
    if (!b.hasAttribute('data-now') && m.dl && k !== AIB.pend) { aiAsk = aiAsk === k ? null : k; $('aiPop').innerHTML = aiPopHTML(); return; }      // needs a download: ask first
    aiAsk = null; send('eb:ai:' + JSON.stringify({ do: 'model', v: k })); return;
  }
  if (q('[data-aipick]')) { aiPick = !aiPick; aiPickQ = ''; $('aiPop').innerHTML = aiPopHTML(); if (aiPick) $('aiDeckQ').focus(); return; }
  if (q('[data-aiskip]')) { aiPick = false; aiSkip((AIB.skip || []).concat([q('[data-aiskip]').dataset.aiskip])); return; }
  if (q('[data-unskip]')) { const id = q('[data-unskip]').dataset.unskip; aiSkip((AIB.skip || []).filter((x) => String(x) !== id)); return; }
  if (isPhone() && q('.crumbs')) { $('app').classList.add('rail-open'); return; }      // the deck name opens decks and tags
  if (q('#railBtn')) {
    if (innerWidth <= 900) $('app').classList.toggle('rail-open');
    else { S.railHide = !S.railHide; syncRail(); fitCols(); savePrefs(); }
    return;
  }
  if (q('#scrim')) { $('app').classList.remove('rail-open'); return; }
  if (q('[data-view]')) { S.view = q('[data-view]').dataset.view; S.limit = 1000; confirmAll = null; $('app').classList.remove('rail-open'); ask(); return; }
  if (q('[data-tab]')) { S.tab = q('[data-tab]').dataset.tab; renderRail(); savePrefs(); return; }
  if (q('#colAll')) { e.preventDefault(); collapseAll(); return; }
  if (q('[data-dtw]')) { const k = q('[data-dtw]').dataset.dtw; if (S.dexp[k]) delete S.dexp[k]; else S.dexp[k] = 1; $('area').innerHTML = deckArea(); syncCol(); savePrefs(); return; }
  if (q('[data-deck]')) { setDeck(q('[data-deck]').dataset.deck); return; }
  if (q('[data-tw]')) {
    const k = q('[data-tw]').dataset.tw, l = exp(), i = l.indexOf(k), forced = forcedOpen().indexOf(k) >= 0;
    if (i >= 0 || forced) { if (i >= 0) l.splice(i, 1); if (forced) S.shut.push(k); }
    else { l.push(k); S.shut = S.shut.filter((x) => x !== k); }
    syncCol(); askTree(); savePrefs(); return;
  }
  if (q('[data-tadd]')) { addFilter(q('[data-tadd]').dataset.tadd, false); return; }
  if (q('[data-trm]')) { dropFilter(q('[data-trm]').dataset.trm); return; }
  if (q('[data-ftrm]')) { dropFilter(q('[data-ftrm]').dataset.ftrm); return; }
  if (q('.tjoin[data-j]')) { flipJoin(q('.tjoin[data-j]').dataset.j); return; }
  if (q('[data-tfocus]')) {
    const k = q('[data-tfocus]').dataset.tfocus;
    if (k) S.focus[S.deck] = k; else delete S.focus[S.deck];
    $('rail').scrollTop = 0; askTree(); savePrefs(); return;
  }
  if (q('[data-pin]')) { const k = q('[data-pin]').dataset.pin, l = pins(), i = l.indexOf(k); if (i >= 0) l.splice(i, 1); else l.push(k); askTree(); savePrefs(); return; }
  if (q('[data-tagrm]') || q('[data-tagin]')) { const b = q('[data-tagrm]') || q('[data-tagin]'), rm = !!b.dataset.tagrm; if (C) send('eb:' + (rm ? 'tagrm' : 'tagin') + ':' + JSON.stringify({ nid: C.nid, tag: rm ? b.dataset.tagrm : b.dataset.tagin })); return; }
  if (q('[data-tag]')) {
    const b = q('[data-tag]'), k = b.dataset.tag;
    if (!isPhone() && !b.dataset.crumb && (e.metaKey || e.ctrlKey || e.altKey)) { if (inFilter(k)) dropFilter(k); else addFilter(k, e.altKey); return; }
    setTag(S.tag === k && q('#rail') && !S.more.length ? null : k, b.dataset.anc ? JSON.parse(b.dataset.anc) : null); return;
  }
  if (q('#slidesBtn')) { const p = $('slidesPop'), open = p.hidden; closePops('slidesPop'); if (!open) { p.hidden = true; return; } if (SLBUSY && SLBUSY.error) SLBUSY = null; p.innerHTML = slPopHTML(); p.hidden = false; send('eb:slides:' + JSON.stringify({ act: 'recent' })); return; }
  if (q('#slInfoBtn')) { slInfoShow(q('#slInfoBtn')); return; }
  if (q('#slPick')) { send('eb:slides:' + JSON.stringify({ act: 'pick' })); return; }
  if (q('[data-slforget]')) { send('eb:slides:' + JSON.stringify({ act: 'forget', key: q('[data-slforget]').dataset.slforget })); return; }
  if (q('[data-slrec]')) { const k = q('[data-slrec]').dataset.slrec; if (SL && S.lec === k) { $('slidesPop').hidden = true; return; } send('eb:slides:' + JSON.stringify({ act: 'open', key: k })); return; }
  if (q('[data-slide]')) { pickSlide(+q('[data-slide]').dataset.slide, e.metaKey || e.ctrlKey || e.shiftKey); return; }
  if (q('[data-slsusp]')) { const on = q('[data-slsusp]').dataset.slsusp === 'on', rs = slSel() || []; setSusp(rs.filter((r) => (r.st === 's') !== on).map((r) => r.id), on); return; }
  if (q('#slTag')) {
    const p = $('tagPop'), open = p.hidden; closePops('tagPop'); if (!open) { p.hidden = true; G = null; return; }
    if (smartTag()) {
      if (DD || PICK != null) { DD = null; PICK = null; renderSugg(); }
      const id = 'g:' + SL.key;
      G = GS[id] = GS[id] || { id, SG: { cid: id, state: 'wait' }, EDIT: null, PICK: null, DD: null, SGMSG: '' };
      p.classList.add('gtag'); p.hidden = false;
      inG(() => { renderSugg(); if (G.SG.state === 'wait') askSugg(true); });
      return;
    }
    p.classList.remove('gtag');
    p.innerHTML = '<div class="find">' + ic('tag') + '<input id="newTag" data-lec="1" placeholder="⟦Tag name, then Enter⟧" autocomplete="off" value="' + esc(SL.tag || '') + '"></div><div class="cap">⟦Use :: for a subtag⟧</div>';
    p.hidden = false; setTimeout(() => { $('newTag').focus(); $('newTag').select(); }, 0); return;
  }
  if (q('[data-clear]')) { const k = q('[data-clear]').dataset.clear; if (k === 'lec') { closeLec(); S.limit = 1000; ask(); return; } if (k === 'view') S.view = 'all'; if (k === 'set') { setClear(); ask(); return; } if (k === 'sim') { simClear(); if (S.sort === 'rel' && !ranked()) S.sort = S.baseSort; S.limit = 1000; } if (k === 'q') { $('q').value = ''; setQ('', true); return; } ask(); return; }
  if (q('#clearAll')) { if (S.lec) closeLec(); S.view = 'all'; S.sim = null; if (S.set) { S.deck = homeDeck(); S.set = null; } $('q').value = ''; S.tag = null; S.more = []; S.status = 'all'; setQ('', true); return; }
  if (q('[data-rs]')) { const id = +q('[data-rs]').dataset.rs, r = D.rows.find((x) => x.id === id); setSusp([id], r.st !== 's'); return; }
  if (q('[data-status]')) { S.status = q('[data-status]').dataset.status; confirmAll = null; S.limit = 1000; ask(); return; }
  if (q('[data-allsusp]')) { confirmAll = q('[data-allsusp]').dataset.allsusp; renderHead(); return; }
  if (q('#allNo')) { confirmAll = null; renderHead(); return; }
  if (q('[data-uwun]')) { keepIds(D.rows.map((r) => r.id)); send('eb:suspall:' + JSON.stringify({ on: false })); return; }
  if (q('[data-uwcopy]')) { send('eb:copy:' + D.uw.miss.join(', ')); return; }
  if (q('[data-uwpick]')) { uwPick(); return; }
  if (q('#allYes')) { const on = confirmAll === 'on'; confirmAll = null; keepIds(D.rows.map((r) => r.id)); send('eb:suspall:' + JSON.stringify({ on })); renderHead(); return; }
  if (q('#pvSusp') || q('#pvActS')) { if (C) setSusp([C.id], C.st !== 's'); return; }
  if (q('#pvActF')) { if (C) flag([C.id]); return; }
  if (q('#pvActE')) { if (C) send('eb:edit:' + JSON.stringify({ ids: [C.id] })); return; }
  if (q('#pvBack')) { closeCard(); return; }
  if (q('#pvPrev') || q('#pvNext')) { const i = D.rows.findIndex((r) => r.id === cur), n = D.rows[i + (q('#pvNext') ? 1 : -1)]; if (n) setCur(n.id); return; }
  if (q('.row')) {
    const id = +q('.row').dataset.id;
    if (PICKING) { pickTap(id); return; }
    if (e.shiftKey) { selectRange(id); return; }
    if (e.metaKey || e.ctrlKey) { toggleOne(id); return; }
    setCur(id); if (isPhone()) openCard(); return;
  }
  if (q('[data-bulk]')) {
    const k = q('[data-bulk]').dataset.bulk, ids = selected();
    if (k === 'clear') { pickEnd(); return; }
    if (k === 'all') return selectAll();
    if ((k === 'susp' || k === 'unsusp') && allSel()) { keepIds(D.rows.map((r) => r.id)); send('eb:suspall:' + JSON.stringify({ on: k === 'susp' })); return; }
    if (k === 'susp') return setSusp(D.rows.filter((r) => sel.has(r.id) && r.st !== 's').map((r) => r.id), true);
    if (k === 'unsusp') return setSusp(D.rows.filter((r) => sel.has(r.id) && r.st === 's').map((r) => r.id), false);
    if (k === 'flag') return flag(ids);
    if (k === 'edit') return send('eb:edit:' + JSON.stringify({ ids }));
    if (k === 'tag') {
      const p = $('tagPop'), open = p.hidden; closePops('tagPop'); if (!open) { p.hidden = true; return; }
      p.innerHTML = '<div class="find">' + ic('tag') + '<input id="newTag" placeholder="⟦Tag name, then Enter⟧" autocomplete="off"></div><div class="cap">⟦Use :: for a subtag⟧</div>';
      p.hidden = false; setTimeout(() => $('newTag').focus(), 0); return;
    }
    if (k === 'move') {
      const p = $('movePop'), open = p.hidden; closePops('movePop'); if (!open) { p.hidden = true; return; }
      p.innerHTML = '<div class="cap">⟦Move⟧ ' + plural(ids.length, 'card') + ' ⟦to⟧</div>' + D.decks.map((d) => '<button class="it" data-moveto="' + d.id + '" style="padding-left:' + (8 + d.depth * 14) + 'px"><span class="lbl">' + esc(d.name) + '</span></button>').join('');
      p.hidden = false; return;
    }
  }
  if (q('[data-moveto]')) { send('eb:move:' + JSON.stringify({ ids: selected(), did: q('[data-moveto]').dataset.moveto })); closePops(); return; }
  if (sgClick(q)) return;
  if (q('#simBtn') && C) { simGo(C.id); return; }
  if (q('#edOpen')) { edOpen(C && C.frontName); return; }
  if (q('#edDone')) { edClose(); return; }
  if (q('[data-addf]')) {
    const b = q('[data-addf]'), i = b.dataset.addf, w = document.querySelector('#edBox [data-fw="' + i + '"]');
    b.remove(); if (!document.querySelector('#edBox .addf')) { const r = document.querySelector('#edBox .addrow'); if (r) r.remove(); }
    if (w) { w.classList.remove('hide'); w.querySelector('.ed').focus(); }
    return;
  }
  if (q('#editBtn')) { send('eb:edit:' + JSON.stringify({ ids: [cur] })); return; }
  if (q('#flagBtn')) { if (C) { keepIds([C.id]); send('eb:flag:' + JSON.stringify({ ids: [C.id], flag: C.flag ? 0 : 1 })); } return; }
  if (q('#resetBtn')) { confirmReset = true; renderPreview(); return; }
  if (q('#resetNo')) { confirmReset = false; renderPreview(); return; }
  if (q('#resetYes')) { confirmReset = false; send('eb:reset:' + JSON.stringify({ ids: [cur] })); return; }
  if (!q('.pop')) closePops();
});
document.addEventListener('input', (e) => {
  const id = e.target.id;
  if (id === 'aiDeckQ') { aiPickQ = e.target.value; $('aiPicks').innerHTML = aiPicksHTML(); return; }
  if (id === 'q') {
    clearTimeout(qTimer); uwSug(false); ssOpen(!e.target.value.trim());
    if (INIT.uw && /^[\d\s,;]+$/.test(e.target.value) && (e.target.value.match(/\d+/g) || []).length > 1) setQ(e.target.value);
    else if (!S.ai) qTimer = setTimeout(() => setQ(e.target.value), 300);
    else if (!e.target.value.trim() && S.q.trim()) setQ('');
  }
  if (id === 'tfind') { clearTimeout(tTimer); tTimer = setTimeout(() => { S.tfind = e.target.value; askTree(); }, 250); }
  if (id === 'dfind') { S.dfind = e.target.value; $('area').innerHTML = deckArea(); syncCol(); }
  if (id === 'sgFind' && G && e.target.closest('#tagPop')) { inG(() => { if (DD) { DD.q = e.target.value; $('tagPop').querySelector('#sgRes').innerHTML = ddRes(); } }); return; }
  if (id === 'sgFind' && DD) { DD.q = e.target.value; $('sgRes').innerHTML = ddRes(); }
});
$('list').addEventListener('scroll', () => { drawNear(); maybeLoadMore(); }, { passive: true });
document.addEventListener('toggle', (e) => {
  if (e.target.id === 'ptagBox' && S.tagsOpen !== e.target.open) { S.tagsOpen = e.target.open; savePrefs(); }
  const g = e.target.dataset && e.target.dataset.tg;
  if (g && tgOpen(g) !== e.target.open) { S.tgOpen[g] = e.target.open ? 1 : 0; savePrefs(); }
}, true);
document.addEventListener('keydown', (e) => {
  const typing = /^(INPUT|TEXTAREA)$/.test(e.target.tagName) || e.target.isContentEditable;
  if (ctxKey(e)) return;
  if (e.target.id === 'tcRenIn') { if (e.key === 'Enter') { e.preventDefault(); tcRenameGo(); } else if (e.key === 'Escape') { e.preventDefault(); $('tcPop').hidden = true; TC = null; } return; }
  if (e.target.closest && e.target.closest('#edBox .ed')) {
    if (e.key === 'Escape' || (e.key === 'Enter' && (e.metaKey || e.ctrlKey))) { e.preventDefault(); edClose(); return; }
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); document.execCommand('insertLineBreak'); return; }
    if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.code === 'KeyC' && C && C.cloze) { e.preventDefault(); edCloze(e.altKey); return; }
    return;
  }
  if (e.target.id === 'ssName') { if (e.key === 'Enter') { e.preventDefault(); ssSaveGo(); } else if (e.key === 'Escape') { e.preventDefault(); ssClose(); } return; }
  if (e.target.id === 'q' && $('ssPop')) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); ssMove(e.key === 'ArrowDown' ? 1 : -1); return; }
    if (e.key === 'Enter' && ssHi >= 0) { e.preventDefault(); const el = document.querySelectorAll('#ssPop .it')[ssHi]; const x = el && ssGet(el.dataset.ssopen); if (x) ssApply(x.s); return; }
    if (e.key === 'Escape') { e.preventDefault(); ssOpen(false); return; }
  }
  if (e.target.id === 'q' && e.key === 'Enter' && $('uwSug')) { e.preventDefault(); uwPick(); return; }
  if (e.target.id === 'q' && e.key === 'Escape' && $('uwSug')) { e.preventDefault(); uwSug(false); return; }
  if (e.target.id === 'q' && e.key === 'Enter' && S.ai) { e.preventDefault(); setQ(e.target.value, true); return; }
  if (e.target.id === 'sgFind' && G && e.target.closest('#tagPop')) {
    inG(() => {
      if (e.key === 'Escape') { e.preventDefault(); DD = null; renderSugg(); return; }
      if (e.key === 'Enter') { e.preventDefault(); const f = $('tagPop').querySelector('#sgRes [data-ddpick]'); if (f && DD) ddSet(DD.lv, JSON.parse(f.dataset.ddpick)); }
    });
    return;
  }
  if (e.target.id === 'sgFind') {
    if (e.key === 'Escape') { e.preventDefault(); DD = null; renderSugg(); return; }
    if (e.key === 'Enter') { e.preventDefault(); const f = document.querySelector('#sgRes [data-ddpick]'); if (f && DD) ddSet(DD.lv, JSON.parse(f.dataset.ddpick)); return; }
    return;
  }
  if (e.target.id === 'tmFind' && e.key === 'Enter') { e.preventDefault(); const f = document.querySelector('#tmRes .res'); if (f) f.click(); return; }
  if (e.target.id === 'newTag' && e.key === 'Enter') {
    const v = e.target.value.trim(), ids = e.target.dataset.lec ? (slSel() || D.rows).map((r) => r.id) : selected();
    if (v && ids.length) { send('eb:addtag:' + JSON.stringify({ ids, tag: v })); closePops(); }
    return;
  }
  if (e.key === 'Escape' && (DD || SMPOP != null)) { DD = null; SMPOP = null; renderSugg(); return; }
  if (e.key === 'Escape') {
    if (typing) e.target.blur();
    if ($('app').classList.contains('pv-open') && !typing) { closeCard(); return; }
    closePops(); $('app').classList.remove('rail-open');
    if (confirmAll) { confirmAll = null; renderHead(); }
    else if (sel.size > 1) { sel = new Set([cur]); renderHead(); updateSel(); }
    else if (confirmReset) { confirmReset = false; renderPreview(); }
    return;
  }
  if (!D) return;
  if (!typing && (e.metaKey || e.ctrlKey) && e.key === 'a') { e.preventDefault(); selectAll(); return; }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  const i = D.rows.findIndex((r) => r.id === cur);
  if (e.key === 'ArrowDown' || e.key === 'j') { e.preventDefault(); if (D.rows[i + 1]) setCur(D.rows[i + 1].id, e.shiftKey); }
  else if (e.key === 'ArrowUp' || e.key === 'k') { e.preventDefault(); if (i > 0) setCur(D.rows[i - 1].id, e.shiftKey); }
  else if (e.key === 's') { const ids = selected(); if (ids.length) toggleSusp(ids); }
  else if (e.key === 'f') { const ids = selected(); if (ids.length) flag(ids); }
  else if (e.key === 'e') { const ids = selected(); if (ids.length) send('eb:edit:' + JSON.stringify({ ids })); }
  else if (e.key === 'm') simGo(cur);
  else if ((e.key === 't' || e.key === 'T') && INIT.aiTags && C) tagNow(e.shiftKey);
  else if (e.key === '/') { e.preventDefault(); $('q').focus(); }
});
/* ---------- resizing the tag column and the card panel ---------- */
const body = document.querySelector('.body');
function fitCols() {
  const W = body.clientWidth, narrow = innerWidth <= 900;
  if (S.railw) S.railw = Math.max(180, Math.min(480, S.railw));
  if (S.pvw) S.pvw = Math.max(260, Math.min(760, S.pvw, W - (narrow ? 0 : (S.railw || $('rail').offsetWidth)) - 340));
  body.style.setProperty('--railw', S.railw ? S.railw + 'px' : '');
  body.style.setProperty('--pvw', S.pvw ? S.pvw + 'px' : '');
  if (!S.railw) body.style.removeProperty('--railw');
  if (!S.pvw) body.style.removeProperty('--pvw');
  $('gutL').style.left = ($('rail').offsetWidth - 4) + 'px';
  $('gutR').style.right = ($('preview').offsetWidth - 4) + 'px';
  drawHL(); padCols(); fitPvHead();
}
let drag = null;
['gutL', 'gutR'].forEach((id) => {
  const g = $(id);
  g.addEventListener('mousedown', (e) => {
    e.preventDefault();
    drag = { id, x: e.clientX, w: id === 'gutL' ? $('rail').offsetWidth : $('preview').offsetWidth };
    g.classList.add('on'); $('app').classList.add('resizing');
  });
  g.addEventListener('dblclick', () => { if (id === 'gutL') S.railw = 0; else S.pvw = 0; fitCols(); savePrefs(); });
});
document.addEventListener('mousemove', (e) => {
  if (!drag) return;
  const dx = e.clientX - drag.x;
  if (drag.id === 'gutL') S.railw = Math.round(drag.w + dx); else S.pvw = Math.round(drag.w - dx);
  fitCols();
});
document.addEventListener('mouseup', () => {
  if (!drag) return;
  $(drag.id).classList.remove('on'); $('app').classList.remove('resizing');
  drag = null; savePrefs();
});
window.addEventListener('resize', () => { syncRail(); fitCols(); });

/* ---------- phones and touch screens ---------- */
let PICKING = false;      // selecting several on a touch screen (started with a long-press)
function openCard() { $('app').classList.add('pv-open'); $('preview').scrollTop = 0; syncCardBars(); }
function closeCard() {
  $('app').classList.remove('pv-open');
  showRow(cur, 'nearest');
}
// a card wider than the screen can still be moved sideways to read it
function sideRoom() { const p = $('preview'); p.classList.toggle('wide', p.scrollWidth > p.clientWidth + 2); }
function syncCardBars() {
  if (!D) return;
  const i = D.rows.findIndex((r) => r.id === cur), c = C && C.id === cur ? C : null;
  $('pvPos').textContent = i >= 0 ? fmt(i + 1) + ' ⟦of⟧ ' + fmt(D.total) : '';
  $('pvPrev').disabled = i <= 0; $('pvNext').disabled = i < 0 || i >= D.rows.length - 1;
  const s = c && c.st === 's';
  $('pvActS').innerHTML = ic(s ? 'play' : 'pause') + (s ? '⟦Unsuspend⟧' : '⟦Suspend⟧');
  $('pvActF').innerHTML = ic('flag') + (c && +c.flag ? '⟦Flagged⟧' : '⟦Flag⟧'); $('pvActF').classList.toggle('on', !!(c && +c.flag));
  $('pvActE').innerHTML = ic('out') + '⟦Open⟧';
  if (TOUCH) requestAnimationFrame(sideRoom);
}
const syncPh = () => { $('q').placeholder = isPhone() ? '⟦Search cards⟧' : Q_HINT[S.ai ? 'on' : 'off']; };
syncPh();
$('pvBack').innerHTML = ic('left') + '<span>⟦List⟧</span>'; $('pvPrev').innerHTML = ic('up'); $('pvNext').innerHTML = ic('down');
syncCardBars();
function startPick(id) {
  PICKING = true; $('app').classList.add('picking');
  sel = new Set([id]); cur = id; anchor = id; C = null; edLeave();
  renderHead(); updateSel(); loadCard();
}
function pickTap(id) {
  if (sel.has(id) && sel.size === 1) { PICKING = false; $('app').classList.remove('picking'); renderHead(); updateSel(); return; }
  if (sel.has(id)) { sel.delete(id); if (cur === id) cur = [...sel].pop(); } else { sel.add(id); cur = id; }
  renderHead(); updateSel();
}
PHONE_Q.addEventListener('change', () => { $('app').classList.remove('pv-open', 'rail-open'); syncPh(); if (D) renderRows(); syncCols(); fitCols(); });
if (TOUCH) {
  // swipe a card left to suspend it or right to unsuspend; hold one to start selecting several
  let sw = null, noClick = 0;
  const list = $('list');
  list.addEventListener('touchstart', (e) => {
    const row = e.target.closest('.row');
    if (sw) clearTimeout(sw.hold);
    if (!row || e.touches.length > 1 || e.target.closest('.rs')) { sw = null; return; }
    const t = e.touches[0];
    sw = { row, id: +row.dataset.id, x0: t.clientX, y0: t.clientY, dx: 0, lock: null };
    if (!PICKING) sw.hold = setTimeout(() => { if (sw && !sw.lock) { sw.lock = 'hold'; noClick = Date.now(); startPick(sw.id); } }, 480);
  }, { passive: true });
  list.addEventListener('touchmove', (e) => {
    if (!sw || sw.lock === 'hold') return;
    const t = e.touches[0], dx = t.clientX - sw.x0, dy = t.clientY - sw.y0;
    if (!sw.lock && (Math.abs(dx) > 9 || Math.abs(dy) > 9)) { clearTimeout(sw.hold); sw.lock = !PICKING && !(dx > 0 && fromEdge(sw.x0)) && Math.abs(dx) > Math.abs(dy) * 1.3 ? 'x' : 'y'; }
    if (sw.lock === 'y' && document.activeElement === $('q')) $('q').blur();      // scrolling puts the keyboard away
    if (sw.lock !== 'x') return;
    e.preventDefault();
    const r = D && D.rows.find((x) => x.id === sw.id), can = r && (dx < 0 ? r.st !== 's' : r.st === 's');
    sw.dx = can ? dx : dx * .2; sw.can = can && Math.abs(dx) > 80;
    sw.row.classList.toggle('swl', dx < 0 && can); sw.row.classList.toggle('swr', dx > 0 && can);
    sw.row.style.transform = 'translateX(' + Math.round(sw.dx) + 'px)';
  }, { passive: false });
  const end = () => {
    if (!sw) return;
    clearTimeout(sw.hold);
    const { row, id, dx, can, lock } = sw; sw = null;
    if (lock === 'hold') noClick = Date.now();
    if (lock !== 'x') return;
    noClick = Date.now();
    row.classList.add('swback'); row.style.transform = '';
    setTimeout(() => { row.classList.remove('swback', 'swl', 'swr'); }, 200);
    if (can) setSusp([id], dx < 0);
  };
  list.addEventListener('touchend', end); list.addEventListener('touchcancel', end);
  // the tap a swipe or a hold ends with isn't a click on the card
  list.addEventListener('click', (e) => { if (Date.now() - noClick < 450) { noClick = 0; e.stopPropagation(); e.preventDefault(); } }, true);
  list.addEventListener('contextmenu', (e) => { if (e.target.closest('.row')) e.preventDefault(); }, true);

  // back from an open card (right); the side panel comes in from the screen's left edge (right) and goes (left)
  swipeAway([$('preview'), $('pvTop'), $('pvAct')], [$('preview'), $('pvTop'), $('pvAct')], 1,
    () => isPhone() && $('app').classList.contains('pv-open'), closeCard);
  $('preview').addEventListener('touchstart', sideRoom, { passive: true });
  const rail = $('rail'), open = (on) => $('app').classList.toggle('rail-open', on), isOpen = () => $('app').classList.contains('rail-open');
  // k: how much of it is in, 0 to 1; null once the finger is off
  const slide = (k) => {
    const s = $('scrim').style;
    s.transition = k === null ? '' : 'none'; s.visibility = k === null ? '' : 'visible'; s.opacity = k === null ? '' : k;
    if (k !== null) rail.style.transform = 'translate3d(' + -104 * (1 - k) + '%,0,0)';
  };
  swipeAway([rail, $('scrim')], [rail], -1, () => innerWidth <= 900 && isOpen(), () => open(false), null, (d, w) => slide(d === null ? null : 1 - Math.min(1, d / w)));
  const layers = () => PICKING || [...document.querySelectorAll('.pop')].some((p) => !p.hidden && p.offsetWidth);
  swipeAway([$('app')], [rail], 1, (x) => innerWidth <= 900 && fromEdge(x) && !/pv-open|rail-open/.test($('app').className), () => {
    if (layers()) { closePops(); if (PICKING) pickEnd(); return; }
    if (document.activeElement === $('q')) $('q').blur();
    open(true);
  }, () => layers(), (d, w) => slide(d === null ? null : Math.min(1, d / w)));
}
function fromEdge(x) { return x <= 40; }
function pickEnd() { PICKING = false; $('app').classList.remove('picking'); sel = new Set([cur]); renderHead(); updateSel(); }
// Swipe something away: it goes with the finger, and on letting go it leaves (a third of the way, or a
// quick flick) or comes back. on: what hears the finger; els: what moves; dir: 1 right, -1 left;
// can(x): there's something to swipe now; done(): it's going; still(): it only goes, without moving first;
// look(d, w): how it looks d px into a swipe over w px, if it's not just moved along; d is null when it's let go.
function swipeAway(on, els, dir, can, done, still, look) {
  let g = null, raf = 0;
  const own = (t) => {      // has a sideways drag of its own, or text is being typed or picked there
    if (String(getSelection())) return true;
    for (; t && t !== document.body; t = t.parentElement) {
      if (t.isContentEditable && t.contains(document.activeElement) || t.tagName === 'INPUT' && t.type === 'range') return true;
      if (t.scrollWidth > t.clientWidth + 2 && /auto|scroll/.test(getComputedStyle(t).overflowX) && t.scrollLeft * dir > (dir > 0 ? 0 : t.clientWidth - t.scrollWidth)) return true;
    }
    return false;
  };
  const draw = () => { raf = 0; if (g && g.go && look) look(g.d, g.w); else if (g && g.go) els.forEach((e) => { e.style.transform = 'translate3d(' + g.d * dir + 'px,0,0)'; }); };
  const drop = (gone) => {
    cancelAnimationFrame(raf); raf = 0;
    if (!g || !g.go) { g = null; return; }
    const moved = !g.still; g = null;
    if (moved) { els.forEach((e) => { e.style.transition = ''; }); void els[0].offsetWidth; if (look) look(null); }
    if (gone) { const back = els.map((e) => e.style.transform); done(); if (moved) els.forEach((e, i) => { if (e.style.transform === back[i]) e.style.transform = ''; }); }
    else if (moved) {
      els.forEach((e) => { e.style.transition = 'transform .2s ease'; e.style.transform = ''; });
      setTimeout(() => { if (!g || !g.go) els.forEach((e) => { e.style.transition = ''; }); }, 230);
    }
  };
  const start = (e) => {
    drop(false);
    if (e.touches.length !== 1 || tutOpen()) return;
    const t = e.touches[0];
    if (!can(t.clientX) || own(e.target)) return;
    g = { x: t.clientX, y: t.clientY, d: 0, v: 0, at: e.timeStamp, lx: t.clientX, w: els[0].offsetWidth || innerWidth };
  };
  const move = (e) => {
    if (!g) return;
    if (e.touches.length > 1) { drop(false); return; }
    const t = e.touches[0], dx = (t.clientX - g.x) * dir, dy = Math.abs(t.clientY - g.y);
    if (!g.go) {
      if (dx < -9 || dy > 9 && dy * 1.3 >= dx) { g = null; return; }
      if (dx <= 9) return;
      if (String(getSelection())) { g = null; return; }      // a held finger was picking text
      g.go = 1; g.x0 = t.clientX; g.still = !!(still && still());
      if (!g.still) els.forEach((x) => { x.style.transition = 'none'; });
    }
    e.preventDefault(); e.stopPropagation();
    const ms = e.timeStamp - g.at;
    if (ms > 0) { g.v = .6 * (t.clientX - g.lx) * dir / ms + .4 * g.v; g.at = e.timeStamp; g.lx = t.clientX; }
    g.d = Math.max(0, (t.clientX - g.x0) * dir);
    if (!g.still && !raf) raf = requestAnimationFrame(draw);
  };
  const end = (e) => {
    if (!g || !g.go) { g = null; return; }
    e.preventDefault(); e.stopPropagation();
    if (e.timeStamp - g.at > 90) g.v = 0;                   // it had stopped
    drop(e.type === 'touchend' && (g.d > g.w / 3 && g.v > -.2 || g.d > 24 && g.v > .35));
  };
  on.forEach((x) => {
    x.addEventListener('touchstart', start, { passive: true });
    x.addEventListener('touchmove', move, { passive: false });
    x.addEventListener('touchend', end, { passive: false }); x.addEventListener('touchcancel', end, { passive: false });
  });
}

/* ---------- first-open AI search welcome, and tips once it's set up ---------- */
const TUT_Q = '⟦drug that makes your gums grow⟧';
const TUT_ROWS = [
  '<span class="czr k2">⟦Phenytoin⟧</span> ⟦is an anti-epileptic associated with⟧ <span class="czr k1">⟦gingival⟧</span> ⟦hyperplasia⟧',
  '⟦One adverse effect associated with Ca2+ channel blockers (e.g., verapamil) is⟧ <span class="czr k1">⟦gingival⟧</span> ⟦hyperplasia⟧',
  '⟦Which calcineurin inhibitor is associated with gingival hyperplasia and hirsutism?⟧ <span class="czr k1">⟦Cyclosporine⟧</span>',
];
const TUT_CHECK = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5l3 3 6-7"/></svg>';
const TUT_STILL = matchMedia('(prefers-reduced-motion: reduce)').matches;
let tutKeys = null, tutResize = null, tutTimers = [];
const tutOpen = () => !!document.querySelector('.tut-card, .tut-tip');
function tutSeen(k) { S.tut[k] = 1; savePrefs(); }
function tutEl(cls, html) { const e = document.createElement('div'); e.className = cls; e.innerHTML = html; document.body.appendChild(e); return e; }
let tutTab = null;      // the sidebar tab before the filter step switched it to Tags
function tutEnd() {
  document.querySelectorAll('.tut-dim, .tut-spot, .tut-card, .tut-tip').forEach((e) => e.remove());
  document.querySelectorAll('.it.tutx').forEach((e) => e.classList.remove('tutx'));
  if (tutTab) { S.tab = tutTab; tutTab = null; renderRail(); savePrefs(); }
  tutTimers.forEach(clearTimeout); clearInterval(tutTimers.iv); tutTimers = [];
  if (tutKeys) { removeEventListener('keydown', tutKeys, true); tutKeys = null; }
  if (tutResize) { removeEventListener('resize', tutResize); tutResize = null; }
  tutTell(false);
}
let tutSent = false;      // Python holds AI work while a tour or tip is up
function tutTell(on) { if (on !== tutSent) { tutSent = on; send('eb:tut:' + (on ? 1 : 0)); } setTimeout(renderBusy, 0); }
function tutDim(clear) {
  tutTell(true);
  const d = tutEl('tut-dim' + (clear ? ' clear' : ''), '');
  ['click', 'mousedown', 'pointerdown', 'dblclick', 'contextmenu'].forEach((k) => d.addEventListener(k, (e) => { e.stopPropagation(); e.preventDefault(); }));
  requestAnimationFrame(() => d.classList.add('on'));
}
function tutKeyCatch(onEsc, onEnter) {   // the page's shortcuts (S, F, arrows…) stay off while a tutorial is up
  tutKeys = (e) => {
    if (e.metaKey || e.ctrlKey) return;
    e.stopPropagation();
    if (e.key === 'Escape') { e.preventDefault(); onEsc(); }
    else if (e.key === 'Enter') { e.preventDefault(); onEnter(); }
    else if (!/^(Tab|Shift|Alt)$/.test(e.key)) e.preventDefault();
  };
  addEventListener('keydown', tutKeys, true);
}
function tutLater(fn, ms) { tutTimers.push(setTimeout(fn, ms)); }

function tutWelcome() {
  tutSeen('w'); closePops();
  tutDim();
  const c = tutEl('tut-card',
    '<div class="tut-k">' + ic('spark') + '⟦AI search⟧</div>' +
    '<h3>⟦Search by meaning⟧</h3>' +
    '<p>⟦Find cards even when you don’t know the exact words.⟧</p>' +
    '<div class="tut-demo" aria-hidden="true"><div class="tq">' + ic('search') + '<span class="x"></span><span class="ai">' + ic('spark') + '⟦AI⟧</span></div>' +
      TUT_ROWS.map((r) => '<div class="r">' + r + '</div>').join('') + '<div class="note">⟦None of these cards say “gums.”⟧</div></div>' +
    '<ul class="tut-facts"><li>' + TUT_CHECK + '⟦Free, and it runs on your computer⟧</li><li>' + TUT_CHECK + '⟦Works offline after a one-time download⟧</li>' +
      '<li>' + TUT_CHECK + '⟦Also lets you search by file, like lecture slides⟧</li></ul>' +
    '<div class="tut-btns"><span class="sp">⟦You can set it up later from AI in the search bar.⟧</span><button class="btn" id="tutLater">⟦Not now⟧</button><button class="btn primary" id="tutGo">⟦Set up⟧</button></div>');
  c.setAttribute('role', 'dialog'); c.setAttribute('aria-label', '⟦AI search⟧');
  ['click', 'mousedown', 'dblclick', 'contextmenu'].forEach((k) => c.addEventListener(k, (e) => e.stopPropagation()));
  const go = () => { tutEnd(); aiOpen(); };
  c.querySelector('#tutLater').onclick = tutEnd;
  c.querySelector('#tutGo').onclick = go;
  tutKeyCatch(tutEnd, go);
  requestAnimationFrame(() => c.classList.add('on'));
  c.querySelector('#tutGo').focus({ preventScroll: true });
  const x = c.querySelector('.tq .x'), rs = c.querySelectorAll('.r'), note = c.querySelector('.note');
  const reveal = (t0) => { rs.forEach((r, i) => tutLater(() => r.classList.add('on'), t0 + i * 140)); tutLater(() => note.classList.add('on'), t0 + rs.length * 140 + 300); };
  if (TUT_STILL) { x.textContent = TUT_Q; reveal(0); return; }
  tutLater(() => {     // types the search once, shows the results and stops
    let i = 0;
    tutTimers.iv = setInterval(() => { i++; x.textContent = TUT_Q.slice(0, i); if (i >= TUT_Q.length) { clearInterval(tutTimers.iv); reveal(250); } }, 42);
  }, 500);
}

function tutPlace(tip, r, side) {
  const tw = tip.offsetWidth, th = tip.offsetHeight, g = 12;
  let left, top;
  if (side === 'right') { left = r.right + g; top = r.height < 80 ? r.top + r.height / 2 - th / 2 : r.top + 40; }
  else if (side === 'left') { left = r.left - g - tw; top = r.top + 40; }
  else { left = side === 'below-left' ? r.left : r.right - tw; top = r.bottom + g; }
  left = Math.min(Math.max(12, left), innerWidth - tw - 12);
  tip.style.left = Math.round(left) + 'px'; tip.style.top = Math.round(Math.max(12, Math.min(top, innerHeight - th - 12))) + 'px';
}
function tutTour(steps, onDone) {
  closePops(); tutDim(true);
  const spot = tutEl('tut-spot', ''), tip = tutEl('tut-tip', '');
  tip.setAttribute('role', 'dialog');
  ['click', 'mousedown', 'dblclick', 'contextmenu'].forEach((k) => tip.addEventListener(k, (e) => e.stopPropagation()));
  let i = 0;
  const fit = () => {
    const s = steps[i], r = s.target().getBoundingClientRect(), p = s.pad == null ? 4 : s.pad;
    Object.assign(spot.style, { left: (r.left - p) + 'px', top: (r.top - p) + 'px', width: (r.width + 2 * p) + 'px', height: (r.height + 2 * p) + 'px', borderRadius: (s.radius || 10) + 'px' });
    tutPlace(tip, r, s.side);
  };
  const move = (k) => {
    if (k === 'skip') { tutEnd(); return; }
    if (k === 'next' && i === steps.length - 1) { tutEnd(); if (onDone) onDone(); return; }
    i += k === 'back' ? -1 : 1; show();
  };
  function show() {
    const s = steps[i], many = steps.length > 1;
    tip.classList.remove('on');
    tutTimers.forEach(clearTimeout); tutTimers = [];
    document.querySelectorAll('.it.tutx').forEach((e) => e.classList.remove('tutx'));
    if (s.before) s.before();
    tip.classList.toggle('wide', !!s.wide);
    tip.innerHTML = '<b class="t">' + s.title + '</b>' + s.text + '<div class="tut-btns"><span class="sp">' + (many ? (i + 1) + ' ⟦of⟧ ' + steps.length : '') + '</span>' +
      (i ? '<button class="btn" data-tk="back">⟦Back|button⟧</button>' : (many ? '<button class="btn" data-tk="skip">⟦Skip⟧</button>' : '')) +
      '<button class="btn primary" data-tk="next">' + (i === steps.length - 1 && !onDone ? '⟦Got it⟧' : '⟦Next⟧') + '</button></div>';
    tip.querySelectorAll('[data-tk]').forEach((b) => { b.onclick = () => move(b.dataset.tk); });
    fit();
    if (s.after) s.after(tip);
    requestAnimationFrame(() => tip.classList.add('on'));
    tip.querySelector('[data-tk="next"]').focus({ preventScroll: true });
  }
  tutKeyCatch(() => move('skip'), () => move('next'));
  tutResize = fit; addEventListener('resize', tutResize);
  show();
}

const tutShown = (e) => !!(e && e.offsetWidth > 40 && e.offsetHeight > 40 && e.getClientRects().length);
const tutTagsOK = () => !!(D && D.tree && D.tree.nodes.some((n) => n.n) && tutShown($('rail')));
function tutTagRow() {
  const rr = $('rail').getBoundingClientRect();
  const all = [...document.querySelectorAll('#rail .it[data-tag]:not(.zero)')];
  return all.find((b) => { const r = b.getBoundingClientRect(); return r.height && r.top >= rr.top + 60 && r.bottom <= rr.bottom - 20; }) || all[0];
}
const TUT_FP = (nm) => '<span class="tpill"><span class="dot"></span><span class="tn">' + nm + '</span></span>';
const TUT_AND = '<span class="tjoin">⟦and⟧</span>';
const TUT_F0 = TUT_FP('⟦Renal⟧') + TUT_AND + TUT_FP('⟦Cardio⟧') + TUT_AND + TUT_FP('⟦Pharm⟧');
const TUT_F1 = '<span class="tgrp">' + TUT_FP('⟦Renal⟧') + '<span class="tjoin">⟦or⟧</span>' + TUT_FP('⟦Cardio⟧') + '</span>' + TUT_AND + TUT_FP('⟦Pharm⟧');
function tutDrag(tip) {      // Cardio is dragged onto Renal and joins it with "or"; plays once
  const fd = tip.querySelector('.tut-fd'); if (!fd || TUT_STILL) return;
  const end = () => { fd.innerHTML = TUT_F1; };
  tutLater(() => {
    const ps = fd.querySelectorAll('.tpill'), a = ps[0], b = ps[1];
    if (!a || !b) return;
    const fr = fd.getBoundingClientRect(), br = b.getBoundingClientRect(), ar = a.getBoundingClientRect();
    const l = b.cloneNode(true); l.classList.add('lift');
    l.style.left = (br.left - fr.left) + 'px'; l.style.top = (br.top - fr.top - 6) + 'px';
    fd.appendChild(l); b.classList.add('slot');
    tutLater(() => { l.style.left = (ar.left - fr.left + ar.width * .5) + 'px'; l.style.top = (ar.top - fr.top - 15) + 'px'; a.classList.add('drop'); }, 60);
    tutLater(end, 1300);
  }, 900);
}
function tutFilterStep(isNew) {
  return { target: tutTagRow, side: 'right', pad: 2, radius: 6, wide: true,
    title: (isNew ? '<span class="tut-k">⟦New⟧</span>' : '') + '⟦Filter by several tags⟧',
    before: () => {
      if (S.tab !== 'tags') { tutTab = tutTab || S.tab; S.tab = 'tags'; renderRail(); }
      const b = tutTagRow(); if (b) { b.scrollIntoView({ block: 'nearest' }); b.classList.add('tutx'); }
    },
    after: tutDrag,
    text: '⟦Hover a tag and click⟧ ' + ic('plus') + ' ⟦to add it to the filter. Drag one tag onto another to group them with “or”. Click the word between two tags to swap and/or.⟧' +
      '<div class="tut-fd" aria-hidden="true">' + (TUT_STILL ? TUT_F1 : TUT_F0) + '</div>' };
}
function tutFilter() { tutSeen('f'); if (tutTagsOK()) tutTour([tutFilterStep(true)]); }
function tutIntro(go) {
  closePops(); tutDim();
  const c = tutEl('tut-card', '<h3 style="margin-top:0">⟦Welcome to the Elemental Browser⟧</h3><p>⟦A quick look around before you start.⟧</p>' +
    '<div class="tut-btns"><span class="sp"></span><button class="btn" id="tutSkip">⟦Skip⟧</button><button class="btn primary" id="tutGo">⟦Show me⟧</button></div>');
  c.style.width = '360px'; c.setAttribute('role', 'dialog'); c.setAttribute('aria-label', '⟦Welcome⟧');
  ['click', 'mousedown', 'dblclick', 'contextmenu'].forEach((k) => c.addEventListener(k, (e) => e.stopPropagation()));
  const start = () => { tutEnd(); go(); };
  c.querySelector('#tutSkip').onclick = tutEnd; c.querySelector('#tutGo').onclick = start;
  tutKeyCatch(tutEnd, start);
  requestAnimationFrame(() => c.classList.add('on'));
  c.querySelector('#tutGo').focus({ preventScroll: true });
}
function tutGeneral(again) {      // the first time the browser opens (or Try it): a short tour, then AI search
  tutSeen('g');
  const row = () => document.querySelector('#list .row.sel') || document.querySelector('#list .row');
  const go = () => {
    const steps = [];
    if (tutShown($('rail'))) steps.push({ target: () => $('rail'), side: 'right', pad: 0, radius: 0, title: '⟦Decks and tags⟧', text: '⟦Pick a deck or tag to list its cards.⟧' });
    if (tutTagsOK()) { steps.push(tutFilterStep(false)); tutSeen('f'); }
    if (document.querySelector('#listhead .seg')) steps.push({ target: () => document.querySelector('#listhead .seg'), side: 'below-left', title: '⟦Active and suspended⟧', text: '⟦Show all cards, or just the active or suspended ones.⟧' });
    if (row()) steps.push({ target: row, side: 'below-left', pad: 0, radius: 6, title: '⟦Suspend in one key⟧',
      text: '⟦Select a card and press⟧ <kbd>S</kbd> ⟦to suspend or unsuspend it. Shift- or ⌘-click to pick several.⟧' });
    if (tutShown($('preview')) && C) steps.push({ target: () => $('preview'), side: 'left', pad: 0, radius: 0, title: '⟦The card⟧', text: '⟦See the whole card here. Edit it in place or open it in Anki.⟧' });
    const ai = INIT.ai && !AIB.installed && !$('aiBtn').hidden && (again || !S.tut.w);
    if (AIB.installed && !$('slWrap').hidden && $('slidesBtn').getClientRects().length) {
      steps.push({ target: () => $('slidesBtn'), side: 'below', title: '⟦Search by file⟧', text: '⟦Open lecture slides or notes to see the cards for each page.⟧' });
      tutSeen('r');
    }
    if (steps.length) tutTour(steps, ai ? tutWelcome : null);
    else if (ai) tutWelcome();
  };
  tutIntro(go);
}
const TUT_FIRST = !Object.keys(P).length;      // nothing saved yet: the browser's first open
const TUT_NEW = !AIB.installed;      // set up during this visit: the first tip says it's ready
function tutReady() {
  if (S.tut.r || tutOpen() || !AIB.installed || AIB.state !== 'ready' || (AIB.pstate && AIB.pstate !== 'error')) return;
  const ae = document.activeElement, busy = editing || (!$('aiPop').hidden && aiPick) || (ae && ae.id !== 'q' && (/^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName) || ae.isContentEditable));
  if (busy) { if ((tutReady.n = (tutReady.n || 0) + 1) < 40) setTimeout(tutReady, 3000); return; }      // not mid-typing: try again shortly
  const steps = [], file = !$('slWrap').hidden && $('slidesBtn').offsetParent;
  if (TUT_NEW || S.tut.w) steps.push({ target: () => document.querySelector('label.search'), side: 'below-left', radius: 12, pad: 2, title: '⟦AI search is ready⟧',
    text: S.ai ? '⟦Describe what you’re looking for and press Enter. Click AI to go back to Anki’s search.⟧' : '⟦Turn on AI and describe what you’re looking for. Press Enter to search.⟧' });
  if (file) steps.push({ target: () => $('slidesBtn'), side: 'below', title: '⟦Search by file⟧', text: '⟦Open lecture slides or notes to see the cards for each page.⟧' });
  tutSeen('r');
  if (steps.length) tutTour(steps);
}
function tutAI() { if (!S.tut.r && AIB.installed && AIB.state === 'ready') setTimeout(tutReady, 600); }
function tutStart(n, again) {
  if (tutOpen() || isPhone()) return;
  if (again === 'filter' || (!TUT_FIRST && !S.tut.f && !again)) {      // Try it, or once for people who had the browser before
    if (!(D && D.tree) && n < 10) { setTimeout(() => tutStart(n + 1, again), 500); return; }
    if (again === 'filter' || tutTagsOK()) { tutFilter(); return; }
  }
  if ((TUT_FIRST && !S.tut.g) || again === true) {
    if (!document.querySelector('#list .row') && n < 10) { setTimeout(() => tutStart(n + 1, again), 500); return; }    // wait for the cards
    tutGeneral(again); return;
  }
  if (INIT.ai && !AIB.installed && !S.tut.w && !$('aiBtn').hidden) tutWelcome();
  else tutAI();
}
if (!INIT.open) setTimeout(() => tutStart(0, INIT.tour === 'filter' ? 'filter' : !!INIT.tour), 700);
window.EB.tour = (k) => { if (editing) edClose(); tutEnd(); tutStart(0, k === 'filter' ? 'filter' : true); };      // Try it while the browser is open
renderTop(); renderPreview(); fitCols();
if (INIT.open) setGo(INIT.open); else ask();
window.EB.openSet = setGo;
window.__ebOK = true;
send('eb:device:' + JSON.stringify({ ios: IOS }));
})();
</script>
</body></html>
"""

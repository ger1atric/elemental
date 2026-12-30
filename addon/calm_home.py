"""Aether home layout: a quieter style over the deck list and the heatmap card.

It only adds a style layer (scoped to body.calm) and a short line on top of the deck card, so
the deck list, rings, reminders, heatmap and graph all work as before. Off = the classic look."""
import math
import datetime
import html as _html
import json
import re
from urllib.parse import quote

from . import lang
from .lang import num, tx, txn

CSS = r"""
body.calm {
  --cw: 740px;
  --fg: rgba(255, 255, 255, .93); --fg2: rgba(255, 255, 255, .66); --fg3: rgba(255, 255, 255, .42);
  --line: rgba(255, 255, 255, .08); --line2: rgba(255, 255, 255, .14); --hov: rgba(255, 255, 255, .05);
  --ok: #4fc597;
}
body.calm:not(.night_mode):not(.nightMode) {
  --fg: #1a1e26; --fg2: #555d6b; --fg3: #8a919d;
  --line: rgba(20, 26, 40, .08); --line2: rgba(20, 26, 40, .14); --hov: rgba(20, 26, 40, .04);
  --ok: #1f8a5f;
}

/* greeting */
.calm-greet, .calm-head { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif; }
.calm-greet { width: var(--cw); max-width: calc(100% - 24px); margin: 26px auto 12px; display: flex; align-items: baseline; gap: 10px;
  text-align: left; padding: 0 4px; box-sizing: border-box; flex-wrap: wrap; }
.calm-greet b { font-size: 20px; font-weight: 600; letter-spacing: -.01em; color: var(--fg); }
.calm-greet span { font-size: 13px; color: var(--fg3); }
/* room for a line under it (greetings.py): the greeting moves up a little and the line comes in
   from the left (.in; .win: then a gold light crosses it once), and later fades out.
   Always the same height, so the cards below never move. */
.calm-greet:has(.calm-hi) { margin-top: -6px; margin-bottom: 6px; }     /* 6px into the page's own 30px margin */
.calm-greet .calm-hi { flex: 1 1 0; min-width: 0; min-height: 42px; position: relative; align-self: center;
  display: flex; flex-direction: column; justify-content: center; }
.calm-greet .calm-hi > div { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; row-gap: 2px; transition: transform .5s cubic-bezier(.3,.7,.2,1); }
.calm-greet .calm-line { position: absolute; left: 0; width: max-content; max-width: 100%; bottom: 3px; color: var(--fg2); line-height: 15px; white-space: nowrap;
  font-variant-numeric: tabular-nums;
  opacity: 0; visibility: hidden; transform: translateY(4px); transition: opacity .4s ease, transform .5s cubic-bezier(.3,.7,.2,1), visibility 0s .5s; }
.calm-greet .calm-line.lnk { cursor: pointer; }
.calm-greet .calm-line.lnk u { text-underline-offset: 2px; }
.calm-greet .calm-hi.say > div { transform: translateY(-12px); }
.calm-greet .calm-hi.say .calm-line { opacity: 1; visibility: visible; transform: none; transition-delay: .12s, .12s, 0s; }
@keyframes hmLineIn { from { -webkit-mask-position: 100% 0; mask-position: 100% 0; } to { -webkit-mask-position: 0 0; mask-position: 0 0; } }
@keyframes hmLineWin { from { background-position: 100% 0; } to { background-position: 0 0; } }
.calm-greet .calm-hi.in .calm-line { transition: none; animation: hmLineIn .95s .18s ease-in-out both;
  -webkit-mask: linear-gradient(90deg, #000 45%, transparent 55%) 0 0 / 220% 100% no-repeat; mask: linear-gradient(90deg, #000 45%, transparent 55%) 0 0 / 220% 100% no-repeat; }
.calm-greet .calm-hi.in.win .calm-line { --gold: #ffe08a; animation: hmLineIn .95s .18s ease-in-out both, hmLineWin 1.3s 1.05s ease-in-out both;
  background: linear-gradient(100deg, var(--fg2) 42%, var(--gold) 50%, var(--fg2) 58%) 0 0 / 300% 100%; -webkit-background-clip: text; background-clip: text;
  -webkit-text-fill-color: transparent; }
body.calm:not(.night_mode):not(.nightMode) .calm-greet .calm-hi.in.win .calm-line { --gold: #d08a00; }
.calm-greet .calm-hi.still > div, .calm-greet .calm-hi.still .calm-line { transition: none !important; }
body.calm-nogreet .calm-greet:not(.calm-ovt) { display: none; }
.calm-ovt > b { min-width: 0; overflow-wrap: anywhere; }
/* the top bar's buttons, beside the greeting (the bar folds away on the deck list) */
.calm-tb { margin-left: auto; display: flex; gap: 2px; align-self: center; }
.calm-tb a { width: 30px; height: 30px; border-radius: 8px; display: inline-flex; align-items: center; justify-content: center;
  color: var(--fg2); cursor: pointer; position: relative; }
.calm-tb a:hover { background: var(--hov); color: var(--fg); }
.calm-tb svg { width: 16px; height: 16px; }
.calm-tb a.calm-tb-x { width: auto; min-width: 30px; padding: 0 7px; box-sizing: border-box; font-size: 12px; font-weight: 500; white-space: nowrap; }
.calm-tb a.calm-tb-x span { display: inline-flex; align-items: center; }
.calm-tb a.calm-tb-x * { font-size: inherit; }
.calm-tb a.calm-tb-x img, .calm-tb a.calm-tb-x svg { max-width: 18px; max-height: 18px; }
.calm-tb a.normal-sync::after, .calm-tb a.full-sync::after { content: ""; position: absolute; top: 5px; right: 5px; width: 6px; height: 6px;
  border-radius: 50%; background: var(--state-new, #3b82f6); }
.calm-tb a.full-sync::after { background: var(--state-learn, #dc2626); }
body.calm-nogreet .glass-deck-container { margin-top: 26px !important; }

/* both cards: one width, one corner radius, a quieter edge */
html body.calm .glass-deck-container, html body.calm .hud {
  width: var(--cw) !important; min-width: 0 !important; max-width: calc(100% - 24px) !important; box-sizing: border-box !important;
  margin-left: auto !important; margin-right: auto !important; border-radius: 14px !important; border: 1px solid var(--line) !important;
}
html body.calm .glass-deck-container { padding: 0 !important; margin-top: 0 !important; margin-bottom: 14px !important; overflow: hidden; }
html body.calm .hud { margin-top: 0 !important; padding: 14px 18px 14px !important; }
html body.calm center > br { display: none !important; }

/* the deck card's top line: what's left today, and Study */
.calm-head { display: flex; align-items: center; gap: 14px; padding: 14px 18px 12px; text-align: left; border-bottom: 1px solid var(--line); }
.calm-head .w { flex: 1; min-width: 0; }
.calm-head .w b { font-size: 15px; font-weight: 600; color: var(--fg); font-variant-numeric: tabular-nums; }
.calm-head .w span { font-size: 13px; color: var(--fg3); margin-left: 6px; }
.calm-head .w .ck { color: var(--ok); margin-right: 6px; }
.calm-head .prog { margin-top: 8px; max-width: 280px; height: 5px; border-radius: 3px; background: var(--line2); overflow: hidden; }
.calm-head .prog i { display: block; height: 100%; border-radius: 3px; background: var(--acc); }
.calm-study { display: inline-flex; align-items: center; gap: 5px; height: 30px; padding: 0 12px; border-radius: 8px; border: 0; cursor: pointer;
  background: color-mix(in srgb, var(--acc) 22%, transparent); color: color-mix(in srgb, var(--acc) 75%, var(--fg));
  font-size: 12.5px; font-weight: 500; font-family: inherit; flex: none; }
.calm-study:hover { background: color-mix(in srgb, var(--acc) 30%, transparent); }
/* Anki's own button:hover adds a border and shadow (the button grew 2px and nudged things); hover only tints */
html body .calm-study, html body .calm-study:hover, html body .calm-study:active, html body .calm-study:focus {
  border: 0 !important; box-shadow: none !important; margin: 0 !important; transform: none !important; outline: none !important; }
html body .calm-study:hover { background: color-mix(in srgb, var(--acc) 30%, transparent) !important; }
.calm-study svg { width: 10px; height: 10px; }

/* deck rows: no slab, no lines, a soft tint for the current deck */
html body.calm .glass-deck-container table { width: 100% !important; box-sizing: border-box !important; padding: 6px !important; border-spacing: 0 !important; border-collapse: separate !important; }
html body.calm .glass-deck-container th { font-size: 10.5px !important; font-weight: 600 !important; letter-spacing: .05em !important; text-transform: uppercase !important;
  color: var(--fg3) !important; padding: 8px 8px 4px !important; text-shadow: none !important; opacity: 1 !important; }
html body.calm .glass-deck-container th:first-child { padding-left: 12px !important; }
html body.calm th.heatmap-ratio-header { font-size: 0 !important; }
html body.calm tr.top-level-drag-row td { height: 2px !important; padding: 0 !important; line-height: 0 !important; font-size: 0 !important; }
html body.calm tr.deck td { height: 36px !important; padding-top: 0 !important; padding-bottom: 0 !important; background: transparent !important;
  border: 0 !important; box-shadow: none !important; }
html body.calm tr.deck td:first-child { border-radius: 9px 0 0 9px !important; padding-left: 12px !important; }
html body.calm tr.deck td:last-child { border-radius: 0 9px 9px 0 !important; }
html body.calm tr.deck:hover td { background: var(--hov) !important; }
html body.calm tr.deck.current td { background: color-mix(in srgb, var(--acc) 15%, transparent) !important; }
html body.calm tr.deck.current { box-shadow: none !important; background: transparent !important; }
html body.calm a.deck { font-weight: 500 !important; color: var(--fg) !important; text-shadow: none !important; }
html body.calm tr.deck.calm-quiet a.deck { color: var(--fg3) !important; }
/* the +/- becomes a small chevron */
html body.calm a.collapse { font-size: 0 !important; display: inline-flex !important; width: 16px; height: 16px; align-items: center; justify-content: center;
  vertical-align: -3px; margin-right: 4px; color: var(--fg3) !important; text-decoration: none !important; }
html body.calm a.collapse::before { content: ""; width: 5px; height: 5px; border-right: 1.6px solid currentColor; border-bottom: 1.6px solid currentColor;
  transform: rotate(-45deg); transition: transform .12s; }
html body.calm a.collapse.open::before { transform: rotate(45deg); margin-top: -3px; }
html body.calm span.collapse { display: inline-block; width: 16px; margin-right: 4px; }
/* counts: a soft tint of the theme's color, no ring */
html body.calm .stat-badge:not(.badge-dim) { background: color-mix(in srgb, currentColor 16%, transparent) !important; border: 0 !important;
  box-shadow: none !important; border-radius: 7px !important; }
html body.calm .badge-dim { background: none !important; border: 0 !important; box-shadow: none !important; }
/* each deck's time: at the right of its name, on hover and for the current deck */
html body.calm td.decktd { position: relative; }
html body.calm td.decktd:has(.calm-t) { padding-right: 92px !important; }
.calm-t { position: absolute; right: 10px; top: 50%; transform: translateY(-50%); font-size: 12px; font-weight: 500; color: var(--fg3);
  font-variant-numeric: tabular-nums; white-space: nowrap; opacity: 0; transition: opacity .12s; pointer-events: none; }
.calm-t em { font-style: normal; margin-left: 5px; opacity: .85; }
html body.calm tr.deck:hover .calm-t, html body.calm tr.deck.current .calm-t { opacity: 1; }
html body.calm .rt-inline { display: none !important; }
@media (max-width: 600px) {
  .calm-t { display: none; }
  html body.calm td.decktd:has(.calm-t) { padding-right: 8px !important; }
  html body.calm tr.deck.current .rt-inline { display: block !important; }
}
/* a long deck name ends in "…". Anki lets it grow with the window (100vw - 300px), but this card stops
   at --cw, so one long name pushed the counts off the card's edge */
@media (min-width: 521px) {
  html body.calm .glass-deck-container td.decktd { width: 100% !important; min-width: 0 !important; max-width: 0 !important;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap !important; }
  html body.calm .glass-deck-container td.decktd > a.deck { display: inline; min-width: 0; max-width: none; overflow: visible; }
}
@media (min-width: 700px) {          /* (the name takes all the spare width: the other columns keep theirs) */
  html body.calm .glass-deck-container th.count { min-width: 60px !important; }
  html body.calm .glass-deck-container th.heatmap-ratio-header { min-width: 45px !important; }
  html body.calm .glass-deck-container th.optscol { min-width: 28px !important; }
}
/* rings: smaller, no header */
html body.calm .heatmap-ring-cell { width: 34px !important; padding: 0 0 0 10px !important; }
html body.calm .heatmap-ring-cell svg { width: 17px !important; height: 17px !important; display: block; }
body.calm-norings .heatmap-ring-cell, body.calm-norings .heatmap-ratio-header { display: none !important; }
/* the gear shows on hover (always on touch screens) */
html body.calm .opts img.gears { opacity: 0 !important; transition: opacity .12s; }
html body.calm tr.deck:hover .opts img.gears { opacity: .55 !important; }
@media (hover: none) { html body.calm .opts img.gears { opacity: .5 !important; } }

/* reminders: one quiet line at the card's foot */
html body.calm .glass-deck-container .hm-notes { margin: 0 !important; padding: 9px 12px !important; border-top: 1px solid var(--line); }
html body.calm .hm-note-pill { background: none !important; border: 0 !important; box-shadow: none !important; backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important; font-size: 12.5px !important; padding: 0 !important; }
/* over a photo: bright enough to read, with a soft shadow in dark mode */
html body.calm .hm-note, html body.calm .hm-note-pill { --note2: rgba(255, 255, 255, .84); color: var(--fg) !important; text-shadow: 0 0 5px rgba(0, 0, 0, .35), 0 1px 1px rgba(0, 0, 0, .25); }
html body.calm:not(.night_mode):not(.nightMode) :is(.hm-note, .hm-note-pill) { --note2: #434a57; text-shadow: none; }
html body.calm :is(.hm-note-w, .hm-exam-w, .hm-exam-p) { color: var(--note2) !important; opacity: 1 !important; font-weight: 450 !important; }
html body.calm .hm-exam-n { color: inherit; }
html body.calm .hm-exam-p { border-left-color: color-mix(in srgb, currentColor 35%, transparent); }
html body.calm .hm-cal { text-shadow: none; }
html body.calm .hm-note-ic.gray { opacity: .85; }
body.calm-nonotes .hm-notes { display: none !important; }

/* heatmap card: summary numbers and mode tabs keep the classic look */
html body.calm .hud .top { height: 0 !important; min-height: 0 !important; }
html body.calm .toggle-wrapper { margin: 12px 0 10px !important; gap: 8px !important; }
html body.calm .h-divider { flex: 1 !important; visibility: hidden; }
html body.calm .toggle-opt.active { background: color-mix(in srgb, var(--acc) 22%, transparent) !important;
  color: color-mix(in srgb, var(--acc) 75%, var(--fg)) !important; box-shadow: none !important; }
html body.calm .stats-link, html body.calm .calm-gear { display: inline-flex !important; align-items: center; gap: 6px; height: 28px; padding: 0 9px !important; border-radius: 8px;
  color: var(--fg2) !important; cursor: pointer; opacity: 1 !important; }
html body.calm .stats-link:hover, html body.calm .calm-gear:hover { background: var(--hov); color: var(--fg) !important; }
html body.calm .calm-gear { padding: 0 7px !important; position: static !important; }
html body.calm .hud .top .sets { display: none !important; }
html body.calm #hm-months div, html body.calm .day-labels div { font-weight: 500 !important; color: var(--fg3) !important; letter-spacing: 0 !important; font-size: 10px !important; }
html body.calm .spark-wrapper { border-top: 1px solid var(--line); margin-top: 12px !important; padding-top: 10px !important; }
body.calm-notrend .spark-wrapper { display: none !important; }

@media (max-width: 560px) {
  .calm-greet { margin-top: 16px; }
  .calm-greet:has(.calm-hi) { margin-top: -6px; }
  .calm-greet b { font-size: 17px; }
  .calm-head { padding: 12px 14px 10px; }
}
"""

# Phone width (Elemental in Kioku, or a slim window): the cards left come first, each deck gets
# three lined-up numbers, and the heatmap card keeps four numbers, its views and the graph. The top
# bar shows its icons (TOOLBAR_CSS). Last, so it wins over the rules above and below 560/600px.
PHONE_W = 520
PHONE_CSS = "@media (max-width: %dpx) {" % PHONE_W + r"""
  /* the greeting under the top bar's icons; no date */
  html body.calm .calm-greet { margin: -20px auto 12px; }      /* into the page's own 30px, close under the icons */
  html body.calm .calm-greet:has(.calm-hi) { margin: -25px auto 4px; }
  html body.calm .calm-greet > span, html body.calm .calm-hi > div > span { display: none; }
  html body.calm .calm-greet b { font-size: 18px; line-height: 1.2; }
  html body.calm .calm-ovt { flex-wrap: nowrap; margin: -20px auto 12px; }
  html body.calm .calm-ovt > span { display: inline; white-space: nowrap; flex: 0 1000 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  html body.calm .calm-ovt b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  html body.calm .calm-tb { display: none; }      /* the top bar shows these icons at this width */
  html body.calm.calm-nogreet .glass-deck-container { margin-top: -12px !important; }
  /* cards left, and Study */
  html body.calm .calm-ovh { display: block; width: 100% !important; max-width: none !important; margin: 0 !important; border-width: 0 0 1px !important; border-radius: 0 !important; }
  html body.calm .calm-ovh + .calm-head { display: none; }
  html body.calm .calm-ov .ovrow { gap: 16px 8px; padding: 18px 16px 14px; }
  html body.calm .calm-ov .ovring { width: 64px; height: 64px; }
  html body.calm .calm-ov .ovn { flex: 1; gap: 4px; }
  html body.calm .calm-ov .ovv { font-size: 28px; } html body.calm .calm-ov .ovn:has(> :nth-child(4)) .ovv { font-size: 24px; }
  html body.calm .calm-ov .ovl { font-size: 9px; }
  html body.calm .calm-ov:not(.done) .ovn:has(> :nth-child(4)) { gap: 6px; }
  @media (max-width: 400px) { html body.calm .calm-ov:not(.done) .ovn:has(> :nth-child(4)) .ovv { font-size: 20px; } }
  html body.calm .calm-ov .ovgo { width: 100%; margin: 0; flex-direction: column; gap: 9px; align-items: center; }
  html body.calm .calm-ov .calm-study { box-sizing: border-box; flex: none; width: 100%; height: 42px !important; justify-content: center; font-size: 15px; border-radius: 11px; }
  html body.calm .calm-study svg { width: 12px; height: 12px; }
  /* decks: name, then New, Learn and Due in the same soft boxes as on a computer, each centered under its heading */
  html body.calm .glass-deck-container table, html body.calm .glass-deck-container tbody { display: block !important; }
  html body.calm .glass-deck-container table { padding: 6px !important; }
  html body.calm .glass-deck-container tr.top-level-drag-row { display: none !important; }
  html body.calm .glass-deck-container tbody > tr:first-child, html body.calm .glass-deck-container tr.deck { display: grid !important;
    grid-template-columns: minmax(0, 1fr) 45px 45px 45px; align-items: center !important; padding-right: 10px; height: 42px; border-radius: 10px; }
  html body.calm .glass-deck-container tbody > tr:first-child { height: 26px; }
  html body.calm .glass-deck-container th, html body.calm .glass-deck-container tr.deck td { display: block; box-sizing: border-box; width: auto !important; min-width: 0 !important;
    height: auto !important; padding: 0 !important; margin: 0 !important; text-align: right !important; }
  html body.calm .glass-deck-container th { font-size: 9.5px !important; letter-spacing: 0 !important; border: 0 !important; }
  html body.calm .glass-deck-container th:first-child { text-align: left !important; padding-left: 12px !important; }
  html body.calm .glass-deck-container th.count { text-align: center !important; padding-left: 3px !important; }
  html body.calm .glass-deck-container tr.deck td.decktd { display: flex; align-items: center; padding: 0 8px 0 6px !important; text-align: left !important; }
  html body.calm tr.deck.current { background: color-mix(in srgb, var(--acc) 15%, transparent) !important; }
  html body.calm tr.deck.current td, html body.calm tr.deck:hover td { background: none !important; }
  html body.calm .decktd a.deck { font-size: 15px !important; max-width: none; min-width: 0; }
  html body.calm .decktd a.deck::after { display: none; }
  html body.calm .decktd .collapse { flex: none; } html body.calm .decktd a.collapse { height: 42px; }
  html body.calm .glass-deck-container .calm-t, html body.calm .glass-deck-container tr.deck .decktd .rt-inline, html body.calm .glass-deck-container .heatmap-ratio-header,
  html body.calm .glass-deck-container .optscol, html body.calm .glass-deck-container td.heatmap-ring-cell, html body.calm .glass-deck-container td.opts { display: none !important; }
  html body.calm .glass-deck-container .stat-badge { display: block; box-sizing: border-box; width: max-content !important; min-width: 42px !important; height: 24px; line-height: 24px; padding: 0 1px !important;
    margin: 0 0 0 auto !important; text-align: center !important; white-space: nowrap; font-size: 13px !important; font-weight: 600 !important; font-variant-numeric: tabular-nums; letter-spacing: 0 !important; }
  html body.calm .glass-deck-container .stat-badge.badge-dim { color: var(--fg3) !important; font-weight: 400 !important; opacity: .55; }
  html body.calm .glass-deck-container .hm-notes { padding: 11px 12px !important; }
  /* heatmap card: four numbers, one row of views, bigger squares */
  html body.calm .hud { padding: 16px 14px 14px !important; }
  html body.calm .hud .mid { margin-bottom: 14px !important; display: grid; grid-template-columns: repeat(4, 1fr); }
  html body.calm .hud .mid > :not(.sg-main) { display: none; }
  html body.calm .hud .stat-val { font-size: 21px; }
  html body.calm .hud .stat-lbl { color: var(--fg3) !important; }
  html body.calm .toggle-wrapper { flex-wrap: nowrap !important; margin: 0 0 16px !important; gap: 0 !important; }
  html body.calm .mode-toggle { flex: 1; min-width: 0; height: 34px; padding: 3px !important; border-radius: 11px !important; box-sizing: border-box; display: flex; align-items: stretch;
    background: color-mix(in srgb, var(--fg) 7%, transparent) !important; border: 0 !important; box-shadow: none !important; }
  html body.calm .toggle-opt { flex: 1 1 auto; display: block; text-align: center; height: 28px; line-height: 28px; padding: 0 4px !important; border-radius: 8px !important;
    font-size: 13px !important; font-weight: 500 !important; letter-spacing: 0 !important; text-transform: lowercase; color: var(--fg2) !important; }
  html body.calm .toggle-opt::first-letter { text-transform: uppercase; }
  html body.calm .toggle-opt.active { background: color-mix(in srgb, var(--fg) 16%, transparent) !important; color: var(--fg) !important; font-weight: 600 !important; }
  html body.calm .stats-link, html body.calm .h-divider, html body.calm .calm-gear, html body.calm .spark-wrapper .graph-labels { display: none !important; }
  html body.calm .graph-container { --hz: var(--hz-phone, 1); }
  html body.calm #heatmap-touch { bottom: -8px; }      /* no dates there: the numbers come right under the graph */
  html body.calm .spark-wrapper { margin-top: 14px !important; } html body.calm .spark-header > span { margin: 0 6px; }
}
"""
if lang.code not in ("en", "zh"):      # "Aprender", "Programadas": no room for them over 46 px; the card above has each color's name
    PHONE_CSS += "@media (max-width: %dpx) { html body.calm .glass-deck-container th:not(:first-child) { visibility: hidden !important; } }\n" % PHONE_W

JS = r"""(function () {
  var D = window.hmCalm || {}, b = document.body;
  b.classList.add('calm');
  ['greet', 'rings', 'notes', 'trend'].forEach(function (k) { b.classList.toggle('calm-no' + k, !(D.opts || {})[k]); });
  if (D.acc) b.style.setProperty('--acc', D.acc);
  function sentence(el) {
    el.childNodes.forEach(function (n) {
      if (n.nodeType === 3 && /[A-Z]{2}/.test(n.textContent)) {
        n.textContent = n.textContent.toLowerCase().replace(/^([^a-z0-9]*)([a-z])/, function (m, p, c) { return p + c.toUpperCase(); });
      }
    });
  }
  // a line under the greeting now and then: in, a few seconds, out
  function hiLines(el, h) {
    var out = el && el.querySelector('.calm-line'), last = h.last || 0;
    if (!out) return;
    function still() { return !!(window.hmStill && window.hmStill()); }
    function fits(text) {                         // on one line, with the greeting on one line too
      out.textContent = text;
      return el.firstElementChild.offsetHeight < 34 && out.scrollWidth <= out.clientWidth + 1;
    }
    function link() {                             // the one asking for a thumbs up can be clicked (more.py)
      var w = h.link || [], on = w.length === 2 && out.textContent === w.join(' ');
      out.classList.toggle('lnk', on); out.onclick = null;
      if (!on) return;
      out.textContent = w[0] + ' ';
      out.appendChild(document.createElement('u')).textContent = w[1];
      out.onclick = function () { hide(); pycmd('heatmap:thumb:up'); };
    }
    function hide() { el.classList.toggle('still', still()); el.classList.remove('say', 'in', 'win'); }
    function count(text) {                        // "A year ago ... 16,000 ... 36,000": the bigger one climbs from the other
      var n = (text.match(/\d[\d,]*/g) || []).map(function (s) { return [+s.replace(/,/g, ''), s]; }).sort(function (a, b) { return a[0] - b[0]; });
      if (n.length < 2) return;
      var a = n[0][0], b = n[n.length - 1][0], t0 = 0, step = b >= 10000 ? 100 : b >= 1000 ? 10 : 1;
      function at(x) { out.textContent = text.replace(n[n.length - 1][1], x < 1 ? (Math.round((a + (b - a) * (1 - Math.pow(1 - x, 3))) / step) * step).toLocaleString('en-US') : n[n.length - 1][1]); }
      at(0);
      setTimeout(function () { requestAnimationFrame(function f(now) {
        t0 = t0 || now; var x = Math.min(1, (now - t0) / 1100); at(x);
        if (x < 1 && el.isConnected) requestAnimationFrame(f);
      }); }, 1000);
    }
    function show() {
      if (!el.isConnected) return;
      if (document.visibilityState !== 'visible') { document.addEventListener('visibilitychange', function () { setTimeout(show, 2500); }, { once: true }); return; }
      if (!fits(h.msg[1])) return;                // a narrow window: not this time
      link();
      el.classList.toggle('still', still()); void out.offsetWidth; el.classList.add('say');
      if (!still()) {
        el.classList.add('in'); el.classList.toggle('win', h.fx === 'shine');
        if (h.fx === 'count') count(h.msg[1]);
        setTimeout(function () { el.classList.remove('in', 'win'); }, 2500);
      }
      pycmd('heatmap:greet:' + h.msg[0] + ':' + h.msg[1]);
      setTimeout(hide, h.stay);
    }
    var left = last + h.stay - Date.now();
    if (h.cur && left > 600 && fits(h.cur)) {     // redrawn while one was up: it stays for the rest of its time
      link(); el.classList.add('still', 'say'); setTimeout(hide, left);
    }
    if (h.msg) setTimeout(show, Math.max(1000, h.at - Date.now()));
  }
  function markRow(tr) {
    var any = false;
    tr.querySelectorAll('.stat-badge').forEach(function (s) { if ((parseInt(s.textContent, 10) || 0) > 0) any = true; });
    if (tr.querySelector('.stat-badge')) tr.classList.toggle('calm-quiet', !any);
    var c = tr.querySelector('a.collapse');
    if (c) c.classList.toggle('open', /^[-\u2212]$/.test(c.textContent.trim()));
  }
  function fix() {
    var box = document.querySelector('.glass-deck-container');
    if (box && !box.querySelector('.calm-head')) {
      var h = document.createElement('div'); h.className = 'calm-head'; h.innerHTML = D.head || '';
      box.insertBefore(h, box.firstChild);
      if (D.phone) h.insertAdjacentHTML('beforebegin', D.phone);
      if (D.greet && !document.querySelector('.calm-greet')) {
        var g = document.createElement('div'); g.className = 'calm-greet'; g.innerHTML = D.greet;
        box.parentNode.insertBefore(g, box);
      }
    }
    var hiEl = document.querySelector('.calm-greet .calm-hi');
    if (D.hi && hiEl && !hiEl._hmHi) { hiEl._hmHi = 1; hiLines(hiEl, D.hi); }
    document.querySelectorAll('tr.deck').forEach(markRow);
    var sets = document.querySelector('.hud .top .sets'), link = document.querySelector('.stats-link');
    if (sets && link && !document.querySelector('.calm-gear')) {
      var gear = sets.cloneNode(true); gear.className = 'calm-gear'; link.parentNode.insertBefore(gear, link.nextSibling);
    }
    document.querySelectorAll('#hm-months div').forEach(sentence);
  }
  // In-place deck collapse/expand (avoids Anki's full stdHtml() reload, blank canvas flash, and ring rebuild).
  function deckDepth(tr) {
    var td = tr && tr.querySelector('td.decktd');
    if (!td) return -1;
    var m = td.textContent.match(/^[ \t\r\n]*(\u00a0+)/);
    return m ? m[1].length : 0;
  }
  function setChevron(tr, open) {
    var c = tr && tr.querySelector('a.collapse');
    if (!c) return;
    c.classList.toggle('open', open);
    c.textContent = open ? '\u2212' : '+';
  }
  // (!important: at phone width the rows are a grid, also !important)
  function show(tr, on) {
    if (on) tr.style.removeProperty('display'); else tr.style.setProperty('display', 'none', 'important');
  }
  // opened subdecks ease in, as after a full redraw (_row_enter_css)
  function easeIn(rows) {
    if (window.hmStill && window.hmStill()) return;
    rows.forEach(function (tr) {
      [].forEach.call(tr.children, function (td) { if (td.animate) td.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 280, easing: 'ease-out' }); });
    });
  }
  window.hmDeckToggle = function (did, collapse) {
    var tr = document.getElementById(String(did)), myDepth = deckDepth(tr);
    if (myDepth < 0) return false;
    var next = tr.nextElementSibling, found = false, hiddenBelow = null, opened = [];
    for (; next && next.classList.contains('deck'); next = next.nextElementSibling) {
      var d = deckDepth(next);
      if (d <= myDepth) break;
      found = true;
      if (hiddenBelow !== null && d <= hiddenBelow) hiddenBelow = null;
      var on = !collapse && hiddenBelow === null;
      show(next, on);
      if (!on) continue;
      opened.push(next);
      var sub = next.querySelector('a.collapse');
      if (sub && !sub.classList.contains('open')) hiddenBelow = d;
    }
    if (!collapse && !found) return false;
    setChevron(tr, !collapse);
    easeIn(opened);
    return true;
  };
  // Returns false when the rows can't go in as they are (another add-on adds cells or labels to its rows): Python redraws
  window.hmDeckInsert = function (did, html) {
    var tr = document.getElementById(String(did));
    if (!tr || !html) return false;
    var myDepth = deckDepth(tr), next = tr.nextElementSibling;
    if (next && next.classList.contains('deck') && deckDepth(next) > myDepth) return window.hmDeckToggle(did, false);
    var tmp = document.createElement('tbody');
    tmp.innerHTML = html;
    var rows = [].slice.call(tmp.querySelectorAll('tr.deck'));
    if (!rows.length || rows[0].children.length !== tr.children.length
        || tr.parentNode.querySelector('td.decktd > :not(.collapse):not(a.deck):not(.calm-t):not(.rt-inline)')) return false;
    var frag = document.createDocumentFragment();
    rows.forEach(function (r) { frag.appendChild(r); });
    tr.parentNode.insertBefore(frag, tr.nextSibling);
    setChevron(tr, true);
    if (window.hmFillRows) window.hmFillRows(rows);
    rows.forEach(markRow);
    if (window.$ && $.fn && $.fn.draggable && typeof handleDropEvent === 'function') {
      $(rows).draggable({ scroll: false, helper: function () { return $(this).clone(false); }, delay: 200, opacity: 0.7 })
             .droppable({ drop: handleDropEvent, hoverClass: 'drag-hover' });
    }
    easeIn(rows);
    return true;
  };
  // the Sync button beside the greeting: Anki's sync state (dot), and a turn while syncing
  window.hmCalmSync = function (n) {
    var a = document.querySelector('.calm-tb-sync'); if (!a) return;
    a.classList.toggle('normal-sync', n === 1); a.classList.toggle('full-sync', n === 2);
  };
  window.hmCalmSyncActive = function (t0, off) {
    var a = document.querySelector('.calm-tb-sync'); if (a && window.hmSpin) window.hmSpin(a, t0, off);
  };
  // The top bar comes back at phone width. While folded its page doesn't hear about resizes, so this one tells it
  // (also once as it loads, in case the width changed before it was listening)
  if (D.greet && !window.hmNarrowOn) {
    window.hmNarrowOn = 1;
    var nq = matchMedia('(max-width: 520px)'), nn = 0;
    var tell = function () { if (window.pycmd) pycmd('heatmap:tbnarrow:' + (nq.matches ? 1 : 0)); else if (++nn < 100) setTimeout(tell, 100); };
    nq.addEventListener('change', tell); if (nq.matches) tell();
  }
  (window.hmAfterGlass = window.hmAfterGlass || []).push(fix);
  // the heatmap card can arrive later (drawn in the background), and a mode switch redraws its labels
  var t = null;
  new MutationObserver(function () { clearTimeout(t); t = setTimeout(fix, 30); }).observe(b, { childList: true, subtree: true });
  setTimeout(fix, 0);
})();"""


# Sync turning: gets going at once, turns steadily while syncing, then finishes its turn and eases to
# rest (never ends mid-turn). Where it is in the turn follows from when the sync started and stopped,
# so a page redrawn mid-turn carries on from the same angle and a sync of half a second still shows a
# whole turn. Bounded: it stops after two minutes even if no "done" arrives.
SPIN_IN, SPIN_TURN, SPIN_OUT = 1150, 1000, 1400     # ms: first turn, each turn after it, last turn

SPIN_CSS = r"""
@keyframes hmspinin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
@keyframes hmspin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
@keyframes hmspinout { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
%(t)s.hm-spin%(e)s { animation: hmspinin 1.15s cubic-bezier(.3,.12,.7,.655) 1, hmspin 1s linear infinite; animation-delay: var(--hm-at, 0ms), calc(1150ms + var(--hm-at, 0ms)); }
%(t)s.hm-spin-out%(e)s { animation: hmspinout 1.4s cubic-bezier(.35,.49,.58,1) var(--hm-at, 0ms) 1; }
"""

SPIN_JS = r"""
window.hmSpin = window.hmSpin || function (el, t0, off) {
  if (!el) return;
  var s = el._hmSpin || (el._hmSpin = { on: 0, timer: null, guard: null }), now = Date.now();
  clearTimeout(s.timer);
  function rest() { el.classList.remove('hm-spin', 'hm-spin-out'); s.on = 0; clearTimeout(s.guard); }
  function turn() {
    if (s.on === t0) return;                     // already turning for this sync
    el.classList.remove('hm-spin', 'hm-spin-out'); void el.offsetWidth;
    el.style.setProperty('--hm-at', -Math.max(0, Date.now() - t0) + 'ms'); el.classList.add('hm-spin'); s.on = t0;
    clearTimeout(s.guard); s.guard = setTimeout(function () { window.hmSpin(el, t0, Date.now()); }, Math.max(0, 120000 - (Date.now() - t0)));
  }
  function out(end) {
    el.classList.remove('hm-spin'); void el.offsetWidth; s.on = 0; clearTimeout(s.guard);
    el.style.setProperty('--hm-at', -Math.max(0, Date.now() - end) + 'ms'); el.classList.add('hm-spin-out');
    s.timer = setTimeout(rest, Math.max(0, end + 1450 - Date.now()));
  }
  if (!off) {                                    // syncing
    if (t0 > now && t0 - now < 3000) { s.timer = setTimeout(turn, t0 - now); return; }     // the last turn is still ending
    turn(); return;
  }
  var end = t0 + 1150 + Math.ceil(Math.max(0, off - t0 - 1150) / 1000) * 1000;             // when this turn is complete
  if (now < end) { turn(); s.timer = setTimeout(function () { out(end); }, end - now); }
  else if (now < end + 1400) out(end);
  else rest();
};
"""


def spin_end(t0: int, off: int) -> int:
    """When (ms) the turn under way at `off` is complete; the same sum as in SPIN_JS."""
    return t0 + SPIN_IN + math.ceil(max(0, off - t0 - SPIN_IN) / SPIN_TURN) * SPIN_TURN


CSS += SPIN_CSS % {"t": "html body.calm .calm-tb-sync", "e": " svg"}
JS = SPIN_JS + JS

# The top bar: the bar grows into its pill with a short transition, so Anki's height (measured at
# the start) is re-measured once it ends. The Sync icon's turn is driven from Python (sync_spin_js).
TOOLBAR_JS = SPIN_JS + r"""
(function () {
  var t = document.querySelector('.toolbar'); if (!t || t._hmFit) return; t._hmFit = 1;
  var k = null;
  function fit() { clearTimeout(k); k = setTimeout(function () { pycmd('heatmap:tbfit'); }, 20); }
  t.addEventListener('transitionend', fit);
  matchMedia('(max-width: 520px)').addEventListener('change', fit);      // icons only, or names too

  // other add-ons' buttons: one with nothing to show gets an icon if it has a tooltip, else it goes
  function drawn(e) {
    if (e.textContent.trim() || e.querySelector('img,svg,canvas,video,object,input')) return true;
    return [e].concat([].slice.call(e.querySelectorAll('*'))).some(function (x) {
      return [null, '::before', '::after'].some(function (p) {
        var c = getComputedStyle(x, p);
        if (p && (c.content === 'none' || c.content === 'normal')) return false;
        return c.backgroundImage !== 'none' && !/^linear-gradient\(rgba\(0, 0, 0, 0\), rgba\(0, 0, 0, 0\)\)$/.test(c.backgroundImage) ||
          (c.maskImage || c.webkitMaskImage || 'none') !== 'none' || p && c.content.length > 2;
      });
    });
  }
  function look() {
    [].forEach.call(t.querySelectorAll('.hitem:not(.hm-ic)'), function (e) {
      if (e.id && /^(decks|add|browse|stats|sync|elementalbrowse)$/.test(e.id)) return;
      e.classList.remove('hm-none', 'hm-what');
      if (!drawn(e)) e.classList.add(e.title.trim() ? 'hm-what' : 'hm-none');
    });
    room();
  }
  function room() {
    var b = document.body, was = b.classList.contains('hm-tight');
    b.classList.remove('hm-tight');
    var on = innerWidth > 520 && t.scrollWidth > innerWidth - 16;
    b.classList.toggle('hm-tight', on); if (on !== was) fit();
  }
  var q = 0;
  function soon() { if (!q) q = requestAnimationFrame(function () { q = 0; look(); }); }
  new MutationObserver(soon).observe(t, { childList: true, subtree: true, characterData: true });
  addEventListener('resize', soon); addEventListener('load', soon); soon();
})();
"""


def sync_spin_js(t0: int, off: int = 0) -> str:
    """Turn the top bar's Sync icon: started at t0, stopped at off (ms; 0: still syncing)."""
    return "window.hmSpin && hmSpin(document.getElementById('sync'), %d, %d);" % (t0, off)

PLAY = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15l12-7.5z"/></svg>'

# Icons for the top bar's buttons (and the same buttons beside the greeting on the deck list)
_SV = 'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"'
ICON_PATHS = {
    "decks": '<rect x="4" y="7" width="13" height="13" rx="2.5"/><path d="M8 4h9.5A2.5 2.5 0 0 1 20 6.5V16"/>',
    "add": '<path d="M12 5v14M5 12h14"/>',
    "browse": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    "stats": '<path d="M5 20V11M12 20V5M19 20v-6"/>',
    "sync": '<path d="M20 12a8 8 0 0 1-14 5.3L4 15"/><path d="M4 12a8 8 0 0 1 14-5.3L20 9"/><path d="M20 4v5h-5"/><path d="M4 20v-5h5"/>',
    "elemental": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/>'
                 '<rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    # another add-on's button with nothing to show of its own
    "other": '<path d="M9 5.5a2 2 0 1 1 4 0V7h3.5A1.5 1.5 0 0 1 18 8.5V12h1a2 2 0 1 1 0 4h-1v2.5a1.5 1.5 0 0 1-1.5 1.5h-10'
             'A1.5 1.5 0 0 1 5 18.5V16h1a2 2 0 1 0 0-4H5V8.5A1.5 1.5 0 0 1 6.5 7H9z"/>',
}
# the top bar's own link ids (Anki's, and the Elemental Browser button)
_BAR_IDS = {"decks": "decks", "add": "add", "browse": "browse", "stats": "stats", "sync": "sync", "elemental": "elementalbrowse"}


def _mask(name: str) -> str:
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" ' + _SV.replace("currentColor", "black") + ">" + ICON_PATHS[name] + "</svg>")
    return "url(\"data:image/svg+xml;utf8," + quote(svg) + "\")"


# Top bar on every screen while Aether is on: each button an icon and its name, in soft buttons
# instead of Anki's bold links. On the home screens (body.hm-home) its floating card goes too, and
# on the deck list it folds away (html.hm-gone) when the buttons sit beside the greeting.
TOOLBAR_CSS = "<style>" + r"""
html body .hitem { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif !important;
  font-weight: 500 !important; font-size: 12.5px !important; height: 28px; line-height: 28px; padding: 0 11px 0 9px !important;
  margin: 0 1px; border-radius: 8px !important; border: 0 !important; background-color: transparent !important; box-shadow: none !important;
  text-decoration: none !important; color: color-mix(in srgb, var(--fg) 68%, transparent) !important; display: inline-flex;
  align-items: center; gap: 6px; position: relative; }
html body .hitem:hover, html body .hitem.hm-on { background-color: color-mix(in srgb, var(--fg) 8%, transparent) !important; color: var(--fg) !important; }
/* Other add-ons' buttons. Only the background's color is ours above: an image there can be the button's
   icon, or color its name (Ankiverse's gold shows through see-through letters). Anki's button behind
   that name goes, like everyone's. */
html body .hitem img, html body .hitem > svg { max-height: 20px; }
html body .toolbar > a { vertical-align: middle; }
html body #ankiverse.hitem { background-image: var(--ankiverse-gold), linear-gradient(transparent, transparent) !important;
  background-size: 250% 100%, auto !important; -webkit-background-clip: text, border-box !important; background-clip: text, border-box !important; }
html body .hitem.hm-none { display: none !important; }
html body .hitem.hm-what::before { content: ""; width: 15px; height: 15px; flex: none; background: currentColor;
  -webkit-mask: var(--ic) center / contain no-repeat; mask: var(--ic) center / contain no-repeat; --ic: """ + _mask("other") + r"""; }
@media (hover: none) { html body .hitem:not(.hm-on):hover { background-color: transparent !important; color: color-mix(in srgb, var(--fg) 68%, transparent) !important; } }      /* a finger leaves its hover behind */
html body .hitem.hm-ic::before { content: ""; width: 15px; height: 15px; flex: none; background: currentColor;
  -webkit-mask: var(--ic) center / contain no-repeat; mask: var(--ic) center / contain no-repeat; }
html body #sync-spinner { display: none !important; }
html body.hm-home .toolbar { background: transparent !important; box-shadow: none !important; -webkit-backdrop-filter: none !important;
  backdrop-filter: none !important; padding: 4px 0 2px; }
html body.hm-home .header { border-bottom: 0 !important; }
/* other screens (review): a floating glass pill, like the reviewer's Finish pill */
html body:not(.hm-home) .toolbar { margin: 8px 0 8px; padding: 3px 4px !important; border-radius: 12px !important;
  background: rgba(22,20,30,.42) !important; border: 1px solid rgba(255,255,255,.07);
  -webkit-backdrop-filter: blur(16px) saturate(1.3) !important; backdrop-filter: blur(16px) saturate(1.3) !important;
  box-shadow: 0 3px 10px rgba(0,0,0,.2) !important; overflow: visible !important; }
html body:not(.nightMode):not(.night_mode):not(.hm-home) .toolbar { background: rgba(255,255,255,.55) !important;
  border-color: rgba(0,0,0,.06); box-shadow: 0 3px 10px rgba(0,0,0,.07) !important; }
html.hm-noblur body:not(.hm-home) .toolbar { background: rgba(26,25,32,.96) !important;
  -webkit-backdrop-filter: none !important; backdrop-filter: none !important; }
html.hm-noblur body:not(.nightMode):not(.night_mode):not(.hm-home) .toolbar { background: rgba(255,255,255,.97) !important; }
html body:not(.hm-home) .header { border-bottom: 0 !important; }
html body #sync.normal-sync, html body #sync.full-sync { color: color-mix(in srgb, var(--fg) 68%, transparent) !important; }
html body #sync.normal-sync::after, html body #sync.full-sync::after { content: ""; position: absolute; top: 4px; left: 19px; width: 6px; height: 6px;
  border-radius: 50%; background: var(--state-new); }
html body #sync.full-sync::after { background: var(--state-learn); }
/* more buttons than fit: ours drop their names */
html body.hm-tight .hitem.hm-ic { font-size: 0 !important; gap: 0; padding: 0 9px !important; }
html body.hm-tight .header { grid-template-columns: auto minmax(0, 1fr) auto; }
html body.hm-tight .toolbar { display: flex; max-width: 100%; box-sizing: border-box; overflow-x: auto !important; scrollbar-width: none; }
html body.hm-tight .toolbar::-webkit-scrollbar { display: none; }
html body.hm-tight .toolbar .hitem { flex: none; }
html body.hm-tight #sync.normal-sync::after, html body.hm-tight #sync.full-sync::after { left: 20px; }
html.hm-notx *, html.hm-notx *::before, html.hm-notx *::after { transition: none !important; }
@media (min-width: 521px) { html.hm-gone, html.hm-gone body { height: 0 !important; min-height: 0 !important; margin: 0 !important; padding: 0 !important; overflow: hidden !important; } }
@media (max-width: 520px) {      /* phone width: icons only, on every screen (the deck list too) */
  html body .header { grid-template-columns: auto minmax(0, 1fr) auto; }
  html body .toolbar { display: flex; max-width: 100%; box-sizing: border-box; overflow-x: auto !important; scrollbar-width: none; }
  html body .toolbar::-webkit-scrollbar { display: none; }
  html body .toolbar .hitem { flex: none; height: 36px; line-height: 36px; margin: 0 2px; }
  html body .toolbar .hitem.hm-ic { font-size: 0 !important; gap: 0; width: 44px; padding: 0 !important; box-sizing: border-box; justify-content: center; }
  html body .toolbar .hitem.hm-ic::before { width: 19px; height: 19px; }
  html body .toolbar .hitem.hm-on { background-color: color-mix(in srgb, var(--fg) 12%, transparent) !important; }
  html body #sync.normal-sync::after, html body #sync.full-sync::after { left: 28px; top: 6px; }
}
""" + SPIN_CSS % {"t": "html body #sync", "e": "::before"} + "".join(f"html body #{i} {{ --ic: {_mask(k)}; }}\n" for k, i in _BAR_IDS.items()) + "</style>"

# The home screens' bottom bars (Create deck / Import / Shared decks; the overview's buttons):
# the same soft buttons as the page instead of Anki's raised ones.
BOTTOM_CSS = r"""<style>
html body #header button, html body button { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif !important;
  font-size: 12.5px !important; font-weight: 500 !important; height: 28px; padding: 0 12px !important; margin: 0 3px; border-radius: 8px !important;
  border: 1px solid color-mix(in srgb, var(--fg) 14%, transparent) !important; background: transparent !important; box-shadow: none !important;
  color: color-mix(in srgb, var(--fg) 70%, transparent) !important; cursor: pointer; }
html body #header button:hover, html body button:hover { background: color-mix(in srgb, var(--fg) 8%, transparent) !important; color: var(--fg) !important; }
html body #header { border-top: 0 !important; }
</style>"""


# The review screen's bottom bar: the same places as Anki's, in quiet buttons. The bar is
# see-through (no band, no top line): its base takes the card's own background colour.
_FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif'
REVIEW_BOTTOM_CSS = r"""<style id="hm-rvbar">
html body #outer { border-top: 0 !important; }
html body #innertable td.stat:first-child { padding-left: 8px !important; }
html body #innertable td.stat:last-child { padding-right: 8px !important; }
/* The middle buttons sit at the middle of the window. (In Anki's table they lean to one side when
   Edit and More have more, or fewer, buttons beside them.) Not on a narrow window, where Anki hides those. */
@media (min-width: 584px) {
  html body #innertable, html body #innertable > tbody { display: block; width: 100%%; }
  html body #innertable > tbody > tr { display: grid; grid-template-columns: 1fr auto 1fr; }
  html body #innertable > tbody > tr > td { display: block; white-space: nowrap; }
}
/* the same height and place for Show Answer as for the four buttons */
body #middle table { border-spacing: 0; }
body #middle td { padding: 10px 0 0 !important; }
html body button { font-family: %(f)s !important; font-size: 12.5px !important; font-weight: 500 !important;
  height: 28px; min-width: 0 !important; padding: 0 12px !important; margin: 14px 3px 8px !important; border-radius: 8px !important;
  border: 1px solid color-mix(in srgb, var(--fg) 14%%, transparent) !important; background: transparent !important;
  box-shadow: none !important; outline: none !important; color: color-mix(in srgb, var(--fg) 72%%, transparent) !important; cursor: pointer; }
html body button:hover { background: color-mix(in srgb, var(--fg) 8%%, transparent) !important; color: var(--fg) !important; }
html body button:active { box-shadow: none !important; }
html body #ansbut { background: color-mix(in srgb, var(--fg) 8%%, transparent) !important; color: color-mix(in srgb, var(--fg) 90%%, transparent) !important; }
html body #ansbut:hover { background: color-mix(in srgb, var(--fg) 13%%, transparent) !important; }
html body button[data-ease] { border-color: transparent !important; --c: #9a9aa6;
  background: color-mix(in srgb, var(--c) 15%%, transparent) !important; color: color-mix(in srgb, var(--c) 78%%, var(--fg)) !important; }
html body button[data-ease]:hover { background: color-mix(in srgb, var(--c) 24%%, transparent) !important; }
html body button[data-ease="1"] { --c: #f87171; }
html body button[data-ease="2"] { --c: #f5b942; }
html body button[data-ease="3"] { --c: #4ade80; }
html body button[data-ease="4"] { --c: #60a5fa; }
html body .stattxt, html body .nobold { font-family: %(f)s !important; font-size: 11.5px !important; font-weight: 500 !important;
  color: color-mix(in srgb, var(--fg) 50%%, transparent) !important; font-variant-numeric: tabular-nums; top: -5px !important; }
html body .stattxt .new-count, html body .stattxt .learn-count, html body .stattxt .review-count { font-weight: 500; }
</style>""" % {"f": _FONT}


def review_bar_base_css(color: str | None) -> str:
    """The bar's base: the card's background colour (it reaches the page canvas, under the photo)."""
    import re
    if not color or not re.fullmatch(r"(rgba?\([0-9.,\s%]+\)|#[0-9a-fA-F]{3,8})", color.strip()):
        return ""
    return f"<style id='hm-rvbase'>html body {{ background-color: {color.strip()} !important; }}</style>"


def review_bar_base_js(color: str) -> str:
    return ("(function(c){var s=document.getElementById('hm-rvbase');if(!s){s=document.createElement('style');"
            "s.id='hm-rvbase';document.head.appendChild(s);}s.textContent='html body { background-color: '+c+' !important; }';})(%s)"
            % json.dumps(color))


# On the review page: sends the card's background colour as each card is drawn (and once more a
# moment later, for styling that loads late). Asking from Python was too early for the first
# card, whose page was still loading. The first answer always comes, even if empty.
def card_bg_watch(tok=None) -> str:
    t = "" if tok is None else str(int(tok))
    return (
        "<script>(function (tok) {\n"
        "  var qa = document.getElementById('qa'), last = null, late = 0, giveup = 0;\n"
        "  if (!qa) { try { pycmd('heatmap:rvbase:' + tok + ':'); } catch (e) {} return; }\n"
        "  if (window.hmCardBg) { if (window.hmCardBgRefresh) window.hmCardBgRefresh(tok); return; }\n"
        "  window.hmCardBg = 1;\n"
        "  function none(c) { return !c || c === 'transparent' || /rgba\\([^)]*,\\s*0\\)$/.test(c); }\n"
        "  function look() {\n"
        "    if (!qa.childNodes.length) return;\n"
        "    var c = document.body ? getComputedStyle(document.body).backgroundColor : '';\n"
        "    if (none(c)) c = getComputedStyle(document.documentElement).backgroundColor;\n"
        "    if (none(c)) c = '';\n"
        "    if (c !== last) { last = c; clearTimeout(giveup); try { pycmd('heatmap:rvbase:' + tok + ':' + c); } catch (e) {} }\n"
        "  }\n"
        "  function armGiveup() {\n"
        "    clearTimeout(giveup);\n"
        "    giveup = setTimeout(function () { if (last === null) { try { pycmd('heatmap:rvbase:' + tok + ':'); } catch (e) {} } }, 1500);\n"
        "  }\n"
        "  function drawn() {\n"
        "    look();\n"
        "    clearTimeout(late); late = setTimeout(look, 300);\n"
        "  }\n"
        "  window.hmCardBgRefresh = function (t) { tok = t; last = null; armGiveup(); drawn(); };\n"
        "  new MutationObserver(drawn).observe(qa, { childList: true });\n"
        "  if (document.body) new MutationObserver(drawn).observe(document.body, { attributes: true, attributeFilter: ['class'] });\n"
        "  armGiveup();\n"
        "  drawn();\n"
        "})(%s);</script>" % json.dumps(t)
    )


CARD_BG_WATCH = card_bg_watch()


def toolbar_blur(cfg: dict | None = None, state: str | None = None) -> bool:
    """Whether the floating review toolbar should blur what sits behind it: only when a
    visible background photo is shown on the top bar and low-power mode is off."""
    try:
        from . import background, lowpower
        if lowpower.on(cfg):
            return False
        return bool(background.on_bars(cfg, state=state))
    except Exception:
        return False


def toolbar_state_js(state: str, gone: bool = False, instant: bool = False, blur: bool | None = None) -> str:
    """Marks the top bar for the screen: the home screens drop its card; Decks is lit on the deck
    list; gone folds the whole bar away (the deck list, with the buttons beside the greeting).
    instant: no transition (a screen change is crossfading over it); hover transitions come
    back two frames later. blur: False adds html.hm-noblur (no backdrop-filter on the floating
    review bar), True removes it, None leaves it alone."""
    if instant:
        return ("document.documentElement.classList.add('hm-notx');" + toolbar_state_js(state, gone, blur=blur)
                + "requestAnimationFrame(function(){requestAnimationFrame(function(){"
                  "document.documentElement.classList.remove('hm-notx');});});")
    home = "true" if state in ("deckBrowser", "overview") else "false"
    on = "true" if state == "deckBrowser" else "false"
    ids = json.dumps(list(_BAR_IDS.values()))
    nb = "" if blur is None else ("document.documentElement.classList.toggle('hm-noblur',%s);" % ("false" if blur else "true"))
    return ("(function(){var b=document.body;if(!b)return;b.classList.toggle('hm-home',%s);"
            "document.documentElement.classList.toggle('hm-gone',%s);"
            "%s"
            "var d=document.getElementById('decks');if(d)d.classList.toggle('hm-on',%s);"
            "%s.forEach(function(i){var e=document.getElementById(i);if(e)e.classList.add('hm-ic');});})();"
            % (home, "true" if gone else "false", nb, on, ids))


def _bar_parts(body: str):
    import re
    return re.search(r'(<div class="left-tray">)(.*?)(</div>\s*<div class="toolbar">)(.*)(</div>\s*<div class="right-tray">)(.*?)(</div>)', body, re.S)


def bar_has_others(body: str) -> bool:
    """Whether another add-on has put panel content in the top bar's trays (then the bar stays).
    Plain buttons in the bar don't count: they move beside the greeting (bar_extras)."""
    m = _bar_parts(body)
    return bool(m) and bool(m.group(2).strip() or m.group(6).strip())


def bar_extras(body: str):
    """Other add-ons' buttons in the top bar. Each gets a data-hmx tag so a copy beside the
    greeting can press it. Returns (tagged body, [(i, inner html, title)])."""
    import re
    m = _bar_parts(body)
    if not m:
        return body, []
    known = set(_BAR_IDS.values())
    extras = []

    def tag(a):
        attrs, inner = a.group(1), a.group(2)
        get = lambda k: next((_html.unescape(x or y) for x, y in re.findall(r'\b%s=(?:"([^"]*)"|\'([^\']*)\')' % k, attrs)), "")
        if get("id") in known:
            return a.group(0)
        words = lambda t: re.sub(r"<[^>]*>", "", t).strip()
        title = get("title").strip() or words(get("aria-label")) or words(_html.unescape(inner))
        shown = words(inner) or re.search(r"<(?:img|svg|canvas|object)\b", inner)
        hidden = re.search(r"display\s*:\s*none", get("style")) or not (shown or title)
        if not hidden:
            extras.append((tag.n, inner if shown else "", title))
        tag.n += 1
        return '<a data-hmx="%d"%s>%s</a>' % (tag.n - 1, attrs, inner)
    tag.n = 0
    # attributes may hold a > (an icon as the label is repeated in aria-label)
    mid = re.sub(r"""<a\b((?:[^>"']|"[^"]*"|'[^']*')*)>(.*?)</a>""", tag, m.group(4), flags=re.S)
    return body[:m.start(4)] + mid + body[m.end(4):], extras


def press_extra_js(i: int) -> str:
    return "(function(){var a=document.querySelector('[data-hmx=\"%d\"]');if(a)a.click();})();" % int(i)


def greet_icons(elemental: bool, extras=(), phone: bool = False) -> str:
    """The top bar's buttons, beside the greeting (the deck list folds the bar away), with other
    add-ons' buttons after them. On a phone the Elemental Browser takes Browse's place."""
    items = [("add", tx("Add|top bar"))] + ([] if phone and elemental else [("browse", tx("Browse"))]) + ([("elemental", "Elemental Browser")] if elemental else []) + \
        [("stats", tx("Stats")), ("sync", tx("Sync"))]
    mine = "".join(
        f'<a class="calm-tb-{k}" title="{t}" onclick="pycmd(\'heatmap:tb:{k}\')"><svg {_SV}>{ICON_PATHS[k]}</svg></a>'
        for k, t in items)
    theirs = "".join(
        f'<a class="calm-tb-x" title="{_html.escape(t)}" onclick="pycmd(\'heatmap:tbx:{i}\')">' + (f'<span>{inner}</span>' if inner else f'<svg {_SV}>{ICON_PATHS["other"]}</svg>') + "</a>"
        for i, inner, t in extras)
    return '<div class="calm-tb">' + mine + theirs + "</div>"


def enabled(cfg) -> bool:
    return cfg.get("home_layout", "classic") in ("aether", "calm") and cfg.get("modern_deck_theme", True)


def _dur(sec: float) -> str:
    return lang.dur(sec)


def _clock(sec_from_now: float) -> str:
    return lang.clock(datetime.datetime.now() + datetime.timedelta(seconds=sec_from_now))


def _hello(now, name=""):
    """Late at night is still the evening before: morning starts at 4:30."""
    at = now.hour + now.minute / 60
    hi = tx("Good morning" if 4.5 <= at < 12 else "Good afternoon" if 12 <= at < 18 else "Good evening")
    name = " ".join(str(name or "").split())[:40]
    return tx("{hi}, {name}!", hi=hi, name=name) if name else tx("{hi}!", hi=hi)


def _safe_json(data) -> str:
    """JSON for inline <script> blocks (escapes </ to avoid closing the tag early)."""
    return json.dumps(data).replace("</", "<\\/")


def opts(cfg, greet: bool = True) -> dict:
    """Aether visibility flags shared by early injection, html(), and layer()."""
    return {
        "greet": bool(greet and cfg.get("home_greeting", True)),
        "rings": bool(cfg.get("show_deck_ratio", True)),
        "notes": True,
        "trend": bool(cfg.get("show_graph", True)),
    }


def early_css(overview: bool = False) -> str:
    """Aether <style> block for <head> injection before body markup parses."""
    ov = OV_CARD_CSS + (_OV_EXTRA_CSS if overview else "")
    return f'<style id="hm-calm-early">{CSS}{ov}{PHONE_CSS}</style>'


def early_body_js(cfg, greet: bool = True) -> str:
    """Inline <script> prepended to <body> so body.calm, calm-no*, and --acc are set
    before the deck table or overview HTML parses (no reveal-gate hiding)."""
    flags = opts(cfg, greet=greet)
    classes = ["calm"] + [f"calm-no{k}" for k in ("greet", "rings", "notes", "trend") if not flags[k]]
    add_args = ",".join(_safe_json(c) for c in classes)
    acc = cfg.get("base_color", "#8e44ad")
    acc_js = f"b.style.setProperty('--acc',{_safe_json(acc)});" if isinstance(acc, str) and acc else ""
    return f"<script>(function(){{var b=document.body;if(!b)return;b.classList.add({add_args});{acc_js}}})();</script>"


_HMCALM = "<script>window.hmCalm = "
_STUDIED_STYLE = "<style>#studiedToday { display: none !important; }</style>"
_DECK_ROW_RE = re.compile(r"(<tr\b[^>]*\bclass=(['\"])[^'\"]*\bdeck\b[^'\"]*\2[^>]*>)([\s\S]*?</tr>)")
_ROW_ID_ATTR_RE = re.compile(r"""\bid=(?:(['"])(?:deck-)?(\d+)\1|(?:deck-)?(\d+))(?=\s|>)""")
_HEADER_OPTS_RE = re.compile(r"(<th\b[^>]*\boptscol\b[^>]*>)")
_ROW_OPTS_RE = re.compile(r"(<td\b[^>]*\bopts\b[^>]*>)")
_COUNT_TD_RE = re.compile(
    r"""(<td\s+align=["']?(?:end|right)["']?\s*>)<span\s+class=["']?(?:new-count|learn-count|review-count|zero-count)["']?\s*>(\d+)</span>((?:<span\s+class=["']?bury-count["']?[^>]*>[^<]*</span>)?)</td>"""
)
_COLLAPSE_RE = re.compile(r"(<a\b[^>]*\bclass=(?:(['\"])([^'\"]*\bcollapse\b[^'\"]*)\2|(collapse)\b)[^>]*>)([^<]*)(</a>)")
_COUNT_BADGE_CLASSES = ("badge-new", "badge-lrn", "badge-due")
_RING_D = 'd="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831" stroke-width="4"'


def _ring_svg(stats: dict | None, known: list | None, pill_new: str, pill_learn: str, pill_due: str) -> str:
    """Match enhanceDeckRows() ringSvg output so rings render on frame 1 with zero jump."""
    st = stats or {}
    done = float(st.get("done") or 0)
    clear = known is not None and not (known[0] + known[1] + known[2])
    n = 0.0 if clear else float(st.get("n") or 0)
    lrn = 0.0 if clear else float(st.get("l") or 0)
    due = 0.0 if clear else float(st.get("d") or 0)
    total = n + lrn + due + done
    if total <= 0:
        return '<svg class="activity-ring-svg" viewBox="0 0 36 36"></svg>'
    n_pct = (n / total) * 100
    l_pct = (lrn / total) * 100
    d_pct = (due / total) * 100
    done_pct = (done / total) * 100
    off_n = done_pct
    off_l = done_pct + n_pct
    off_d = done_pct + n_pct + l_pct
    parts = [f'<path class="ring-bg" {_RING_D} />']
    if done > 0:
        parts.append(f'<path class="ring-seg" stroke="#2ecc71" stroke-dasharray="{done_pct}, 100" {_RING_D} />')
    if n > 0:
        parts.append(f'<path class="ring-seg" stroke="{_html.escape(pill_new, quote=True)}" stroke-dasharray="{n_pct}, 100" stroke-dashoffset="-{off_n}" {_RING_D} />')
    if lrn > 0:
        parts.append(f'<path class="ring-seg" stroke="{_html.escape(pill_learn, quote=True)}" stroke-dasharray="{l_pct}, 100" stroke-dashoffset="-{off_l}" {_RING_D} />')
    if due > 0:
        parts.append(f'<path class="ring-seg" stroke="{_html.escape(pill_due, quote=True)}" stroke-dasharray="{d_pct}, 100" stroke-dashoffset="-{off_d}" {_RING_D} />')
    if done >= total - 1e-6:
        parts.append('<path class="ring-checkmark" d="M12 18.5 l 4 4 l 8.5 -8.5" transform="rotate(90 18 18)" />')
    return f'<svg class="activity-ring-svg" viewBox="0 0 36 36">{"".join(parts)}</svg>'


def hoist_heatmap_style(body: str) -> tuple[str, str]:
    """Move #heatmap-root's <style> block (and #studiedToday hide rule) out of <body> so they
    are available in <head> before <body> parses. Placed before early_css(), specificity keeps
    Aether rules and PLAIN_COUNTS_CSS winning."""
    hoisted = []
    if _STUDIED_STYLE in body:
        body = body.replace(_STUDIED_STYLE, "", 1)
        hoisted.append(_STUDIED_STYLE)
    hm_i = body.find('id="heatmap-root"')
    if hm_i >= 0:
        st_i = body.find("<style>", hm_i)
        st_e = body.find("</style>", st_i) if st_i >= 0 else -1
        if st_i >= 0 and st_e >= 0 and st_i - hm_i < 8000:
            end = st_e + len("</style>")
            hoisted.append(body[st_i:end].replace("<style>", '<style id="hm-heatmap-head">', 1))
            body = body[:st_i] + body[end:]
    return "".join(hoisted), body


def _pre_style_deck_row(m: re.Match, convert_badges: bool, show_ratio: bool,
                        full_stats: dict | None, pill_colors: tuple[str, str, str]) -> str:
    open_tag, _quote, inner = m.group(1), m.group(2), m.group(3)

    # Rotate expanded deck chevrons immediately (Anki emits Unicode minus U+2212, entity, or ASCII '-').
    def _mark_collapse(cm: re.Match) -> str:
        text = _html.unescape(cm.group(5)).strip()
        if text not in ("-", "\u2212"):
            return cm.group(0)
        tag = cm.group(1)
        if re.search(r"\bopen\b", cm.group(3) or ""):
            return cm.group(0)
        if cm.group(4):
            tag = re.sub(r"\bclass=collapse\b", 'class="collapse open"', tag, count=1)
        else:
            q = cm.group(2)
            tag = tag.replace(f"class={q}{cm.group(3)}{q}", f"class={q}{cm.group(3)} open{q}", 1)
        return f"{tag}{cm.group(5)}{cm.group(6)}"

    inner = _COLLAPSE_RE.sub(_mark_collapse, inner, count=1)

    vals = None
    counts = list(_COUNT_TD_RE.finditer(inner))
    if len(counts) == 3:
        vals = [int(c.group(2)) for c in counts]
        if not any(vals) and not re.search(r"\bcalm-quiet\b", open_tag):
            open_tag = re.sub(
                r"(\bclass=(['\"])[^'\"]*\bdeck\b[^'\"]*)(\2)",
                r"\1 calm-quiet\3",
                open_tag,
                count=1,
            )
        if convert_badges:
            out = []
            pos = 0
            for idx, cm in enumerate(counts):
                out.append(inner[pos:cm.start()])
                val = vals[idx]
                cls = _COUNT_BADGE_CLASSES[idx] if val > 0 else "badge-dim"
                out.append(f'{cm.group(1)}<span class="stat-badge {cls}">{val}</span>{cm.group(3)}</td>')
                pos = cm.end()
            out.append(inner[pos:])
            inner = "".join(out)

    # Reserve / pre-render the ring column on frame 1 so columns never shift when initHeatmap() runs.
    if show_ratio and "heatmap-ring-cell" not in inner:
        if full_stats is not None:
            idm = _ROW_ID_ATTR_RE.search(open_tag)
            did = (idm.group(2) or idm.group(3)) if idm else ""
            svg = _ring_svg(full_stats.get(did), vals, *pill_colors)
            ring_td = f'<td class="heatmap-ring-cell" data-hm-ring="1">{svg}</td>'
        else:
            ring_td = '<td class="heatmap-ring-cell"></td>'
        inner = _ROW_OPTS_RE.sub(lambda rm: ring_td + rm.group(1), inner, count=1)

    return open_tag + inner


def style_deck_rows(rows_html: str, cfg: dict | None = None, show_ratio: bool = False,
                    full_stats: dict | None = None, convert_badges: bool = True) -> str:
    """Apply Aether row styling (collapse chevrons, calm-quiet, count badges, ring cells) to
    raw Anki deck <tr> HTML. Shared by pre_wrap_deck_browser() and in-place deck expansion."""
    c = cfg or {}
    pill_colors = (
        str(c.get("pill_new_color", "#4a90e2")),
        str(c.get("pill_learn_color", "#e74c3c")),
        str(c.get("pill_due_color", "#f1c40f")),
    )
    return _DECK_ROW_RE.sub(
        lambda m: _pre_style_deck_row(m, convert_badges, show_ratio, full_stats, pill_colors),
        rows_html,
    )


def _json_after(body: str, mark: str):
    """The JSON object right after mark in the page, or None. (A plain search: a regular
    expression over the whole page took 8 ms of every deck list.)"""
    i = body.find(mark)
    if i < 0:
        return None
    try:
        data = json.JSONDecoder().raw_decode(body, i + len(mark))[0]
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def pre_wrap_deck_browser(body: str, cfg: dict | None = None) -> str:
    """Wrap Anki's raw deck <table> in .glass-deck-container with .calm-greet, .calm-ovh,
    .calm-head, count badges, and ratio rings directly in the initial HTML (no reveal gate).
    Eliminates the classic bordered-table flash, +102px vertical jump, and ring column shift
    that occurred while waiting for applyDeckGlass() and fix() to run at the end of content.stats."""
    data, hm_start = _json_after(body, _HMCALM), body.find(_HMCALM)
    if data is None:
        return body

    # Search only before Elemental's injected content.stats section so we never match another table
    # or CSS/JS references to ".glass-deck-container" in _EXAM_CSS / time_left / dup_style.
    limits = [i for i in (body.find("window.hmDeckCounts"), body.find('id="heatmap-root"'), hm_start) if i >= 0]
    limit = min(limits) if limits else hm_start
    head_slice = body[:limit]
    if 'class="glass-deck-container"' in head_slice or "class='glass-deck-container'" in head_slice:
        return body
    t_start = body.find("<table", 0, limit)
    if t_start < 0:
        return body
    t_end = body.find("</table>", t_start, limit)
    if t_end < 0:
        return body
    t_end += len("</table>")

    table_html = body[t_start:t_end]
    # Guard against unexpected nested tables.
    if table_html.count("<table") != 1:
        return body

    # Skip pre-converting badges / ring SVGs when window.hmPrevCounts is assigned so drain/grow animations still run.
    has_prev = "window.hmPrevCounts =" in body
    convert_badges = not has_prev
    show_ratio = "const showRatio = true" in body
    full_stats = _json_after(body, "const fullDeckStats = ") if show_ratio and not has_prev else None

    if show_ratio and "heatmap-ratio-header" not in table_html:
        table_html = _HEADER_OPTS_RE.sub(r'<th class="heatmap-ratio-header"></th>\1', table_html, count=1)

    table_html = style_deck_rows(table_html, cfg=cfg, show_ratio=show_ratio, full_stats=full_stats, convert_badges=convert_badges)

    greet = data.get("greet") or ""
    phone = data.get("phone") or ""
    head = data.get("head") or ""
    greet_html = f'<div class="calm-greet">{greet}</div>' if greet else ""
    head_html = f'<div class="calm-head">{head}</div>' if head else ""
    wrapped = f'{greet_html}<div class="glass-deck-container">{phone}{head_html}{table_html}</div>'
    new_body = body[:t_start] + wrapped + body[t_end:]

    # Drop the duplicate ~25 KB Aether <style> from <body> now that early_css() is already in <head>.
    dup_style = f"<style>{CSS}{OV_CARD_CSS}{PHONE_CSS}</style>"
    dup_marker = dup_style + "<script>window.hmCalm ="
    if dup_marker in new_body:
        new_body = new_body.replace(dup_marker, "<script>window.hmCalm =", 1)
    return new_body


def html(cfg, left: int, done_today: int, secs, finish_clock: bool, all_done: bool, deck_name: str = "",
         icons: str = "", hi: dict | None = None, counts=None, done_cards: int | None = None,
         waiting: int = 0) -> str:
    """The style layer and the deck card's top line. hi: the line that comes up under
    the greeting on this visit, if any (greetings.lines). left: cards left in all decks; secs: the
    time they'd take (None = unknown); finish_clock: say when you'd finish rather than how long.
    counts: (new, learning, review) left in all decks, for phone width.
    done_today: answers today; done_cards, waiting: as in _part_done (None: use done_today)."""
    done_cards = done_today if done_cards is None else done_cards
    if all_done:
        head = (f'<div class="w"><b><span class="ck">✓</span>{tx("Done for today")}</b>'
                f'<span>{txn(done_today, "{n} review", "{n} reviews")}</span></div>')
    else:
        when = ""
        if secs:
            when = tx("done by about {time}", time=_clock(secs)) if finish_clock else tx("about {time}", time=_dur(secs))
        pct = round(100 * _part_done(done_cards, left, waiting))
        title = f' title="{_html.escape(tx("Study {name}", name=deck_name))}"' if deck_name else ""
        head = (f'<div class="w"><b>{txn(left, "{n} left today", "{n} left today")}</b>' + (f'<span>{when}</span>' if when else "") +
                f'<div class="prog"><i style="width:{pct}%"></i></div></div>'
                f'<button class="calm-study"{title} onclick="pycmd(\'heatmap:study\')">{PLAY}{tx("Study")}</button>')
    now = datetime.datetime.now()
    greet = f'<b>{_html.escape(_hello(now, cfg.get("greeting_name")))}</b><span>{lang.long_day(now)}</span>'
    if hi is not None:
        greet = f'<div class="calm-hi"><div>{greet}</div><span class="calm-line"></span></div>'
    greet += icons
    phone = ""
    if counts and not all_done:
        phone = (f'<div class="calm-ov calm-ovh" style="{_count_colors(cfg)}">'
                 + _count_card(counts, done_cards, secs, finish_clock, "heatmap:study", waiting=waiting) + "</div>")
    data = {
        "phone": phone, "head": head, "greet": greet if cfg.get("home_greeting", True) else "", "hi": hi,
        "acc": cfg.get("base_color", "#8e44ad"),
        "opts": opts(cfg, greet=True),
    }
    return (f"<style>{CSS}{OV_CARD_CSS}{PHONE_CSS}</style><script>window.hmCalm = {_safe_json(data)};</script>"
            f"<script>{JS}</script>")


# ──────────────────────────────────────────────────────────────
# The deck screen (overview): the deck's name, then one card with today's ring (how much of
# today's work in this deck is done), its New / Learning / To review numbers, and Study.
# ──────────────────────────────────────────────────────────────
OV_CARD_CSS = r"""
html body.calm .calm-ov { width: var(--cw) !important; min-width: 0 !important; max-width: calc(100% - 24px) !important;
  box-sizing: border-box !important; margin: 0 auto 14px !important; padding: 0 !important; border-radius: 14px !important;
  border: 1px solid var(--line) !important; overflow: hidden; }
.calm-ov .ovrow { display: flex; align-items: center; gap: 22px; padding: 18px 22px; text-align: left;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif; }
.calm-ov .ovring { position: relative; flex: none; width: 60px; height: 60px; }
.calm-ov .ovring::before { content: ""; position: absolute; inset: 5px; border-radius: 50%; background: color-mix(in srgb, var(--acc) 12%, transparent); }
.calm-ov .ovring svg { position: relative; width: 100%; height: 100%; transform: rotate(-90deg); display: block; overflow: visible; }
.calm-ov .ovring circle { fill: none; stroke-width: 3; }
.calm-ov .ovring .trk { stroke: color-mix(in srgb, var(--acc) 14%, transparent); }
.calm-ov .ovring .arc { stroke: var(--acc); stroke-linecap: round; }
.calm-ov .ovring .in { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; }
.calm-ov .ovring .in b { font-size: 18px; font-weight: 400; letter-spacing: -.5px; color: var(--fg); font-variant-numeric: tabular-nums; margin-left: 3px; }
.calm-ov .ovring .in b span { font-size: 10px; }
.calm-ov .ovn { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 22px; }   /* equal columns: even spacing */
.calm-ov:not(.done) .ovn:has(> :nth-child(5)) { grid-auto-columns: auto; gap: 16px; }
.calm-ov .ovn:has(> :nth-child(5)) .ovv { font-size: 25px; }
.calm-ov .ovn > div { text-align: center; }
.calm-ov .ovv { font-size: 30px; font-weight: 400; letter-spacing: -.5px; line-height: 1; font-variant-numeric: tabular-nums; }
.calm-ov .ovl { font-size: 8px; font-weight: 700; letter-spacing: .5px; margin-right: -.5px; color: var(--fg3); margin-top: 5px; text-transform: uppercase; white-space: nowrap; }
.calm-ov .dim .ovv { color: var(--fg3); }
.calm-ov .ovgo { margin-left: auto; display: flex; flex-direction: column; align-items: flex-end; gap: 7px; }
.calm-ov .ovfin { font-size: 12.5px; color: var(--fg3); white-space: nowrap; }
.calm-ov .ovfin.wait { visibility: hidden; }
@media (max-width: 780px) {         /* Study goes under the numbers when it has to */
  .calm-ov:not(.done) .ovn:has(> :nth-child(4)) { grid-auto-columns: auto; gap: 16px; }
  .calm-ov:not(.done) .ovrow { flex-wrap: wrap; row-gap: 12px; }
  .calm-ov:not(.done) .ovn:has(> :nth-child(4)) .ovv { font-size: 24px; }
}
@media (max-width: 560px) {
  .calm-ov:not(.done) .ovn:has(> :nth-child(4)) .ovl { white-space: normal; }
  .calm-ov .ovrow { gap: 14px; padding: 14px; flex-wrap: wrap; }
  .calm-ov .ovn { gap: 14px; }
  .calm-ov .ovv { font-size: 24px; }
  .calm-ov .ovgo { width: 100%; flex-direction: row; justify-content: space-between; align-items: center; }
}
/* the same card on the deck list, for all decks: only at phone width (PHONE_CSS) */
html body.calm .calm-ovh { display: none; }
"""
_OV_EXTRA_CSS = r"""
html body.calm center > h3:first-child { display: none !important; }
html body.calm .description { width: var(--cw); max-width: calc(100% - 24px); box-sizing: border-box; margin: -4px auto 14px !important;
  padding: 0 4px; text-align: left; font-size: 13px; line-height: 1.45; color: var(--fg2);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif; max-height: 4.4em; overflow: hidden; cursor: pointer; }
html body.calm .description.open { max-height: none; cursor: default; }
"""
OV_CSS = "<style>" + OV_CARD_CSS + _OV_EXTRA_CSS + "</style>"

OV_JS = r"""<script>(function () {
  // the deck's description sits under the card, a few lines until clicked
  var d = document.querySelector('.description'), c = document.querySelector('.calm-ov');
  if (d && c && c.nextSibling !== d) {
    c.parentNode.insertBefore(d, c.nextSibling);
    d.addEventListener('click', function () { d.classList.add('open'); });
  }
})();</script>"""


_PHONE_STYLE = "<style>" + PHONE_CSS + "</style>"      # after the deck screen's own rules


def _count_colors(cfg) -> str:
    return (f'--cn:{cfg.get("pill_new_color", "#4a90e2")};--cl:{cfg.get("pill_learn_color", "#e74c3c")};'
            f'--cr:{cfg.get("pill_due_color", "#f1c40f")}')


def _part_done(done: int, left: int, waiting: int = 0) -> float:
    """How much of today is done, in cards. waiting: cards on a learning step later today, which
    Anki doesn't count as left yet."""
    total = done + left + waiting
    return done / total if total else 0


def _ring(done: int, left: int, waiting: int = 0) -> str:
    """Today's ring with its percentage: 100% only once nothing is left."""
    frac = _part_done(done, left, waiting)
    arc = ""
    if frac > 0:
        ln = max(0.6, frac * 100)
        arc = f'<circle cx="18" cy="18" r="15.9155" class="arc" stroke-dasharray="{ln:.2f} {100 - ln:.2f}"/>'
    pct = min(round(frac * 100), 99 if left + waiting else 100)
    today = tx("{n} left, {later} later today", n=num(left), later=num(waiting)) if waiting else txn(left, "{n} left today", "{n} left today")
    return (f'<div class="ovring" title="{tx("{n} done", n=num(done))}, {today}"><svg viewBox="0 0 36 36">'
            f'<circle cx="18" cy="18" r="15.9155" class="trk"/>{arc}</svg>'
            f'<div class="in"><b>{pct}<span>%</span></b></div></div>')


def finish_text(secs, finish_clock: bool) -> str:
    """Short finish-time / time-left label for the study card."""
    if not secs:
        return ""
    return tx("Done by about {time}", time=_clock(secs)) if finish_clock else tx("About {time} left", time=_dur(secs))


def _count_card(counts, done: int, secs, finish_clock: bool, study: str, later: int | None = None,
                waiting: int = 0, fin_id: str = "", fin_pending: bool = False,
                fin_gen: int | None = None) -> str:
    """Today's ring, the New / Learning / To review numbers and Study (the deck screen's card, and
    the deck list's at phone width). study: what the button sends; later: the Later-button
    add-on's count; waiting: as in _part_done, shown as "Later today" when there are any."""
    new, lrn, rev = (int(x) for x in list(counts)[:3])
    left = new + lrn + rev
    ring = _ring(done, left, waiting)
    cols = [(new, tx("New|cards"), "var(--cn)"), (lrn, tx("Learning"), "var(--cl)"), (rev, tx("To review"), "var(--cr)")]
    if waiting:         # (named apart from the Later-button add-on's own number)
        cols.insert(2, (waiting, tx("Learning later") if later else tx("Later today"), "color-mix(in srgb, var(--cl) 60%, var(--fg2))"))
    if later:
        cols.append((later, tx("Later"), "#9b7ede"))
    nums = '<div class="ovn">' + "".join(
        f'<div class="{"" if n else "dim"}"><div class="ovv"' + (f' style="color:{c}"' if n else "") +
        f'>{num(n)}</div><div class="ovl">{lbl}</div></div>' for n, lbl, c in cols) + "</div>"
    when = finish_text(secs, finish_clock) if left else ""
    if fin_id and left:
        id_attr = f' id="{_html.escape(fin_id, quote=True)}"'
        gen_attr = f' data-gen="{int(fin_gen)}"' if fin_gen is not None else ""
        if when:
            fin = f'<div class="ovfin"{id_attr}{gen_attr}>{_html.escape(when)}</div>'
        elif fin_pending:
            fin = f'<div class="ovfin wait"{id_attr}{gen_attr}>&nbsp;</div>'
        else:
            fin = f'<div class="ovfin"{id_attr}{gen_attr} style="display:none"></div>'
    else:
        fin = f'<div class="ovfin">{_html.escape(when)}</div>' if when else ""
    go = f'<div class="ovgo"><button class="calm-study" onclick="pycmd(\'{study}\')">{PLAY}{tx("Study")}</button>{fin}</div>'
    return f'<div class="ovrow">{ring}{nums}{go}</div>'


OV_LAYER_JS = r"""(function () {
  var D = window.hmCalm || {}, b = document.body;
  if (!b) return;
  b.classList.add('calm');
  ['greet', 'rings', 'notes', 'trend'].forEach(function (k) { b.classList.toggle('calm-no' + k, !(D.opts || {})[k]); });
  if (D.acc) b.style.setProperty('--acc', D.acc);
  function sentence(el) {
    el.childNodes.forEach(function (n) {
      if (n.nodeType === 3 && /[A-Z]{2}/.test(n.textContent)) {
        n.textContent = n.textContent.toLowerCase().replace(/^([^a-z0-9]*)([a-z])/, function (m, p, c) { return p + c.toUpperCase(); });
      }
    });
  }
  function fix() {
    var sets = document.querySelector('.hud .top .sets'), link = document.querySelector('.stats-link');
    if (sets && link && !document.querySelector('.calm-gear')) {
      var gear = sets.cloneNode(true); gear.className = 'calm-gear'; link.parentNode.insertBefore(gear, link.nextSibling);
    }
    document.querySelectorAll('#hm-months div').forEach(sentence);
  }
  (window.hmAfterGlass = window.hmAfterGlass || []).push(fix);
  var t = null, mo = null;
  function attach() {
    var root = document.getElementById('heatmap-root');
    if (mo) { mo.disconnect(); mo = null; }
    var target = root || b;
    mo = new MutationObserver(function () {
      clearTimeout(t);
      t = setTimeout(function () {
        fix();
        if (!root && document.getElementById('heatmap-root')) attach();
      }, 30);
    });
    mo.observe(target, { childList: true, subtree: true });
  }
  attach();
  setTimeout(fix, 0);
})();"""


def strip_overview_dup_styles(body: str) -> str:
    """Remove duplicate Aether <style> blocks already placed in <head> by early_css(overview=True)."""
    dup_layer = f"<style>{CSS}</style>"
    dup_marker = dup_layer + _HMCALM
    if dup_marker in body:
        body = body.replace(dup_marker, _HMCALM, 1)
    if OV_CSS in body:
        body = body.replace(OV_CSS, "", 1)
    if _PHONE_STYLE in body:
        body = body.replace(_PHONE_STYLE, "", 1)
    return body


def layer(cfg) -> str:
    """The style layer alone (no deck-list line or greeting): for the deck screen."""
    data = {"head": "", "greet": "", "acc": cfg.get("base_color", "#8e44ad"),
            "opts": opts(cfg, greet=False)}
    return f"<style>{CSS}</style><script>window.hmCalm = {_safe_json(data)};</script><script>{OV_LAYER_JS}</script>"


def overview_html(cfg, deck_full_name: str, total_cards: int, counts, done: int, secs, finish_clock: bool,
                  later: int | None = None, waiting: int = 0, fin_id: str = "", fin_pending: bool = False,
                  fin_gen: int | None = None) -> str:
    """The deck screen's title and card. counts: (new, learning, review) left today in this deck;
    done, waiting: as in _part_done; secs: time for what's left (None = unknown)."""
    parts = deck_full_name.split("::")
    sub = " / ".join(parts[:-1])
    sub = (f"{_html.escape(sub)} · " if sub else "") + txn(total_cards, "{n} card", "{n} cards")
    title = f'<div class="calm-greet calm-ovt"><b>{_html.escape(parts[-1])}</b><span>{sub}</span></div>'
    return (title + f'<div class="calm-ov overview-glass-container" style="{_count_colors(cfg)}">'
            + _count_card(counts, done, secs, finish_clock, "study", later, waiting,
                          fin_id=fin_id, fin_pending=fin_pending, fin_gen=fin_gen) + "</div>" + OV_CSS + _PHONE_STYLE + OV_JS)


# ──────────────────────────────────────────────────────────────
# The finished-deck screen, in place of Anki's "Congratulations" page: one card with a ring
# (full once no learning cards come back today), today's numbers in this deck, Anki's own notices (learning cards due later, daily
# limits, buried cards) as short rows, then the day's weaker areas and often forgotten cards.
# ──────────────────────────────────────────────────────────────
DONE_CSS = r"""<style>
body:has(#hm-congrats .calm-ov) .congrats { display: none !important; }
#hm-congrats .calm-ovt { margin-top: 26px; }
html body .calm-ov.done button { margin-top: 0 !important; }     /* (the add-on's older overview style adds 15px) */
.calm-ov.done .ovring .ck { position: static; width: 22px; height: 22px; transform: none; }
.calm-ov.done .ovring .ck path { fill: none; stroke: var(--acc); stroke-width: 2.4; stroke-linecap: round; stroke-linejoin: round; }
.calm-ov.done .ovv { color: var(--fg); }
.calm-ov.done .ovv small { font-size: 16px; letter-spacing: 0; }
.calm-ov.done .ovv small + span { margin-left: 5px; }
.calm-ov.done .ovl, .calm-ov.done .ovfin, #hm-congrats .calm-ovt span { color: var(--fg2); }
.calm-ov.done .ovmsg { font-size: 14px; color: var(--fg2); }
html body .calm-ov.done .calm-study { background: color-mix(in srgb, var(--fg) 8%, transparent) !important; color: var(--fg) !important; }
html body .calm-ov.done .calm-study:hover { background: color-mix(in srgb, var(--fg) 14%, transparent) !important; }
.calm-ov.done .dnote { display: flex; align-items: baseline; gap: 16px; border-top: 1px solid var(--line); padding: 10px 22px; text-align: left;
  font: 12.5px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif; color: var(--fg2); }
.calm-ov.done .dnote a { margin-left: auto; cursor: pointer; font-weight: 500; white-space: nowrap; text-decoration: none;
  color: color-mix(in srgb, var(--acc) 72%, var(--fg)); }
.calm-ov.done .dnote a:hover { text-decoration: underline; }
.calm-ov.done #hm-wrap { max-width: none; margin: 0; padding: 12px 22px 14px; border-top: 1px solid var(--line); }
.calm-ov.done #hm-wrap .sw-sec { padding: 0; margin: 0; }
.calm-ov.done #hm-wrap .sw-sec + .sw-sec { margin: 12px 0 0; padding: 12px 0 0; border-top: 1px solid var(--line); }
.calm-ov.done #hm-wrap .sw-head { align-items: center; margin: 0 0 2px; }
.calm-ov.done #hm-wrap .sw-row { padding-left: 0; padding-right: 0; }
.calm-ov.done #hm-wrap .sw-topic { grid-template-columns: minmax(0, 210px) minmax(0, 1fr) 38px; gap: 14px; }
.calm-ov.done #hm-wrap .sw-foot:first-child { margin-top: 0; }
@media (max-width: 560px) { .calm-ov.done #hm-wrap .sw-topic { grid-template-columns: minmax(0, 150px) minmax(0, 1fr) 38px; gap: 10px; }
  .calm-ov.done .dnote, .calm-ov.done #hm-wrap { padding-left: 14px; padding-right: 14px; } }
</style>"""

# The learning row counts down on its own (a text change every 20 s, nothing animates). Once the
# next card is inside Anki's learn-ahead time, the row offers Study.
DONE_JS = r"""<script>(function () {
  clearInterval(window.hmDoneT);
  var r = document.querySelector('.calm-ov .dlearn'); if (!r) return;
  var n = +r.dataset.n, due = +r.dataset.due, ahead = +r.dataset.ahead, was = '';
  function draw() {
    if (!r.isConnected) { clearInterval(window.hmDoneT); return; }
    var s = Math.max(0, (due - Date.now()) / 1000), m = Math.ceil(s / 60), h = Math.floor(m / 60);
    var t = s <= 0 ? TX("now") : (h ? TX("in {h}h {m}m").replace('{h}', h).replace('{m}', m % 60) : m === 1 ? TX("in 1 minute") : TX("in {m} minutes").replace('{m}', m));
    var x = (n === 1 ? TX("1 learning card is due again {when}.") : TX("{n} learning cards are due again, the first {when}.")).replace('{n}', n).replace('{when}', t);
    if (x !== was) { r.querySelector('span').textContent = was = x; }
    r.querySelector('a').style.display = s <= ahead ? '' : 'none';
  }
  draw(); window.hmDoneT = setInterval(draw, 20000);
})();</script>"""


def _dur_parts(sec: float) -> str:
    m = int(round(sec / 60))
    if m < 1:
        return f'<span>{max(1, int(round(sec)))}</span><small>{tx("s|seconds")}</small>'
    h_, m_ = tx("h|hours"), tx("m|minutes")
    return (f"<span>{m // 60}</span><small>{h_}</small><span>{m % 60}</span><small>{m_}</small>" if m >= 60
            else f"<span>{m}</span><small>{m_}</small>")


def finished_html(deck_full_name: str, w: dict | None, info: dict, details: str = "") -> str:
    """The finished-deck screen. w: today's summary in this deck (session_wrap.today), None when
    nothing was answered; info: done, waiting (as in _part_done; waiting 0 = a full ring), learn, learn_due (epoch s), learn_ahead (s), new_limit, review_limit,
    buried, can_unbury, filtered, tomorrow, desc; details: session_wrap.details_html or ""."""
    learn = info.get("learn") or 0
    state = tx("Done for now" if learn else "Done for today" if w else "Nothing due today")
    if info.get("filtered"):
        state = tx("Done for now" if w else "No cards left")
    title = (f'<div class="calm-greet calm-ovt"><b>{_html.escape(deck_full_name.split("::")[-1])}</b>'
             f'<span>{state}</span></div>')
    ring = ('<div class="ovring"><svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="15.9155" class="trk"/>'
            '<circle cx="18" cy="18" r="15.9155" class="arc"/></svg><div class="in">'
            '<svg class="ck" viewBox="0 0 24 24"><path d="M5 12.5l4.6 4.6L19.5 7.2"/></svg></div></div>')
    if info.get("waiting"):             # learning cards still come back today: not all done yet
        ring = _ring(info.get("done") or 0, 0, info["waiting"])
    if w:
        cols = [(num(w["n"]), txn(w["n"], "Card", "Cards")), (_dur_parts(w["secs"]), tx("Time"))]
        ret = w.get("ret_day", w["ret"])
        if ret is not None:
            cols.append((lang.dec(f'{100 * ret:.1f}') + '<small>%</small>', tx("Retention")))
        if w["focus"] is not None:
            cols.append((f'{round(100 * w["focus"])}<small>%</small>', tx("Focus")))
        mid = '<div class="ovn">' + "".join(f'<div><div class="ovv">{v}</div><div class="ovl">{k}</div></div>'
                                            for v, k in cols) + "</div>"
    else:
        mid = f'<div class="ovmsg">{tx("No cards studied today")}</div>'
    go = ""
    if not info.get("filtered"):        # (Anki has no custom study for filtered decks)
        due = info.get("tomorrow")
        go = (f'<div class="ovgo"><button class="calm-study" title="{tx("Custom study")}" onclick="pycmd(\'customStudy\')">{tx("Study more")}</button>'
              + ("" if due is None else f'<div class="ovfin">{txn(due, "{n} review tomorrow", "{n} reviews tomorrow")}</div>') + "</div>")
    rows = ""
    if learn:
        rows += (f'<div class="dnote dlearn" data-n="{int(learn)}" data-due="{int(info["learn_due"] * 1000)}" '
                 f'data-ahead="{int(info.get("learn_ahead") or 0)}"><span></span>'
                 f'<a onclick="pycmd(\'study\')" style="display:none">{tx("Study")}</a></div>')
    new, rev = info.get("new_limit"), info.get("review_limit")
    if new or rev:
        text = tx("You reached today\u2019s new card and review limits." if new and rev else
                  "You reached today\u2019s new card limit." if new else "You reached today\u2019s review limit.")
        rows += (f'<div class="dnote"><span>{text}</span>'
                 f'<a onclick="pycmd(\'opts\')">{tx("Change limits" if new and rev else "Change limit")}</a></div>')
    b = info.get("buried") or 0
    if info.get("can_unbury"):
        what = (txn(b, "{n} card is buried until tomorrow.", "{n} cards are buried until tomorrow.") if b else
                tx("Some cards are buried until tomorrow."))
        rows += f'<div class="dnote"><span>{what}</span><a onclick="pycmd(\'unbury\')">{tx("Unbury")}</a></div>'
    desc = (f'<div class="description" onclick="this.classList.add(\'open\')">{info["desc"]}</div>'
            if (info.get("desc") or "").strip() else "")
    return (OV_CSS + DONE_CSS + _PHONE_STYLE + title + f'<div class="calm-ov overview-glass-container done"><div class="ovrow">{ring}{mid}{go}</div>'
            f'{rows}{details}</div>' + desc + lang.js(DONE_JS))


# ──────────────────────────────────────────────────────────────
# The Aether tour: once on a new install's first deck list (and from "Show me around" in
# Settings → General). A welcome card, four stops, then how to go back to Classic.
# Transitions only; nothing keeps animating.
# ──────────────────────────────────────────────────────────────
TOUR = r"""<style>
body { --at-bg: rgba(255,255,255,.94); --at-line: rgba(0,0,0,.08); --at-fg: #111; --at-fg2: rgba(0,0,0,.66); --at-fg3: rgba(0,0,0,.42);
  --at-btn: rgba(0,0,0,.14); --at-hov: rgba(0,0,0,.06); --at-dim: rgba(20,26,40,.36); }
body.nightMode, body.night_mode { --at-bg: rgba(30,32,34,.93); --at-line: rgba(255,255,255,.09); --at-fg: #fff; --at-fg2: rgba(255,255,255,.72);
  --at-fg3: rgba(255,255,255,.42); --at-btn: rgba(255,255,255,.14); --at-hov: rgba(255,255,255,.08); --at-dim: rgba(0,0,0,.55); }
.at-dim { position: fixed; inset: 0; z-index: 900; background: var(--at-dim); opacity: 0; transition: opacity .25s ease; }
.at-dim.on { opacity: 1; } .at-dim.clear { background: transparent; }
.at-spot { position: fixed; z-index: 901; pointer-events: none; border-radius: 12px;
  box-shadow: 0 0 0 9999px var(--at-dim), 0 0 0 2px var(--acc); transition: left .3s ease, top .3s ease, width .3s ease, height .3s ease; }
.at-card, .at-tip { position: fixed; z-index: 902; color: var(--at-fg2); text-align: left;
  font: 12.5px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Roboto, sans-serif;
  background: var(--at-bg); border: 1px solid var(--at-line); box-shadow: 0 16px 40px rgba(0,0,0,.3);
  -webkit-backdrop-filter: blur(18px) saturate(1.3); backdrop-filter: blur(18px) saturate(1.3); }
.at-card { left: 50%; top: 50%; width: 420px; max-width: calc(100vw - 32px); border-radius: 16px; padding: 20px 22px 16px;
  transform: translate(-50%, -48%); opacity: 0; transition: opacity .25s ease, transform .25s ease; }
.at-card.on { opacity: 1; transform: translate(-50%, -50%); }
.at-k { color: var(--acc); font-size: 12px; font-weight: 600; }
.at-card h3 { margin: 5px 0 3px; font-size: 19px; font-weight: 650; color: var(--at-fg); letter-spacing: -.01em; }
.at-card p { margin: 0 0 16px; }
.at-tip { width: 270px; max-width: calc(100vw - 24px); border-radius: 12px; padding: 12px 14px; opacity: 0; transition: opacity .2s ease, left .3s ease, top .3s ease; }
.at-tip.on { opacity: 1; }
.at-tip b.t { display: block; color: var(--at-fg); font-size: 13px; margin-bottom: 3px; }
.at-btns { display: flex; align-items: center; gap: 8px; margin-top: 12px; }
.at-btns .sp { flex: 1; color: var(--at-fg3); font-size: 11.5px; }
html body .at-b { height: 28px; padding: 0 12px; margin: 0; border-radius: 8px; font: 500 12.5px -apple-system, BlinkMacSystemFont, sans-serif; cursor: pointer;
  border: 1px solid var(--at-btn); background: transparent; color: var(--at-fg2); box-shadow: none; }
html body .at-b:hover { background: var(--at-hov); color: var(--at-fg); border: 1px solid var(--at-btn); }
html body .at-b.go, html body .at-b.go:hover { border-color: transparent; background: color-mix(in srgb, var(--acc) 26%, transparent); color: color-mix(in srgb, var(--acc) 72%, var(--at-fg)); }
html body .at-b.go:hover { background: color-mix(in srgb, var(--acc) 34%, transparent); }
.at-seg { display: inline-flex; gap: 2px; padding: 3px; border-radius: 9px; background: var(--at-hov); margin: 2px 0 14px; }
.at-seg span { padding: 5px 14px; border-radius: 7px; font-weight: 500; color: var(--at-fg3); }
.at-seg span.on { background: var(--at-btn); color: var(--at-fg); }
.at-path { color: var(--at-fg); font-weight: 500; }
/* a small drawing of the review screen: the glass pill on top, the quiet buttons at the bottom */
.at-rv { position: relative; height: 172px; border-radius: 10px; overflow: hidden; margin: 2px 0 4px; border: 1px solid var(--at-line);
  background: linear-gradient(160deg, color-mix(in srgb, var(--acc) 16%, #eef0ec), #e4e6e2 75%); --rf: 0,0,0; }
body.nightMode .at-rv, body.night_mode .at-rv { background: linear-gradient(160deg, color-mix(in srgb, var(--acc) 20%, #1c1f22), #131517 75%); --rf: 255,255,255; }
.at-rv .tp { position: absolute; top: 9px; left: 50%; transform: translateX(-50%); display: flex; gap: 9px; padding: 4px 10px; border-radius: 8px; white-space: nowrap;
  font-size: 9px; font-weight: 500; color: rgba(var(--rf), .72); background: rgba(255,255,255,.55); border: 1px solid rgba(var(--rf), .07); box-shadow: 0 2px 6px rgba(0,0,0,.08); }
body.nightMode .at-rv .tp, body.night_mode .at-rv .tp { background: rgba(22,20,30,.45); }
.at-rv .q { position: absolute; top: 50px; left: 50%; transform: translateX(-50%); width: 66%; display: grid; gap: 7px; justify-items: center; }
.at-rv .q i { display: block; height: 7px; border-radius: 4px; background: rgba(var(--rf), .2); }
.at-rv .q i.cz { width: 34px; background: color-mix(in srgb, #60a5fa 45%, transparent); }
.at-rv .bt { position: absolute; left: 9px; right: 9px; bottom: 9px; display: flex; align-items: flex-end; justify-content: space-between; }
.at-rv .bt div { display: flex; gap: 4px; }
.at-rv .mb { font-size: 9px; font-weight: 500; line-height: 1; padding: 4px 8px; border-radius: 5px; color: rgba(var(--rf), .68); border: 1px solid rgba(var(--rf), .16); }
.at-rv .mb.e { border-color: transparent; background: color-mix(in srgb, var(--c) 18%, transparent); color: color-mix(in srgb, var(--c) 78%, rgb(var(--rf))); }
@media (prefers-reduced-motion: reduce) { .at-dim, .at-spot, .at-card, .at-tip { transition: none !important; } }
</style>
<script>
(function () {
  if (window.hmAetherTour) return;
  var STEPS = [
    { sel: '.calm-tb', side: 'below-right', t: '⟦Top bar buttons⟧', p: '⟦Add, Browse, Stats and Sync are next to the greeting now.⟧' },
    { sel: '.calm-head, .calm-ovh', side: 'below-left', t: '⟦Today⟧', p: '⟦Cards left today and an estimated finish time. Study opens your current deck.⟧' },
    { sel: '.glass-deck-container table', side: 'below-left', t: '⟦Your decks⟧', p: '⟦Decks with nothing due are dimmed.⟧', pad: 4 },
    { sel: '.hud', side: 'above', t: '⟦Heatmap and stats⟧', p: '⟦Unchanged.⟧', pad: 2 }
  ];
  var els = [], keys = null, spot = null, tip = null, i = 0, steps = [];
  function el(cls, html) { var e = document.createElement('div'); e.className = cls; e.innerHTML = html; document.body.appendChild(e); els.push(e); return e; }
  function shown(sel) { return [].filter.call(document.querySelectorAll(sel), function (e) { return e.getClientRects().length; })[0]; }
  function clear() {
    els.forEach(function (e) { e.remove(); }); els = []; spot = tip = null;
    removeEventListener('resize', fit); if (keys) { removeEventListener('keydown', keys, true); keys = null; }
  }
  function finish(kind) { clear(); try { pycmd('heatmap:atour:' + kind); } catch (e) {} }
  function stop(e) { e.stopPropagation(); }
  function onKeys(esc, enter) {
    if (keys) removeEventListener('keydown', keys, true);
    keys = function (e) { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); esc(); }
                          else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); enter(); } };
    addEventListener('keydown', keys, true);
  }
  function card(html, wire) {
    clear(); var d = el('at-dim', ''), c = el('at-card', html);
    c.setAttribute('role', 'dialog');
    ['click', 'mousedown', 'dblclick'].forEach(function (k) { c.addEventListener(k, stop); d.addEventListener(k, stop); });
    requestAnimationFrame(function () { d.classList.add('on'); c.classList.add('on'); });
    wire(c);
  }
  function welcome() {
    card('<div class="at-k">⟦New look⟧</div><h3>⟦Meet Aether⟧</h3><p>⟦A new layout for the home screen. Here\u2019s what changed.⟧</p>' +
         '<div class="at-btns"><span class="sp">⟦About 20 seconds⟧</span><button class="at-b" id="atSkip">⟦Not now⟧</button><button class="at-b go" id="atGo">⟦Show me⟧</button></div>',
      function (c) {
        var go = function () { tour(0); };
        c.querySelector('#atSkip').onclick = choice; c.querySelector('#atGo').onclick = go;
        onKeys(choice, go); c.querySelector('#atGo').focus({ preventScroll: true });
      });
  }
  function place() {
    var s = steps[i], t = shown(s.sel); if (!t || !spot) return;
    t.scrollIntoView({ block: 'nearest' });
    var r = t.getBoundingClientRect(), p = s.pad == null ? 6 : s.pad;
    Object.assign(spot.style, { left: (r.left - p) + 'px', top: (r.top - p) + 'px', width: (r.width + 2 * p) + 'px', height: (r.height + 2 * p) + 'px' });
    var tw = tip.offsetWidth, th = tip.offsetHeight, g = 14, left, top;
    if (s.side === 'above') { left = r.left + r.width / 2 - tw / 2; top = r.top - th - g; if (top < 12) top = r.top + 40; }
    else if (s.side === 'below-right') { left = r.right - tw; top = r.bottom + g; }
    else { left = r.left; top = r.bottom + g; }
    if (top + th > innerHeight - 12 && s.side !== 'above') top = Math.max(12, r.top - th - g);
    tip.style.left = Math.round(Math.max(12, Math.min(left, innerWidth - tw - 12))) + 'px';
    tip.style.top = Math.round(Math.max(12, Math.min(top, innerHeight - th - 12))) + 'px';
  }
  function fit() { place(); }
  function tour(n) {
    if (!spot) {
      clear(); el('at-dim clear on', ''); spot = el('at-spot', ''); tip = el('at-tip', '');
      tip.setAttribute('role', 'dialog'); addEventListener('resize', fit);
      ['click', 'mousedown', 'dblclick'].forEach(function (k) { tip.addEventListener(k, stop); els[0].addEventListener(k, stop); });
    }
    i = n; var s = steps[i], last = i + 1 >= steps.length;
    tip.innerHTML = '<b class="t">' + s.t + '</b>' + s.p + '<div class="at-btns"><span class="sp">' + (i + 1) + ' ⟦of⟧ ' + (steps.length + 1) + '</span>' +
      (i ? '<button class="at-b" id="atBack">⟦Back|button⟧</button>' : '<button class="at-b" id="atEnd">⟦Skip⟧</button>') +
      '<button class="at-b go" id="atNext">⟦Next⟧</button></div>';
    var next = function () { if (last) review(); else tour(i + 1); };
    var b = tip.querySelector('#atBack'), x = tip.querySelector('#atEnd');
    if (b) b.onclick = function () { tour(i - 1); };
    if (x) x.onclick = choice;
    tip.querySelector('#atNext').onclick = next;
    onKeys(choice, next);
    place(); requestAnimationFrame(function () { if (tip) tip.classList.add('on'); });
    tip.querySelector('#atNext').focus({ preventScroll: true });
  }
  function review() {      // the review screen can't be pointed at from here: a small drawing of it
    var e = function (c, t) { return '<span class="mb e" style="--c:' + c + '">' + t + '</span>'; };
    card('<div class="at-k">⟦Reviewing⟧</div><h3>⟦The review screen⟧</h3>' +
         '<p>⟦The top and bottom bars are redesigned to better match the rest of Elemental.⟧</p>' +
         '<div class="at-rv" aria-hidden="true"><div class="tp"><span>⟦Decks⟧</span><span>⟦Add⟧</span><span>⟦Browse⟧</span><span>⟦Stats⟧</span><span>⟦Sync⟧</span></div>' +
         '<div class="q"><i style="width:100%"></i><i style="width:72%"></i><i class="cz"></i></div>' +
         '<div class="bt"><div><span class="mb">⟦Edit⟧</span></div><div>' + e('#f87171', '⟦Again⟧') + e('#f5b942', '⟦Hard⟧') + e('#4ade80', '⟦Good⟧') + e('#60a5fa', '⟦Easy⟧') +
         '</div><div><span class="mb">⟦More⟧</span></div></div></div>' +
         '<div class="at-btns"><span class="sp">' + (steps.length + 1) + ' ⟦of⟧ ' + (steps.length + 1) + '</span><button class="at-b" id="atBack">⟦Back|button⟧</button><button class="at-b go" id="atNext">⟦Next⟧</button></div>',
      function (c) {
        c.querySelector('#atBack').onclick = function () { if (steps.length) tour(steps.length - 1); else welcome(); };
        c.querySelector('#atNext').onclick = choice;
        onKeys(choice, choice); c.querySelector('#atNext').focus({ preventScroll: true });
      });
  }
  function choice() {
    card('<div class="at-k">⟦Your choice⟧</div><h3>⟦Prefer the classic look?⟧</h3>' +
         '<p>⟦Switch any time in⟧ <span class="at-path">⟦Settings \u2192 General \u2192 Home layout⟧</span>.</p>' +
         '<div class="at-seg"><span>⟦Classic⟧</span><span class="on">Aether</span></div>' +
         '<div class="at-btns"><span class="sp"></span><button class="at-b" id="atClassic">⟦Switch to Classic⟧</button><button class="at-b go" id="atKeep">⟦Keep Aether⟧</button></div>',
      function (c) {
        var keep = function () { finish('done'); };
        c.querySelector('#atKeep').onclick = keep;
        c.querySelector('#atClassic').onclick = function () { finish('classic'); };
        onKeys(keep, keep); c.querySelector('#atKeep').focus({ preventScroll: true });
      });
  }
  window.hmAetherTour = function () {
    steps = STEPS.filter(function (s) { return shown(s.sel); });
    if (steps.length) welcome(); else choice();
  };
  setTimeout(function () {
    // once the deck list and heatmap have settled (the heatmap card can arrive a little later; wait at most 3 s)
    var tries = 0;
    (function go() { if (document.querySelector('.hud') || ++tries > 10) window.hmAetherTour(); else setTimeout(go, 300); })();
  }, 900);
})();
</script>"""

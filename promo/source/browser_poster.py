"""19-elemental-browser: the Elemental Browser poster (2.0), in the same style as make_posters.py.
Renders at 2x with headless Chrome, then writes the Rounded/ and AnkiWeb/ copies like round_corners.py.
Run with Anki's venv python (needs PyQt6)."""
import importlib.util, os, subprocess, tempfile, shutil

ADDON = os.path.expanduser("~/Library/Application Support/Anki2/addons21/Interactive Heatmap")
HERE = os.path.dirname(os.path.abspath(__file__))
PROMO = os.path.dirname(HERE)
NAME = "19-elemental-browser"
spec = importlib.util.spec_from_file_location("brand", os.path.join(ADDON, "brand.py"))
brand = importlib.util.module_from_spec(spec); spec.loader.exec_module(brand)
FONT = "-apple-system,'SF Pro Display','Segoe UI',Roboto,sans-serif"
SHOT = "file://" + os.path.join(HERE, "elemental_browser.png")     # 2480x1200, dark, the AI search demo
SW = 1100; SH = round(SW * 1200 / 2480)

html = f"""<!doctype html><html><head><meta charset='utf-8'><style>
html,body{{margin:0;overflow:hidden}}
body{{width:1300px;height:800px;position:relative;
 background:radial-gradient(ellipse 90% 70% at 50% -10%,#24302f 0%,#161a1b 62%,#121516 100%);color:#f4f4f5;
 font-family:{FONT};-webkit-font-smoothing:antialiased}}
.mark{{position:absolute;left:40px;top:32px;display:flex;align-items:center;gap:10px;font-weight:700;letter-spacing:-.2px;
 font-size:17px;color:#e8e8ea}}
.head{{text-align:center;padding-top:46px}}h1{{font-size:42px;font-weight:700;letter-spacing:-.5px;margin:0}}
.sub{{font-size:18px;color:#a1a1aa;margin:10px 0 0}}.sub b{{color:#6fd1c0;font-weight:600}}
.keys span.hi{{color:#6fd1c0;background:rgba(111,209,192,.1);border-color:rgba(111,209,192,.35)}}
.st{{position:absolute;left:0;right:0;top:172px;display:flex;flex-direction:column;align-items:center;gap:26px}}
.shot{{width:{SW}px;height:{SH}px;border-radius:12px;background:url('{SHOT}') 0 0/{SW}px {SH}px no-repeat;
 box-shadow:0 26px 60px rgba(0,0,0,.55),0 0 0 1px rgba(255,255,255,.08)}}
.keys{{display:flex;gap:12px}}.keys span{{font-size:14px;font-weight:600;color:#d4d8d7;padding:8px 14px;border-radius:10px;
 background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.1)}}
</style></head><body>
<div class="mark">{brand.svg("#0e7d6e", True, 26)}Elemental</div>
<div class="head"><h1>The Elemental Browser</h1>
<div class="sub">Find the cards you want to suspend or unsuspend, with AI search built in. <b>Completely free.</b></div></div>
<div class="st"><div class="shot"></div>
<div class="keys"><span class="hi">Free AI search</span><span>Suspend in one click</span><span>Tag suggestions</span><span>Runs on your computer</span></div></div>
</body></html>"""

tmp = tempfile.mkdtemp()
page = os.path.join(HERE, "html", NAME + ".html"); os.makedirs(os.path.dirname(page), exist_ok=True)
open(page, "w").write(html)
out = os.path.join(PROMO, NAME + ".png")
subprocess.run(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--headless=new", "--disable-gpu",
                "--no-first-run", f"--user-data-dir={tmp}", "--window-size=1300,800", "--force-device-scale-factor=2",
                "--hide-scrollbars", "--allow-file-access-from-files", "--virtual-time-budget=3000",
                f"--screenshot={out}", "file://" + page], check=True, capture_output=True)
shutil.rmtree(tmp, ignore_errors=True)

from PyQt6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath, QColor
from PyQt6.QtCore import QRectF
app = QGuiApplication([])
im = QImage(out).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
w, h = im.width(), im.height(); r = max(32, round(0.045 * min(w, h)))
rnd = QImage(w, h, QImage.Format.Format_RGB32); rnd.fill(QColor("#ffffff"))
p = QPainter(rnd); p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
path = QPainterPath(); path.addRoundedRect(QRectF(0, 0, w, h), r, r); p.setClipPath(path); p.drawImage(0, 0, im); p.end()
rnd.save(os.path.join(PROMO, "Rounded", NAME + ".png"))
W = round(w / 0.8); gap = round(0.045 * h)
pad = QImage(W, h + 2 * gap, QImage.Format.Format_RGB32); pad.fill(QColor("#ffffff"))
p = QPainter(pad); p.drawImage((W - w) // 2, gap, rnd); p.end()
pad.save(os.path.join(PROMO, "AnkiWeb", NAME + ".png"))
print("ok", w, h, "->", W, h + 2 * gap)

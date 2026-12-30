import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..", "..");

const PYTHON_FILES = [
  "addon/calm_home.py",
  "addon/touch.py",
  "addon/transitions.py",
  "addon/review_pill.py",
  "addon/session_wrap.py",
  "addon/card_milestones.py",
  "addon/time_left.py",
  "addon/stats_view.py",
  "addon/__init__.py",
];

// Extract JS constants and <script>...</script> blocks accurately via Python AST.
const EXTRACT_PY = String.raw`
import ast, json, pathlib, re, sys

files = sys.argv[1:]
items = []
SCRIPT_RE = re.compile(r"<script\b[^>]*>(.*?)</script>", re.S | re.I)

def is_js_const_name(name):
    return name.endswith("JS") or name == "JS" or "_JS" in name

def add_item(file, name, code, kind):
    code = code.strip()
    if not code:
        return
    # Skip non-JS URL / marker / style strings or tiny fragments like "<script>window.hmCalm = "
    if kind == "const" and name in ("_HMCALM",):
        return
    items.append({"file": file, "name": name, "code": code, "kind": kind})

def unparse_fstring(node):
    parts = []
    for v in node.values:
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            parts.append(v.value)
        else:
            # Replace dynamic Python expression with a valid JS literal placeholder
            parts.append("0")
    return "".join(parts)

for rel in files:
    src = pathlib.Path(rel).read_text(encoding="utf-8")
    tree = ast.parse(src, filename=rel)

    # 1. Top-level string constants named *JS*
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and is_js_const_name(t.id):
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        val = node.value.value
                        scripts = SCRIPT_RE.findall(val)
                        if scripts:
                            for idx, sc in enumerate(scripts):
                                add_item(rel, f"{t.id}[script#{idx}]", sc, "script")
                        else:
                            add_item(rel, t.id, val, "const")

    # 2. Inline <script>...</script> inside string constants & f-strings anywhere in AST
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if "<script" in node.value.lower() and "</script>" in node.value.lower():
                for idx, sc in enumerate(SCRIPT_RE.findall(node.value)):
                    if sc.strip() and not sc.strip().endswith("="):
                        add_item(rel, f"line{node.lineno}#script{idx}", sc, "inline")
        elif isinstance(node, ast.JoinedStr):
            joined = unparse_fstring(node)
            if "<script" in joined.lower() and "</script>" in joined.lower():
                for idx, sc in enumerate(SCRIPT_RE.findall(joined)):
                    if sc.strip() and not sc.strip().endswith("="):
                        add_item(rel, f"line{node.lineno}#fscript{idx}", sc, "fstring")

print(json.dumps(items))
`;

function runPython(args) {
  let lastErr = null;
  for (const bin of ["python", "python3"]) {
    try {
      return execFileSync(bin, args, {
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

function sanitizeTemplate(code, file, name) {
  let s = code;

  // Known add-on token placeholders
  s = s
    .replaceAll("__NL__", "0")
    .replaceAll("__DP__", "0")
    .replaceAll("__DL__", "0")
    .replaceAll("__LANG__", "en")
    .replaceAll("%DATA%", "({})")
    .replaceAll("CONF", "({})");

  // Python % formatting placeholders used inside JS template strings
  s = s.replace(/%\([^)]+\)[sdifx]/g, "0");
  s = s.replace(/%s/g, "null");
  s = s.replace(/%d/g, "0");

  // Handle card_milestones._CHIP_JS and similar bare object/expr placeholders
  if (file === "addon/review_pill.py" && name === "_SHOWN_JS") {
    s = s.replace(/window\.__rtShown\s*=\s*;/, "window.__rtShown = null;");
  }
  if (file === "addon/stats_view.py" && name.includes("fscript")) {
    s = s.replace(/^0(?=[A-Za-z_$])/, "0;");
  }

  return s;
}

function checkScript(label, code) {
  new vm.Script(code, { filename: label });
}

function main() {
  const checked = [];
  const failures = [];

  // 1. Check addon/marker.js directly
  const markerPath = path.join(ROOT, "addon", "marker.js");
  const markerCode = fs.readFileSync(markerPath, "utf-8");
  try {
    checkScript("addon/marker.js", markerCode);
    checked.push("addon/marker.js");
  } catch (err) {
    failures.push({ label: "addon/marker.js", error: err });
  }

  // 2. Extract and check inline JS from Python files
  const raw = runPython(["-c", EXTRACT_PY, ...PYTHON_FILES]);
  const items = JSON.parse(raw);

  // Deduplicate identical (file, code) pairs so constants also matched by AST walk aren't double-counted
  const seen = new Set();
  for (const item of items) {
    const key = `${item.file}::${item.code}`;
    if (seen.has(key)) continue;
    seen.add(key);

    const label = `${item.file}:${item.name}`;
    const sanitized = sanitizeTemplate(item.code, item.file, item.name);
    try {
      checkScript(label, sanitized);
      checked.push(label);
    } catch (err) {
      failures.push({ label, error: err, preview: sanitized.slice(0, 200) });
    }
  }

  if (failures.length > 0) {
    console.error(`JS syntax check FAILED (${failures.length} of ${checked.length + failures.length} scripts):`);
    for (const f of failures) {
      console.error(`\n--- ${f.label} ---`);
      console.error(f.error.stack || f.error.message || String(f.error));
      if (f.preview) {
        console.error(`Preview: ${f.preview.replace(/\n/g, "\\n")}`);
      }
    }
    process.exit(1);
  }

  console.log(`JS syntax check PASSED: ${checked.length} scripts verified across addon/marker.js and ${PYTHON_FILES.length} Python files.`);
}

main();

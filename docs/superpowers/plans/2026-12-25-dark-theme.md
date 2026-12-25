# Dark Theme Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** All views can be drawn with `--theme light|dark|auto`, with the same colors in Python and JavaScript.

**Architecture:** A new module recolors the finished SVG with one table (light color -> dark color). Elements marked `data-theme="fixed"` keep their color. `auto` leaves the light attributes in place and adds CSS rules in `@media (prefers-color-scheme: dark)`.

**Tech Stack:** Python 3.9+ standard library, JavaScript (Node with jsdom, browser), `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-25-dark-theme-design.md`

## Global Constraints

- Python and JavaScript change together and produce the same colors.
- `light` is the default. Its output changes only by the invisible marker and by the rounding of the inner line color in Python.
- The single FB and network converters still work as single files without `--theme`.
- Never use `git add .`: the working tree contains private files of the user.
- Commit messages end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- The code below was tried out in a copy of `dcae19a`, all tests passed there.

---

### Task 1: Theme module and `--theme` in all converters

**Files:**
- Create: `iec61499_theme.py`, `iec61499_theme.js`
- Modify: `iec61499_to_svg.py`, `iec61499_to_svg.js`, `iec61499_network_to_svg.py`, `iec61499_network_to_svg.js`, `iec61499_system_to_svg.py`, `iec61499_system_to_svg.js`, `iec61499_ecc_to_svg.py`, `iec61499_ecc_to_svg.js`
- Modify: `tests/test_network_regression.py`
- Test: `tests/test_theme.py`

**Interfaces:**
- Produces: `apply_theme(svg: str, theme: str) -> str`, `DARK: dict`, `PAGE: str` (Python); `applyTheme(svg, theme)` (JavaScript, also as a global in the browser). Both reject unknown themes with an exception.

- [ ] **Step 1: Write the failing test** as `tests/test_theme.py`

````python
"""--theme: dark and automatic colors of all converters."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, LIB, ROOT, SVG

from iec61499_network_to_svg import NetworkSVGRenderer
from iec61499_theme import DARK, PAGE, apply_theme

VIEWS = {
    "single": ("iec61499_to_svg", "ExampleFB.fbt", []),
    "network": ("iec61499_network_to_svg", "E_N_TABLE.fbt", ["--type-lib", LIB]),
    "app": ("iec61499_system_to_svg", "Demo.sys", ["--type-lib", LIB, "--view", "app", "--name", "Main"]),
    "sysconf": ("iec61499_system_to_svg", "Demo.sys", ["--type-lib", LIB, "--view", "sysconf"]),
    "ecc": ("iec61499_ecc_to_svg", "EccDemo.fbt", []),
}
ICON_COLORS = {"#87CEEB", "#1565C0", "#3DA015", "#FF0000", "#8A8A8A", "#E3B341", "#9A7420"}  # same in both themes


def colors(svg: str) -> list:
    """(tag, attribute, color, fixed) of every colored element."""
    return [(e.tag.replace(SVG, ""), name, e.get(name), e.get("data-theme") == "fixed")
            for e in ET.fromstring(svg).iter() for name in ("fill", "stroke")
            if e.get(name) and e.get(name) != "none" and not e.get(name).startswith("url")]


class ThemeChecks:
    program, suffix = [sys.executable], ".py"

    @classmethod
    def render(cls, view: str, theme: str) -> str:
        tool, source, extra = VIEWS[view]
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "out.svg"
            subprocess.run([*cls.program, str(ROOT / (tool + cls.suffix)), str(FIXTURES / source), "-o", str(target),
                            *map(str, extra), *(["--theme", theme] if theme else [])],
                           check=True, capture_output=True)
            return target.read_text(encoding="utf-8")

    @classmethod
    def setUpClass(cls):
        jobs = [(view, theme) for view in VIEWS for theme in ("", "light", "dark", "auto")]
        with ThreadPoolExecutor(4) as pool:
            cls.svgs = dict(zip(jobs, pool.map(lambda job: cls.render(*job), jobs)))

    def test_light_is_the_default(self):
        for view in VIEWS:
            self.assertEqual(self.svgs[view, ""], self.svgs[view, "light"], view)

    def test_every_color_has_a_dark_counterpart(self):
        for view in VIEWS:
            for tag, _, color, fixed in colors(self.svgs[view, "light"]):
                self.assertTrue(fixed or color in ICON_COLORS or color in DARK or f"{tag}:{color}" in DARK,
                                (view, tag, color))

    def test_dark_replaces_all_but_fixed_colors(self):
        for view in VIEWS:
            light, dark = colors(self.svgs[view, "light"]), colors(self.svgs[view, "dark"])
            self.assertEqual(dark[0], ("rect", "fill", PAGE, False), view)
            for (tag, name, color, fixed), result in zip(light, dark[1:]):
                expected = color if fixed else DARK.get(f"{tag}:{color}") or DARK.get(color) or color
                self.assertEqual(result, (tag, name, expected, fixed), view)

    def test_colors_from_the_file_are_kept(self):
        for theme in ("light", "dark"):
            used = {color for _, _, color, _ in colors(self.svgs["sysconf", theme])}
            self.assertLessEqual({"#FF8000", "#00C8FF", "#78D291"}, used, theme)

    def test_auto_keeps_the_light_colors_and_lists_the_dark_ones(self):
        for view in VIEWS:
            auto = self.svgs[view, "auto"]
            self.assertEqual(colors(auto), colors(self.svgs[view, "light"]), view)
            rules = dict(re.findall(r'\.auto-theme (\w+\[\w+="[^"]+"\]):not\(\[data-theme\]\) \{ \w+: (#\w+); \}', auto))
            wanted = {f'{tag}[{name}="{color}"]': DARK.get(f"{tag}:{color}") or DARK[color]
                      for tag, name, color, fixed in colors(self.svgs[view, "light"])
                      if not fixed and color not in ICON_COLORS}
            self.assertEqual(rules, wanted, view)

    def test_unknown_theme_is_an_error(self):
        done = subprocess.run([*self.program, str(ROOT / f"iec61499_ecc_to_svg{self.suffix}"),
                               str(FIXTURES / "EccDemo.fbt"), "--stdout", "--theme", "blue"], capture_output=True)
        self.assertNotEqual(done.returncode, 0)


class PythonTheme(ThemeChecks, unittest.TestCase):
    def test_default_device_color_is_kept(self):
        """The default device color equals the block outline, which does change."""
        system = (FIXTURES / "Demo.sys").read_text(encoding="utf-8").replace("255,128,0", "160,160,160")
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "Demo.sys", Path(folder) / "out.svg"
            source.write_text(system, encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "iec61499_system_to_svg.py"), str(source), "--view", "sysconf",
                            "--type-lib", str(LIB), "--theme", "dark", "-o", str(target)], check=True, capture_output=True)
            self.assertIn(("rect", "fill", "#A0A0A0", True), colors(target.read_text(encoding="utf-8")))


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class JsTheme(ThemeChecks, unittest.TestCase):
    program, suffix = ["node"], ".js"

    def test_same_colors_as_python(self):
        for view in VIEWS:
            for theme in ("light", "dark"):
                self.assertEqual(colors(self.svgs[view, theme]), colors(PythonTheme.render(view, theme)), (view, theme))

    def test_same_lighter_colors_as_python(self):
        ports = ["#63B31F", "#A3B08F", "#82A3A9", "#18519E", "#DBB418", "#BD8663", "#3366FF", "#845DAF"]
        script = ("const {NetworkSVGRenderer} = require('./iec61499_network_to_svg.js');"
                  "const r = new NetworkSVGRenderer({});"
                  f"process.stdout.write(JSON.stringify({json.dumps(ports)}.map(c => r._lighterColor(c))));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=ROOT, check=True)
        lighter = json.loads(done.stdout)
        self.assertEqual(lighter, [NetworkSVGRenderer._lighter_color(c) for c in ports])
        self.assertLessEqual(set(lighter), set(DARK))

    def test_same_result_as_python(self):
        script = ("const {applyTheme} = require('./iec61499_theme.js');"
                  "const jobs = JSON.parse(require('fs').readFileSync(0, 'utf-8'));"
                  "process.stdout.write(JSON.stringify(jobs.map(([svg, theme]) => applyTheme(svg, theme))));")
        jobs = [(self.svgs[view, "light"], theme) for view in VIEWS for theme in ("light", "dark", "auto")]
        done = subprocess.run(["node", "-e", script], input=json.dumps(jobs), capture_output=True, text=True,
                              encoding="utf-8", cwd=ROOT, check=True)
        self.assertEqual(json.loads(done.stdout), [apply_theme(*job) for job in jobs])


if __name__ == "__main__":
    unittest.main()
````

- [ ] **Step 2: Run it**

Run: `python3 -m unittest discover -s tests -p test_theme.py`
Expected: ERROR, `No module named 'iec61499_theme'`

- [ ] **Step 3: Create `iec61499_theme.py`**

````python
"""
Dark theme for the SVGs of all converters.

Works on the finished SVG: every fill and stroke has a known light color, which is
replaced by its dark counterpart. Elements with data-theme="fixed" keep their color.
"""

import re

THEMES = ("light", "dark", "auto")
PAGE = "#25262B"
TEXT = "#CDDCEB"

# Light color -> dark color. "tag:color" applies to this element only.
DARK = {
    # Page, blocks and text
    "white": PAGE, "rect:#FFFFFF": PAGE, "path:#FFFFFF": "#262E38", "text:#FFFFFF": "#F0F5FF",
    "#000000": TEXT, "#333333": TEXT, "#666666": "#9AA5B1",
    "rect:#000000": "#829182", "line:#000000": "#647364",  # WITH boxes and lines
    "#A0A0A0": "#8C959F", "#EEF5FF": "#2D4155", "#C0C0C0": "#454A52",
    "#4A6FA5": "#88A8E4",  # chain icon
    # Ports and connections: hues of the IDE, all about equally light and muted
    "#63B31F": "#89A362", "#A3B08F": "#929E7C", "#82A3A9": "#7F9FA4", "#18519E": "#5B7AB3",
    "#DBB418": "#AD9750", "#BD8663": "#BE8C65", "#3366FF": "#88A8E4", "#845DAF": "#A589C8",
    # Inner lines of double connections (_lighter_color of the colors above)
    "#AAE777": PAGE, "#E6EAE1": PAGE, "#E1E9EA": PAGE, "#4C8CE4": PAGE,
    "#F5E4A0": PAGE, "#F0E3DB": PAGE, "#CCD9FF": PAGE, "#DFD5EA": PAGE,
    # ECC (dark_ecc_colors.css of the 4diac IDE)
    "#4678BE": "#4B73BE", "#5F91D2": "#78A0E6", "#D7E1EB": "#30363C", "#32323C": "#DCE1EB",
    "#D7EBC3": "#78AA55", "#2D3C23": "#142314", "#AFB9C8": "#96A0AF", "#465064": "#CDD7E6",
}


def apply_theme(svg: str, theme: str) -> str:
    """Return the SVG in the given theme: light (unchanged), dark or auto (follows the viewer)."""
    if theme not in THEMES:
        raise ValueError(f"Unknown theme {theme}")
    if theme == "light":
        return svg
    rules = []

    def recolor(match):
        tag, attributes = match.groups()
        if 'data-theme="fixed"' in attributes:
            return match.group(0)

        def replace(attribute):
            name, color = attribute.groups()
            dark = DARK.get(f"{tag}:{color}") or DARK.get(color)
            if dark is None:
                return attribute.group(0)
            if theme == "dark":
                return f'{name}="{dark}"'
            rule = f'{tag}[{name}="{color}"]:not([data-theme]) {{ {name}: {dark}; }}'
            if rule not in rules:
                rules.append(rule)
            return attribute.group(0)

        return f"<{tag}" + re.sub(r'\b(fill|stroke)="([^"]+)"', replace, attributes)

    root = re.search(r'<svg [^>]*viewBox="(\S+) (\S+) (\S+) (\S+)"[^>]*>', svg)
    head, body = svg[:root.end()], svg[root.end():]
    body = re.sub(r"<([a-z]\w*)([^>]*)", recolor, body)
    x, y, w, h = root.groups()
    page = f'<rect data-theme="page" x="{x}" y="{y}" width="{w}" height="{h}" fill="{PAGE if theme == "dark" else "none"}"/>'
    if theme == "dark":
        return f"{head}\n  {page}{body}"
    rules.append(f'[data-theme="page"] {{ fill: {PAGE}; }}')
    head = head.replace("<svg ", '<svg class="auto-theme" ', 1)
    css = "\n".join(f"      .auto-theme {rule}" for rule in rules)
    return f"{head}\n  <style>\n    @media (prefers-color-scheme: dark) {{\n{css}\n    }}\n  </style>\n  {page}{body}"
````

- [ ] **Step 4: Create `iec61499_theme.js`**

````javascript
/**
 * Dark theme for the SVGs of all converters.
 *
 * Works on the finished SVG: every fill and stroke has a known light color, which is
 * replaced by its dark counterpart. Elements with data-theme="fixed" keep their color.
 */

(function () {
"use strict";

const THEMES = ["light", "dark", "auto"];
const PAGE = "#25262B";
const TEXT = "#CDDCEB";

// Light color -> dark color. "tag:color" applies to this element only.
const DARK = {
    // Page, blocks and text
    white: PAGE, "rect:#FFFFFF": PAGE, "path:#FFFFFF": "#262E38", "text:#FFFFFF": "#F0F5FF",
    "#000000": TEXT, "#333333": TEXT, "#666666": "#9AA5B1",
    "rect:#000000": "#829182", "line:#000000": "#647364",  // WITH boxes and lines
    "#A0A0A0": "#8C959F", "#EEF5FF": "#2D4155", "#C0C0C0": "#454A52",
    "#4A6FA5": "#88A8E4",  // chain icon
    // Ports and connections: hues of the IDE, all about equally light and muted
    "#63B31F": "#89A362", "#A3B08F": "#929E7C", "#82A3A9": "#7F9FA4", "#18519E": "#5B7AB3",
    "#DBB418": "#AD9750", "#BD8663": "#BE8C65", "#3366FF": "#88A8E4", "#845DAF": "#A589C8",
    // Inner lines of double connections (_lighterColor of the colors above)
    "#AAE777": PAGE, "#E6EAE1": PAGE, "#E1E9EA": PAGE, "#4C8CE4": PAGE,
    "#F5E4A0": PAGE, "#F0E3DB": PAGE, "#CCD9FF": PAGE, "#DFD5EA": PAGE,
    // ECC (dark_ecc_colors.css of the 4diac IDE)
    "#4678BE": "#4B73BE", "#5F91D2": "#78A0E6", "#D7E1EB": "#30363C", "#32323C": "#DCE1EB",
    "#D7EBC3": "#78AA55", "#2D3C23": "#142314", "#AFB9C8": "#96A0AF", "#465064": "#CDD7E6",
};

/**
 * Return the SVG in the given theme.
 * @param {string} svg - Output of one of the converters
 * @param {string} theme - "light" (unchanged), "dark" or "auto" (follows the viewer)
 * @returns {string} SVG
 */
function applyTheme(svg, theme) {
    if (!THEMES.includes(theme)) throw new Error(`Unknown theme ${theme}`);
    if (theme === "light") return svg;
    const rules = [];

    const recolor = (element, tag, attributes) => {
        if (attributes.includes('data-theme="fixed"')) return element;
        return `<${tag}` + attributes.replace(/\b(fill|stroke)="([^"]+)"/g, (attribute, name, color) => {
            const dark = DARK[`${tag}:${color}`] || DARK[color];
            if (!dark) return attribute;
            if (theme === "dark") return `${name}="${dark}"`;
            const rule = `${tag}[${name}="${color}"]:not([data-theme]) { ${name}: ${dark}; }`;
            if (!rules.includes(rule)) rules.push(rule);
            return attribute;
        });
    };

    const root = svg.match(/<svg [^>]*viewBox="(\S+) (\S+) (\S+) (\S+)"[^>]*>/);
    const split = root.index + root[0].length;
    const head = svg.slice(0, split);
    const body = svg.slice(split).replace(/<([a-z]\w*)([^>]*)/g, recolor);
    const [, x, y, w, h] = root;
    const page = `<rect data-theme="page" x="${x}" y="${y}" width="${w}" height="${h}" fill="${theme === "dark" ? PAGE : "none"}"/>`;
    if (theme === "dark") return `${head}\n  ${page}${body}`;
    rules.push(`[data-theme="page"] { fill: ${PAGE}; }`);
    const css = rules.map(rule => `      .auto-theme ${rule}`).join("\n");
    return `${head.replace("<svg ", '<svg class="auto-theme" ')}\n  <style>\n    @media (prefers-color-scheme: dark) {\n${css}\n    }\n  </style>\n  ${page}${body}`;
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = { applyTheme };
} else {
    Object.assign(window, { applyTheme });
}
})();
````

- [ ] **Step 5: Change the converters and the regression test** (apply with `git apply`)

The patch adds the option, marks the fixed colors and rounds `_lighter_color` in Python like `Math.round`. The regression test ignores the marker; its stored checksums stay the same.

````diff
diff --git a/iec61499_ecc_to_svg.js b/iec61499_ecc_to_svg.js
index 55552ab..d136c53 100644
--- a/iec61499_ecc_to_svg.js
+++ b/iec61499_ecc_to_svg.js
@@ -213,9 +213,9 @@ class EccRenderer {
         return `<rect x="${n(x)}" y="${n(y)}" width="${n(w)}" height="${n(h)}" fill="${fill}"${extra}/>`;
     }
 
-    _text(x, y, text, fill, anchor = "start", size = this.fontSize) {
+    _text(x, y, text, fill, anchor = "start", size = this.fontSize, extra = "") {
         return `<text x="${n(x)}" y="${n(y + size * 0.35)}" font-family="${this.base.FONT_FAMILY}"`
-            + ` font-size="${n(size)}" fill="${fill}" text-anchor="${anchor}">${net._xmlEscape(text)}</text>`;
+            + ` font-size="${n(size)}" fill="${fill}" text-anchor="${anchor}"${extra}>${net._xmlEscape(text)}</text>`;
     }
 
     // ----- States -----
@@ -305,7 +305,8 @@ class EccRenderer {
         const r = this.NUMBER_RADIUS;
         this.boxes.push([p[0] - r, p[1] - r, 2 * r, 2 * r]);
         return `    <circle class="number" cx="${n(p[0])}" cy="${n(p[1])}" r="${r}" fill="${this.TRANSITION_COLOR}"/>`
-            + this._text(p[0], p[1], String(number), this.ALGORITHM_TEXT, "middle", this.fontSize * 2 / 3);
+            + this._text(p[0], p[1], String(number), this.ALGORITHM_TEXT, "middle", this.fontSize * 2 / 3,
+                ' data-theme="fixed"');
     }
 
     // ----- Diagram -----
@@ -373,13 +374,14 @@ function main(argv) {
     const fs = require('fs');
     const path = require('path');
     const usage = 'Usage: node iec61499_ecc_to_svg.js input.fbt [-o output.svg] [--stdout] [--no-shadow]'
-        + ' [--settings file.ini] [--font FAMILY] [--font-size PX] [--embed-font] [--version]';
+        + ' [--settings file.ini] [--font FAMILY] [--font-size PX] [--embed-font] [--theme light|dark|auto] [--version]';
     if (argv.includes('--version')) {
         console.log(`iec61499_ecc_to_svg.js ${net.VERSION}`);
         return;
     }
-    const args = { showShadow: true };
-    const takeValue = { "-o": "output", "--output": "output", "--settings": "settings", "--font": "font", "--font-size": "fontSize" };
+    const args = { showShadow: true, theme: "light" };
+    const takeValue = { "-o": "output", "--output": "output", "--settings": "settings", "--font": "font", "--font-size": "fontSize",
+        "--theme": "theme" };
     for (let i = 0; i < argv.length; i++) {
         if (argv[i] in takeValue) {
             if (i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
@@ -403,6 +405,7 @@ function main(argv) {
     if (args.fontSize) settings.fontSize = parseInt(args.fontSize, 10);
     let svg = convertEccToSvg(fs.readFileSync(args.input, 'utf-8'), { showShadow: args.showShadow, settings });
     if (args.embedFont) svg = net.embedFonts(svg);
+    svg = require('./iec61499_theme.js').applyTheme(svg, args.theme);
     if (args.stdout) {
         console.log(svg);
         return;
diff --git a/iec61499_ecc_to_svg.py b/iec61499_ecc_to_svg.py
index 271f108..3b25f03 100644
--- a/iec61499_ecc_to_svg.py
+++ b/iec61499_ecc_to_svg.py
@@ -14,6 +14,7 @@ from dataclasses import dataclass, field
 from pathlib import Path
 from typing import Dict, List, Tuple
 
+from iec61499_theme import THEMES, apply_theme
 from iec61499_network_to_svg import (
     __version__, BlockSizeSettings, NetworkSVGRenderer, _xml_escape, embed_fonts, load_block_size_settings,
 )
@@ -218,10 +219,11 @@ class EccRenderer:
         self.boxes.append(box)
         return f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" fill="{fill}"{extra}/>'
 
-    def _text(self, x: float, y: float, text: str, fill: str, anchor: str = "start", size: float = None) -> str:
+    def _text(self, x: float, y: float, text: str, fill: str, anchor: str = "start", size: float = None,
+              extra: str = "") -> str:
         size = size or self.font_size
         return (f'<text x="{_n(x)}" y="{_n(y + size * 0.35)}" font-family="{self.base.FONT_FAMILY}"'
-                f' font-size="{_n(size)}" fill="{fill}" text-anchor="{anchor}">{_xml_escape(text)}</text>')
+                f' font-size="{_n(size)}" fill="{fill}" text-anchor="{anchor}"{extra}>{_xml_escape(text)}</text>')
 
     # ----- States -----
 
@@ -302,7 +304,8 @@ class EccRenderer:
         r = self.NUMBER_RADIUS
         self.boxes.append((p[0] - r, p[1] - r, 2 * r, 2 * r))
         return (f'    <circle class="number" cx="{_n(p[0])}" cy="{_n(p[1])}" r="{r}" fill="{self.TRANSITION_COLOR}"/>'
-                + self._text(p[0], p[1], str(number), self.ALGORITHM_TEXT, "middle", self.font_size * 2 / 3))
+                + self._text(p[0], p[1], str(number), self.ALGORITHM_TEXT, "middle", self.font_size * 2 / 3,
+                             ' data-theme="fixed"'))
 
     # ----- Diagram -----
 
@@ -365,6 +368,8 @@ def main() -> int:
     parser.add_argument("--settings", help="Path to block_size_settings.ini (only [Font] is used)")
     parser.add_argument("--font", metavar="SPEC", help="CSS font-family stack or font file")
     parser.add_argument("--font-size", type=int, metavar="PX", help="Font size in pixels (default: 12)")
+    parser.add_argument("--theme", choices=THEMES, default="light",
+                        help="light (default), dark, or auto: one SVG that follows the viewer's setting")
     parser.add_argument("--embed-font", action="store_true",
                         help="Write the bundled TGL fonts into the SVG (about 100 KB each), "
                              "so that it looks right without installed fonts")
@@ -390,6 +395,7 @@ def main() -> int:
             svg = convert_ecc_to_svg(path.read_bytes(), settings, not args.no_shadow)
             if args.embed_font:
                 svg = embed_fonts(svg)
+            svg = apply_theme(svg, args.theme)
             if args.stdout:
                 print(svg)
                 continue
diff --git a/iec61499_network_to_svg.js b/iec61499_network_to_svg.js
index e57abef..926ffb2 100644
--- a/iec61499_network_to_svg.js
+++ b/iec61499_network_to_svg.js
@@ -2090,7 +2090,7 @@ class NetworkSVGRenderer {
             iconContent = `
       <text x="${(iconX + (iconW - this._iconLetterWidth(iconLetter, 10)) / 2).toFixed(2)}" y="${centerY + 4}"
             font-family="${this.FONT_FAMILY}" font-size="10" font-weight="bold"
-            fill="#000000">${iconLetter}</text>`;
+            fill="#000000" data-theme="fixed">${iconLetter}</text>`;
         }
 
         // Type name text position (after icon)
@@ -2126,7 +2126,7 @@ class NetworkSVGRenderer {
         return `      <path class="mapping-bar" d="M ${i} ${top.toFixed(1)} L ${right.toFixed(2)} ${top.toFixed(1)}`
             + ` L ${right.toFixed(2)} ${(bottom - r).toFixed(2)} A ${r} ${r} 0 0 1 ${(right - r).toFixed(2)} ${bottom.toFixed(2)}`
             + ` L ${i + r} ${bottom.toFixed(2)} A ${r} ${r} 0 0 1 ${i} ${(bottom - r).toFixed(2)} Z"`
-            + ` fill="${inst.mappingColor}"/>`;
+            + ` fill="${inst.mappingColor}" data-theme="fixed"/>`;
     }
 
     // Lock left of the instance name: the FB belongs to the resource type.
@@ -2571,7 +2571,7 @@ if (typeof module !== 'undefined' && module.exports) {
         }
         if (args.length === 0) {
             console.log('Usage: node iec61499_network_to_svg.js input.fbt [-o output.svg] [--type-lib path] [--no-shadow] [--grid]');
-            console.log('                                          [--settings file.ini] [--font FAMILY] [--font-italic FAMILY] [--font-size PX] [--embed-font]');
+            console.log('                                          [--settings file.ini] [--font FAMILY] [--font-italic FAMILY] [--font-size PX] [--embed-font] [--theme light|dark|auto]');
             console.log('  --font/--font-italic take a CSS font-family stack, e.g. "Menlo, Consolas, monospace"');
             process.exit(1);
         }
@@ -2580,12 +2580,13 @@ if (typeof module !== 'undefined' && module.exports) {
         let outputFile = null;
         let typeLibPaths = [];
         let settingsPath = null;
-        const options = { showShadow: true };
+        const options = { showShadow: true, theme: 'light' };
 
         for (let i = 1; i < args.length; i++) {
             if (args[i] === '-o' && args[i + 1]) outputFile = args[++i];
             else if (args[i] === '--type-lib' && args[i + 1]) typeLibPaths.push(args[++i]);
             else if (args[i] === '--no-shadow') options.showShadow = false;
+            else if (args[i] === '--theme') options.theme = args[++i];
             else if (args[i] === '--embed-font') options.embedFont = true;
             else if (args[i] === '--grid') options.showGrid = true;
             else if (args[i] === '--settings' && args[i + 1]) settingsPath = args[++i];
@@ -2629,6 +2630,7 @@ if (typeof module !== 'undefined' && module.exports) {
             options.settings = settings;
             let svg = convertNetworkToSvg(xmlContent, options);
             if (options.embedFont) svg = embedFonts(svg);
+            if (options.theme !== 'light') svg = require('./iec61499_theme.js').applyTheme(svg, options.theme);
             fs.writeFileSync(outputFile, svg, 'utf-8');
             console.log(`SVG written to: ${outputFile}`);
         } catch (error) {
diff --git a/iec61499_network_to_svg.py b/iec61499_network_to_svg.py
index 5ed9957..17d4534 100644
--- a/iec61499_network_to_svg.py
+++ b/iec61499_network_to_svg.py
@@ -2146,9 +2146,10 @@ class NetworkSVGRenderer:
             r1, g1, b1 = x, 0, c
         else:
             r1, g1, b1 = c, 0, x
-        ro = int(min(255, (r1 + m) * 255))
-        go = int(min(255, (g1 + m) * 255))
-        bo = int(min(255, (b1 + m) * 255))
+        # Round half up like Math.round in the JavaScript version
+        ro = min(255, int((r1 + m) * 255 + 0.5))
+        go = min(255, int((g1 + m) * 255 + 0.5))
+        bo = min(255, int((b1 + m) * 255 + 0.5))
         return f"#{ro:02X}{go:02X}{bo:02X}"
 
     def _is_struct_type(self, port_type: str) -> bool:
@@ -2580,7 +2581,7 @@ class NetworkSVGRenderer:
             icon_content = f'''
       <text x="{icon_x + (icon_w - self._icon_letter_width(icon_letter, 10)) / 2:.2f}" y="{center_y + 4}"
             font-family="{self.FONT_FAMILY}" font-size="10" font-weight="bold"
-            fill="#000000">{icon_letter}</text>'''
+            fill="#000000" data-theme="fixed">{icon_letter}</text>'''
 
         # Type name text position (after icon)
         text_x = icon_x + icon_w + gap_icon_text
@@ -2639,7 +2640,7 @@ class NetworkSVGRenderer:
         return (f'      <path class="mapping-bar" d="M {i} {top:.1f} L {right:.2f} {top:.1f}'
                 f' L {right:.2f} {bottom - r:.2f} A {r} {r} 0 0 1 {right - r:.2f} {bottom:.2f}'
                 f' L {i + r} {bottom:.2f} A {r} {r} 0 0 1 {i} {bottom - r:.2f} Z"'
-                f' fill="{inst.mapping_color}"/>')
+                f' fill="{inst.mapping_color}" data-theme="fixed"/>')
 
     def _render_lock(self, inst: FBInstance) -> str:
         """Lock left of the instance name: the FB belongs to the resource type."""
@@ -3102,7 +3103,8 @@ def convert_network_to_svg(xml_source, output_path: str = None,
                            show_shadow: bool = True,
                            show_grid: bool = False,
                            settings: BlockSizeSettings = None,
-                           embed_font: bool = False) -> str:
+                           embed_font: bool = False,
+                           theme: str = "light") -> str:
     """Convert an IEC 61499 network XML to SVG.
 
     Args:
@@ -3112,6 +3114,7 @@ def convert_network_to_svg(xml_source, output_path: str = None,
         show_shadow: Enable drop shadow
         settings: Block size settings (default: load from block_size_settings.ini)
         embed_font: Write the bundled TGL fonts into the SVG
+        theme: "light", "dark" or "auto" (follows the viewer)
 
     Returns:
         SVG string
@@ -3139,6 +3142,9 @@ def convert_network_to_svg(xml_source, output_path: str = None,
     svg = render_network_model(model, TypeResolver(type_lib_paths), settings, show_shadow, show_grid)
     if embed_font:
         svg = embed_fonts(svg)
+    if theme != "light":
+        from iec61499_theme import apply_theme
+        svg = apply_theme(svg, theme)
 
     # Write output
     if output_path:
@@ -3155,7 +3161,8 @@ def convert_batch(input_dir: str, output_dir: str,
                   show_grid: bool = False,
                   recursive: bool = True,
                   settings: BlockSizeSettings = None,
-                  embed_font: bool = False) -> int:
+                  embed_font: bool = False,
+                  theme: str = "light") -> int:
     """Batch convert all network files in a directory."""
     input_path = Path(input_dir)
     output_path = Path(output_dir)
@@ -3187,7 +3194,8 @@ def convert_batch(input_dir: str, output_dir: str,
                                       show_shadow=show_shadow,
                                       show_grid=show_grid,
                                       settings=settings,
-                                      embed_font=embed_font)
+                                      embed_font=embed_font,
+                                      theme=theme)
                 count += 1
             except Exception as e:
                 print(f"Error converting {f}: {e}", file=sys.stderr)
@@ -3225,6 +3233,8 @@ def main():
                              "Defaults to --font when only that is given.")
     parser.add_argument("--font-size", type=int, metavar="PX",
                         help="Font size in pixels (default: 12)")
+    parser.add_argument("--theme", choices=["light", "dark", "auto"], default="light",
+                        help="light (default), dark, or auto: one SVG that follows the viewer's setting")
     parser.add_argument("--embed-font", action="store_true",
                         help="Write the bundled TGL fonts into the SVG (about 100 KB each), "
                              "so that it looks right without installed fonts")
@@ -3262,7 +3272,8 @@ def main():
                             show_grid=show_grid,
                             recursive=not args.no_recursive,
                             settings=settings,
-                            embed_font=args.embed_font)
+                            embed_font=args.embed_font,
+                            theme=args.theme)
         print(f"Converted {count} network files to {output_dir}")
     elif args.stdout:
         svg = convert_network_to_svg(str(input_path),
@@ -3270,7 +3281,8 @@ def main():
                                      show_shadow=show_shadow,
                                      show_grid=show_grid,
                                      settings=settings,
-                                     embed_font=args.embed_font)
+                                     embed_font=args.embed_font,
+                                     theme=args.theme)
         print(svg)
     else:
         output_path = args.output or str(input_path.with_suffix('.network.svg'))
@@ -3279,7 +3291,8 @@ def main():
                               show_shadow=show_shadow,
                               show_grid=show_grid,
                               settings=settings,
-                              embed_font=args.embed_font)
+                              embed_font=args.embed_font,
+                              theme=args.theme)
         print(f"Written to {output_path}")
 
 
diff --git a/iec61499_system_to_svg.js b/iec61499_system_to_svg.js
index 33ec46d..c2f8c26 100644
--- a/iec61499_system_to_svg.js
+++ b/iec61499_system_to_svg.js
@@ -376,11 +376,12 @@ class SystemConfigRenderer {
         this.shadow = options.showShadow !== false ? ' filter="url(#dropShadow)"' : "";
     }
 
-    _text(x, y, text, { anchor = "start", italic = false, bold = false } = {}) {
+    // Fixed text keeps its color in the dark theme because it stands on a color from the file.
+    _text(x, y, text, { anchor = "start", italic = false, bold = false, fixed = false } = {}) {
         const r = this.renderer;
         return `<text x="${x.toFixed(1)}" y="${(y + r.FONT_SIZE * 0.35).toFixed(1)}"`
             + ` font-family="${italic ? r.FONT_FAMILY_ITALIC : r.FONT_FAMILY}" font-size="${r.FONT_SIZE}"`
-            + `${bold ? ' font-weight="bold"' : ""} fill="#000000" text-anchor="${anchor}">${net._xmlEscape(text)}</text>`;
+            + `${bold ? ' font-weight="bold"' : ""} fill="#000000" text-anchor="${anchor}"${fixed ? ' data-theme="fixed"' : ""}>${net._xmlEscape(text)}</text>`;
     }
 
     _width(text, italic = false) {
@@ -399,8 +400,8 @@ class SystemConfigRenderer {
     // Render "name : type" starting at x.
     _nameAndType(x, y, name, typeName, bold) {
         const nameW = this._width(name), colonW = this._width(":");
-        return this._text(x, y, name, { bold }) + this._text(x + nameW + 5, y, ":")
-            + this._text(x + nameW + 10 + colonW, y, typeName, { italic: true });
+        return this._text(x, y, name, { bold, fixed: true }) + this._text(x + nameW + 5, y, ":", { fixed: true })
+            + this._text(x + nameW + 10 + colonW, y, typeName, { italic: true, fixed: true });
     }
 
     _nameAndTypeWidth(name, typeName) {
@@ -411,7 +412,7 @@ class SystemConfigRenderer {
         const typeName = shortName(segment.typeName);
         const textX = x + (w - this._nameAndTypeWidth(segment.name, typeName)) / 2;
         return `    <g id="segment_${net._xmlEscape(segment.name)}"><rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}"`
-            + ` height="${h.toFixed(1)}" rx="6" fill="${segment.color}"${this.shadow}/>`
+            + ` height="${h.toFixed(1)}" rx="6" fill="${segment.color}" data-theme="fixed"${this.shadow}/>`
             + `${this._nameAndType(textX, y + h / 2, segment.name, typeName, true)}</g>`;
     }
 
@@ -434,12 +435,12 @@ class SystemConfigRenderer {
     _renderDevice(device, ports, [x, y, w, h]) {
         const lh = this.LINE_HEIGHT;
         const line = at => `<line x1="${x.toFixed(1)}" y1="${(at + 0.5).toFixed(1)}" x2="${(x + w).toFixed(1)}" y2="${(at + 0.5).toFixed(1)}"`
-            + ` stroke="${darkerColor(device.color)}" stroke-width="1"/>`;
+            + ` stroke="${darkerColor(device.color)}" stroke-width="1" data-theme="fixed"/>`;
         const parts = [
             `    <g id="device_${net._xmlEscape(device.name)}">`,
             this._text(x + w / 2, y - lh / 2, device.name, { anchor: "middle", bold: true }),
-            `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="3" fill="${device.color}"${this.shadow}/>`,
-            this._text(x + w / 2, y + lh / 2, shortName(device.typeName), { anchor: "middle", italic: true })
+            `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="3" fill="${device.color}" data-theme="fixed"${this.shadow}/>`,
+            this._text(x + w / 2, y + lh / 2, shortName(device.typeName), { anchor: "middle", italic: true, fixed: true })
         ];
         let cur = y + lh + 10;
         parts.push(line(cur));
@@ -447,8 +448,8 @@ class SystemConfigRenderer {
         for (const port of ports) {
             const mid = cur + lh / 2;
             parts.push(`<polygon points="${x.toFixed(1)},${(mid - 5).toFixed(1)} ${(x + 5).toFixed(1)},${mid.toFixed(1)} ${x.toFixed(1)},${(mid + 5).toFixed(1)}"`
-                + ` fill="${this.renderer._getPortColor(port.portType)}"/>`);
-            parts.push(this._text(x + 6, mid, port.name));
+                + ` fill="${this.renderer._getPortColor(port.portType)}" data-theme="fixed"/>`);
+            parts.push(this._text(x + 6, mid, port.name, { fixed: true }));
             const value = this._paramText(device, port);
             if (value) parts.push(this._text(x - 3, mid, value, { anchor: "end" }));
             cur += lh;
@@ -487,7 +488,7 @@ class SystemConfigRenderer {
                 ys.push(py);
             }
             links.push(`    <polyline class="link" points="${points.map(p => p.map(v => v.toFixed(1)).join(",")).join(" ")}" fill="none"`
-                + ` stroke="${colors.get(segmentName)}" stroke-width="3"/>`);
+                + ` stroke="${colors.get(segmentName)}" stroke-width="3" data-theme="fixed"/>`);
         }
         const segments = system.segments.map(s => this._renderSegment(s, segmentBoxes.get(s.name)));
         for (const [x, y, w, h] of [...segmentBoxes.values(), ...deviceBoxes.values()]) {
@@ -566,14 +567,14 @@ function main(argv) {
     const fs = require('fs');
     const path = require('path');
     const usage = 'Usage: node iec61499_system_to_svg.js input.sys [-o dir|file.svg] [--view app|resource|sysconf|all]'
-        + ' [--name NAME] [--type-lib path] [--stdout] [--no-shadow] [--grid] [--settings file.ini] [--font FAMILY] [--font-italic FAMILY] [--font-size PX] [--embed-font] [--version]';
+        + ' [--name NAME] [--type-lib path] [--stdout] [--no-shadow] [--grid] [--settings file.ini] [--font FAMILY] [--font-italic FAMILY] [--font-size PX] [--embed-font] [--theme light|dark|auto] [--version]';
     if (argv.includes('--version')) {
         console.log(`iec61499_system_to_svg.js ${net.VERSION}`);
         return;
     }
-    const args = { typeLibs: [], view: "all", name: null, output: null, showShadow: true, showGrid: false };
+    const args = { typeLibs: [], view: "all", name: null, output: null, showShadow: true, showGrid: false, theme: "light" };
     const takeValue = { "-o": "output", "--output": "output", "--view": "view", "--name": "name", "--settings": "settings",
-        "--font": "font", "--font-italic": "fontItalic", "--font-size": "fontSize" };
+        "--font": "font", "--font-italic": "fontItalic", "--font-size": "fontSize", "--theme": "theme" };
     for (let i = 0; i < argv.length; i++) {
         if ((argv[i] in takeValue || argv[i] === "--type-lib") && i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
         if (argv[i] in takeValue) args[takeValue[argv[i]]] = argv[++i];
@@ -603,6 +604,8 @@ function main(argv) {
     const xmlText = fs.readFileSync(args.input, 'utf-8');
     const views = convertSystemToSvgs(xmlText, { ...args, ...library, settings });
     if (args.embedFont) views.forEach(view => { view.svg = net.embedFonts(view.svg); });
+    const { applyTheme } = require('./iec61499_theme.js');
+    views.forEach(view => { view.svg = applyTheme(view.svg, args.theme); });
 
     const singleFile = args.output && args.output.toLowerCase().endsWith(".svg");
     if ((args.stdout || singleFile) && views.length !== 1) {
diff --git a/iec61499_system_to_svg.py b/iec61499_system_to_svg.py
index eab07d6..92de010 100644
--- a/iec61499_system_to_svg.py
+++ b/iec61499_system_to_svg.py
@@ -15,6 +15,7 @@ from dataclasses import dataclass, field
 from pathlib import Path
 from typing import Dict, List, Optional, Tuple
 
+from iec61499_theme import THEMES, apply_theme
 from iec61499_network_to_svg import (
     __version__,
     BlockSizeSettings, Connection, FBInstance, NetworkLayoutEngine, NetworkModel,
@@ -370,11 +371,13 @@ class SystemConfigRenderer:
         self.shadow = ' filter="url(#dropShadow)"' if show_shadow else ""
 
     def _text(self, x: float, y: float, text: str, anchor: str = "start",
-              italic: bool = False, bold: bool = False) -> str:
+              italic: bool = False, bold: bool = False, fixed: bool = False) -> str:
+        """Fixed text keeps its color in the dark theme because it stands on a color from the file."""
         family = self.renderer.FONT_FAMILY_ITALIC if italic else self.renderer.FONT_FAMILY
         weight = ' font-weight="bold"' if bold else ""
+        keep = ' data-theme="fixed"' if fixed else ""
         return (f'<text x="{x:.1f}" y="{y + self.renderer.FONT_SIZE * 0.35:.1f}" font-family="{family}"'
-                f' font-size="{self.renderer.FONT_SIZE}"{weight} fill="#000000" text-anchor="{anchor}">'
+                f' font-size="{self.renderer.FONT_SIZE}"{weight} fill="#000000" text-anchor="{anchor}"{keep}>'
                 f'{_xml_escape(text)}</text>')
 
     def _width(self, text: str, italic: bool = False) -> float:
@@ -394,9 +397,9 @@ class SystemConfigRenderer:
         """Render 'name : type' starting at x."""
         name_w, colon_w = self._width(name), self._width(":")
         return "".join([
-            self._text(x, y, name, bold=bold),
-            self._text(x + name_w + 5, y, ":"),
-            self._text(x + name_w + 10 + colon_w, y, type_name, italic=True)])
+            self._text(x, y, name, bold=bold, fixed=True),
+            self._text(x + name_w + 5, y, ":", fixed=True),
+            self._text(x + name_w + 10 + colon_w, y, type_name, italic=True, fixed=True)])
 
     def _name_and_type_width(self, name: str, type_name: str) -> float:
         return self._width(name) + 10 + self._width(":") + self._width(type_name, italic=True)
@@ -406,7 +409,7 @@ class SystemConfigRenderer:
         type_name = _short(segment.type_name)
         text_x = x + (w - self._name_and_type_width(segment.name, type_name)) / 2
         return (f'    <g id="segment_{_xml_escape(segment.name)}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}"'
-                f' height="{h:.1f}" rx="6" fill="{segment.color}"{self.shadow}/>'
+                f' height="{h:.1f}" rx="6" fill="{segment.color}" data-theme="fixed"{self.shadow}/>'
                 f'{self._name_and_type(text_x, y + h / 2, segment.name, type_name, True)}</g>')
 
     def _device_size(self, device: Device, ports: List[Port]) -> Tuple[float, float]:
@@ -426,12 +429,12 @@ class SystemConfigRenderer:
     def _render_device(self, device: Device, ports: List[Port], box: Box) -> str:
         lh = self.LINE_HEIGHT
         x, y, w, h = box
-        line = f'stroke="{darker_color(device.color)}" stroke-width="1"/>'
+        line = f'stroke="{darker_color(device.color)}" stroke-width="1" data-theme="fixed"/>'
         parts = [f'    <g id="device_{_xml_escape(device.name)}">',
                  self._text(x + w / 2, y - lh / 2, device.name, "middle", bold=True),
                  f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3"'
-                 f' fill="{device.color}"{self.shadow}/>',
-                 self._text(x + w / 2, y + lh / 2, _short(device.type_name), "middle", italic=True)]
+                 f' fill="{device.color}" data-theme="fixed"{self.shadow}/>',
+                 self._text(x + w / 2, y + lh / 2, _short(device.type_name), "middle", italic=True, fixed=True)]
         cur = y + lh + 10
         parts.append(f'<line x1="{x:.1f}" y1="{cur + 0.5:.1f}" x2="{x + w:.1f}" y2="{cur + 0.5:.1f}" {line}')
         cur += 1
@@ -439,8 +442,8 @@ class SystemConfigRenderer:
             mid = cur + lh / 2
             color = self.renderer._get_port_color(port.port_type)
             parts.append(f'<polygon points="{x:.1f},{mid - 5:.1f} {x + 5:.1f},{mid:.1f} {x:.1f},{mid + 5:.1f}"'
-                         f' fill="{color}"/>')
-            parts.append(self._text(x + 6, mid, port.name))
+                         f' fill="{color}" data-theme="fixed"/>')
+            parts.append(self._text(x + 6, mid, port.name, fixed=True))
             value = self._param_text(device, port)
             if value:
                 parts.append(self._text(x - 3, mid, value, "end"))
@@ -477,7 +480,7 @@ class SystemConfigRenderer:
             ys.extend(p[1] for p in points)
             pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
             links.append(f'    <polyline class="link" points="{pts}" fill="none"'
-                         f' stroke="{colors[segment_name]}" stroke-width="3"/>')
+                         f' stroke="{colors[segment_name]}" stroke-width="3" data-theme="fixed"/>')
         segments = [self._render_segment(s, segment_boxes[s.name]) for s in system.segments]
         for x, y, w, h in list(segment_boxes.values()) + list(device_boxes.values()):
             xs.extend([x, x + w])
@@ -554,6 +557,7 @@ def convert_file(path: Path, args, settings: BlockSizeSettings, type_libs: List[
     views = convert_system_to_svgs(text, libs, args.view, args.name, settings, not args.no_shadow, args.grid)
     if args.embed_font:
         views = [SystemView(v.view, v.name, embed_fonts(v.svg)) for v in views]
+    views = [SystemView(v.view, v.name, apply_theme(v.svg, args.theme)) for v in views]
     single_file = args.output and args.output.lower().endswith(".svg")
     if (args.stdout or single_file) and len(views) != 1:
         raise ValueError(f"{len(views)} views selected; use --view/--name to select exactly one")
@@ -587,6 +591,8 @@ def main() -> int:
     parser.add_argument("--font", metavar="SPEC", help="CSS font-family stack or font file for regular text")
     parser.add_argument("--font-italic", metavar="SPEC", help="Same for italic text (default: --font if given)")
     parser.add_argument("--font-size", type=int, metavar="PX", help="Font size in pixels (default: 12)")
+    parser.add_argument("--theme", choices=THEMES, default="light",
+                        help="light (default), dark, or auto: one SVG that follows the viewer's setting")
     parser.add_argument("--embed-font", action="store_true",
                         help="Write the bundled TGL fonts into the SVG (about 100 KB each), "
                              "so that it looks right without installed fonts")
diff --git a/iec61499_to_svg.js b/iec61499_to_svg.js
index fb0dccd..4ad95e8 100644
--- a/iec61499_to_svg.js
+++ b/iec61499_to_svg.js
@@ -883,7 +883,7 @@ class SVGRenderer {
             iconContent = `
     <text x="${(iconX + (iconW - this._iconLetterWidth(iconLetter, 12)) / 2).toFixed(2)}" y="${centerY + 5}"
           font-family="${this.FONT_FAMILY}" font-size="12" font-weight="bold"
-          fill="#000000">${iconLetter}</text>`;
+          fill="#000000" data-theme="fixed">${iconLetter}</text>`;
         }
 
         return `
@@ -1414,7 +1414,7 @@ if (typeof module !== 'undefined' && module.exports) {
         }
         if (args.length === 0) {
             console.log('Usage: node iec61499_to_svg.js input.fbt [-o output.svg] [--no-comments] [--no-types] [--no-shadow]');
-            console.log('                                  [--font FAMILY] [--font-italic FAMILY] [--font-size PX] [--embed-font]');
+            console.log('                                  [--font FAMILY] [--font-italic FAMILY] [--font-size PX] [--embed-font] [--theme light|dark|auto]');
             console.log('                                  [--adapter-view plug|socket]');
             console.log('  --font/--font-italic take a CSS font-family stack, e.g. "Menlo, Consolas, monospace"');
             process.exit(1);
@@ -1425,7 +1425,8 @@ if (typeof module !== 'undefined' && module.exports) {
         const options = {
             showComments: true,
             showTypes: true,
-            showShadow: true
+            showShadow: true,
+            theme: 'light'
         };
 
         for (let i = 1; i < args.length; i++) {
@@ -1443,6 +1444,8 @@ if (typeof module !== 'undefined' && module.exports) {
                 options.fontItalic = args[++i];
             } else if (args[i] === '--font-size' && args[i + 1]) {
                 options.fontSize = parseInt(args[++i], 10);
+            } else if (args[i] === '--theme') {
+                options.theme = args[++i];
             } else if (args[i] === '--embed-font') {
                 options.embedFont = true;
             } else if (args[i] === '--adapter-view') {
@@ -1473,6 +1476,7 @@ if (typeof module !== 'undefined' && module.exports) {
 
             let svg = convertFbtToSvg(xmlContent, options);
             if (options.embedFont) svg = embedFonts(svg);
+            if (options.theme !== 'light') svg = require('./iec61499_theme.js').applyTheme(svg, options.theme);
             fs.writeFileSync(outputFile, svg, 'utf-8');
             console.log(`SVG written to: ${outputFile}`);
         } catch (error) {
diff --git a/iec61499_to_svg.py b/iec61499_to_svg.py
index 52f59bc..18c341c 100644
--- a/iec61499_to_svg.py
+++ b/iec61499_to_svg.py
@@ -1101,7 +1101,7 @@ class SVGRenderer:
             icon_content = f'''
     <text x="{icon_x + (icon_w - self._icon_letter_width(icon_letter, 12)) / 2:.2f}" y="{center_y + 5}"
           font-family="{self.FONT_FAMILY}" font-size="12" font-weight="bold"
-          fill="#000000">{icon_letter}</text>'''
+          fill="#000000" data-theme="fixed">{icon_letter}</text>'''
 
         return f'''
     <!-- Name Section -->
@@ -1611,7 +1611,8 @@ def convert_fbt_to_svg(input_path: str, output_path: Optional[str] = None,
                        show_shadow: bool = True, font: Optional[str] = None,
                        font_italic: Optional[str] = None,
                        font_size: Optional[int] = None,
-                       adapter_view: str = "plug", embed_font: bool = False) -> str:
+                       adapter_view: str = "plug", embed_font: bool = False,
+                       theme: str = "light") -> str:
     parser = IEC61499Parser()
     renderer = SVGRenderer(show_comments=show_comments, show_types=show_types,
                            show_shadow=show_shadow, font=font,
@@ -1623,6 +1624,9 @@ def convert_fbt_to_svg(input_path: str, output_path: Optional[str] = None,
     svg = renderer.render(fb)
     if embed_font:
         svg = embed_fonts(svg)
+    if theme != "light":
+        from iec61499_theme import apply_theme
+        svg = apply_theme(svg, theme)
 
     if output_path:
         with open(output_path, 'w', encoding='utf-8') as f:
@@ -1637,7 +1641,8 @@ def convert_batch(input_dir: str, output_dir: str, recursive: bool = True,
                   show_shadow: bool = True, font: Optional[str] = None,
                   font_italic: Optional[str] = None,
                   font_size: Optional[int] = None,
-                  adapter_view: str = "plug", embed_font: bool = False) -> int:
+                  adapter_view: str = "plug", embed_font: bool = False,
+                  theme: str = "light") -> int:
     input_path = Path(input_dir)
     output_path = Path(output_dir)
     output_path.mkdir(parents=True, exist_ok=True)
@@ -1665,7 +1670,7 @@ def convert_batch(input_dir: str, output_dir: str, recursive: bool = True,
                              show_comments=show_comments, show_types=show_types,
                              show_shadow=show_shadow, font=font,
                              font_italic=font_italic, font_size=font_size,
-                             adapter_view=adapter_view, embed_font=embed_font)
+                             adapter_view=adapter_view, embed_font=embed_font, theme=theme)
             count += 1
         except Exception as e:
             print(f"Error converting {fbt_file}: {e}", file=sys.stderr)
@@ -1698,6 +1703,8 @@ def main():
                              "that is given.")
     parser.add_argument("--font-size", type=int, metavar="PX",
                         help="Font size in pixels (default: 14)")
+    parser.add_argument("--theme", choices=["light", "dark", "auto"], default="light",
+                        help="light (default), dark, or auto: one SVG that follows the viewer's setting")
     parser.add_argument("--embed-font", action="store_true",
                         help="Write the bundled TGL fonts into the SVG (about 100 KB each), "
                              "so that it looks right without installed fonts")
@@ -1719,7 +1726,7 @@ def main():
 
     font_opts = dict(font=args.font, font_italic=args.font_italic,
                      font_size=args.font_size, adapter_view=args.adapter_view,
-                     embed_font=args.embed_font)
+                     embed_font=args.embed_font, theme=args.theme)
 
     if args.batch or input_path.is_dir():
         output_dir = args.output or str(input_path) + "_svg"
diff --git a/tests/test_network_regression.py b/tests/test_network_regression.py
index 44621d2..6953f34 100644
--- a/tests/test_network_regression.py
+++ b/tests/test_network_regression.py
@@ -14,7 +14,8 @@ REFERENCES = FIXTURES / "network_references.json"
 
 
 def checksum(converter, name: str) -> str:
-    return hashlib.sha256(converter.network(read(f"lib/{name}")).encode("utf-8")).hexdigest()
+    svg = converter.network(read(f"lib/{name}")).replace(' data-theme="fixed"', "")  # invisible marker for --theme
+    return hashlib.sha256(svg.encode("utf-8")).hexdigest()
 
 
 class RegressionChecks:
````

- [ ] **Step 6: Run all tests**

Run: `python3 -m unittest discover -s tests` and `/usr/bin/python3 -m unittest discover -s tests -p test_theme.py` (Python 3.9)
Expected: OK, 16 tests in `test_theme.py`

- [ ] **Step 7: Commit**

```bash
git add iec61499_theme.py iec61499_theme.js iec61499_to_svg.py iec61499_to_svg.js iec61499_network_to_svg.py iec61499_network_to_svg.js iec61499_system_to_svg.py iec61499_system_to_svg.js iec61499_ecc_to_svg.py iec61499_ecc_to_svg.js tests/test_theme.py tests/test_network_regression.py
git commit -m "Add --theme with dark and automatic colors to all converters"
```

### Task 2: Test pages, documentation and CI

**Files:**
- Modify: `test_iec61499_to_svg.html`, `test_iec61499_network_to_svg.html`, `test_iec61499_system_to_svg.html`, `test_iec61499_ecc_to_svg.html`, `README.md`, `CLAUDE.md`, `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: the global `applyTheme(svg, theme)` from Task 1.

- [ ] **Step 1: Apply the patch** with `git apply`

````diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
index 63fe2b0..08057ef 100644
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -34,6 +34,7 @@ jobs:
           python -m py_compile iec61499_network_to_svg.py
           python -m py_compile iec61499_system_to_svg.py
           python -m py_compile iec61499_ecc_to_svg.py
+          python -m py_compile iec61499_theme.py
       - name: Render fixtures
         run: |
           python iec61499_to_svg.py tests/fixtures/ExampleFB.fbt -o /tmp/py_ExampleFB.svg
@@ -73,6 +74,7 @@ jobs:
           node --check iec61499_network_to_svg.js
           node --check iec61499_system_to_svg.js
           node --check iec61499_ecc_to_svg.js
+          node --check iec61499_theme.js
       - name: Render fixtures
         run: |
           node iec61499_to_svg.js tests/fixtures/ExampleFB.fbt -o /tmp/js_ExampleFB.svg
@@ -119,7 +121,7 @@ jobs:
         with:
           node-version: 22
       - name: Run ESLint
-        run: npx --yes eslint@8 iec61499_to_svg.js iec61499_network_to_svg.js iec61499_ecc_to_svg.js
+        run: npx --yes eslint@8 iec61499_to_svg.js iec61499_network_to_svg.js iec61499_ecc_to_svg.js iec61499_theme.js
 
   version-consistency:
     name: Version consistency (all 4 converters)
diff --git a/CLAUDE.md b/CLAUDE.md
index 495cc35..4bdf85f 100644
--- a/CLAUDE.md
+++ b/CLAUDE.md
@@ -100,6 +100,10 @@ Network layout uses canvas→pixel scale (default 0.05), 20-unit grid snap, auto
   canvas the layout computed for it. Raqm would give subpixel advances directly but is
   frequently absent from Pillow builds. The JS converters measure via Canvas `measureText`,
   which is already subpixel — they need no equivalent workaround.
+- `--theme` runs on the finished SVG, after `--embed-font` (`apply_theme()` in `iec61499_theme.py`,
+  `applyTheme()` in `.js`). The table `DARK` maps every light color to a dark one, so **a new color
+  in a renderer needs an entry there**. Elements whose color must not change (colors from the file,
+  text on them, icon letters) carry `data-theme="fixed"`. `tests/test_theme.py` finds missing entries.
 - `--embed-font` runs on the finished SVG (`embed_fonts()` / `embedFonts()`): it adds the bundled
   TGL files as data URLs after `local(...)`. The single FB converter has its own copy because it
   names the family `TGL`. Safari never finds TGL through `local(...)`, even if it is installed.
diff --git a/README.md b/README.md
index 98f9576..7581a89 100644
--- a/README.md
+++ b/README.md
@@ -194,7 +194,7 @@ python3 iec61499_ecc_to_svg.py /path/to/dir --batch -o /output/dir
 node iec61499_ecc_to_svg.js input.fbt -o output.svg
 ```
 
-`--stdout`, `--no-shadow`, `--settings`, `--font`, `--font-size`, `--embed-font` and `--version` work as in the network converter. `--batch` skips blocks without an ECC.
+`--stdout`, `--no-shadow`, `--settings`, `--font`, `--font-size`, `--embed-font`, `--theme` and `--version` work as in the network converter. `--batch` skips blocks without an ECC.
 
 In a browser, open `test_iec61499_ecc_to_svg.html`, or load both scripts:
 
@@ -266,6 +266,25 @@ python3 -m unittest discover -s tests
 
 The `tgl/` directory contains TGL fonts (technical drawing standard) licensed under the [SIL Open Font License](tgl/Open%20Font%20License.txt). Install `TGL 0-17_std.ttf` (regular) and `TGL 0-16_std.ttf` (italic) for best results.
 
+### Dark theme
+
+All four converters draw in light or dark colors:
+
+| Theme | Result |
+|---|---|
+| `light` | Default |
+| `dark` | Always dark |
+| `auto` | One SVG that follows the light or dark setting of the viewer. Programs that do not support this show it in light colors |
+
+```bash
+python3 iec61499_network_to_svg.py input.fbt --theme dark
+node iec61499_ecc_to_svg.js input.fbt --theme auto --embed-font
+```
+
+The colors follow the dark theme of the 4diac IDE, except for ports and connections,
+which are more muted. Colors stored in `.sys` files stay as they are. In your own web
+page, load `iec61499_theme.js` and call `applyTheme(svg, 'dark')`.
+
 ### Embedding the font
 
 By default the SVG only names the font. Viewers without an installed TGL font
@@ -290,6 +309,7 @@ used for type names and the `Event` label; regular for everything else.
 | `--font-italic SPEC` | Font for italic text. Defaults to `--font` when only that is given |
 | `--font-size PX` | Font size. Default 14 (single FB) / 12 (network) |
 | `--embed-font` | Write the bundled TGL fonts into the SVG, see below |
+| `--theme light\|dark\|auto` | Colors, see "Dark theme" below. Default `light` |
 | `--adapter-view plug\|socket` | Adapter types only (single FB). `plug` draws the declaration, `socket` the mirrored interface (IEC 61499-1, 5.5.3). Default `plug` |
 
 A `SPEC` is either a **CSS font-family stack**, passed through to the SVG
diff --git a/test_iec61499_ecc_to_svg.html b/test_iec61499_ecc_to_svg.html
index 1b1824e..ef71e71 100644
--- a/test_iec61499_ecc_to_svg.html
+++ b/test_iec61499_ecc_to_svg.html
@@ -26,6 +26,7 @@
             <h3>XML Input (.fbt)</h3>
             <textarea id="xmlInput" placeholder="Paste a basic function block here..."></textarea>
             <label><input type="checkbox" id="showShadow" checked onchange="convert()"> Show Shadow</label><br>
+            <label>Theme <select id="theme" onchange="convert()"><option>light</option><option>dark</option><option>auto</option></select></label><br>
             <input type="file" id="fileInput" accept=".fbt" style="display:none" onchange="loadFile(this)">
             <button onclick="document.getElementById('fileInput').click()">Open File...</button>
             <button onclick="convert()">Convert to SVG</button>
@@ -40,6 +41,7 @@
 
     <script src="iec61499_network_to_svg.js"></script>
     <script src="iec61499_ecc_to_svg.js"></script>
+    <script src="iec61499_theme.js"></script>
     <script>
         const byId = id => document.getElementById(id);
         let svg = '';
@@ -66,6 +68,7 @@
             byId('svgOutput').innerHTML = svg = '';
             try {
                 svg = convertEccToSvg(byId('xmlInput').value, { showShadow: byId('showShadow').checked });
+                svg = applyTheme(svg, byId('theme').value);
                 byId('svgOutput').innerHTML = svg;
             } catch (e) {
                 byId('error').textContent = 'Error: ' + e.message;
diff --git a/test_iec61499_network_to_svg.html b/test_iec61499_network_to_svg.html
index 0283828..13cd56b 100644
--- a/test_iec61499_network_to_svg.html
+++ b/test_iec61499_network_to_svg.html
@@ -139,6 +139,7 @@
 
             <div class="options">
                 <label><input type="checkbox" id="showShadow" checked> Show Shadow</label>
+                <label>Theme <select id="theme" onchange="convertToSvg()"><option>light</option><option>dark</option><option>auto</option></select></label>
                 <label><input type="checkbox" id="showGrid"> Show Grid</label>
             </div>
 
@@ -164,6 +165,7 @@
     </div>
 
     <script src="iec61499_network_to_svg.js"></script>
+    <script src="iec61499_theme.js"></script>
     <script>
         // Type library and settings storage
         let typeLibXmls = {};
@@ -239,7 +241,7 @@
                     settingsIni: settingsIniText
                 };
 
-                const svg = convertNetworkToSvg(xmlInput, options);
+                const svg = applyTheme(convertNetworkToSvg(xmlInput, options), document.getElementById('theme').value);
                 svgOutput.innerHTML = svg;
                 currentZoom = 1.0;
                 document.getElementById('zoomLevel').textContent = '100%';
diff --git a/test_iec61499_system_to_svg.html b/test_iec61499_system_to_svg.html
index 7bfbfab..4d8eda8 100644
--- a/test_iec61499_system_to_svg.html
+++ b/test_iec61499_system_to_svg.html
@@ -139,6 +139,7 @@
 
             <div class="options">
                 <label><input type="checkbox" id="showShadow" checked> Show Shadow</label>
+                <label>Theme <select id="theme" onchange="convertToSvg()"><option>light</option><option>dark</option><option>auto</option></select></label>
                 <label><input type="checkbox" id="showGrid"> Show Grid</label>
             </div>
 
@@ -166,6 +167,7 @@
 
     <script src="iec61499_network_to_svg.js"></script>
     <script src="iec61499_system_to_svg.js"></script>
+    <script src="iec61499_theme.js"></script>
     <script>
         // Type library and settings storage
         let typeLibXmls = {};
@@ -265,6 +267,7 @@
                 };
 
                 views = convertSystemToSvgs(xmlInput, options);
+                views.forEach(view => { view.svg = applyTheme(view.svg, document.getElementById('theme').value); });
                 systemName = new DOMParser().parseFromString(xmlInput, 'text/xml').documentElement.getAttribute('Name');
                 const select = document.getElementById('viewSelect');
                 const previous = select.selectedIndex;
diff --git a/test_iec61499_to_svg.html b/test_iec61499_to_svg.html
index 23997bb..276a014 100644
--- a/test_iec61499_to_svg.html
+++ b/test_iec61499_to_svg.html
@@ -86,6 +86,7 @@
                 <label><input type="checkbox" id="showComments" checked> Show Comments</label>
                 <label><input type="checkbox" id="showTypes" checked> Show Types</label>
                 <label><input type="checkbox" id="showShadow" checked> Show Shadow</label>
+                <label>Theme <select id="theme" onchange="convertToSvg()"><option>light</option><option>dark</option><option>auto</option></select></label>
             </div>
 
             <input type="file" id="fileInput" accept=".fbt,.adp,.sub,.fct" style="display:none" onchange="loadFile(this)">
@@ -104,6 +105,7 @@
     </div>
 
     <script src="iec61499_to_svg.js"></script>
+    <script src="iec61499_theme.js"></script>
     <script>
         // Example FBT XML
         const exampleXml = `<?xml version="1.0" encoding="UTF-8"?>
@@ -159,7 +161,7 @@
                     showShadow: document.getElementById('showShadow').checked
                 };
 
-                const svg = convertFbtToSvg(xmlInput, options);
+                const svg = applyTheme(convertFbtToSvg(xmlInput, options), document.getElementById('theme').value);
                 svgOutput.innerHTML = svg;
             } catch (e) {
                 errorDiv.textContent = 'Error: ' + e.message;
````

- [ ] **Step 2: Check the pages in a browser**

Open each of the four pages, convert the example and switch the theme to `dark` and `auto`. Expected: no console errors, dark drawing with `dark`; `auto` follows the emulated color scheme. A drawing with `auto` must not change the rest of the page.

- [ ] **Step 3: Run ESLint and the version check**

Run: `npx --yes eslint@8 iec61499_to_svg.js iec61499_network_to_svg.js iec61499_ecc_to_svg.js iec61499_theme.js` and `python3 tests/check_versions.py`
Expected: 0 errors, one common version

- [ ] **Step 4: Commit**

```bash
git add test_iec61499_to_svg.html test_iec61499_network_to_svg.html test_iec61499_system_to_svg.html test_iec61499_ecc_to_svg.html README.md CLAUDE.md .github/workflows/ci.yml
git commit -m "Add the theme to the test pages, the documentation and CI"
```

### Task 3: Visual check

**Files:** none; results stay outside the repository.

- [ ] **Step 1: Render all views** with `light`, `dark` and `auto`, each with `--embed-font`, from the fixtures and from real projects.
- [ ] **Step 2: Compare in WebKit.** `auto` must equal `dark` in a dark environment and `light` in a light one, pixel by pixel.
- [ ] **Step 3: Compare with the 4diac IDE in its dark theme**, only after the user has agreed to switch the theme and restart the IDE. Colors of ports and connections differ on purpose (spec, section 3). Save nothing in the IDE.
- [ ] **Step 4: Show the drawings to the user** before push and pull request.

# Systemansichten aus `.sys`-Dateien – Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Aus einer `.sys`-Datei entstehen SVGs aller Applications, aller Resources und der System-Konfiguration, in Python und JavaScript.

**Architecture:** Ein neuer System-Konverter liest die `.sys`-Datei und übersetzt Applications und Resources in das vorhandene `NetworkModel`. Der Netzwerk-Konverter zeichnet es und kann dafür neu Balken, Schloss, Link-Symbole und einen mitwachsenden Rahmen. Die System-Konfiguration hat einen eigenen, kleinen Renderer.

**Tech Stack:** Python 3 (Standardbibliothek, optional Pillow), JavaScript (Browser oder Node.js mit `jsdom`), `unittest`.

**Spezifikation:** `docs/superpowers/specs/2026-12-25-system-views-design.md`

## Global Constraints

- Python und JavaScript haben denselben Funktionsumfang; einzige Ausnahme ist `--batch` (nur Python). Jede Aufgabe wird in beiden Sprachen abgeschlossen.
- Schrift: ausschließlich `FONT_FAMILY` (TGL 0-17) und `FONT_FAMILY_ITALIC` (TGL 0-16). Die Abweichung von der IDE-Schrift ist Absicht.
- Zeilenhöhe 17 px, `SCALE = 0.15`, Farb-Rückfallwert `#A0A0A0`.
- `.fbt`- und `.sub`-Ausgaben bleiben gegenüber Aufgabe 1 byte-identisch, solange keine Linie den Rahmen verlässt.
- Keine neuen Python-Abhängigkeiten. Keine Projektdateien Dritter im Repository.
- JS: `interfaceMap` ist ein einfaches Objekt; `in` statt `.has()`.
- Warnungen gehen nach stderr, Fehler führen zu Exit-Code 1.

## Hinweise zur Ausführung

- „Datei“ heißt: mit genau diesem Inhalt anlegen. „Patch“ heißt: mit `git apply` anwenden, vom Repository-Wurzelverzeichnis aus.
- Die JS-Tests brauchen `jsdom`. Es ist auf diesem Rechner nicht installiert; ohne das Paket werden sie **übersprungen, nicht bestanden**. Vor Beginn mit Zustimmung des Benutzers installieren: `npm install --no-save jsdom`.
- Empfohlen ist ein eigener Branch, da `update-readme` noch andere Arbeiten enthält.
- Unversionierte Bilder und `E_TRAIN.fbt` im Wurzelverzeichnis gehören dem Benutzer und werden nicht committet. Deshalb nie `git add .` verwenden.

## Dateien

| Datei | Aufgabe |
|---|---|
| `iec61499_network_to_svg.py/.js` | geändert: gemeinsamer Renderer für alle Netzwerke |
| `iec61499_system_to_svg.py/.js` | neu: `.sys` lesen, Ansichten bauen, CLI |
| `test_iec61499_system_to_svg.html` | neu: Testseite im Browser |
| `tests/common.py`, `tests/run_js.js` | neu: dieselben Prüfungen für beide Sprachen |
| `tests/test_*.py`, `tests/fixtures/` | neu: Tests und eigene Testdaten |

---

### Task 1: Block-Korrekturen und Testgerüst

Die beiden Korrekturen am Blockbild (zentriertes Typkürzel, höherer Unterteil bei Blöcken ohne Datenports) **liegen bereits uncommittet im Arbeitsverzeichnis**. Diese Aufgabe sichert sie mit Tests ab und hält danach die Referenzen als Prüfsummen fest.

**Files:**
- Modify (bereits geändert): `iec61499_network_to_svg.py`, `iec61499_network_to_svg.js`, `iec61499_to_svg.py`, `iec61499_to_svg.js`
- Modify: `.gitignore`
- Create: `tests/common.py`, `tests/run_js.js`, `tests/test_network_blocks.py`, `tests/test_network_regression.py`, `tests/fixtures/**`

**Interfaces:**
- Produces: `PythonConverter` und `JsConverter` mit `network(xml) -> str` und `system(xml, lib=LIB, **options) -> {(view, name): svg}`; `self.warnings: str`; Helfer `by_class`, `instance_ids`, `element`, `texts`, `connection_lines`, `frame`, `block_box`, `read`.

- [ ] **Step 1: Prüfen, ob die Korrekturen vorhanden sind**

```bash
git diff --stat
```

Erwartet: vier geänderte Konverter-Dateien. Fehlen sie, die folgenden vier Patches anwenden, sonst überspringen.

Patch `iec61499_network_to_svg.py`:

````diff
--- a/iec61499_network_to_svg.py
+++ b/iec61499_network_to_svg.py
@@ -89,6 +89,11 @@
     return settings
 
 
+# Advance widths of the type icon letters in TGL 0-17, in em. The letters are
+# placed by their left edge because macOS shifts text-anchor="middle" by 1px.
+ICON_LETTER_WIDTHS = {"A": 0.610, "B": 0.603, "C": 0.579, "S": 0.610, "Si": 0.808}
+
+
 def _truncate_label(text: str, max_len: int) -> str:
     """Truncate a label and append '...' if it exceeds max_len characters.
 
@@ -854,6 +859,7 @@
     TRIANGLE_HEIGHT = 10
     FONT_SIZE = 12
     MARGIN = 60           # Margin around the diagram for interface ports
+    EMPTY_BODY_EXTRA = 10  # extra height of the lower part when it has no ports
     SCALE = 0.15          # 4diac canvas units → SVG pixels (lineHeight/100 = 15/100)
 
     def __init__(self, settings: BlockSizeSettings = None):
@@ -961,6 +967,8 @@
         inst.event_section_height = num_event_rows * self.PORT_ROW_HEIGHT + 4  # +2 top + 2 bottom padding
         inst.data_section_height = (num_data_rows * self.PORT_ROW_HEIGHT + 1) if num_data_rows > 0 else 0  # +1 top padding
         inst.adapter_section_height = num_adapter_rows * self.PORT_ROW_HEIGHT if num_adapter_rows > 0 else 0
+        if num_data_rows + num_adapter_rows == 0:
+            inst.block_height += self.EMPTY_BODY_EXTRA
 
         # Width calculation
         # Instance name is rendered ABOVE the block, so it doesn't constrain block width.
@@ -2208,9 +2216,9 @@
             stroke="#FF0000" stroke-width="1.2"/>'''
         else:
             icon_content = f'''
-      <text x="{icon_x + icon_w / 2}" y="{center_y + 4}"
+      <text x="{icon_x + (icon_w - 10 * ICON_LETTER_WIDTHS[icon_letter]) / 2:.2f}" y="{center_y + 4}"
             font-family="{self.FONT_FAMILY}" font-size="10" font-weight="bold"
-            fill="#000000" text-anchor="middle">{icon_letter}</text>'''
+            fill="#000000">{icon_letter}</text>'''
 
         # Type name text position (after icon)
         text_x = icon_x + icon_w + gap_icon_text
````

Patch `iec61499_network_to_svg.js`:

````diff
--- a/iec61499_network_to_svg.js
+++ b/iec61499_network_to_svg.js
@@ -64,6 +64,10 @@
     bs.typeLibPaths = typeLibPaths;
     return bs;
 }
+
+// Advance widths of the type icon letters in TGL 0-17, in em. The letters are
+// placed by their left edge because macOS shifts text-anchor="middle" by 1px.
+const ICON_LETTER_WIDTHS = {A: 0.610, B: 0.603, C: 0.579, S: 0.610, Si: 0.808};
 
 function _truncateLabel(text, maxLen) {
     if (maxLen <= 0 || text.length <= maxLen) return text;
@@ -759,6 +763,7 @@
         this.TRIANGLE_HEIGHT = 10;
         this.FONT_SIZE = 12;
         this.MARGIN = 60;  // Margin around the diagram for interface ports
+        this.EMPTY_BODY_EXTRA = 10;  // extra height of the lower part when it has no ports
         this.SCALE = 0.15;  // 4diac canvas units → SVG pixels (lineHeight/100 = 15/100)
         this.settings = settings || new BlockSizeSettings();
 
@@ -812,6 +817,7 @@
 
         const portRows = numEventRows + numDataRows + numAdapterRows;
         inst.blockHeight = (portRows + 1) * this.PORT_ROW_HEIGHT + this.BLOCK_MARGIN_PX + 2;  // +2 bottom padding
+        if (numDataRows + numAdapterRows === 0) inst.blockHeight += this.EMPTY_BODY_EXTRA;
 
         let shortType = inst.typeName.includes("::") ? inst.typeName.split("::").pop() : inst.typeName;
         shortType = _truncateLabel(shortType, this.settings.maxTypeLabelSize);
@@ -1882,9 +1888,9 @@
       <line x1="${cx1}" y1="${dcy}" x2="${cx2}" y2="${dcy}" stroke="#FF0000" stroke-width="1.2"/>`;
         } else {
             iconContent = `
-      <text x="${iconX + iconW / 2}" y="${centerY + 4}"
+      <text x="${(iconX + (iconW - 10 * ICON_LETTER_WIDTHS[iconLetter]) / 2).toFixed(2)}" y="${centerY + 4}"
             font-family="${this.FONT_FAMILY}" font-size="10" font-weight="bold"
-            fill="#000000" text-anchor="middle">${iconLetter}</text>`;
+            fill="#000000">${iconLetter}</text>`;
         }
 
         // Type name text position (after icon)
````

Patch `iec61499_to_svg.py`:

````diff
--- a/iec61499_to_svg.py
+++ b/iec61499_to_svg.py
@@ -19,6 +19,11 @@
     PILLOW_AVAILABLE = True
 except ImportError:
     PILLOW_AVAILABLE = False
+
+
+# Advance widths of the type icon letters in TGL 0-17, in em. The letters are
+# placed by their left edge because macOS shifts text-anchor="middle" by 1px.
+ICON_LETTER_WIDTHS = {"A": 0.610, "B": 0.603, "C": 0.579, "S": 0.610, "Si": 0.808}
 
 
 @dataclass
@@ -860,9 +865,9 @@
           stroke="#FF0000" stroke-width="1.2"/>'''
         else:
             icon_content = f'''
-    <text x="{icon_x + icon_w / 2}" y="{center_y + 5}"
+    <text x="{icon_x + (icon_w - 12 * ICON_LETTER_WIDTHS[icon_letter]) / 2:.2f}" y="{center_y + 5}"
           font-family="{self.FONT_FAMILY}" font-size="12" font-weight="bold"
-          fill="#000000" text-anchor="middle">{icon_letter}</text>'''
+          fill="#000000">{icon_letter}</text>'''
 
         return f'''
     <!-- Name Section -->
````

Patch `iec61499_to_svg.js`:

````diff
--- a/iec61499_to_svg.js
+++ b/iec61499_to_svg.js
@@ -10,6 +10,10 @@
  * Usage (Browser):
  *   const svg = convertFbtToSvg(xmlString, options);
  */
+
+// Advance widths of the type icon letters in TGL 0-17, in em. The letters are
+// placed by their left edge because macOS shifts text-anchor="middle" by 1px.
+const ICON_LETTER_WIDTHS = {A: 0.610, B: 0.603, C: 0.579, S: 0.610, Si: 0.808};
 
 // Port class
 class Port {
@@ -807,9 +811,9 @@
           stroke="#FF0000" stroke-width="1.2"/>`;
         } else {
             iconContent = `
-    <text x="${iconX + iconW / 2}" y="${centerY + 5}"
+    <text x="${(iconX + (iconW - 12 * ICON_LETTER_WIDTHS[iconLetter]) / 2).toFixed(2)}" y="${centerY + 5}"
           font-family="${this.FONT_FAMILY}" font-size="12" font-weight="bold"
-          fill="#000000" text-anchor="middle">${iconLetter}</text>`;
+          fill="#000000">${iconLetter}</text>`;
         }
 
         return `
````

- [ ] **Step 2: Testdaten anlegen**

Datei `tests/fixtures/lib/Adder.fbt`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<FBType Name="Adder" Comment="Adds two numbers">
  <InterfaceList>
    <EventInputs><Event Name="REQ" Type="Event"/></EventInputs>
    <EventOutputs><Event Name="CNF" Type="Event"/></EventOutputs>
    <InputVars><VarDeclaration Name="IN1" Type="INT"/><VarDeclaration Name="IN2" Type="INT"/></InputVars>
    <OutputVars><VarDeclaration Name="OUT" Type="INT"/></OutputVars>
  </InterfaceList>
  <BasicFB/>
</FBType>
````

Datei `tests/fixtures/lib/Ticker.fbt`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<FBType Name="Ticker" Comment="Periodic event">
  <InterfaceList>
    <EventInputs><Event Name="START" Type="Event"/><Event Name="STOP" Type="Event"/></EventInputs>
    <EventOutputs><Event Name="EO" Type="Event"/></EventOutputs>
    <InputVars><VarDeclaration Name="DT" Type="TIME"/></InputVars>
  </InterfaceList>
  <BasicFB/>
</FBType>
````

Datei `tests/fixtures/lib/E_RESTART.fbt`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<FBType Name="E_RESTART" Comment="Start events">
  <InterfaceList>
    <EventOutputs><Event Name="COLD" Type="Event"/><Event Name="WARM" Type="Event"/><Event Name="STOP" Type="Event"/></EventOutputs>
  </InterfaceList>
  <Service/>
</FBType>
````

Datei `tests/fixtures/lib/Composite.fbt`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<FBType Name="Composite" Comment="Ticks &amp; adds">
  <InterfaceList>
    <EventInputs><Event Name="START" Type="Event"/></EventInputs>
    <EventOutputs><Event Name="DONE" Type="Event"/></EventOutputs>
    <InputVars><VarDeclaration Name="VALUE" Type="INT"/></InputVars>
    <OutputVars><VarDeclaration Name="SUM" Type="INT"/></OutputVars>
  </InterfaceList>
  <FBNetwork>
    <FB Name="Tick" Type="Ticker" x="300" y="200"><Parameter Name="DT" Value="T#1s"/></FB>
    <FB Name="Add" Type="Adder" x="2000" y="400"><Parameter Name="IN2" Value="5"/></FB>
    <EventConnections>
      <Connection Source="START" Destination="Tick.START" dx1="100"/>
      <Connection Source="Tick.EO" Destination="Add.REQ" dx1="300"/>
      <Connection Source="Add.CNF" Destination="DONE" dx1="200"/>
    </EventConnections>
    <DataConnections>
      <Connection Source="VALUE" Destination="Add.IN1" dx1="150"/>
      <Connection Source="Add.OUT" Destination="SUM" dx1="100"/>
    </DataConnections>
  </FBNetwork>
</FBType>
````

Datei `tests/fixtures/lib/Typed.sub`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<SubAppType Name="Typed" Comment="Two adders">
  <SubAppInterfaceList>
    <SubAppEventInputs><SubAppEvent Name="REQ" Type="Event"/></SubAppEventInputs>
    <SubAppEventOutputs><SubAppEvent Name="CNF" Type="Event"/></SubAppEventOutputs>
    <InputVars><VarDeclaration Name="A" Type="INT"/></InputVars>
    <OutputVars><VarDeclaration Name="B" Type="INT"/></OutputVars>
  </SubAppInterfaceList>
  <SubAppNetwork>
    <FB Name="First" Type="Adder" x="200" y="100"/>
    <FB Name="Second" Type="Adder" x="1500" y="100"/>
    <EventConnections>
      <Connection Source="REQ" Destination="First.REQ" dx1="100"/>
      <Connection Source="First.CNF" Destination="Second.REQ" dx1="200"/>
      <Connection Source="Second.CNF" Destination="CNF" dx1="100"/>
    </EventConnections>
    <DataConnections>
      <Connection Source="A" Destination="First.IN1" dx1="100"/>
      <Connection Source="First.OUT" Destination="Second.IN1" dx1="200"/>
      <Connection Source="Second.OUT" Destination="B" dx1="100"/>
    </DataConnections>
  </SubAppNetwork>
</SubAppType>
````

Datei `tests/fixtures/lib/MINI_RES.res`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<ResourceType Name="MINI_RES" Comment="Resource with start block">
  <VersionInfo Version="1.0"/>
  <CompilerInfo packageName="mini"/>
  <FBNetwork>
    <FB Name="START" Type="E_RESTART" x="100" y="0"/>
  </FBNetwork>
</ResourceType>
````

Datei `tests/fixtures/lib/MINI_DEV.dev`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<DeviceType Name="MINI_DEV" Comment="Device">
  <VersionInfo Version="1.0"/>
  <CompilerInfo packageName="mini"/>
  <VarDeclaration Name="MGR_ID" Type="WSTRING"/>
  <VarDeclaration Name="PRIO" Type="INT"/>
</DeviceType>
````

Datei `tests/fixtures/Demo.sys`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<System Name="Demo" Comment="Test system">
  <Application Name="Main" Comment="Counting">
    <SubAppNetwork>
      <FB Name="Tick" Type="Ticker" x="700" y="300"><Parameter Name="DT" Value="T#1s"/></FB>
      <FB Name="Add" Type="Adder" x="2000" y="300"><Parameter Name="IN2" Value="5"/></FB>
      <FB Name="Far" Type="Adder" x="3500" y="300"/>
      <FB Name="Loose" Type="Adder" x="3500" y="1500"/>
      <SubApp Name="Inline" x="2000" y="1500">
        <SubAppInterfaceList>
          <SubAppEventInputs><SubAppEvent Name="GO" Type="Event"/></SubAppEventInputs>
          <SubAppEventOutputs><SubAppEvent Name="OK" Type="Event"/></SubAppEventOutputs>
          <InputVars><VarDeclaration Name="X" Type="INT"/></InputVars>
        </SubAppInterfaceList>
        <SubAppNetwork>
          <FB Name="Hidden" Type="Adder" x="0" y="0"/>
          <EventConnections><Connection Source="GO" Destination="Hidden.REQ"/></EventConnections>
        </SubAppNetwork>
      </SubApp>
      <EventConnections>
        <Connection Source="Tick.EO" Destination="Add.REQ" dx1="300"/>
        <Connection Source="Add.CNF" Destination="Far.REQ" dx1="300"/>
        <Connection Source="Add.CNF" Destination="Inline.GO" dx1="300" dx2="300" dy="700"/>
        <Connection Source="Far.CNF" Destination="Loose.REQ" dx1="300" dx2="300" dy="700"/>
      </EventConnections>
      <DataConnections>
        <Connection Source="Add.OUT" Destination="Far.IN1" dx1="200"/>
      </DataConnections>
    </SubAppNetwork>
  </Application>
  <Application Name="Second">
    <SubAppNetwork>
      <FB Name="Tick" Type="Ticker" x="700" y="1500"/>
    </SubAppNetwork>
  </Application>
  <Device Name="PLC" Type="mini::MINI_DEV" x="500" y="1000">
    <Parameter Name="MGR_ID" Value="&quot;localhost:61499&quot;"/>
    <Parameter Name="EXTRA" Value="&quot;x&quot;"/>
    <Attribute Name="Color" Value="255,128,0"/>
    <Resource Name="RES1" Type="mini::MINI_RES" Comment="First">
      <FBNetwork>
        <FB Name="Tick" Type="Ticker" x="700" y="900"/>
        <EventConnections>
          <Connection Source="START.COLD" Destination="Main.Tick.START" dx1="100"/>
          <Connection Source="START.WARM" Destination="Tick.START" dx1="100"/>
        </EventConnections>
      </FBNetwork>
    </Resource>
    <Resource Name="RES2" Type="mini::MINI_RES"><FBNetwork/></Resource>
  </Device>
  <Device Name="Panel" Type="mini::MINI_DEV" x="6000" y="100">
    <Attribute Name="Color" Value="0,200,255"/>
    <Resource Name="RES" Type="mini::MINI_RES"><FBNetwork/></Resource>
  </Device>
  <Mapping From="Main.Tick" To="PLC.RES1"/>
  <Mapping From="Main.Add" To="PLC.RES1.Main.Add"/>
  <Mapping From="Main.Inline" To="PLC.RES1"/>
  <Mapping From="Main.Far" To="Panel.RES"/>
  <Mapping From="Second.Tick" To="PLC.RES1"/>
  <Segment Name="Net" Type="mini::Ethernet" x="600" y="300" dx1="2000">
    <Attribute Name="Color" Value="120,210,145"/>
  </Segment>
  <Link SegmentName="Net" CommResource="PLC"/>
  <Link SegmentName="Net" CommResource="Panel"/>
</System>
````

- [ ] **Step 3: Testhelfer und Tests anlegen**

Patch `.gitignore`:

````diff
--- a/.gitignore
+++ b/.gitignore
@@ -14,3 +14,6 @@
 
 # Node.js (if used)
 node_modules/
+
+# Node
+node_modules/
````

Datei `tests/common.py`:

````python
"""Shared helpers: run the Python and the JavaScript converter on the same input."""
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

TESTS = Path(__file__).parent
ROOT = TESTS.parent
FIXTURES = TESTS / "fixtures"
LIB = FIXTURES / "lib"
sys.path.insert(0, str(ROOT))

import iec61499_network_to_svg as net  # noqa: E402

net.PILLOW_AVAILABLE = False  # fixed character width: same layout on every machine and in Node

SVG = "{http://www.w3.org/2000/svg}"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def js_available() -> bool:
    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "require('jsdom')"], cwd=ROOT, capture_output=True).returncode == 0


JS_AVAILABLE = js_available()


def run_js(tool: str, xml: str, lib: Path = LIB, **options) -> dict:
    library = {}
    if lib:
        library = {f.stem: f.read_text(encoding="utf-8") for f in lib.iterdir() if f.suffix in (".fbt", ".sub", ".adp")}
    job = {"tool": tool, "xml": xml, "lib": str(lib) if lib else None, "library": library, "options": options}
    done = subprocess.run(["node", str(TESTS / "run_js.js")], input=json.dumps(job), capture_output=True,
                          text=True, encoding="utf-8", cwd=ROOT)
    if done.returncode:
        raise RuntimeError(done.stderr)
    return json.loads(done.stdout)


class PythonConverter:
    language = "py"

    def network(self, xml: str) -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.fbt"
            path.write_text(xml, encoding="utf-8")
            return net.convert_network_to_svg(str(path), type_lib=[str(LIB)], settings=net.BlockSizeSettings())

    def system(self, xml: str, lib: Path = LIB, **options) -> dict:
        """Return {(view, name): svg}; warnings are kept in self.warnings."""
        import iec61499_system_to_svg as system
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            views = system.convert_system_to_svgs(xml, [str(lib)] if lib else [], settings=net.BlockSizeSettings(), **options)
        self.warnings = err.getvalue()
        return {(v.view, v.name): v.svg for v in views}


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class JsConverter:
    language = "js"

    def _run(self, *args, **kwargs):
        done = run_js(*args, **kwargs)
        self.warnings = "\n".join(done["warnings"])
        if done["error"]:
            raise ValueError(done["error"])
        return done["result"]

    def network(self, xml: str) -> str:
        return self._run("network", xml)

    def system(self, xml: str, lib: Path = LIB, **options) -> dict:
        return {(v["view"], v["name"]): v["svg"] for v in self._run("system", xml, lib, **options)}


def by_class(svg: str, name: str) -> list:
    return [e for e in ET.fromstring(svg).iter() if e.get("class") == name]


def instance_ids(svg: str) -> list:
    return [e.get("id")[3:] for e in ET.fromstring(svg).iter(SVG + "g") if e.get("id", "").startswith("fb_")]


def element(svg: str, element_id: str) -> ET.Element:
    return next(e for e in ET.fromstring(svg).iter() if e.get("id") == element_id)


def texts(svg: str) -> list:
    return ["".join(e.itertext()) for e in ET.fromstring(svg).iter(SVG + "text")]


def connection_lines(svg: str) -> list:
    """Return the points of every connection; double lines count once."""
    lines = []
    for e in element(svg, "connections").iter(SVG + "polyline"):
        points = [tuple(map(float, p.split(","))) for p in e.get("points").split()]
        if points not in lines:
            lines.append(points)
    return lines


def frame(svg: str) -> tuple:
    """Return left, top (below the header), right, bottom of the drawing area."""
    rects = ET.fromstring(svg).findall(SVG + "rect")
    border = next(r for r in rects if r.get("stroke-width") == "2")
    x, y, w, h = (float(border.get(k)) for k in ("x", "y", "width", "height"))
    return x, y + 25, x + w, y + h


def block_box(svg: str, name: str) -> tuple:
    """Return x, y, width, height of an FB block."""
    group = element(svg, f"fb_{name}")
    x, y = map(float, re.findall(r"-?[\d.]+", group.get("transform")))
    d = group.find(SVG + "path").get("d")
    width = float(re.search(r"0 0 1 (-?[\d.]+) 3", d).group(1))
    height = float(re.findall(r"A 3 3 0 0 1 [\d.]+ ([\d.]+)", d)[3])
    return x, y, width, height
````

Datei `tests/run_js.js`:

````javascript
// Test bridge: reads {tool, xml, lib, options} as JSON from stdin and prints the result as JSON.
const path = require('path');
const { JSDOM } = require('jsdom');
global.DOMParser = new JSDOM().window.DOMParser;
const root = path.join(__dirname, '..');
const net = require(path.join(root, 'iec61499_network_to_svg.js'));

const job = JSON.parse(require('fs').readFileSync(0, 'utf-8'));
const warnings = [];
console.warn = message => warnings.push(message);
const library = net.loadTypeLibraryFromDisk ? net.loadTypeLibraryFromDisk(job.lib ? [job.lib] : [], job.lib || __dirname)
    : { typeLibXmls: job.library };
const options = { ...library, ...job.options, settings: new net.BlockSizeSettings() };
let result, error = null;
try {
    result = job.tool === 'network'
        ? net.convertNetworkToSvg(job.xml, options)
        : require(path.join(root, 'iec61499_system_to_svg.js')).convertSystemToSvgs(job.xml, options);
} catch (e) {
    error = e.message;
}
process.stdout.write(JSON.stringify({ result, error, warnings }));
````

Datei `tests/test_network_blocks.py`:

````python
"""Block geometry and type icons."""
import unittest

from common import JsConverter, PythonConverter, SVG, block_box, element, read


class BlockChecks:
    def test_block_without_data_ports_has_a_body(self):
        boot = '<FB Name="Boot" Type="E_RESTART" x="300" y="1500"/>'
        svg = self.network(read("lib/Composite.fbt").replace("<EventConnections>", boot + "<EventConnections>"))
        self.assertEqual(block_box(svg, "Boot")[3], (3 + 1) * 17 + 4 + 10)

    def test_type_icon_letter_is_centered_without_text_anchor(self):
        group = element(self.network(read("lib/Composite.fbt")), "fb_Tick")
        letter = next(t for t in group.iter(SVG + "text") if t.text == "B")
        self.assertIsNone(letter.get("text-anchor"))
        name = next(t for t in group.iter(SVG + "text") if t.text == "Ticker")
        icon_left = float(name.get("x")) - 2 - 16
        self.assertAlmostEqual(float(letter.get("x")) + 6.03 / 2, icon_left + 8, delta=0.02)


class PythonBlocks(BlockChecks, PythonConverter, unittest.TestCase):
    pass


class JsBlocks(BlockChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()
````

Datei `tests/test_network_regression.py`:

````python
"""Composite and SubApp views must not change as long as no line leaves the frame.

The references are SHA-256 sums of the SVG text, so no graphics are stored.
"""
import hashlib
import json
import sys
import unittest

from common import FIXTURES, JsConverter, PythonConverter, read

NAMES = ("Composite.fbt", "Typed.sub")
REFERENCES = FIXTURES / "network_references.json"


def checksum(converter, name: str) -> str:
    return hashlib.sha256(converter.network(read(f"lib/{name}")).encode("utf-8")).hexdigest()


class RegressionChecks:
    def test_output_is_byte_identical(self):
        references = json.loads(REFERENCES.read_text(encoding="utf-8"))
        for name in NAMES:
            with self.subTest(name):
                self.assertEqual(checksum(self, name), references[f"{name}.{self.language}"])


class PythonRegression(RegressionChecks, PythonConverter, unittest.TestCase):
    pass


class JsRegression(RegressionChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    if "--write" in sys.argv:  # only on purpose: replaces the references
        sums = {f"{name}.{c.language}": checksum(c, name) for c in (PythonConverter(), JsConverter()) for name in NAMES}
        REFERENCES.write_text(json.dumps(sums, indent=2) + "\n", encoding="utf-8")
    else:
        unittest.main()
````

- [ ] **Step 4: Blocktests ausführen**

```bash
python3 tests/test_network_blocks.py -v
```

Erwartet: 4 Tests, `OK`, keiner übersprungen. Dass sie den Fehler finden, zeigt `git stash push iec61499_network_to_svg.py iec61499_network_to_svg.js`, erneuter Lauf (4 Fehler), `git stash pop`.

- [ ] **Step 5: Referenzen erzeugen und prüfen**

Die Referenzen entstehen **vor** dem Umbau in Task 2 und werden danach nicht mehr neu geschrieben.

```bash
python3 tests/test_network_regression.py --write
```

Erwartet: vier Prüfsummen in `tests/fixtures/network_references.json`

```bash
python3 tests/test_network_regression.py -v
```

Erwartet: 2 Tests, `OK`

- [ ] **Step 6: Commit**

```bash
git add .gitignore iec61499_network_to_svg.py iec61499_network_to_svg.js iec61499_to_svg.py iec61499_to_svg.js tests
```

```bash
git commit -m "Center type icons, enlarge empty block bodies, add tests" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
```

---

### Task 2: Netzwerk-Konverter vorbereiten

**Files:**
- Modify: `iec61499_network_to_svg.py`, `iec61499_network_to_svg.js`, `test_iec61499_network_to_svg.html`
- Test: `tests/test_network_frame.py`

**Interfaces:**
- Consumes: Testhelfer aus Task 1.
- Produces (Python): `render_network_model(model, resolver, settings, show_shadow=True, show_grid=False) -> str`; `FBInstance.display_name`, `.mapping_color`, `.is_type_fb`, `.interface_fixed`, `.port_links`, `.label`; `NetworkModel.extra_svg`; `NetworkLayoutEngine.fit_header_text(model)`. `root_type` `"Application"` und `"Resource"` schalten den allseitig wachsenden Rahmen ein.
- Produces (JS): `renderNetworkModel(model, resolver, options)`; `displayName`, `mappingColor`, `isTypeFb`, `interfaceFixed`, `portLinks`, `label`; `extraSvg`; `fitHeaderText(model)`; `loadTypeLibraryFromDisk(typeLibPaths, inputDir) -> {typeLibXmls, systemTypeXmls}`; zusätzlich exportiert `_formatParameterValue`, `_xmlEscape`.

- [ ] **Step 1: Fehlschlagenden Test schreiben**

Datei `tests/test_network_frame.py`:

````python
"""The network converter rejects systems and keeps lines inside the frame."""
import unittest

from common import JsConverter, PythonConverter, connection_lines, frame, read


class NetworkChecks:
    def test_system_file_names_the_new_script(self):
        with self.assertRaisesRegex(ValueError, "iec61499_system_to_svg"):
            self.network(read("Demo.sys"))

    def test_frame_grows_vertically_around_lines(self):
        route = 'Destination="Add.REQ" dx1="300"'
        for dy in ("-4000", "6000"):
            with self.subTest(dy=dy):
                xml = read("lib/Composite.fbt")
                self.assertIn(route, xml)
                svg = self.network(xml.replace(route, f'{route} dx2="300" dy="{dy}"'))
                left, top, right, bottom = frame(svg)
                ys = [y for line in connection_lines(svg) for _, y in line]
                self.assertGreaterEqual(min(ys), top + 19.9)
                self.assertLessEqual(max(ys), bottom - 19.9)


class PythonNetwork(NetworkChecks, PythonConverter, unittest.TestCase):
    pass


class JsNetwork(NetworkChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()
````

- [ ] **Step 2: Test ausführen**

```bash
python3 tests/test_network_frame.py
```

Erwartet: `FAILED`: `.sys` wird noch angenommen und Linien ragen über den Rahmen

- [ ] **Step 3: Python ändern**

Patch `iec61499_network_to_svg.py`:

````diff
--- a/iec61499_network_to_svg.py
+++ b/iec61499_network_to_svg.py
@@ -2,7 +2,7 @@
 """
 IEC 61499 Function Block Network to SVG Converter
 
-Renders the internal network of composite FBs, SubApps, and Systems as SVG
+Renders the internal network of composite FBs and SubApps as SVG
 diagrams in the style of 4diac IDE's network view.
 
 Shows FB instances as boxes with event/data/adapter connections routed between them.
@@ -174,6 +174,17 @@
     adapter_section_height: float = 0
     port_positions: Dict[str, Tuple[float, float]] = field(default_factory=dict)
 
+    # Set by the system converter only
+    display_name: str = ""       # label, when name is an internal key such as "App/FB"
+    mapping_color: str = ""      # device color; draws the mapping bar
+    is_type_fb: bool = False     # FB owned by the resource type; draws the lock
+    interface_fixed: bool = False  # ports already set, skip type resolution
+    port_links: Dict[str, List[str]] = field(default_factory=dict)  # port -> remote endpoints
+
+    @property
+    def label(self) -> str:
+        return self.display_name or self.name
+
 
 @dataclass
 class Connection:
@@ -202,7 +213,7 @@
     """Complete network model."""
     name: str = ""
     comment: str = ""
-    root_type: str = ""          # "SubAppType", "FBType", "System"
+    root_type: str = ""          # "SubAppType", "FBType", "Application", "Resource", "SystemConfiguration"
     instances: List[FBInstance] = field(default_factory=list)
     connections: List[Connection] = field(default_factory=list)
     interface_ports: List[InterfacePort] = field(default_factory=list)
@@ -217,6 +228,7 @@
     # Canvas-to-pixel mapping (set by layout engine)
     canvas_origin_x: float = 0   # pixel x corresponding to canvas x=0
     canvas_origin_y: float = 0   # pixel y corresponding to canvas y=0
+    extra_svg: str = ""          # pre-rendered content drawn inside the frame
 
 
 # ===========================================================================
@@ -239,7 +251,7 @@
         elif root.tag == "FBType":
             return self._parse_fb_type(root)
         elif root.tag == "System":
-            return self._parse_system(root)
+            raise ValueError("System files are handled by iec61499_system_to_svg.py")
         else:
             raise ValueError(f"Unknown root element: {root.tag}")
 
@@ -285,22 +297,6 @@
         network = fb_network if fb_network is not None else comp_fb
         if network is not None:
             self._parse_network_contents(network, model)
-
-        return model
-
-    def _parse_system(self, root: ET.Element) -> NetworkModel:
-        """Parse a System file."""
-        model = NetworkModel(
-            name=root.get("Name", "Unknown"),
-            comment=root.get("Comment", ""),
-            root_type="System"
-        )
-
-        # Systems have Application elements containing SubAppNetwork
-        for app in root.findall("Application"):
-            network = app.find("SubAppNetwork")
-            if network is not None:
-                self._parse_network_contents(network, model)
 
         return model
 
@@ -547,6 +543,8 @@
         self._build_file_index()
 
         for inst in model.instances:
+            if inst.interface_fixed:
+                continue
             if inst.is_adapter:
                 self._resolve_adapter_instance(inst, model)
             else:
@@ -861,6 +859,9 @@
     MARGIN = 60           # Margin around the diagram for interface ports
     EMPTY_BODY_EXTRA = 10  # extra height of the lower part when it has no ports
     SCALE = 0.15          # 4diac canvas units → SVG pixels (lineHeight/100 = 15/100)
+    MAPPING_BAR_HEIGHT = 7
+    FRAME_CLEARANCE = 20  # minimum distance between content and frame
+    SYSTEM_VIEWS = ("Application", "Resource")
 
     def __init__(self, settings: BlockSizeSettings = None):
         self.settings = settings or BlockSizeSettings()
@@ -942,6 +943,9 @@
 
         # Compute header and outer border
         self._compute_header_and_border(model)
+        self._fit_border_to_content(model)
+        if model.root_type in self.SYSTEM_VIEWS:
+            self.fit_header_text(model)
 
     def _size_instance(self, inst: FBInstance):
         """Calculate block dimensions for an instance."""
@@ -963,6 +967,8 @@
         # (marginHeight=1 per section, verticalSpacing=-1 between sections).
         port_rows = num_event_rows + num_data_rows + num_adapter_rows
         inst.block_height = (port_rows + 1) * self.PORT_ROW_HEIGHT + self.BLOCK_MARGIN_PX + 2  # +2 bottom padding
+        if inst.mapping_color:
+            inst.block_height += self.MAPPING_BAR_HEIGHT
 
         inst.event_section_height = num_event_rows * self.PORT_ROW_HEIGHT + 4  # +2 top + 2 bottom padding
         inst.data_section_height = (num_data_rows * self.PORT_ROW_HEIGHT + 1) if num_data_rows > 0 else 0  # +1 top padding
@@ -1009,7 +1015,9 @@
         inst.block_width = max(name_section_width, ports_width)
 
         # Figure width includes the instance name label (may be wider than block)
-        instance_name_width = self._measure_text(inst.name, italic=False) + 4  # small padding
+        instance_name_width = self._measure_text(inst.label, italic=False) + 4  # small padding
+        if inst.is_type_fb:
+            instance_name_width += 2 * 14  # lock icon; doubled because the name stays centered
         inst.figure_width = max(instance_name_width, inst.block_width)
 
         inst.name_section_top = inst.event_section_height
@@ -1325,6 +1333,9 @@
             all_y.extend([sy, sy + sh])
 
         if not all_x:
+            if model.root_type in self.SYSTEM_VIEWS:
+                model.header_rect = (0, 0, 1112, HEADER_HEIGHT)
+                model.outer_border_rect = (0, 0, 1112, 574)
             return
 
         content_left = min(all_x)
@@ -1413,6 +1424,74 @@
         for i, port in enumerate(outputs):
             port.render_y = header_bottom + label_top_pad + i * sidebar_row_h
 
+
+    def fit_header_text(self, model: NetworkModel):
+        """Shorten the header text so that it stays inside the frame."""
+        available = model.header_rect[2] - 10
+        text = model.comment
+        while text and self._measure_text(text) * 1.1 > available:  # 1.1: bold
+            text = text[:-1]
+        if text != model.comment:
+            model.comment = text[:-1] + "…"
+
+    def _fit_border_to_content(self, model: NetworkModel):
+        """Extend the frame where connections or labels would cross it.
+
+        Nothing is moved. Composite and SubApp views only grow vertically and
+        only when a line really crosses the frame, because their sidebars are
+        tied to the left and right edges.
+        """
+        if not model.outer_border_rect or not model.instances:
+            return
+        system_view = model.root_type in self.SYSTEM_VIEWS
+        xs, ys = [], []
+
+        router = ConnectionRouter()
+        instance_map = {inst.name: inst for inst in model.instances}
+        interface_map = {ip.name: ip for ip in model.interface_ports}
+        for conn in model.connections:
+            for px, py in router.route(conn, model, instance_map, interface_map):
+                xs.append(px)
+                ys.append(py)
+
+        if system_view:
+            for inst in model.instances:
+                center = inst.render_x + inst.block_width / 2
+                xs.extend([center - inst.figure_width / 2, center + inst.figure_width / 2])
+                types = {p.name: p.port_type for p in inst.data_inputs}
+                types.update({p.name: "Event" for p in inst.event_inputs})
+                for name, value in inst.parameters.items():
+                    if name in types:
+                        text = _truncate_label(_format_parameter_value(value, types[name]),
+                                               self.settings.max_value_label_size)
+                        xs.append(inst.render_x - 3 - self._measure_text(text))
+                for name in inst.port_links:
+                    if name in inst.port_positions:
+                        px, _ = inst.port_positions[name]
+                        xs.append(px - 20 if px == inst.render_x else px + 17)
+        if not ys:
+            ys = [inst.render_y for inst in model.instances]
+
+        trigger = self.FRAME_CLEARANCE if system_view else 0
+        x, y, w, h = model.outer_border_rect
+        header_h = model.header_rect[3]
+        left, right, top, bottom = x, x + w, y + header_h, y + h
+        if min(ys) < top + trigger:
+            top = min(ys) - self.FRAME_CLEARANCE
+        if max(ys) > bottom - trigger:
+            bottom = max(ys) + self.FRAME_CLEARANCE
+        if system_view:
+            left = min(left, min(xs) - self.FRAME_CLEARANCE)
+            right = max(right, max(xs) + self.FRAME_CLEARANCE)
+
+        model.header_rect = (left, top - header_h, right - left, header_h)
+        model.outer_border_rect = (left, top - header_h, right - left, bottom - top + header_h)
+        if model.input_sidebar_rect:
+            sx, _, sw, _ = model.input_sidebar_rect
+            model.input_sidebar_rect = (sx, top, sw, bottom - top)
+        if model.output_sidebar_rect:
+            sx, _, sw, _ = model.output_sidebar_rect
+            model.output_sidebar_rect = (sx, top, sw, bottom - top)
 
     def get_diagram_bounds(self, model: NetworkModel) -> Tuple[float, float, float, float]:
         """Get the bounding box of the entire diagram (min_x, min_y, max_x, max_y)."""
@@ -2030,6 +2109,9 @@
             parts.append(self._render_instance(inst))
         parts.append('  </g>')
 
+        if model.extra_svg:
+            parts.append(model.extra_svg)
+
         parts.append('</svg>')
         return "\n".join(parts)
 
@@ -2063,10 +2145,12 @@
         x = inst.render_x
         y = inst.render_y
 
-        parts.append(f'    <g id="fb_{inst.name}" transform="translate({x:.1f}, {y:.1f})">')
+        parts.append(f'    <g id="fb_{inst.name.replace('/', '.')}" transform="translate({x:.1f}, {y:.1f})">')
 
         # Block outline
         parts.append(self._render_block_outline(inst))
+        if inst.mapping_color:
+            parts.append(self._render_mapping_bar(inst))
 
         # Name section
         parts.append(self._render_name_section(inst))
@@ -2085,6 +2169,10 @@
 
         # Instance name above the block
         parts.append(self._render_instance_label(inst))
+        if inst.is_type_fb:
+            parts.append(self._render_lock(inst))
+        for port_name, targets in inst.port_links.items():
+            parts.append(self._render_port_link(inst, port_name, targets))
 
         parts.append('    </g>')
         return "\n".join(parts)
@@ -2267,7 +2355,38 @@
         return f'''      <!-- Instance Name -->
       <text x="{label_x}" y="{label_y}"
             font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
-            fill="#000000" text-anchor="middle">{inst.name}</text>'''
+            fill="#000000" text-anchor="middle">{inst.label}</text>'''
+
+    def _render_mapping_bar(self, inst: FBInstance) -> str:
+        """Bar in the device color along the bottom edge of a mapped block."""
+        i, r = 0.75, 2.25  # stay inside the 1.5px block outline
+        top = inst.block_height - 7
+        right, bottom = inst.block_width - i, inst.block_height - i
+        return (f'      <path class="mapping-bar" d="M {i} {top:.1f} L {right:.2f} {top:.1f}'
+                f' L {right:.2f} {bottom - r:.2f} A {r} {r} 0 0 1 {right - r:.2f} {bottom:.2f}'
+                f' L {i + r} {bottom:.2f} A {r} {r} 0 0 1 {i} {bottom - r:.2f} Z"'
+                f' fill="{inst.mapping_color}"/>')
+
+    def _render_lock(self, inst: FBInstance) -> str:
+        """Lock left of the instance name: the FB belongs to the resource type."""
+        x = inst.block_width / 2 - self._measure_text(inst.label) / 2 - 12
+        return (f'      <g class="type-lock" transform="translate({x:.1f}, -15)">'
+                f'<path d="M 2 5 V 3.5 A 2.5 2.5 0 0 1 7 3.5 V 5" fill="none" stroke="#8A8A8A" stroke-width="1.3"/>'
+                f'<rect x="0.5" y="5" width="8" height="6" rx="1" fill="#E3B341" stroke="#9A7420" stroke-width="0.7"/></g>')
+
+    def _render_port_link(self, inst: FBInstance, port_name: str, targets: List[str]) -> str:
+        """Chain icon at a port whose connection leads to another resource."""
+        if port_name not in inst.port_positions:
+            return ""
+        px, py = inst.port_positions[port_name]
+        x = -20 if px == inst.render_x else inst.block_width + 1
+        y = py - inst.render_y - 8
+        title = _xml_escape("\n".join(targets))
+        return (f'      <g class="port-link" transform="translate({x:.1f}, {y:.1f})"><title>{title}</title>'
+                f'<rect width="16" height="16" fill="#FFFFFF" fill-opacity="0"/>'
+                f'<g fill="none" stroke="#4A6FA5" stroke-width="1.6">'
+                f'<rect x="1.5" y="5.5" width="7.5" height="5" rx="2.5"/>'
+                f'<rect x="7" y="5.5" width="7.5" height="5" rx="2.5"/></g></g>')
 
     def _render_event_ports(self, inst: FBInstance) -> str:
         parts = []
@@ -2675,6 +2794,16 @@
 # High-Level API
 # ===========================================================================
 
+def render_network_model(model: NetworkModel, resolver: TypeResolver, settings: BlockSizeSettings,
+                         show_shadow: bool = True, show_grid: bool = False) -> str:
+    """Resolve types, lay out and render an already parsed network."""
+    resolver.resolve(model)
+    layout = NetworkLayoutEngine(settings=settings)
+    layout.layout(model)
+    renderer = NetworkSVGRenderer(show_shadow=show_shadow, show_grid=show_grid, settings=settings)
+    return renderer.render(model, layout)
+
+
 def convert_network_to_svg(xml_source, output_path: str = None,
                            type_lib = None,
                            show_shadow: bool = True,
@@ -2712,16 +2841,7 @@
         if input_dir not in type_lib_paths:
             type_lib_paths.append(input_dir)
 
-    resolver = TypeResolver(type_lib_paths)
-    resolver.resolve(model)
-
-    # Layout
-    layout = NetworkLayoutEngine(settings=settings)
-    layout.layout(model)
-
-    # Render
-    renderer = NetworkSVGRenderer(show_shadow=show_shadow, show_grid=show_grid, settings=settings)
-    svg = renderer.render(model, layout)
+    svg = render_network_model(model, TypeResolver(type_lib_paths), settings, show_shadow, show_grid)
 
     # Write output
     if output_path:
@@ -2784,7 +2904,7 @@
     parser = argparse.ArgumentParser(
         description="Convert IEC 61499 Function Block Network to SVG (4diac network view style)"
     )
-    parser.add_argument("input", help="Input .fbt/.sub/.sys file or directory")
+    parser.add_argument("input", help="Input .fbt/.sub file or directory")
     parser.add_argument("-o", "--output", help="Output SVG file or directory")
     parser.add_argument("--type-lib", action="append", default=[], help="Type library root directory (can be specified multiple times)")
     parser.add_argument("--stdout", action="store_true", help="Print SVG to stdout")
````

- [ ] **Step 4: JavaScript und Testseite ändern**

Patch `iec61499_network_to_svg.js`:

````diff
--- a/iec61499_network_to_svg.js
+++ b/iec61499_network_to_svg.js
@@ -1,7 +1,7 @@
 /**
  * IEC 61499 Function Block Network to SVG Converter
  *
- * Renders the internal network of composite FBs, SubApps, and Systems as SVG
+ * Renders the internal network of composite FBs and SubApps as SVG
  * diagrams in the style of 4diac IDE's network view.
  *
  * Usage (Node.js):
@@ -134,6 +134,16 @@
         this.adapterSectionTop = 0;
         this.adapterSectionHeight = 0;
         this.portPositions = {};
+        // Set by the system converter only
+        this.displayName = "";        // label, when name is an internal key such as "App/FB"
+        this.mappingColor = "";       // device color; draws the mapping bar
+        this.isTypeFb = false;        // FB owned by the resource type; draws the lock
+        this.interfaceFixed = false;  // ports already set, skip type resolution
+        this.portLinks = {};          // port -> remote endpoints
+    }
+
+    get label() {
+        return this.displayName || this.name;
     }
 }
 
@@ -178,6 +188,7 @@
         // Canvas-to-pixel mapping (set by layout engine)
         this.canvasOriginX = 0;   // pixel x corresponding to canvas x=0
         this.canvasOriginY = 0;   // pixel y corresponding to canvas y=0
+        this.extraSvg = "";       // pre-rendered content drawn inside the frame
     }
 }
 
@@ -196,7 +207,7 @@
         } else if (root.tagName === "FBType") {
             return this._parseFBType(root);
         } else if (root.tagName === "System") {
-            return this._parseSystem(root);
+            throw new Error("System files are handled by iec61499_system_to_svg.js");
         } else {
             throw new Error(`Unknown root element: ${root.tagName}`);
         }
@@ -234,20 +245,6 @@
 
         const network = fbNetwork || compFB;
         if (network) this._parseNetworkContents(network, model);
-
-        return model;
-    }
-
-    _parseSystem(root) {
-        const model = new NetworkModel();
-        model.name = root.getAttribute("Name") || "Unknown";
-        model.comment = root.getAttribute("Comment") || "";
-        model.rootType = "System";
-
-        for (const app of root.querySelectorAll("Application")) {
-            const network = app.querySelector("SubAppNetwork");
-            if (network) this._parseNetworkContents(network, model);
-        }
 
         return model;
     }
@@ -420,14 +417,14 @@
             );
             inst.isSubapp = true;
             inst.fbType = "SubApp";
-            for (const param of sub.querySelectorAll("Parameter")) {
+            for (const param of sub.querySelectorAll(":scope > Parameter")) {
                 inst.parameters[param.getAttribute("Name") || ""] = param.getAttribute("Value") || "";
             }
             model.instances.push(inst);
         }
 
         // Connections
-        for (const ec of network.querySelectorAll("EventConnections")) {
+        for (const ec of network.querySelectorAll(":scope > EventConnections")) {
             for (const conn of ec.querySelectorAll("Connection")) {
                 model.connections.push(new Connection(
                     conn.getAttribute("Source") || "",
@@ -440,7 +437,7 @@
             }
         }
 
-        for (const dc of network.querySelectorAll("DataConnections")) {
+        for (const dc of network.querySelectorAll(":scope > DataConnections")) {
             for (const conn of dc.querySelectorAll("Connection")) {
                 model.connections.push(new Connection(
                     conn.getAttribute("Source") || "",
@@ -453,7 +450,7 @@
             }
         }
 
-        for (const ac of network.querySelectorAll("AdapterConnections")) {
+        for (const ac of network.querySelectorAll(":scope > AdapterConnections")) {
             for (const conn of ac.querySelectorAll("Connection")) {
                 model.connections.push(new Connection(
                     conn.getAttribute("Source") || "",
@@ -481,6 +478,7 @@
 
     resolve(model) {
         for (const inst of model.instances) {
+            if (inst.interfaceFixed) continue;
             if (inst.isAdapter) {
                 this._resolveAdapterInstance(inst, model);
             } else {
@@ -765,6 +763,9 @@
         this.MARGIN = 60;  // Margin around the diagram for interface ports
         this.EMPTY_BODY_EXTRA = 10;  // extra height of the lower part when it has no ports
         this.SCALE = 0.15;  // 4diac canvas units → SVG pixels (lineHeight/100 = 15/100)
+        this.MAPPING_BAR_HEIGHT = 7;
+        this.FRAME_CLEARANCE = 20;  // minimum distance between content and frame
+        this.SYSTEM_VIEWS = ["Application", "Resource"];
         this.settings = settings || new BlockSizeSettings();
 
         // Canvas for text measurement (browser only)
@@ -793,6 +794,8 @@
         for (const inst of model.instances) this._computePortPositions(inst);
         this._positionInterfacePorts(model);
         this._computeHeaderAndBorder(model);
+        this._fitBorderToContent(model);
+        if (this.SYSTEM_VIEWS.includes(model.rootType)) this.fitHeaderText(model);
     }
 
     _sizeInstance(inst) {
@@ -817,6 +820,7 @@
 
         const portRows = numEventRows + numDataRows + numAdapterRows;
         inst.blockHeight = (portRows + 1) * this.PORT_ROW_HEIGHT + this.BLOCK_MARGIN_PX + 2;  // +2 bottom padding
+        if (inst.mappingColor) inst.blockHeight += this.MAPPING_BAR_HEIGHT;
         if (numDataRows + numAdapterRows === 0) inst.blockHeight += this.EMPTY_BODY_EXTRA;
 
         let shortType = inst.typeName.includes("::") ? inst.typeName.split("::").pop() : inst.typeName;
@@ -855,7 +859,8 @@
         inst.blockWidth = Math.max(typeSectionW, portsWidth);
 
         // Figure width includes the instance name label (may be wider than block)
-        const instanceNameWidth = this._measureText(inst.name, false) + 4;
+        let instanceNameWidth = this._measureText(inst.label, false) + 4;
+        if (inst.isTypeFb) instanceNameWidth += 2 * 14;  // lock icon; doubled because the name stays centered
         inst.figureWidth = Math.max(instanceNameWidth, inst.blockWidth);
 
         inst.nameSectionTop = inst.eventSectionHeight;
@@ -1136,7 +1141,13 @@
             allY.push(r.y, r.y + r.h);
         }
 
-        if (allX.length === 0) return;
+        if (allX.length === 0) {
+            if (this.SYSTEM_VIEWS.includes(model.rootType)) {
+                model.headerRect = { x: 0, y: 0, w: 1112, h: HEADER_HEIGHT };
+                model.outerBorderRect = { x: 0, y: 0, w: 1112, h: 574 };
+            }
+            return;
+        }
 
         const contentLeft = Math.min(...allX);
         let contentRight = Math.max(...allX);
@@ -1227,6 +1238,81 @@
         outputs2.forEach((port, i) => {
             port.renderY = headerBottom + labelTopPad + i * sidebarRowH2;
         });
+    }
+
+    // Shorten the header text so that it stays inside the frame.
+    fitHeaderText(model) {
+        const available = model.headerRect.w - 10;
+        let text = model.comment;
+        while (text && this._measureText(text) * 1.1 > available) text = text.slice(0, -1);  // 1.1: bold
+        if (text !== model.comment) model.comment = text.slice(0, -1) + "\u2026";
+    }
+
+    // Extend the frame where connections or labels would cross it. Nothing is
+    // moved. Composite and SubApp views only grow vertically and only when a
+    // line really crosses the frame, because their sidebars are tied to the
+    // left and right edges.
+    _fitBorderToContent(model) {
+        if (!model.outerBorderRect || model.instances.length === 0) return;
+        const systemView = this.SYSTEM_VIEWS.includes(model.rootType);
+        const xs = [];
+        let ys = [];
+
+        const router = new ConnectionRouter();
+        const instanceMap = {};
+        for (const inst of model.instances) instanceMap[inst.name] = inst;
+        const interfaceMap = {};
+        for (const ip of model.interfacePorts) interfaceMap[ip.name] = ip;
+        for (const conn of model.connections) {
+            for (const [px, py] of router.route(conn, model, instanceMap, interfaceMap)) {
+                xs.push(px);
+                ys.push(py);
+            }
+        }
+
+        if (systemView) {
+            for (const inst of model.instances) {
+                const center = inst.renderX + inst.blockWidth / 2;
+                xs.push(center - inst.figureWidth / 2, center + inst.figureWidth / 2);
+                const types = {};
+                for (const p of inst.dataInputs) types[p.name] = p.portType;
+                for (const p of inst.eventInputs) types[p.name] = "Event";
+                for (const [name, value] of Object.entries(inst.parameters)) {
+                    if (name in types) {
+                        const text = _truncateLabel(_formatParameterValue(value, types[name]), this.settings.maxValueLabelSize);
+                        xs.push(inst.renderX - 3 - this._measureText(text));
+                    }
+                }
+                for (const name of Object.keys(inst.portLinks)) {
+                    if (name in inst.portPositions) {
+                        const px = inst.portPositions[name][0];
+                        xs.push(px === inst.renderX ? px - 20 : px + 17);
+                    }
+                }
+            }
+        }
+        if (ys.length === 0) ys = model.instances.map(i => i.renderY);
+
+        const trigger = systemView ? this.FRAME_CLEARANCE : 0;
+        const r = model.outerBorderRect;
+        const headerH = model.headerRect.h;
+        let left = r.x, right = r.x + r.w, top = r.y + headerH, bottom = r.y + r.h;
+        const minY = Math.min(...ys), maxY = Math.max(...ys);
+        if (minY < top + trigger) top = minY - this.FRAME_CLEARANCE;
+        if (maxY > bottom - trigger) bottom = maxY + this.FRAME_CLEARANCE;
+        if (systemView) {
+            left = Math.min(left, Math.min(...xs) - this.FRAME_CLEARANCE);
+            right = Math.max(right, Math.max(...xs) + this.FRAME_CLEARANCE);
+        }
+
+        model.headerRect = { x: left, y: top - headerH, w: right - left, h: headerH };
+        model.outerBorderRect = { x: left, y: top - headerH, w: right - left, h: bottom - top + headerH };
+        for (const sidebar of [model.inputSidebarRect, model.outputSidebarRect]) {
+            if (sidebar) {
+                sidebar.y = top;
+                sidebar.h = bottom - top;
+            }
+        }
     }
 
     getDiagramBounds(model) {
@@ -1766,6 +1852,8 @@
         }
         parts.push('  </g>');
 
+        if (model.extraSvg) parts.push(model.extraSvg);
+
         parts.push('</svg>');
         return parts.join("\n");
     }
@@ -1797,14 +1885,19 @@
     // Instance rendering
     _renderInstance(inst) {
         const parts = [];
-        parts.push(`    <g id="fb_${inst.name}" transform="translate(${inst.renderX.toFixed(1)}, ${inst.renderY.toFixed(1)})">`);
+        parts.push(`    <g id="fb_${inst.name.replace("/", ".")}" transform="translate(${inst.renderX.toFixed(1)}, ${inst.renderY.toFixed(1)})">`);
         parts.push(this._renderBlockOutline(inst));
+        if (inst.mappingColor) parts.push(this._renderMappingBar(inst));
         parts.push(this._renderNameSection(inst));
         parts.push(this._renderEventPorts(inst));
         parts.push(this._renderDataPorts(inst));
         parts.push(this._renderParameterLabels(inst));
         parts.push(this._renderAdapterPorts(inst));
         parts.push(this._renderInstanceLabel(inst));
+        if (inst.isTypeFb) parts.push(this._renderLock(inst));
+        for (const [portName, targets] of Object.entries(inst.portLinks)) {
+            parts.push(this._renderPortLink(inst, portName, targets));
+        }
         parts.push('    </g>');
         return parts.join("\n");
     }
@@ -1915,7 +2008,39 @@
         return `      <!-- Instance Name -->
       <text x="${labelX}" y="${labelY}"
             font-family="${this.FONT_FAMILY}" font-size="${this.FONT_SIZE}"
-            fill="#000000" text-anchor="middle">${inst.name}</text>`;
+            fill="#000000" text-anchor="middle">${inst.label}</text>`;
+    }
+
+    // Bar in the device color along the bottom edge of a mapped block.
+    _renderMappingBar(inst) {
+        const i = 0.75, r = 2.25;  // stay inside the 1.5px block outline
+        const top = inst.blockHeight - 7;
+        const right = inst.blockWidth - i, bottom = inst.blockHeight - i;
+        return `      <path class="mapping-bar" d="M ${i} ${top.toFixed(1)} L ${right.toFixed(2)} ${top.toFixed(1)}`
+            + ` L ${right.toFixed(2)} ${(bottom - r).toFixed(2)} A ${r} ${r} 0 0 1 ${(right - r).toFixed(2)} ${bottom.toFixed(2)}`
+            + ` L ${i + r} ${bottom.toFixed(2)} A ${r} ${r} 0 0 1 ${i} ${(bottom - r).toFixed(2)} Z"`
+            + ` fill="${inst.mappingColor}"/>`;
+    }
+
+    // Lock left of the instance name: the FB belongs to the resource type.
+    _renderLock(inst) {
+        const x = inst.blockWidth / 2 - this._measureText(inst.label) / 2 - 12;
+        return `      <g class="type-lock" transform="translate(${x.toFixed(1)}, -15)">`
+            + `<path d="M 2 5 V 3.5 A 2.5 2.5 0 0 1 7 3.5 V 5" fill="none" stroke="#8A8A8A" stroke-width="1.3"/>`
+            + `<rect x="0.5" y="5" width="8" height="6" rx="1" fill="#E3B341" stroke="#9A7420" stroke-width="0.7"/></g>`;
+    }
+
+    // Chain icon at a port whose connection leads to another resource.
+    _renderPortLink(inst, portName, targets) {
+        if (!(portName in inst.portPositions)) return "";
+        const [px, py] = inst.portPositions[portName];
+        const x = px === inst.renderX ? -20 : inst.blockWidth + 1;
+        const y = py - inst.renderY - 8;
+        return `      <g class="port-link" transform="translate(${x.toFixed(1)}, ${y.toFixed(1)})"><title>${_xmlEscape(targets.join("\n"))}</title>`
+            + `<rect width="16" height="16" fill="#FFFFFF" fill-opacity="0"/>`
+            + `<g fill="none" stroke="#4A6FA5" stroke-width="1.6">`
+            + `<rect x="1.5" y="5.5" width="7.5" height="5" rx="2.5"/>`
+            + `<rect x="7" y="5.5" width="7.5" height="5" rx="2.5"/></g></g>`;
     }
 
     _renderEventPorts(inst) {
@@ -2235,14 +2360,58 @@
     const parser = new NetworkParser();
     const model = parser.parse(xmlString);
 
-    const resolver = new TypeResolver(options.typeLibXmls || {});
+    return renderNetworkModel(model, new TypeResolver(options.typeLibXmls || {}), { ...options, settings });
+}
+
+// Resolve types, lay out and render an already parsed network.
+function renderNetworkModel(model, resolver, options) {
     resolver.resolve(model);
-
-    const layout = new NetworkLayoutEngine(settings);
+    const layout = new NetworkLayoutEngine(options.settings);
     layout.layout(model);
-
-    const renderer = new NetworkSVGRenderer({ ...options, settings });
-    return renderer.render(model, layout);
+    return new NetworkSVGRenderer(options).render(model, layout);
+}
+
+// Node.js only: read all types below the library paths plus those next to the input file.
+// Returns { typeLibXmls: name -> XML, systemTypeXmls: contents of .res and .dev files }.
+function loadTypeLibraryFromDisk(typeLibPaths, inputDir) {
+    const fs = require('fs');
+    const path = require('path');
+    const typeLibXmls = {};
+    const systemTypeXmls = [];
+    const fbTypes = /\.(fbt|sub|adp)$/i;
+    const systemTypes = /\.(res|dev)$/i;
+
+    const walk = (dir, root) => {
+        for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
+            const fullPath = path.join(dir, entry.name);
+            if (entry.isDirectory()) {
+                walk(fullPath, root);
+            } else if (systemTypes.test(entry.name)) {
+                systemTypeXmls.push(fs.readFileSync(fullPath, 'utf-8'));
+            } else if (fbTypes.test(entry.name)) {
+                const content = fs.readFileSync(fullPath, 'utf-8');
+                const name = entry.name.replace(fbTypes, '');
+                typeLibXmls[name] = content;
+                const parts = path.relative(root, fullPath).split(path.sep);
+                parts[parts.length - 1] = name;
+                typeLibXmls[parts.join("::")] = content;
+            }
+        }
+    };
+    for (const libPath of typeLibPaths) {
+        if (fs.existsSync(libPath)) walk(libPath, libPath);
+    }
+    if (!typeLibPaths.includes(inputDir)) {
+        for (const entry of fs.readdirSync(inputDir, { withFileTypes: true })) {
+            const name = entry.name.replace(fbTypes, '');
+            if (fbTypes.test(entry.name) && !typeLibXmls[name]) {
+                typeLibXmls[name] = fs.readFileSync(path.join(inputDir, entry.name), 'utf-8');
+            } else if (systemTypes.test(entry.name)) {
+                systemTypeXmls.push(fs.readFileSync(path.join(inputDir, entry.name), 'utf-8'));
+            }
+        }
+    }
+    return { typeLibXmls, systemTypeXmls };
 }
 
 // ===========================================================================
@@ -2254,7 +2423,8 @@
         convertNetworkToSvg,
         NetworkParser, TypeResolver, NetworkLayoutEngine, ConnectionRouter, NetworkSVGRenderer,
         NetworkModel, FBInstance, Connection, InterfacePort, Port,
-        BlockSizeSettings, loadBlockSizeSettings, _truncateLabel
+        BlockSizeSettings, loadBlockSizeSettings, _truncateLabel, _formatParameterValue, _xmlEscape,
+        renderNetworkModel, loadTypeLibraryFromDisk
     };
 
     if (require.main === module) {
@@ -2298,7 +2468,7 @@
         typeLibPaths = iniTypeLibPaths;
 
         if (!outputFile) {
-            outputFile = inputFile.replace(/\.(fbt|sub|sys)$/i, '.network.svg');
+            outputFile = inputFile.replace(/\.(fbt|sub)$/i, '.network.svg');
         }
 
         try {
@@ -2308,49 +2478,7 @@
             const { JSDOM } = require('jsdom');
             global.DOMParser = new JSDOM().window.DOMParser;
 
-            // Build type library from filesystem
-            const typeLibXmls = {};
-            for (const tlPath of typeLibPaths) {
-                const walkDir = (dir, rootPath) => {
-                    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
-                        const fullPath = path.join(dir, entry.name);
-                        if (entry.isDirectory()) {
-                            walkDir(fullPath, rootPath);
-                        } else if (/\.(fbt|sub|adp)$/i.test(entry.name)) {
-                            try {
-                                const content = fs.readFileSync(fullPath, 'utf-8');
-                                const name = entry.name.replace(/\.(fbt|sub|adp)$/i, '');
-                                typeLibXmls[name] = content;
-
-                                // Also index by relative path with :: separators
-                                const rel = path.relative(rootPath, fullPath);
-                                const parts = rel.split(path.sep);
-                                parts[parts.length - 1] = name;
-                                const qualified = parts.join("::");
-                                typeLibXmls[qualified] = content;
-                            } catch (e) {}
-                        }
-                    }
-                };
-                if (fs.existsSync(tlPath)) walkDir(tlPath, tlPath);
-            }
-
-            // Also add the input file's directory
-            const inputDir = path.dirname(inputFile);
-            if (!typeLibPaths.includes(inputDir)) {
-                for (const entry of fs.readdirSync(inputDir, { withFileTypes: true })) {
-                    if (/\.(fbt|sub|adp)$/i.test(entry.name)) {
-                        try {
-                            const name = entry.name.replace(/\.(fbt|sub|adp)$/i, '');
-                            if (!typeLibXmls[name]) {
-                                typeLibXmls[name] = fs.readFileSync(path.join(inputDir, entry.name), 'utf-8');
-                            }
-                        } catch (e) {}
-                    }
-                }
-            }
-
-            options.typeLibXmls = typeLibXmls;
+            options.typeLibXmls = loadTypeLibraryFromDisk(typeLibPaths, path.dirname(inputFile)).typeLibXmls;
             options.settings = settings;
             const svg = convertNetworkToSvg(xmlContent, options);
             fs.writeFileSync(outputFile, svg, 'utf-8');
````

Patch `test_iec61499_network_to_svg.html`:

````diff
--- a/test_iec61499_network_to_svg.html
+++ b/test_iec61499_network_to_svg.html
@@ -142,7 +142,7 @@
                 <label><input type="checkbox" id="showGrid"> Show Grid</label>
             </div>
 
-            <input type="file" id="fileInput" accept=".fbt,.sub,.sys" style="display:none" onchange="loadFile(this)">
+            <input type="file" id="fileInput" accept=".fbt,.sub" style="display:none" onchange="loadFile(this)">
             <button onclick="document.getElementById('fileInput').click()">Open File...</button>
             <button onclick="convertToSvg()">Convert to SVG</button>
             <button onclick="loadExample()">Load Example</button>
````

- [ ] **Step 5: Tests ausführen**

```bash
python3 -m unittest discover -s tests
```

Erwartet: `OK`. Schlägt der Regressionstest fehl, den Code korrigieren und **nicht** die Referenzen neu schreiben.

- [ ] **Step 6: Commit**

```bash
git add iec61499_network_to_svg.py iec61499_network_to_svg.js test_iec61499_network_to_svg.html tests/test_network_frame.py
```

```bash
git commit -m "Extract render_network_model and keep lines inside the frame" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
```

---

### Task 3: System-Parser, App-Ansicht und CLI

**Files:**
- Create: `iec61499_system_to_svg.py`, `iec61499_system_to_svg.js`
- Test: `tests/test_system_app.py`

**Interfaces:**
- Consumes: alles aus Task 2.
- Produces (Python): `SystemParser().parse(xml) -> SystemModel`; `SystemTypeIndex(xml_texts).find(tag, type_name)`; `NetworkViewBuilder(system, types).build_app(app) -> NetworkModel` mit den Helfern `_load`, `_split`, `_known`, `_title`; `convert_system_to_svgs(xml_text, type_lib_paths=None, view="all", name=None, settings=None, show_shadow=True, show_grid=False) -> List[SystemView]`; `SystemView(view, name, svg)`; `output_name(system_name, view)`.
- Produces (JS): `convertSystemToSvgs(xmlText, options) -> [{view, name, svg}]`; `outputName(systemName, view)`, im Browser als `systemSvgFileName`.

- [ ] **Step 1: Fehlschlagenden Test schreiben**

Datei `tests/test_system_app.py`:

````python
"""Application view."""
import unittest

from common import (JsConverter, PythonConverter, block_box, by_class, connection_lines, element, frame, instance_ids,
                    read, texts)

ROUTE = 'Destination="Add.REQ" dx1="300"'


class AppChecks:
    def app(self, name="Main", xml=None, **options):
        return self.system(xml or read("Demo.sys"), view="app", **options)[("app", name)]

    def test_one_view_per_application(self):
        self.assertEqual(list(self.system(read("Demo.sys"), view="app")), [("app", "Main"), ("app", "Second")])

    def test_instances_without_nested_ones(self):
        self.assertEqual(sorted(instance_ids(self.app())), ["Add", "Far", "Inline", "Loose", "Tick"])
        self.assertEqual(len(connection_lines(self.app())), 5)

    def test_bar_only_on_mapped_instances_in_device_color(self):
        svg = self.app()
        colors = {}
        for name in instance_ids(svg):
            bars = [e for e in element(svg, f"fb_{name}").iter() if e.get("class") == "mapping-bar"]
            colors[name] = [b.get("fill") for b in bars]
        self.assertEqual(colors, {"Tick": ["#FF8000"], "Add": ["#FF8000"], "Inline": ["#FF8000"],
                                  "Far": ["#00C8FF"], "Loose": []})

    def test_mapped_block_is_seven_pixels_higher(self):
        svg = self.app()
        self.assertAlmostEqual(block_box(svg, "Far")[3] - block_box(svg, "Loose")[3], 7)

    def test_mapping_to_segment_uses_segment_color(self):
        svg = self.app(xml=read("Demo.sys").replace('To="Panel.RES"', 'To="Net"'))
        self.assertEqual([b.get("fill") for b in by_class(svg, "mapping-bar")].count("#78D291"), 1)

    def test_invalid_color_falls_back_to_gray(self):
        svg = self.app(xml=read("Demo.sys").replace("0,200,255", "0,200,999"))
        self.assertIn("#A0A0A0", [b.get("fill") for b in by_class(svg, "mapping-bar")])

    def test_untyped_subapp_uses_its_own_interface(self):
        svg = self.app()
        labels = ["".join(e.itertext()) for e in element(svg, "fb_Inline").iter() if e.tag.endswith("text")]
        for port in ("GO", "OK", "X"):
            self.assertIn(port, labels)

    def test_header(self):
        self.assertIn("Demo.Main - Counting", texts(self.app()))
        self.assertIn("Demo.Second", texts(self.app("Second")))

    def test_long_header_is_shortened(self):
        svg = self.app(xml=read("Demo.sys").replace('Comment="Counting"', f'Comment="{"long " * 100}"'))
        header = next(t for t in texts(svg) if t.startswith("Demo.Main"))
        self.assertTrue(header.endswith("…"))
        left, _, right, _ = frame(svg)
        self.assertLess(len(header) * 8.5, right - left)

    def test_everything_stays_inside_the_frame(self):
        cases = {
            "above": f'{ROUTE} dx2="300" dy="-5000"',
            "below": f'{ROUTE} dx2="300" dy="9000"',
            "left": f'{ROUTE} dx1="300" dx2="6000" dy="500"'.replace('dx1="300" dx1="300"', 'dx1="300"'),
            "right": 'Destination="Add.REQ" dx1="9000" dx2="300" dy="500"',
        }
        plain = frame(self.app())
        for side, route in cases.items():
            with self.subTest(side):
                xml = read("Demo.sys")
                self.assertIn(ROUTE, xml)
                svg = self.app(xml=xml.replace(ROUTE, route))
                left, top, right, bottom = frame(svg)
                grown = {"above": top < plain[1], "below": bottom > plain[3],
                         "left": left < plain[0], "right": right > plain[2]}
                self.assertEqual([s for s, g in grown.items() if g], [side])
                points = [p for line in connection_lines(svg) for p in line]
                for name in instance_ids(svg):
                    x, y, w, h = block_box(svg, name)
                    points += [(x, y - 19), (x + w, y + h)]
                self.assertGreaterEqual(min(x for x, _ in points), left + 19.9)
                self.assertGreaterEqual(min(y for _, y in points), top + 19.9)
                self.assertLessEqual(max(x for x, _ in points), right - 19.9)
                self.assertLessEqual(max(y for _, y in points), bottom - 19.9)

    def test_parameter_values_stay_inside_the_frame(self):
        value = "'" + "x" * 60 + "'"
        svg = self.app(xml=read("Demo.sys").replace('Value="T#1s"', f'Value="{value}"'))
        label = next(t for t in texts(svg) if t.startswith("TIME#"))
        self.assertGreaterEqual(block_box(svg, "Tick")[0] - 3 - len(label) * 8.5, frame(svg)[0] + 19.9)

    def test_name_filter(self):
        self.assertEqual(list(self.system(read("Demo.sys"), name="Second")), [("app", "Second")])
        with self.assertRaisesRegex(ValueError, "Main, Second"):
            self.system(read("Demo.sys"), name="Nope")

    def test_wrong_root_element(self):
        with self.assertRaisesRegex(ValueError, "Not a system file"):
            self.system(read("lib/Adder.fbt"))

    def test_unknown_mapping_is_ignored_with_warning(self):
        xml = read("Demo.sys").replace('From="Main.Far" To="Panel.RES"', 'From="Main.Far" To="Gone.RES"')
        self.assertEqual(len(by_class(self.app(xml=xml), "mapping-bar")), 3)
        self.assertIn("Gone.RES", self.warnings)

    def test_unknown_endpoint_is_skipped_with_warning(self):
        xml = read("Demo.sys").replace('Destination="Far.IN1"', 'Destination="Gone.IN1"')
        self.assertEqual(len(connection_lines(self.app(xml=xml))), 4)
        self.assertIn("Gone.IN1", self.warnings)

    def test_missing_fb_type_infers_ports(self):
        svg = self.system(read("Demo.sys"), lib=None, view="app", name="Main")[("app", "Main")]
        labels = texts(svg)
        for port in ("EO", "CNF", "OUT", "IN1"):
            self.assertIn(port, labels)


class PythonApp(AppChecks, PythonConverter, unittest.TestCase):
    pass


class JsApp(AppChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()
````

- [ ] **Step 2: Test ausführen**

```bash
python3 tests/test_system_app.py
```

Erwartet: `FAILED` mit `No module named 'iec61499_system_to_svg'`

- [ ] **Step 3: Python schreiben**

Datei `iec61499_system_to_svg.py`:

````python
#!/usr/bin/env python3
"""
IEC 61499 System to SVG Converter

Renders the applications, resources and the system configuration of a .sys
file as separate SVGs in 4diac IDE style.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from iec61499_network_to_svg import (
    BlockSizeSettings, Connection, NetworkModel, NetworkParser, TypeResolver,
    load_block_size_settings, render_network_model,
)

DEFAULT_COLOR = "#A0A0A0"
VIEWS = ("app", "resource", "sysconf")


def _warn(message: str):
    print(f"Warning: {message}", file=sys.stderr)


def _parse_color(elem: ET.Element) -> str:
    for attr in elem.findall("Attribute"):
        if attr.get("Name") == "Color":
            match = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*", attr.get("Value", ""))
            if match and all(int(v) <= 255 for v in match.groups()):
                return "#" + "".join(f"{int(v):02X}" for v in match.groups())
    return DEFAULT_COLOR


# ===========================================================================
# Data Model
# ===========================================================================

@dataclass
class Application:
    name: str
    comment: str
    network: Optional[ET.Element]


@dataclass
class Resource:
    name: str
    type_name: str
    comment: str
    network: Optional[ET.Element]


@dataclass
class Device:
    name: str
    type_name: str
    x: float
    y: float
    color: str
    parameters: Dict[str, str] = field(default_factory=dict)
    resources: List[Resource] = field(default_factory=list)


@dataclass
class Segment:
    name: str
    type_name: str
    x: float
    y: float
    width: float
    color: str


@dataclass
class MappingTarget:
    color: str
    resource: str = ""           # "Device.Resource"; empty for segments


@dataclass
class SystemModel:
    name: str
    comment: str
    applications: List[Application] = field(default_factory=list)
    devices: List[Device] = field(default_factory=list)
    segments: List[Segment] = field(default_factory=list)
    links: List[Tuple[str, str]] = field(default_factory=list)        # (segment, device)
    mappings: Dict[str, MappingTarget] = field(default_factory=dict)  # "App.FB" -> target


# ===========================================================================
# Parser
# ===========================================================================

class SystemParser:
    """Parses a .sys file and validates its cross references."""

    def parse(self, xml_text) -> SystemModel:
        root = ET.fromstring(xml_text)
        if root.tag != "System":
            raise ValueError(f"Not a system file: root element is {root.tag}")
        system = SystemModel(root.get("Name", "Unknown"), root.get("Comment", ""))

        for app in root.findall("Application"):
            system.applications.append(Application(
                app.get("Name", ""), app.get("Comment", ""), app.find("SubAppNetwork")))
        for dev in root.findall("Device"):
            device = Device(dev.get("Name", ""), dev.get("Type", ""),
                            float(dev.get("x", "0")), float(dev.get("y", "0")), _parse_color(dev))
            for param in dev.findall("Parameter"):
                device.parameters[param.get("Name", "")] = param.get("Value", "")
            for res in dev.findall("Resource"):
                device.resources.append(Resource(
                    res.get("Name", ""), res.get("Type", ""), res.get("Comment", ""), res.find("FBNetwork")))
            system.devices.append(device)
        for seg in root.findall("Segment"):
            system.segments.append(Segment(
                seg.get("Name", ""), seg.get("Type", ""), float(seg.get("x", "0")),
                float(seg.get("y", "0")), float(seg.get("dx1", "0")), _parse_color(seg)))

        self._parse_links(root, system)
        self._parse_mappings(root, system)
        return system

    def _parse_links(self, root: ET.Element, system: SystemModel):
        segments = {s.name for s in system.segments}
        devices = {d.name for d in system.devices}
        for link in root.findall("Link"):
            segment, device = link.get("SegmentName", ""), link.get("CommResource", "")
            if segment in segments and device in devices:
                system.links.append((segment, device))
            else:
                _warn(f"ignoring link {segment} - {device}: unknown segment or device")

    def _parse_mappings(self, root: ET.Element, system: SystemModel):
        elements = set()
        for app in system.applications:
            if app.network is not None:
                for elem in app.network.findall("FB") + app.network.findall("SubApp"):
                    elements.add(f"{app.name}.{elem.get('Name', '')}")
        targets = {s.name: MappingTarget(s.color) for s in system.segments}
        for device in system.devices:
            for resource in device.resources:
                key = f"{device.name}.{resource.name}"
                targets[key] = MappingTarget(device.color, key)
        for mapping in root.findall("Mapping"):
            source, dest = mapping.get("From", ""), mapping.get("To", "")
            parts = dest.split(".")
            target = targets.get(".".join(parts[:2])) or targets.get(parts[0])
            if source in elements and target:
                system.mappings[source] = target
            else:
                _warn(f"ignoring mapping {source} -> {dest}: unknown element or target")


class SystemTypeIndex:
    """Finds resource and device types among the contents of .res and .dev files."""

    def __init__(self, xml_texts):
        self._types: Dict[Tuple[str, str], list] = {}
        for text in xml_texts:
            try:
                root = ET.fromstring(text)
            except ET.ParseError:
                continue
            info = root.find("CompilerInfo")
            package = info.get("packageName", "") if info is not None else ""
            version = max((self._version(v.get("Version", "")) for v in root.findall("VersionInfo")), default=())
            self._types.setdefault((root.tag, root.get("Name", "")), []).append((package, version, root))

    @staticmethod
    def _version(text: str) -> Tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", text))

    def find(self, tag: str, type_name: str) -> Optional[ET.Element]:
        package, _, name = type_name.rpartition("::")
        candidates = self._types.get((tag, name), [])
        if not candidates:
            return None
        return max(candidates, key=lambda c: (c[0] == package, c[1]))[2]


# ===========================================================================
# Network Views
# ===========================================================================

class NetworkViewBuilder:
    """Translates applications and resources into network models."""

    def __init__(self, system: SystemModel, types: SystemTypeIndex):
        self.system = system
        self.types = types

    @staticmethod
    def _title(path: str, comment: str) -> str:
        return f"{path} - {comment}" if comment else path

    @staticmethod
    def _load(network: Optional[ET.Element]) -> NetworkModel:
        model = NetworkModel()
        if network is None:
            return model
        NetworkParser()._parse_network_contents(network, model)
        inline = {e.get("Name"): e for e in network.findall("SubApp")
                  if not e.get("Type") and e.find("SubAppInterfaceList") is not None}
        extractor = TypeResolver()
        for inst in model.instances:
            if inst.is_subapp and inst.name in inline:
                iface = extractor._extract_interface(inline[inst.name])
                for key in ("event_inputs", "event_outputs", "data_inputs", "data_outputs", "plugs", "sockets"):
                    setattr(inst, key, iface[key])
                inst.interface_fixed = True
        return model

    @staticmethod
    def _split(endpoint: str) -> Tuple[str, str]:
        name, _, port = endpoint.partition(".")
        return name, port

    def build_app(self, app: Application) -> NetworkModel:
        model = self._load(app.network)
        model.name, model.root_type = app.name, "Application"
        model.comment = self._title(f"{self.system.name}.{app.name}", app.comment)
        for inst in model.instances:
            target = self.system.mappings.get(f"{app.name}.{inst.name}")
            if target:
                inst.mapping_color = target.color
        names = {inst.name for inst in model.instances}
        model.connections = [c for c in model.connections if self._known(c, names, model.comment)]
        return model

    def _known(self, conn: Connection, names: set, where: str) -> bool:
        for endpoint in (conn.source, conn.destination):
            if self._split(endpoint)[0] not in names:
                _warn(f"{where}: skipping connection {conn.source} -> {conn.destination}: unknown endpoint")
                return False
        return True


# ===========================================================================
# High-Level API
# ===========================================================================

@dataclass
class SystemView:
    view: str    # "app", "resource" or "sysconf"
    name: str    # "App", "Device.Resource" or ""
    svg: str


def convert_system_to_svgs(xml_text, type_lib_paths: List[str] = None, view: str = "all", name: str = None,
                           settings: BlockSizeSettings = None, show_shadow: bool = True,
                           show_grid: bool = False) -> List[SystemView]:
    """Convert the text of a .sys file to one SVG per selected view."""
    settings = settings or load_block_size_settings()
    paths = list(type_lib_paths or [])
    system = SystemParser().parse(xml_text)
    types = SystemTypeIndex(f.read_bytes() for p in paths for ext in ("*.res", "*.dev")
                            for f in sorted(Path(p).rglob(ext)))
    builder = NetworkViewBuilder(system, types)
    jobs = [("app", a.name, lambda a=a: builder.build_app(a)) for a in system.applications]

    selected = [j for j in jobs if view in ("all", j[0]) and (name is None or j[1] == name)]
    if name is not None and not selected:
        available = ", ".join(j[1] for j in jobs if j[1] and view in ("all", j[0]))
        raise ValueError(f"No view named '{name}'. Available: {available}")

    resolver = TypeResolver(paths)
    result = []
    for kind, view_name, build in selected:
        resolver._type_cache.clear()  # resolving extends cached port lists; keep views independent
        svg = render_network_model(build(), resolver, settings, show_shadow, show_grid)
        result.append(SystemView(kind, view_name, svg))
    return result


def output_name(system_name: str, view: SystemView) -> str:
    kind = {"app": "app", "resource": "res", "sysconf": "sysconf"}[view.view]
    return ".".join(p for p in (system_name, kind, view.name) if p) + ".svg"


# ===========================================================================
# CLI
# ===========================================================================

def convert_file(path: Path, args, settings: BlockSizeSettings, type_libs: List[str]):
    libs = type_libs + [str(path.parent)] if str(path.parent) not in type_libs else type_libs
    text = path.read_bytes()
    views = convert_system_to_svgs(text, libs, args.view, args.name, settings, not args.no_shadow, args.grid)
    single_file = args.output and args.output.lower().endswith(".svg")
    if (args.stdout or single_file) and len(views) != 1:
        raise ValueError(f"{len(views)} views selected; use --view/--name to select exactly one")
    if args.stdout:
        print(views[0].svg)
        return
    if single_file:
        targets = [(Path(args.output), views[0])]
    else:
        out_dir = Path(args.output) if args.output else path.parent
        system_name = ET.fromstring(text).get("Name", path.stem)
        targets = [(out_dir / output_name(system_name, v), v) for v in views]
    for target, view in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(view.svg, encoding="utf-8")
        print(f"Written to {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert IEC 61499 systems (.sys) to SVG")
    parser.add_argument("input", help="Input .sys file, or directory with --batch")
    parser.add_argument("-o", "--output", help="Output directory, or .svg file for a single view")
    parser.add_argument("--view", choices=VIEWS + ("all",), default="all")
    parser.add_argument("--name", help="Only this view: App or Device.Resource")
    parser.add_argument("--type-lib", action="append", default=[], help="Type library root (repeatable)")
    parser.add_argument("--stdout", action="store_true", help="Print the single selected SVG")
    parser.add_argument("--batch", action="store_true", help="Convert all .sys files below a directory")
    parser.add_argument("--no-shadow", action="store_true", help="Disable drop shadow")
    parser.add_argument("--grid", action="store_true", help="Show background grid")
    parser.add_argument("--settings", help="Path to block_size_settings.ini")
    args = parser.parse_args()

    settings = load_block_size_settings(args.settings)
    type_libs = list(dict.fromkeys((settings.type_lib_paths or []) + args.type_lib))
    source = Path(args.input)
    if args.batch and (args.stdout or (args.output or "").lower().endswith(".svg")):
        parser.error("--batch needs an output directory")
    files = sorted(source.rglob("*.sys")) if args.batch else [source]
    failed = False
    for path in files:
        try:
            convert_file(path, args, settings, type_libs)
        except (OSError, ValueError, ET.ParseError) as error:
            print(f"Error: {path}: {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
````

- [ ] **Step 4: JavaScript schreiben**

Datei `iec61499_system_to_svg.js`:

````javascript
#!/usr/bin/env node
/**
 * IEC 61499 System to SVG Converter
 *
 * Renders the applications, resources and the system configuration of a .sys
 * file as separate SVGs in 4diac IDE style. In the browser, load
 * iec61499_network_to_svg.js first.
 */

(function () {
"use strict";

const isNode = typeof module !== 'undefined' && module.exports;
const net = isNode ? require('./iec61499_network_to_svg.js') : {
    BlockSizeSettings, NetworkModel, NetworkParser, TypeResolver, loadBlockSizeSettings,
    renderNetworkModel
};

const DEFAULT_COLOR = "#A0A0A0";
const VIEWS = ["app", "resource", "sysconf"];

function warn(message) {
    console.warn(`Warning: ${message}`);
}

function shortName(typeName) {
    return typeName.split("::").pop();
}

function attr(elem, name) {
    return elem.getAttribute(name) || "";
}

function num(elem, name) {
    return parseFloat(attr(elem, name) || "0");
}

function childrenOf(elem, tag) {
    return Array.from(elem.children).filter(c => c.tagName === tag);
}

function childOf(elem, tag) {
    return childrenOf(elem, tag)[0] || null;
}

function parseXml(text) {
    const doc = new DOMParser().parseFromString(text, "text/xml");
    if (doc.getElementsByTagName("parsererror").length > 0) throw new Error("Invalid XML");
    return doc.documentElement;
}

function toHex(values) {
    return "#" + values.map(v => v.toString(16).padStart(2, "0").toUpperCase()).join("");
}

function parseColor(elem) {
    for (const a of childrenOf(elem, "Attribute")) {
        if (attr(a, "Name") !== "Color") continue;
        const match = attr(a, "Value").match(/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*$/);
        const values = match ? match.slice(1).map(Number) : [];
        if (match && values.every(v => v <= 255)) return toHex(values);
    }
    return DEFAULT_COLOR;
}

// ===========================================================================
// Parser
// ===========================================================================

// Parses a .sys file and validates its cross references.
class SystemParser {
    parse(xmlText) {
        const root = parseXml(xmlText);
        if (root.tagName !== "System") throw new Error(`Not a system file: root element is ${root.tagName}`);
        const system = {
            name: attr(root, "Name") || "Unknown",
            comment: attr(root, "Comment"),
            applications: childrenOf(root, "Application").map(a => ({
                name: attr(a, "Name"), comment: attr(a, "Comment"), network: childOf(a, "SubAppNetwork")
            })),
            devices: childrenOf(root, "Device").map(d => ({
                name: attr(d, "Name"), typeName: attr(d, "Type"), x: num(d, "x"), y: num(d, "y"), color: parseColor(d),
                parameters: Object.fromEntries(childrenOf(d, "Parameter").map(p => [attr(p, "Name"), attr(p, "Value")])),
                resources: childrenOf(d, "Resource").map(r => ({
                    name: attr(r, "Name"), typeName: attr(r, "Type"), comment: attr(r, "Comment"),
                    network: childOf(r, "FBNetwork")
                }))
            })),
            segments: childrenOf(root, "Segment").map(s => ({
                name: attr(s, "Name"), typeName: attr(s, "Type"), x: num(s, "x"), y: num(s, "y"),
                width: num(s, "dx1"), color: parseColor(s)
            })),
            links: [],
            mappings: new Map()   // "App.FB" -> { color, resource }
        };
        this._parseLinks(root, system);
        this._parseMappings(root, system);
        return system;
    }

    _parseLinks(root, system) {
        for (const link of childrenOf(root, "Link")) {
            const segment = attr(link, "SegmentName"), device = attr(link, "CommResource");
            if (system.segments.some(s => s.name === segment) && system.devices.some(d => d.name === device)) {
                system.links.push([segment, device]);
            } else {
                warn(`ignoring link ${segment} - ${device}: unknown segment or device`);
            }
        }
    }

    _parseMappings(root, system) {
        const elements = new Set();
        for (const app of system.applications) {
            if (!app.network) continue;
            for (const elem of [...childrenOf(app.network, "FB"), ...childrenOf(app.network, "SubApp")]) {
                elements.add(`${app.name}.${attr(elem, "Name")}`);
            }
        }
        const targets = new Map(system.segments.map(s => [s.name, { color: s.color, resource: "" }]));
        for (const device of system.devices) {
            for (const resource of device.resources) {
                const key = `${device.name}.${resource.name}`;
                targets.set(key, { color: device.color, resource: key });
            }
        }
        for (const mapping of childrenOf(root, "Mapping")) {
            const source = attr(mapping, "From"), dest = attr(mapping, "To");
            const parts = dest.split(".");
            const target = targets.get(parts.slice(0, 2).join(".")) || targets.get(parts[0]);
            if (elements.has(source) && target) system.mappings.set(source, target);
            else warn(`ignoring mapping ${source} -> ${dest}: unknown element or target`);
        }
    }
}

// Finds resource and device types among the contents of .res and .dev files.
class SystemTypeIndex {
    constructor(xmlTexts) {
        this._types = [];
        for (const text of xmlTexts) {
            let root;
            try { root = parseXml(text); } catch (e) { continue; }
            const info = childOf(root, "CompilerInfo");
            const versions = childrenOf(root, "VersionInfo").map(v => (attr(v, "Version").match(/\d+/g) || []).map(Number));
            this._types.push({
                tag: root.tagName, name: attr(root, "Name"), root,
                packageName: info ? attr(info, "packageName") : "",
                version: versions.sort(SystemTypeIndex._compare).pop() || []
            });
        }
    }

    static _compare(a, b) {
        for (let i = 0; i < Math.max(a.length, b.length); i++) {
            const diff = (a[i] ?? -1) - (b[i] ?? -1);
            if (diff) return diff;
        }
        return 0;
    }

    find(tag, typeName) {
        const packageName = typeName.split("::").slice(0, -1).join("::");
        const candidates = this._types.filter(t => t.tag === tag && t.name === shortName(typeName));
        candidates.sort((a, b) => (b.packageName === packageName) - (a.packageName === packageName)
            || SystemTypeIndex._compare(b.version, a.version));
        return candidates.length ? candidates[0].root : null;
    }
}

// ===========================================================================
// Network Views
// ===========================================================================

function title(path, comment) {
    return comment ? `${path} - ${comment}` : path;
}

function splitEndpoint(endpoint) {
    const dot = endpoint.indexOf(".");
    return dot < 0 ? [endpoint, ""] : [endpoint.slice(0, dot), endpoint.slice(dot + 1)];
}

// Translates applications and resources into network models.
class NetworkViewBuilder {
    constructor(system, types) {
        this.system = system;
        this.types = types;
    }

    _load(network) {
        const model = new net.NetworkModel();
        if (!network) return model;
        new net.NetworkParser()._parseNetworkContents(network, model);
        const inline = new Map(childrenOf(network, "SubApp")
            .filter(e => !attr(e, "Type") && childOf(e, "SubAppInterfaceList"))
            .map(e => [attr(e, "Name"), e]));
        const extractor = new net.TypeResolver();
        for (const inst of model.instances) {
            if (inst.isSubapp && inline.has(inst.name)) {
                const iface = extractor._extractInterface(inline.get(inst.name));
                for (const key of ["eventInputs", "eventOutputs", "dataInputs", "dataOutputs", "plugs", "sockets"]) {
                    inst[key] = iface[key];
                }
                inst.interfaceFixed = true;
            }
        }
        return model;
    }

    _known(conn, names, where) {
        for (const endpoint of [conn.source, conn.destination]) {
            if (!names.has(splitEndpoint(endpoint)[0])) {
                warn(`${where}: skipping connection ${conn.source} -> ${conn.destination}: unknown endpoint`);
                return false;
            }
        }
        return true;
    }

    buildApp(app) {
        const model = this._load(app.network);
        model.name = app.name;
        model.rootType = "Application";
        model.comment = title(`${this.system.name}.${app.name}`, app.comment);
        for (const inst of model.instances) {
            const target = this.system.mappings.get(`${app.name}.${inst.name}`);
            if (target) inst.mappingColor = target.color;
        }
        const names = new Set(model.instances.map(i => i.name));
        model.connections = model.connections.filter(c => this._known(c, names, model.comment));
        return model;
    }
}

// ===========================================================================
// High-Level API
// ===========================================================================

/**
 * Convert the text of a .sys file to one SVG per selected view.
 * @param {string} xmlText - Content of the .sys file
 * @param {Object} options - showShadow, showGrid, settings or settingsIni, typeLibXmls (name -> XML),
 *     systemTypeXmls (contents of .res/.dev files), view ("app"|"resource"|"sysconf"|"all"), name
 * @returns {Array<{view: string, name: string, svg: string}>}
 */
function convertSystemToSvgs(xmlText, options = {}) {
    const settings = options.settings || net.loadBlockSizeSettings(options.settingsIni);
    const view = options.view || "all", name = options.name ?? null;
    const system = new SystemParser().parse(xmlText);
    const types = new SystemTypeIndex(options.systemTypeXmls || []);
    const builder = new NetworkViewBuilder(system, types);
    const jobs = [
        ...system.applications.map(a => ({ view: "app", name: a.name, build: () => builder.buildApp(a) })),
    ];
    const inView = j => view === "all" || view === j.view;
    const selected = jobs.filter(j => inView(j) && (name === null || j.name === name));
    if (name !== null && selected.length === 0) {
        throw new Error(`No view named '${name}'. Available: ${jobs.filter(j => j.name && inView(j)).map(j => j.name).join(", ")}`);
    }
    const renderOptions = { showShadow: options.showShadow, showGrid: options.showGrid, settings };
    return selected.map(job => ({
        view: job.view,
        name: job.name,
        svg: net.renderNetworkModel(job.build(), new net.TypeResolver(options.typeLibXmls || {}), renderOptions)
    }));
}

function outputName(systemName, view) {
    const kind = { app: "app", resource: "res", sysconf: "sysconf" }[view.view];
    return [systemName, kind, view.name].filter(Boolean).join(".") + ".svg";
}

// ===========================================================================
// Exports and Node.js CLI
// ===========================================================================

function main(argv) {
    const fs = require('fs');
    const path = require('path');
    const usage = 'Usage: node iec61499_system_to_svg.js input.sys [-o dir|file.svg] [--view app|resource|sysconf|all]'
        + ' [--name NAME] [--type-lib path] [--stdout] [--no-shadow] [--grid] [--settings file.ini]';
    const args = { typeLibs: [], view: "all", name: null, output: null, showShadow: true, showGrid: false };
    const takeValue = { "-o": "output", "--output": "output", "--view": "view", "--name": "name", "--settings": "settings" };
    for (let i = 0; i < argv.length; i++) {
        if ((argv[i] in takeValue || argv[i] === "--type-lib") && i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
        if (argv[i] in takeValue) args[takeValue[argv[i]]] = argv[++i];
        else if (argv[i] === "--type-lib") args.typeLibs.push(argv[++i]);
        else if (argv[i] === "--stdout") args.stdout = true;
        else if (argv[i] === "--no-shadow") args.showShadow = false;
        else if (argv[i] === "--grid") args.showGrid = true;
        else if (!argv[i].startsWith("-") && !args.input) args.input = argv[i];
        else throw new Error(`Unknown argument ${argv[i]}\n${usage}`);
    }
    if (!args.input) throw new Error(usage);
    if (![...VIEWS, "all"].includes(args.view)) throw new Error(`Unknown view ${args.view}`);

    if (typeof DOMParser === 'undefined') {
        const { JSDOM } = require('jsdom');
        global.DOMParser = new JSDOM().window.DOMParser;
    }
    const defaultIni = path.join(__dirname, 'block_size_settings.ini');
    const iniPath = args.settings || (fs.existsSync(defaultIni) ? defaultIni : null);
    const settings = net.loadBlockSizeSettings(iniPath ? fs.readFileSync(iniPath, 'utf-8') : null);
    const inputDir = path.dirname(args.input);
    const library = net.loadTypeLibraryFromDisk([...new Set([...settings.typeLibPaths, ...args.typeLibs])], inputDir);
    const xmlText = fs.readFileSync(args.input, 'utf-8');
    const views = convertSystemToSvgs(xmlText, { ...args, ...library, settings });

    const singleFile = args.output && args.output.toLowerCase().endsWith(".svg");
    if ((args.stdout || singleFile) && views.length !== 1) {
        throw new Error(`${views.length} views selected; use --view/--name to select exactly one`);
    }
    if (args.stdout) {
        console.log(views[0].svg);
        return;
    }
    const systemName = attr(parseXml(xmlText), "Name") || path.parse(args.input).name;
    for (const view of views) {
        const target = singleFile ? args.output : path.join(args.output || inputDir, outputName(systemName, view));
        fs.mkdirSync(path.dirname(target), { recursive: true });
        fs.writeFileSync(target, view.svg, 'utf-8');
        console.log(`Written to ${target}`);
    }
}

const api = { convertSystemToSvgs, outputName, SystemParser, SystemTypeIndex, NetworkViewBuilder };

if (isNode) {
    module.exports = api;
    if (require.main === module) {
        try {
            main(process.argv.slice(2));
        } catch (error) {
            console.error(`Error: ${error.message}`);
            process.exit(1);
        }
    }
} else {
    Object.assign(window, { convertSystemToSvgs, systemSvgFileName: outputName });
}
})();
````

- [ ] **Step 5: Tests ausführen**

```bash
python3 tests/test_system_app.py
```

Erwartet: `OK`

- [ ] **Step 6: Commit**

```bash
git add iec61499_system_to_svg.py iec61499_system_to_svg.js tests/test_system_app.py
```

```bash
git commit -m "Add system converter with application view" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
```

---

### Task 4: Resource-Ansicht

**Files:**
- Modify: `iec61499_system_to_svg.py`, `iec61499_system_to_svg.js`
- Test: `tests/test_system_resource.py`

**Interfaces:**
- Consumes: `NetworkViewBuilder`, `SystemTypeIndex`, `SystemModel.mappings` (`"App.FB"` → `MappingTarget(color, resource)`).
- Produces: `build_resource(device, resource) -> NetworkModel` / `buildResource(device, resource)`. Gemappte Instanzen heißen intern `App/FB`, im SVG lautet die ID `fb_App.FB`.

- [ ] **Step 1: Fehlschlagenden Test schreiben**

Datei `tests/test_system_resource.py`:

````python
"""Resource view."""
import unittest

from common import (JsConverter, PythonConverter, SVG, block_box, by_class, connection_lines, element, frame,
                    instance_ids, read, texts)


class ResourceChecks:
    def resource(self, name="PLC.RES1", xml=None, **options):
        return self.system(xml or read("Demo.sys"), view="resource", name=name, **options)[("resource", name)]

    def test_one_view_per_resource(self):
        names = [name for _, name in self.system(read("Demo.sys"), view="resource")]
        self.assertEqual(names, ["PLC.RES1", "PLC.RES2", "Panel.RES"])

    def test_same_names_stay_separate(self):
        svg = self.resource()
        self.assertEqual(sorted(instance_ids(svg)),
                         ["Main.Add", "Main.Inline", "Main.Tick", "START", "Second.Tick", "Tick"])
        self.assertEqual(texts(svg).count("Tick"), 3)

    def test_lock_only_on_type_block(self):
        svg = self.resource()
        self.assertEqual(len(by_class(svg, "type-lock")), 1)
        self.assertTrue(any(e.get("class") == "type-lock" for e in element(svg, "fb_START").iter()))

    def test_bar_only_on_mapped_blocks(self):
        self.assertEqual([b.get("fill") for b in by_class(self.resource(), "mapping-bar")], ["#FF8000"] * 4)

    def test_connections(self):
        svg = self.resource()
        lines = connection_lines(svg)
        self.assertEqual(len(lines), 4)  # COLD, WARM, Tick-Add, Add-Inline
        start_x, _, start_w, _ = block_box(svg, "START")
        targets = {line[-1][0] for line in lines if abs(line[0][0] - start_x - start_w) < 0.2}
        self.assertEqual(targets, {round(block_box(svg, "Main.Tick")[0], 1), round(block_box(svg, "Tick")[0], 1)})

    def test_link_symbols_name_their_targets(self):
        def titles(name):
            return sorted(e.find(SVG + "title").text for e in by_class(self.resource(name), "port-link"))
        self.assertEqual(titles("PLC.RES1"), ["Panel.RES.Far.IN1", "Panel.RES.Far.REQ"])
        self.assertEqual(titles("Panel.RES"), ["PLC.RES1.Add.CNF", "PLC.RES1.Add.OUT"])

    def test_one_symbol_per_port_lists_all_targets(self):
        xml = read("Demo.sys").replace('From="Main.Inline" To="PLC.RES1"', 'From="Main.Inline" To="Panel.RES"')
        found = [e.find(SVG + "title").text for e in by_class(self.resource(xml=xml), "port-link")]
        self.assertIn("Panel.RES.Far.REQ\nPanel.RES.Inline.GO", found)
        self.assertEqual(len(found), 2)

    def test_link_symbol_position(self):
        out = self.resource("PLC.RES1")
        x = float(by_class(out, "port-link")[0].get("transform").split("(")[1].split(",")[0])
        self.assertAlmostEqual(x, block_box(out, "Main.Add")[2] + 1, delta=0.1)
        x = float(by_class(self.resource("Panel.RES"), "port-link")[0].get("transform").split("(")[1].split(",")[0])
        self.assertEqual(x, -20)

    def test_header(self):
        self.assertIn("Demo.PLC.RES1 - First", texts(self.resource()))
        self.assertIn("Demo.PLC.RES2", texts(self.resource("PLC.RES2")))

    def test_missing_resource_type_assumes_start(self):
        svg = self.resource(lib=None)
        self.assertIn("START", instance_ids(svg))
        for port in ("COLD", "WARM", "STOP"):
            self.assertIn(port, texts(svg))
        self.assertIn("MINI_RES", self.warnings)

    def test_empty_resource_has_frame_and_header(self):
        svg = self.resource("PLC.RES2", lib=None)
        self.assertEqual(instance_ids(svg), [])
        left, top, right, bottom = frame(svg)
        self.assertGreater(right - left, 1000)
        self.assertGreater(bottom - top, 500)
        self.assertIn("Demo.PLC.RES2", texts(svg))


class PythonResource(ResourceChecks, PythonConverter, unittest.TestCase):
    pass


class JsResource(ResourceChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()
````

- [ ] **Step 2: Test ausführen**

```bash
python3 tests/test_system_resource.py
```

Erwartet: `FAILED` mit `No view named 'PLC.RES1'`

- [ ] **Step 3: Python ändern**

Patch `iec61499_system_to_svg.py`:

````diff
--- a/iec61499_system_to_svg.py
+++ b/iec61499_system_to_svg.py
@@ -15,8 +15,8 @@
 from typing import Dict, List, Optional, Tuple
 
 from iec61499_network_to_svg import (
-    BlockSizeSettings, Connection, NetworkModel, NetworkParser, TypeResolver,
-    load_block_size_settings, render_network_model,
+    BlockSizeSettings, Connection, FBInstance, NetworkModel, NetworkParser, Port,
+    TypeResolver, load_block_size_settings, render_network_model,
 )
 
 DEFAULT_COLOR = "#A0A0A0"
@@ -241,6 +241,82 @@
                 return False
         return True
 
+    def build_resource(self, device: Device, resource: Resource) -> NetworkModel:
+        path = f"{device.name}.{resource.name}"
+        model = NetworkModel(name=resource.name, root_type="Resource")
+        model.comment = self._title(f"{self.system.name}.{path}", resource.comment)
+
+        local = self._load(resource.network)
+        for inst in self._type_instances(resource, local, model):
+            inst.is_type_fb = True
+            model.instances.append(inst)
+        model.instances.extend(local.instances)
+
+        app_connections = []
+        for app in self.system.applications:
+            app_connections.extend(self._add_mapped(app, path, model))
+
+        names = {inst.name for inst in model.instances}
+        for conn in local.connections:
+            conn.source = self._local_endpoint(conn.source, names)
+            conn.destination = self._local_endpoint(conn.destination, names)
+            model.connections.append(conn)
+        model.connections = [c for c in model.connections if self._known(c, names, path)]
+        model.connections.extend(app_connections)
+        return model
+
+    def _type_instances(self, resource: Resource, local: NetworkModel, model: NetworkModel) -> List[FBInstance]:
+        root = self.types.find("ResourceType", resource.type_name)
+        if root is not None:
+            typed = self._load(root.find("FBNetwork"))
+            model.connections.extend(typed.connections)
+            return typed.instances
+        _warn(f"resource type {resource.type_name} not found")
+        uses_start = any(self._split(e)[0] == "START"
+                         for c in local.connections for e in (c.source, c.destination))
+        if not uses_start or any(i.name == "START" for i in local.instances):
+            return []
+        return [FBInstance(
+            name="START", type_name="E_RESTART", x=100, fb_type="ServiceInterfaceFB", interface_fixed=True,
+            event_outputs=[Port(n, "Event") for n in ("COLD", "WARM", "STOP")])]
+
+    def _add_mapped(self, app: Application, path: str, model: NetworkModel) -> List[Connection]:
+        """Add the FBs mapped to this resource and return the connections among them."""
+        network = self._load(app.network)
+        targets = {i.name: self.system.mappings.get(f"{app.name}.{i.name}") for i in network.instances}
+        mapped = {}
+        for inst in network.instances:
+            target = targets[inst.name]
+            if target and target.resource == path:
+                mapped[inst.name] = inst
+                inst.display_name = inst.name
+                inst.name = f"{app.name}/{inst.name}"
+                inst.mapping_color = target.color
+                model.instances.append(inst)
+
+        inner = []
+        for conn in network.connections:
+            (src, src_port), (dst, dst_port) = self._split(conn.source), self._split(conn.destination)
+            if src in mapped and dst in mapped:
+                conn.source = f"{app.name}/{conn.source}"
+                conn.destination = f"{app.name}/{conn.destination}"
+                inner.append(conn)
+                continue
+            for here, port, there, there_port in ((src, src_port, dst, dst_port), (dst, dst_port, src, src_port)):
+                target = targets.get(there)
+                if here in mapped and target and target.resource:
+                    mapped[here].port_links.setdefault(port, []).append(
+                        f"{target.resource}.{there}.{there_port}")
+        return inner
+
+    @staticmethod
+    def _local_endpoint(endpoint: str, names: set) -> str:
+        """Rewrite App.FB.Port to App/FB.Port; local FB.Port stays as it is."""
+        parts = endpoint.split(".")
+        if len(parts) >= 3 and f"{parts[0]}/{parts[1]}" in names:
+            return f"{parts[0]}/{parts[1]}." + ".".join(parts[2:])
+        return endpoint
+
 
 # ===========================================================================
 # High-Level API
@@ -264,6 +340,8 @@
                             for f in sorted(Path(p).rglob(ext)))
     builder = NetworkViewBuilder(system, types)
     jobs = [("app", a.name, lambda a=a: builder.build_app(a)) for a in system.applications]
+    jobs += [("resource", f"{d.name}.{r.name}", lambda d=d, r=r: builder.build_resource(d, r))
+             for d in system.devices for r in d.resources]
 
     selected = [j for j in jobs if view in ("all", j[0]) and (name is None or j[1] == name)]
     if name is not None and not selected:
````

- [ ] **Step 4: JavaScript ändern**

Patch `iec61499_system_to_svg.js`:

````diff
--- a/iec61499_system_to_svg.js
+++ b/iec61499_system_to_svg.js
@@ -12,7 +12,7 @@
 
 const isNode = typeof module !== 'undefined' && module.exports;
 const net = isNode ? require('./iec61499_network_to_svg.js') : {
-    BlockSizeSettings, NetworkModel, NetworkParser, TypeResolver, loadBlockSizeSettings,
+    BlockSizeSettings, FBInstance, NetworkModel, NetworkParser, Port, TypeResolver, loadBlockSizeSettings,
     renderNetworkModel
 };
 
@@ -231,6 +231,98 @@
         model.connections = model.connections.filter(c => this._known(c, names, model.comment));
         return model;
     }
+
+    buildResource(device, resource) {
+        const path = `${device.name}.${resource.name}`;
+        const model = new net.NetworkModel();
+        model.name = resource.name;
+        model.rootType = "Resource";
+        model.comment = title(`${this.system.name}.${path}`, resource.comment);
+
+        const local = this._load(resource.network);
+        for (const inst of this._typeInstances(resource, local, model)) {
+            inst.isTypeFb = true;
+            model.instances.push(inst);
+        }
+        model.instances.push(...local.instances);
+
+        const appConnections = [];
+        for (const app of this.system.applications) appConnections.push(...this._addMapped(app, path, model));
+
+        const names = new Set(model.instances.map(i => i.name));
+        for (const conn of local.connections) {
+            conn.source = this._localEndpoint(conn.source, names);
+            conn.destination = this._localEndpoint(conn.destination, names);
+            model.connections.push(conn);
+        }
+        model.connections = model.connections.filter(c => this._known(c, names, path));
+        model.connections.push(...appConnections);
+        return model;
+    }
+
+    _typeInstances(resource, local, model) {
+        const root = this.types.find("ResourceType", resource.typeName);
+        if (root) {
+            const typed = this._load(childOf(root, "FBNetwork"));
+            model.connections.push(...typed.connections);
+            return typed.instances;
+        }
+        warn(`resource type ${resource.typeName} not found`);
+        const usesStart = local.connections.some(c =>
+            [c.source, c.destination].some(e => splitEndpoint(e)[0] === "START"));
+        if (!usesStart || local.instances.some(i => i.name === "START")) return [];
+        const start = new net.FBInstance("START", "E_RESTART", 100, 0);
+        start.fbType = "ServiceInterfaceFB";
+        start.interfaceFixed = true;
+        start.eventOutputs = ["COLD", "WARM", "STOP"].map(n => new net.Port(n, "Event"));
+        return [start];
+    }
+
+    // Add the FBs mapped to this resource and return the connections among them.
+    _addMapped(app, path, model) {
+        const network = this._load(app.network);
+        const targets = new Map(network.instances.map(i => [i.name, this.system.mappings.get(`${app.name}.${i.name}`)]));
+        const mapped = new Map();
+        for (const inst of network.instances) {
+            const target = targets.get(inst.name);
+            if (target && target.resource === path) {
+                mapped.set(inst.name, inst);
+                inst.displayName = inst.name;
+                inst.name = `${app.name}/${inst.name}`;
+                inst.mappingColor = target.color;
+                model.instances.push(inst);
+            }
+        }
+
+        const inner = [];
+        for (const conn of network.connections) {
+            const [src, srcPort] = splitEndpoint(conn.source);
+            const [dst, dstPort] = splitEndpoint(conn.destination);
+            if (mapped.has(src) && mapped.has(dst)) {
+                conn.source = `${app.name}/${conn.source}`;
+                conn.destination = `${app.name}/${conn.destination}`;
+                inner.push(conn);
+                continue;
+            }
+            for (const [here, port, there, therePort] of [[src, srcPort, dst, dstPort], [dst, dstPort, src, srcPort]]) {
+                const target = targets.get(there);
+                if (mapped.has(here) && target && target.resource) {
+                    const links = mapped.get(here).portLinks;
+                    (links[port] = links[port] || []).push(`${target.resource}.${there}.${therePort}`);
+                }
+            }
+        }
+        return inner;
+    }
+
+    // Rewrite App.FB.Port to App/FB.Port; local FB.Port stays as it is.
+    _localEndpoint(endpoint, names) {
+        const parts = endpoint.split(".");
+        if (parts.length >= 3 && names.has(`${parts[0]}/${parts[1]}`)) {
+            return `${parts[0]}/${parts[1]}.${parts.slice(2).join(".")}`;
+        }
+        return endpoint;
+    }
 }
 
 // ===========================================================================
@@ -252,6 +344,8 @@
     const builder = new NetworkViewBuilder(system, types);
     const jobs = [
         ...system.applications.map(a => ({ view: "app", name: a.name, build: () => builder.buildApp(a) })),
+        ...system.devices.flatMap(d => d.resources.map(r => (
+            { view: "resource", name: `${d.name}.${r.name}`, build: () => builder.buildResource(d, r) }))),
     ];
     const inView = j => view === "all" || view === j.view;
     const selected = jobs.filter(j => inView(j) && (name === null || j.name === name));
````

- [ ] **Step 5: Tests ausführen**

```bash
python3 tests/test_system_resource.py && python3 tests/test_system_app.py
```

Erwartet: zweimal `OK`

- [ ] **Step 6: Commit**

```bash
git add iec61499_system_to_svg.py iec61499_system_to_svg.js tests/test_system_resource.py
```

```bash
git commit -m "Add resource view" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
```

---

### Task 5: System-Konfiguration

**Files:**
- Modify: `iec61499_system_to_svg.py`, `iec61499_system_to_svg.js`
- Test: `tests/test_system_config.py`, `tests/test_system_cli.py`

**Interfaces:**
- Consumes: `SystemTypeIndex.find("DeviceType", name)`, `NetworkModel.extra_svg`, `fit_header_text`.
- Produces: `SystemConfigRenderer(types, settings, show_shadow, show_grid).render(system) -> str`; `link_points(device_box, segment_box)`; `darker_color(hex)`.

- [ ] **Step 1: Fehlschlagende Tests schreiben**

Datei `tests/test_system_config.py`:

````python
"""System configuration view."""
import unittest

from common import JsConverter, PythonConverter, SVG, by_class, element, frame, read, texts


def box(svg, element_id):
    rect = element(svg, element_id).find(SVG + "rect")
    return tuple(float(rect.get(k)) for k in ("x", "y", "width", "height"))


class ConfigChecks:
    def config(self, xml=None, **options):
        return self.system(xml or read("Demo.sys"), view="sysconf", **options)[("sysconf", "")]

    def links(self, svg):
        return [[tuple(map(float, p.split(","))) for p in e.get("points").split()] for e in by_class(svg, "link")]

    def test_segment_geometry(self):
        self.assertEqual(box(self.config(), "segment_Net"), (90, 45, 300, 29))

    def test_device_geometry(self):
        x, y, width, height = box(self.config(), "device_PLC")
        self.assertEqual((x, y), (75, 167))  # 1000 * 0.15 + one line for the name
        self.assertEqual(height, (17 + 10 + 1) + (3 * 17 + 1) + 2 * 21)
        self.assertEqual(width, len("RES1:MINI_RES") * 8.5 + 10 + 10)

    def test_parameters_in_type_order_then_extra(self):
        svg = self.config()
        labels = ["".join(t.itertext()) for t in element(svg, "device_PLC").iter(SVG + "text")]
        self.assertEqual([t for t in labels if t in ("MGR_ID", "PRIO", "EXTRA")], ["MGR_ID", "PRIO", "EXTRA"])
        self.assertIn('WSTRING#"localhost:61499"', labels)
        self.assertIn('WSTRING#"x"', labels)
        self.assertFalse([t for t in labels if t.startswith("INT#")])

    def test_types_without_namespace(self):
        self.assertFalse([t for t in texts(self.config()) if "::" in t])

    def test_separator_color(self):
        lines = element(self.config(), "device_PLC").findall(SVG + "line")
        self.assertEqual([line.get("stroke") for line in lines], ["#994D00"] * 2)

    def test_link_below_segment_is_vertical(self):
        svg = self.config()
        (start, end), _ = self.links(svg)
        x, y, w, h = box(svg, "device_PLC")
        self.assertEqual(start, (end[0], 74))
        self.assertAlmostEqual(end[1], y - 17, delta=0.1)
        self.assertTrue(x <= end[0] <= x + w)

    def test_link_beside_segment_has_one_bend(self):
        svg = self.config()
        _, (start, bend, end) = self.links(svg)
        self.assertEqual(start, (390, 59.5))
        self.assertEqual(bend, (end[0], 59.5))
        self.assertAlmostEqual(end[0], box(svg, "device_Panel")[0], delta=0.1)

    def test_link_style(self):
        self.assertEqual({(e.get("stroke"), e.get("stroke-width")) for e in by_class(self.config(), "link")},
                         {("#78D291", "3")})

    def test_everything_inside_the_frame(self):
        svg = self.config(read("Demo.sys").replace('x="6000" y="100"', 'x="16000" y="9000"'))
        left, top, right, bottom = frame(svg)
        for name in ("device_PLC", "device_Panel", "segment_Net"):
            x, y, w, h = box(svg, name)
            self.assertGreaterEqual(x, left + 20)
            self.assertGreaterEqual(y, top + 20)
            self.assertLessEqual(x + w, right - 20)
            self.assertLessEqual(y + h, bottom - 20)
        value_width = len('WSTRING#"localhost:61499"') * 8.5
        self.assertGreaterEqual(box(svg, "device_PLC")[0] - 3 - value_width, left + 19.9)

    def test_header(self):
        self.assertIn("Demo - Test system", texts(self.config()))

    def test_missing_device_type(self):
        labels = texts(self.config(lib=None))
        self.assertIn('WSTRING#"localhost:61499"', labels)
        self.assertNotIn("PRIO", labels)
        self.assertIn("MINI_DEV", self.warnings)

    def test_unknown_link_is_ignored_with_warning(self):
        svg = self.config(read("Demo.sys").replace('CommResource="Panel"', 'CommResource="Gone"'))
        self.assertEqual(len(self.links(svg)), 1)
        self.assertIn("Gone", self.warnings)

    def test_system_without_devices(self):
        svg = self.config('<System Name="Empty"/>')
        self.assertIn("Empty", texts(svg))


class PythonConfig(ConfigChecks, PythonConverter, unittest.TestCase):
    pass


class JsConfig(ConfigChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()
````

Datei `tests/test_system_cli.py`:

````python
"""Command line, type lookup, fonts, and Python against JavaScript."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, LIB, ROOT, SVG, JsConverter, PythonConverter, read

FILES = ["Demo.app.Main.svg", "Demo.app.Second.svg", "Demo.res.PLC.RES1.svg", "Demo.res.PLC.RES2.svg",
         "Demo.res.Panel.RES.svg", "Demo.sysconf.svg"]


class CliChecks:
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def run_cli(self, *args):
        return subprocess.run([*self.command, *map(str, args)], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)

    def test_writes_all_views_to_directory(self):
        done = self.run_cli(FIXTURES / "Demo.sys", "-o", self.dir / "out", "--type-lib", LIB)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(p.name for p in (self.dir / "out").iterdir()), sorted(FILES))

    def test_default_directory_is_that_of_the_input(self):
        shutil.copy(FIXTURES / "Demo.sys", self.dir)
        self.run_cli(self.dir / "Demo.sys", "--view", "sysconf")
        self.assertTrue((self.dir / "Demo.sysconf.svg").exists())

    def test_single_file_and_stdout(self):
        select = ["--view", "resource", "--name", "PLC.RES1", "--type-lib", LIB]
        done = self.run_cli(FIXTURES / "Demo.sys", *select, "-o", self.dir / "one.svg")
        self.assertEqual(done.returncode, 0, done.stderr)
        printed = self.run_cli(FIXTURES / "Demo.sys", *select, "--stdout").stdout
        self.assertEqual(printed.strip(), (self.dir / "one.svg").read_text(encoding="utf-8").strip())

    def test_single_file_needs_exactly_one_view(self):
        done = self.run_cli(FIXTURES / "Demo.sys", "-o", self.dir / "one.svg")
        self.assertEqual(done.returncode, 1)
        self.assertIn("6 views", done.stderr)
        self.assertEqual(self.run_cli(FIXTURES / "Demo.sys", "--stdout").returncode, 1)

    def test_errors_exit_with_one(self):
        for args in ([LIB / "Adder.fbt"], [self.dir / "missing.sys"], [FIXTURES / "Demo.sys", "--name", "Nope"]):
            with self.subTest(args):
                done = self.run_cli(*args)
                self.assertEqual(done.returncode, 1)
                self.assertIn("Error", done.stderr)


class PythonCli(CliChecks, unittest.TestCase):
    command = [sys.executable, "iec61499_system_to_svg.py"]

    def test_batch_continues_after_an_error(self):
        source = self.dir / "in"
        source.mkdir()
        (source / "A.sys").write_text("<System", encoding="utf-8")
        shutil.copy(FIXTURES / "Demo.sys", source / "B.sys")
        done = self.run_cli(source, "--batch", "-o", self.dir / "out")
        self.assertEqual(done.returncode, 1)
        self.assertIn("A.sys", done.stderr)
        self.assertEqual(len(list((self.dir / "out").iterdir())), 6)


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class JsCli(CliChecks, unittest.TestCase):
    command = ["node", "iec61499_system_to_svg.js"]


class TypeLookupChecks:
    """Two versions and a foreign package of the same device type."""

    def test_package_then_highest_version(self):
        with tempfile.TemporaryDirectory() as folder:
            for file, package, version, param in (("a", "mini", "1.9", "OLD"), ("b", "mini", "1.10", "NEW"),
                                                  ("c", "other", "9.0", "FOREIGN")):
                (Path(folder) / f"{file}.dev").write_text(
                    f'<DeviceType Name="MINI_DEV"><VersionInfo Version="{version}"/>'
                    f'<CompilerInfo packageName="{package}"/><VarDeclaration Name="{param}" Type="INT"/></DeviceType>',
                    encoding="utf-8")
            svg = self.system(read("Demo.sys"), lib=Path(folder), view="sysconf")[("sysconf", "")]
        self.assertIn(">NEW<", svg)
        self.assertNotIn(">OLD<", svg)
        self.assertNotIn(">FOREIGN<", svg)


class PythonTypeLookup(TypeLookupChecks, PythonConverter, unittest.TestCase):
    pass


class JsTypeLookup(TypeLookupChecks, JsConverter, unittest.TestCase):
    pass


class FontTest(PythonConverter, unittest.TestCase):
    def test_every_text_uses_a_tgl_font(self):
        for view, svg in self.system(read("Demo.sys")).items():
            for text in ET.fromstring(svg).iter(SVG + "text"):
                if text.get("font-family", "").startswith("'TGL 0-1"):
                    continue
                self.assertIn("".join(text.itertext()), ("A", "B", "C", "S", "Si"), view)  # type icon letters


def shape(svg: str) -> list:
    """Reduce an SVG to elements, attributes and texts, with numbers rounded."""
    def clean(value):
        return re.sub(r"-?\d+\.\d+", lambda m: f"{float(m.group()):.0f}", " ".join(value.split()))
    root = ET.fromstring(svg)
    return [(e.tag, sorted((k, clean(v)) for k, v in e.attrib.items() if k in ("id", "class", "fill", "stroke")),
             (e.text or "").strip()) for e in root.iter() if not e.tag.endswith("style")]


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class PythonAgainstJs(unittest.TestCase):
    def test_same_elements_texts_and_colors(self):
        python, js = PythonConverter().system(read("Demo.sys")), JsConverter().system(read("Demo.sys"))
        self.assertEqual(list(python), list(js))
        for view in python:
            with self.subTest(view):
                self.assertEqual(shape(python[view]), shape(js[view]))


if __name__ == "__main__":
    unittest.main()
````

- [ ] **Step 2: Tests ausführen**

```bash
python3 tests/test_system_config.py; python3 tests/test_system_cli.py
```

Erwartet: zweimal `FAILED`: die Ansicht `sysconf` fehlt

- [ ] **Step 3: Python ändern**

Patch `iec61499_system_to_svg.py`:

````diff
--- a/iec61499_system_to_svg.py
+++ b/iec61499_system_to_svg.py
@@ -7,6 +7,7 @@
 """
 
 import argparse
+import colorsys
 import re
 import sys
 import xml.etree.ElementTree as ET
@@ -15,8 +16,9 @@
 from typing import Dict, List, Optional, Tuple
 
 from iec61499_network_to_svg import (
-    BlockSizeSettings, Connection, FBInstance, NetworkModel, NetworkParser, Port,
-    TypeResolver, load_block_size_settings, render_network_model,
+    BlockSizeSettings, Connection, FBInstance, NetworkLayoutEngine, NetworkModel,
+    NetworkParser, NetworkSVGRenderer, Port, TypeResolver, _format_parameter_value,
+    _truncate_label, _xml_escape, load_block_size_settings, render_network_model,
 )
 
 DEFAULT_COLOR = "#A0A0A0"
@@ -25,6 +27,10 @@
 
 def _warn(message: str):
     print(f"Warning: {message}", file=sys.stderr)
+
+
+def _short(type_name: str) -> str:
+    return type_name.split("::")[-1]
 
 
 def _parse_color(elem: ET.Element) -> str:
@@ -34,6 +40,13 @@
             if match and all(int(v) <= 255 for v in match.groups()):
                 return "#" + "".join(f"{int(v):02X}" for v in match.groups())
     return DEFAULT_COLOR
+
+
+def darker_color(hex_color: str) -> str:
+    """Scale HSL lightness by 0.6, the counterpart of the renderer's _lighter_color."""
+    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
+    h, l, s = colorsys.rgb_to_hls(r, g, b)
+    return "#" + "".join(f"{int(v * 255 + 0.5):02X}" for v in colorsys.hls_to_rgb(h, l * 0.6, s))
 
 
 # ===========================================================================
@@ -319,6 +332,169 @@
 
 
 # ===========================================================================
+# System Configuration View
+# ===========================================================================
+
+Box = Tuple[float, float, float, float]  # x, y, w, h
+
+
+def link_points(device: Box, segment: Box) -> List[Tuple[float, float]]:
+    """Route a link from the segment to the device border like 4diac's LinkConnectionRouter."""
+    dx, dy, dw, dh = device
+    sx, sy, sw, sh = segment
+    cx, cy, mx, my = dx + dw / 2, dy + dh / 2, sx + sw / 2, sy + sh / 2
+    reach = max(abs(mx - cx) / dw, abs(my - cy) / dh)
+    end = (cx + (mx - cx) * 0.5 / reach, cy + (my - cy) * 0.5 / reach) if reach else (cx, dy)
+    if end[0] < sx:
+        return [(sx, my), (end[0], my), end]
+    if end[0] > sx + sw:
+        return [(sx + sw, my), (end[0], my), end]
+    return [(end[0], sy + sh if cy > my else sy), end]
+
+
+class SystemConfigRenderer:
+    """Renders devices, resources, segments and links."""
+
+    LINE_HEIGHT = 17
+    MIN_WIDTH, MIN_HEIGHT = 1112, 574
+    HEADER_HEIGHT, PAD_V, CLEARANCE = 25, 117, 20
+
+    def __init__(self, types: SystemTypeIndex, settings: BlockSizeSettings,
+                 show_shadow: bool = True, show_grid: bool = False):
+        self.types = types
+        self.settings = settings
+        self.layout = NetworkLayoutEngine(settings=settings)
+        self.renderer = NetworkSVGRenderer(show_shadow=show_shadow, show_grid=show_grid, settings=settings)
+        self.shadow = ' filter="url(#dropShadow)"' if show_shadow else ""
+
+    def _text(self, x: float, y: float, text: str, anchor: str = "start",
+              italic: bool = False, bold: bool = False) -> str:
+        family = self.renderer.FONT_FAMILY_ITALIC if italic else self.renderer.FONT_FAMILY
+        weight = ' font-weight="bold"' if bold else ""
+        return (f'<text x="{x:.1f}" y="{y + self.renderer.FONT_SIZE * 0.35:.1f}" font-family="{family}"'
+                f' font-size="{self.renderer.FONT_SIZE}"{weight} fill="#000000" text-anchor="{anchor}">'
+                f'{_xml_escape(text)}</text>')
+
+    def _width(self, text: str, italic: bool = False) -> float:
+        return self.layout._measure_text(text, italic=italic)
+
+    def _device_ports(self, device: Device) -> List[Port]:
+        root = self.types.find("DeviceType", device.type_name)
+        ports = []
+        if root is None:
+            _warn(f"device type {device.type_name} not found")
+        else:
+            ports = [Port(v.get("Name", ""), v.get("Type", "")) for v in root.iter("VarDeclaration")]
+        known = {p.name for p in ports}
+        return ports + [Port(name, "WSTRING") for name in device.parameters if name not in known]
+
+    def _name_and_type(self, x: float, y: float, name: str, type_name: str, bold: bool) -> str:
+        """Render 'name : type' starting at x."""
+        name_w, colon_w = self._width(name), self._width(":")
+        return "".join([
+            self._text(x, y, name, bold=bold),
+            self._text(x + name_w + 5, y, ":"),
+            self._text(x + name_w + 10 + colon_w, y, type_name, italic=True)])
+
+    def _name_and_type_width(self, name: str, type_name: str) -> float:
+        return self._width(name) + 10 + self._width(":") + self._width(type_name, italic=True)
+
+    def _render_segment(self, segment: Segment, box: Box) -> str:
+        x, y, w, h = box
+        type_name = _short(segment.type_name)
+        text_x = x + (w - self._name_and_type_width(segment.name, type_name)) / 2
+        return (f'    <g id="segment_{_xml_escape(segment.name)}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}"'
+                f' height="{h:.1f}" rx="6" fill="{segment.color}"{self.shadow}/>'
+                f'{self._name_and_type(text_x, y + h / 2, segment.name, type_name, True)}</g>')
+
+    def _device_size(self, device: Device, ports: List[Port]) -> Tuple[float, float]:
+        lh = self.LINE_HEIGHT
+        width = max([self._width(device.name), self._width(_short(device.type_name), italic=True) + 10]
+                    + [self._width(p.name) + 12 for p in ports]
+                    + [self._name_and_type_width(r.name, _short(r.type_name)) + 10 for r in device.resources])
+        height = (lh + 11) + (lh * len(ports) + 1) + (lh + 4) * len(device.resources)
+        return width, height
+
+    def _param_text(self, device: Device, port: Port) -> str:
+        if port.name not in device.parameters:
+            return ""
+        value = _format_parameter_value(device.parameters[port.name], port.port_type)
+        return _truncate_label(value, self.settings.max_value_label_size)
+
+    def _render_device(self, device: Device, ports: List[Port], box: Box) -> str:
+        lh = self.LINE_HEIGHT
+        x, y, w, h = box
+        line = f'stroke="{darker_color(device.color)}" stroke-width="1"/>'
+        parts = [f'    <g id="device_{_xml_escape(device.name)}">',
+                 self._text(x + w / 2, y - lh / 2, device.name, "middle", bold=True),
+                 f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3"'
+                 f' fill="{device.color}"{self.shadow}/>',
+                 self._text(x + w / 2, y + lh / 2, _short(device.type_name), "middle", italic=True)]
+        cur = y + lh + 10
+        parts.append(f'<line x1="{x:.1f}" y1="{cur + 0.5:.1f}" x2="{x + w:.1f}" y2="{cur + 0.5:.1f}" {line}')
+        cur += 1
+        for port in ports:
+            mid = cur + lh / 2
+            color = self.renderer._get_port_color(port.port_type)
+            parts.append(f'<polygon points="{x:.1f},{mid - 5:.1f} {x + 5:.1f},{mid:.1f} {x:.1f},{mid + 5:.1f}"'
+                         f' fill="{color}"/>')
+            parts.append(self._text(x + 6, mid, port.name))
+            value = self._param_text(device, port)
+            if value:
+                parts.append(self._text(x - 3, mid, value, "end"))
+            cur += lh
+        parts.append(f'<line x1="{x:.1f}" y1="{cur + 0.5:.1f}" x2="{x + w:.1f}" y2="{cur + 0.5:.1f}" {line}')
+        cur += 1
+        for resource in device.resources:
+            parts.append(self._name_and_type(x + 5, cur + (lh + 4) / 2, resource.name,
+                                             _short(resource.type_name), False))
+            cur += lh + 4
+        parts.append("</g>")
+        return "".join(parts)
+
+    def render(self, system: SystemModel) -> str:
+        scale, lh = self.layout.SCALE, self.LINE_HEIGHT
+        body, xs, ys = [], [], []
+        segment_boxes, device_boxes = {}, {}
+
+        for segment in system.segments:
+            segment_boxes[segment.name] = (segment.x * scale, segment.y * scale, segment.width * scale, lh + 12)
+        for device in system.devices:
+            ports = self._device_ports(device)
+            width, height = self._device_size(device, ports)
+            x, y = device.x * scale, device.y * scale + lh
+            device_boxes[device.name] = (x, y - lh, width, height + lh)
+            body.append(self._render_device(device, ports, (x, y, width, height)))
+            xs.extend(x - 3 - self._width(self._param_text(device, p)) for p in ports)
+
+        colors = {s.name: s.color for s in system.segments}
+        links = []
+        for segment_name, device_name in system.links:
+            points = link_points(device_boxes[device_name], segment_boxes[segment_name])
+            xs.extend(p[0] for p in points)
+            ys.extend(p[1] for p in points)
+            pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
+            links.append(f'    <polyline class="link" points="{pts}" fill="none"'
+                         f' stroke="{colors[segment_name]}" stroke-width="3"/>')
+        segments = [self._render_segment(s, segment_boxes[s.name]) for s in system.segments]
+        for x, y, w, h in list(segment_boxes.values()) + list(device_boxes.values()):
+            xs.extend([x, x + w])
+            ys.extend([y, y + h])
+
+        model = NetworkModel(name=system.name, root_type="SystemConfiguration")
+        model.comment = NetworkViewBuilder._title(system.name, system.comment)
+        model.extra_svg = "\n".join(['  <g id="system_configuration">'] + links + segments + body + ["  </g>"])
+        left, right, top, bottom = min(xs, default=0), max(xs, default=0), min(ys, default=0), max(ys, default=0)
+        width = max(right - left + 2 * self.CLEARANCE, self.MIN_WIDTH)
+        height = max(bottom - top + 2 * self.PAD_V + self.HEADER_HEIGHT, self.MIN_HEIGHT)
+        frame_x, frame_y = (left + right - width) / 2, top - self.PAD_V - self.HEADER_HEIGHT
+        model.header_rect = (frame_x, frame_y, width, self.HEADER_HEIGHT)
+        model.outer_border_rect = (frame_x, frame_y, width, height)
+        self.layout.fit_header_text(model)
+        return self.renderer.render(model, self.layout)
+
+
+# ===========================================================================
 # High-Level API
 # ===========================================================================
 
@@ -342,6 +518,7 @@
     jobs = [("app", a.name, lambda a=a: builder.build_app(a)) for a in system.applications]
     jobs += [("resource", f"{d.name}.{r.name}", lambda d=d, r=r: builder.build_resource(d, r))
              for d in system.devices for r in d.resources]
+    jobs.append(("sysconf", "", None))
 
     selected = [j for j in jobs if view in ("all", j[0]) and (name is None or j[1] == name)]
     if name is not None and not selected:
@@ -351,8 +528,11 @@
     resolver = TypeResolver(paths)
     result = []
     for kind, view_name, build in selected:
-        resolver._type_cache.clear()  # resolving extends cached port lists; keep views independent
-        svg = render_network_model(build(), resolver, settings, show_shadow, show_grid)
+        if build is None:
+            svg = SystemConfigRenderer(types, settings, show_shadow, show_grid).render(system)
+        else:
+            resolver._type_cache.clear()  # resolving extends cached port lists; keep views independent
+            svg = render_network_model(build(), resolver, settings, show_shadow, show_grid)
         result.append(SystemView(kind, view_name, svg))
     return result
 
````

- [ ] **Step 4: JavaScript ändern**

Patch `iec61499_system_to_svg.js`:

````diff
--- a/iec61499_system_to_svg.js
+++ b/iec61499_system_to_svg.js
@@ -12,8 +12,8 @@
 
 const isNode = typeof module !== 'undefined' && module.exports;
 const net = isNode ? require('./iec61499_network_to_svg.js') : {
-    BlockSizeSettings, FBInstance, NetworkModel, NetworkParser, Port, TypeResolver, loadBlockSizeSettings,
-    renderNetworkModel
+    BlockSizeSettings, FBInstance, NetworkLayoutEngine, NetworkModel, NetworkParser, NetworkSVGRenderer,
+    Port, TypeResolver, _formatParameterValue, _truncateLabel, _xmlEscape, loadBlockSizeSettings, renderNetworkModel
 };
 
 const DEFAULT_COLOR = "#A0A0A0";
@@ -61,6 +61,26 @@
         if (match && values.every(v => v <= 255)) return toHex(values);
     }
     return DEFAULT_COLOR;
+}
+
+// Scale HSL lightness by 0.6, the counterpart of the renderer's _lighterColor.
+function darkerColor(hexColor) {
+    const [r, g, b] = [1, 3, 5].map(i => parseInt(hexColor.substr(i, 2), 16) / 255);
+    const max = Math.max(r, g, b), min = Math.min(r, g, b), delta = max - min;
+    const light = (max + min) / 2;
+    let hue = 0, sat = 0;
+    if (delta > 0) {
+        sat = delta / (1 - Math.abs(2 * light - 1));
+        if (max === r) hue = ((g - b) / delta + 6) % 6;
+        else if (max === g) hue = (b - r) / delta + 2;
+        else hue = (r - g) / delta + 4;
+    }
+    const l = light * 0.6;
+    const channel = n => {
+        const k = (n + hue * 2) % 12;
+        return Math.floor((l - sat * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))) * 255 + 0.5);
+    };
+    return toHex([channel(0), channel(8), channel(4)]);
 }
 
 // ===========================================================================
@@ -326,6 +346,176 @@
 }
 
 // ===========================================================================
+// System Configuration View
+// ===========================================================================
+
+// Route a link from the segment to the device border like 4diac's LinkConnectionRouter.
+// Boxes are [x, y, w, h].
+function linkPoints([dx, dy, dw, dh], [sx, sy, sw, sh]) {
+    const cx = dx + dw / 2, cy = dy + dh / 2, mx = sx + sw / 2, my = sy + sh / 2;
+    const reach = Math.max(Math.abs(mx - cx) / dw, Math.abs(my - cy) / dh);
+    const end = reach ? [cx + (mx - cx) * 0.5 / reach, cy + (my - cy) * 0.5 / reach] : [cx, dy];
+    if (end[0] < sx) return [[sx, my], [end[0], my], end];
+    if (end[0] > sx + sw) return [[sx + sw, my], [end[0], my], end];
+    return [[end[0], cy > my ? sy + sh : sy], end];
+}
+
+// Renders devices, resources, segments and links.
+class SystemConfigRenderer {
+    constructor(types, options) {
+        this.LINE_HEIGHT = 17;
+        this.MIN_WIDTH = 1112;
+        this.MIN_HEIGHT = 574;
+        this.HEADER_HEIGHT = 25;
+        this.PAD_V = 117;
+        this.CLEARANCE = 20;
+        this.types = types;
+        this.settings = options.settings;
+        this.layout = new net.NetworkLayoutEngine(options.settings);
+        this.renderer = new net.NetworkSVGRenderer(options);
+        this.shadow = options.showShadow !== false ? ' filter="url(#dropShadow)"' : "";
+    }
+
+    _text(x, y, text, { anchor = "start", italic = false, bold = false } = {}) {
+        const r = this.renderer;
+        return `<text x="${x.toFixed(1)}" y="${(y + r.FONT_SIZE * 0.35).toFixed(1)}"`
+            + ` font-family="${italic ? r.FONT_FAMILY_ITALIC : r.FONT_FAMILY}" font-size="${r.FONT_SIZE}"`
+            + `${bold ? ' font-weight="bold"' : ""} fill="#000000" text-anchor="${anchor}">${net._xmlEscape(text)}</text>`;
+    }
+
+    _width(text, italic = false) {
+        return this.layout._measureText(text, italic);
+    }
+
+    _devicePorts(device) {
+        const root = this.types.find("DeviceType", device.typeName);
+        if (!root) warn(`device type ${device.typeName} not found`);
+        const ports = root ? Array.from(root.getElementsByTagName("VarDeclaration"))
+            .map(v => new net.Port(attr(v, "Name"), attr(v, "Type"))) : [];
+        const known = new Set(ports.map(p => p.name));
+        return ports.concat(Object.keys(device.parameters).filter(n => !known.has(n)).map(n => new net.Port(n, "WSTRING")));
+    }
+
+    // Render "name : type" starting at x.
+    _nameAndType(x, y, name, typeName, bold) {
+        const nameW = this._width(name), colonW = this._width(":");
+        return this._text(x, y, name, { bold }) + this._text(x + nameW + 5, y, ":")
+            + this._text(x + nameW + 10 + colonW, y, typeName, { italic: true });
+    }
+
+    _nameAndTypeWidth(name, typeName) {
+        return this._width(name) + 10 + this._width(":") + this._width(typeName, true);
+    }
+
+    _renderSegment(segment, [x, y, w, h]) {
+        const typeName = shortName(segment.typeName);
+        const textX = x + (w - this._nameAndTypeWidth(segment.name, typeName)) / 2;
+        return `    <g id="segment_${net._xmlEscape(segment.name)}"><rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}"`
+            + ` height="${h.toFixed(1)}" rx="6" fill="${segment.color}"${this.shadow}/>`
+            + `${this._nameAndType(textX, y + h / 2, segment.name, typeName, true)}</g>`;
+    }
+
+    _deviceSize(device, ports) {
+        const lh = this.LINE_HEIGHT;
+        const width = Math.max(
+            this._width(device.name), this._width(shortName(device.typeName), true) + 10,
+            ...ports.map(p => this._width(p.name) + 12),
+            ...device.resources.map(r => this._nameAndTypeWidth(r.name, shortName(r.typeName)) + 10));
+        const height = (lh + 11) + (lh * ports.length + 1) + (lh + 4) * device.resources.length;
+        return [width, height];
+    }
+
+    _paramText(device, port) {
+        if (!(port.name in device.parameters)) return "";
+        const value = net._formatParameterValue(device.parameters[port.name], port.portType);
+        return net._truncateLabel(value, this.settings.maxValueLabelSize);
+    }
+
+    _renderDevice(device, ports, [x, y, w, h]) {
+        const lh = this.LINE_HEIGHT;
+        const line = at => `<line x1="${x.toFixed(1)}" y1="${(at + 0.5).toFixed(1)}" x2="${(x + w).toFixed(1)}" y2="${(at + 0.5).toFixed(1)}"`
+            + ` stroke="${darkerColor(device.color)}" stroke-width="1"/>`;
+        const parts = [
+            `    <g id="device_${net._xmlEscape(device.name)}">`,
+            this._text(x + w / 2, y - lh / 2, device.name, { anchor: "middle", bold: true }),
+            `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="3" fill="${device.color}"${this.shadow}/>`,
+            this._text(x + w / 2, y + lh / 2, shortName(device.typeName), { anchor: "middle", italic: true })
+        ];
+        let cur = y + lh + 10;
+        parts.push(line(cur));
+        cur += 1;
+        for (const port of ports) {
+            const mid = cur + lh / 2;
+            parts.push(`<polygon points="${x.toFixed(1)},${(mid - 5).toFixed(1)} ${(x + 5).toFixed(1)},${mid.toFixed(1)} ${x.toFixed(1)},${(mid + 5).toFixed(1)}"`
+                + ` fill="${this.renderer._getPortColor(port.portType)}"/>`);
+            parts.push(this._text(x + 6, mid, port.name));
+            const value = this._paramText(device, port);
+            if (value) parts.push(this._text(x - 3, mid, value, { anchor: "end" }));
+            cur += lh;
+        }
+        parts.push(line(cur));
+        cur += 1;
+        for (const resource of device.resources) {
+            parts.push(this._nameAndType(x + 5, cur + (lh + 4) / 2, resource.name, shortName(resource.typeName), false));
+            cur += lh + 4;
+        }
+        parts.push("</g>");
+        return parts.join("");
+    }
+
+    render(system) {
+        const scale = this.layout.SCALE, lh = this.LINE_HEIGHT;
+        const body = [], links = [], xs = [], ys = [];
+        const segmentBoxes = new Map(), deviceBoxes = new Map(), colors = new Map();
+
+        for (const s of system.segments) {
+            segmentBoxes.set(s.name, [s.x * scale, s.y * scale, s.width * scale, lh + 12]);
+            colors.set(s.name, s.color);
+        }
+        for (const device of system.devices) {
+            const ports = this._devicePorts(device);
+            const [width, height] = this._deviceSize(device, ports);
+            const x = device.x * scale, y = device.y * scale + lh;
+            deviceBoxes.set(device.name, [x, y - lh, width, height + lh]);
+            body.push(this._renderDevice(device, ports, [x, y, width, height]));
+            for (const p of ports) xs.push(x - 3 - this._width(this._paramText(device, p)));
+        }
+        for (const [segmentName, deviceName] of system.links) {
+            const points = linkPoints(deviceBoxes.get(deviceName), segmentBoxes.get(segmentName));
+            for (const [px, py] of points) {
+                xs.push(px);
+                ys.push(py);
+            }
+            links.push(`    <polyline class="link" points="${points.map(p => p.map(v => v.toFixed(1)).join(",")).join(" ")}" fill="none"`
+                + ` stroke="${colors.get(segmentName)}" stroke-width="3"/>`);
+        }
+        const segments = system.segments.map(s => this._renderSegment(s, segmentBoxes.get(s.name)));
+        for (const [x, y, w, h] of [...segmentBoxes.values(), ...deviceBoxes.values()]) {
+            xs.push(x, x + w);
+            ys.push(y, y + h);
+        }
+        if (xs.length === 0) {
+            xs.push(0);
+            ys.push(0);
+        }
+
+        const model = new net.NetworkModel();
+        model.name = system.name;
+        model.rootType = "SystemConfiguration";
+        model.comment = title(system.name, system.comment);
+        model.extraSvg = ['  <g id="system_configuration">', ...links, ...segments, ...body, "  </g>"].join("\n");
+        const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
+        const w = Math.max(right - left + 2 * this.CLEARANCE, this.MIN_WIDTH);
+        const h = Math.max(bottom - top + 2 * this.PAD_V + this.HEADER_HEIGHT, this.MIN_HEIGHT);
+        const x = (left + right - w) / 2, y = top - this.PAD_V - this.HEADER_HEIGHT;
+        model.headerRect = { x, y, w, h: this.HEADER_HEIGHT };
+        model.outerBorderRect = { x, y, w, h };
+        this.layout.fitHeaderText(model);
+        return this.renderer.render(model, this.layout);
+    }
+}
+
+// ===========================================================================
 // High-Level API
 // ===========================================================================
 
@@ -346,6 +536,7 @@
         ...system.applications.map(a => ({ view: "app", name: a.name, build: () => builder.buildApp(a) })),
         ...system.devices.flatMap(d => d.resources.map(r => (
             { view: "resource", name: `${d.name}.${r.name}`, build: () => builder.buildResource(d, r) }))),
+        { view: "sysconf", name: "", build: null }
     ];
     const inView = j => view === "all" || view === j.view;
     const selected = jobs.filter(j => inView(j) && (name === null || j.name === name));
@@ -356,7 +547,9 @@
     return selected.map(job => ({
         view: job.view,
         name: job.name,
-        svg: net.renderNetworkModel(job.build(), new net.TypeResolver(options.typeLibXmls || {}), renderOptions)
+        svg: job.build
+            ? net.renderNetworkModel(job.build(), new net.TypeResolver(options.typeLibXmls || {}), renderOptions)
+            : new SystemConfigRenderer(types, renderOptions).render(system)
     }));
 }
 
@@ -418,7 +611,7 @@
     }
 }
 
-const api = { convertSystemToSvgs, outputName, SystemParser, SystemTypeIndex, NetworkViewBuilder };
+const api = { convertSystemToSvgs, outputName, SystemParser, SystemTypeIndex, NetworkViewBuilder, SystemConfigRenderer, linkPoints, darkerColor };
 
 if (isNode) {
     module.exports = api;
````

- [ ] **Step 5: Alle Tests ausführen**

```bash
python3 -m unittest discover -s tests
```

Erwartet: `OK`, keiner übersprungen

- [ ] **Step 6: Commit**

```bash
git add iec61499_system_to_svg.py iec61499_system_to_svg.js tests/test_system_config.py tests/test_system_cli.py
```

```bash
git commit -m "Add system configuration view" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
```

---

### Task 6: Testseite, Dokumentation und Sichtprüfung

**Files:**
- Create: `test_iec61499_system_to_svg.html`
- Modify: `README.md`, `CLAUDE.md`

**Interfaces:**
- Consumes: `convertSystemToSvgs`, `systemSvgFileName` aus Task 3.

- [ ] **Step 1: Testseite anlegen**

Datei `test_iec61499_system_to_svg.html`:

````html
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>IEC 61499 System to SVG Converter</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            margin: 20px;
            background-color: #f5f5f5;
        }
        h1 {
            color: #333;
        }
        .container {
            display: flex;
            gap: 20px;
            flex-wrap: wrap;
        }
        .panel {
            background: white;
            padding: 15px;
            border-radius: 8px;
            box-shadow: 0 2px 5px rgba(0,0,0,0.1);
        }
        .input-panel {
            flex: 1;
            min-width: 400px;
        }
        .output-panel {
            flex: 2;
            min-width: 600px;
        }
        textarea {
            width: 100%;
            height: 350px;
            font-family: monospace;
            font-size: 12px;
            border: 1px solid #ccc;
            border-radius: 4px;
            padding: 10px;
            box-sizing: border-box;
        }
        button {
            background-color: #4CAF50;
            color: white;
            padding: 10px 20px;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            margin: 10px 5px 10px 0;
        }
        button:hover {
            background-color: #45a049;
        }
        button.secondary {
            background-color: #607D8B;
        }
        button.secondary:hover {
            background-color: #546E7A;
        }
        .options {
            margin: 10px 0;
        }
        .options label {
            margin-right: 15px;
        }
        #svgOutput {
            border: 1px solid #ccc;
            border-radius: 4px;
            padding: 10px;
            background: white;
            min-height: 400px;
            overflow: auto;
            position: relative;
        }
        #svgOutput svg {
            max-width: none;
        }
        .zoom-controls {
            margin: 10px 0;
        }
        .zoom-controls button {
            padding: 5px 15px;
            margin-right: 5px;
        }
        .zoom-controls span {
            margin: 0 10px;
            font-weight: bold;
        }
        #error {
            color: red;
            margin-top: 10px;
        }
        .type-lib-section {
            margin: 10px 0;
            padding: 10px;
            background: #f9f9f9;
            border-radius: 4px;
        }
        .type-lib-section h4 {
            margin: 0 0 8px 0;
            color: #555;
        }
        #typeLibStatus {
            color: #666;
            font-size: 12px;
            margin-top: 5px;
        }
    </style>
</head>
<body>
    <h1>IEC 61499 System to SVG Converter</h1>

    <div class="container">
        <div class="panel input-panel">
            <h3>XML Input (.sys)</h3>
            <textarea id="xmlInput" placeholder="Paste your system XML here..."></textarea>

            <div class="type-lib-section">
                <h4>Type Library (optional — for full interface resolution)</h4>
                <input type="file" id="typeLibInput" webkitdirectory directory multiple
                       style="display:none" onchange="loadTypeLibrary(this)">
                <button class="secondary" onclick="document.getElementById('typeLibInput').click()">
                    Select Type Library Folder...
                </button>
                <div id="typeLibStatus">No type library loaded. FB instances will use connection-inferred interfaces.</div>
            </div>

            <div class="type-lib-section">
                <h4>Block Size Settings (optional)</h4>
                <input type="file" id="settingsInput" accept=".ini" style="display:none" onchange="loadSettings(this)">
                <button class="secondary" onclick="document.getElementById('settingsInput').click()">
                    Load Settings INI...
                </button>
                <div id="settingsStatus">Using defaults. Load block_size_settings.ini to customize.</div>
            </div>

            <div class="options">
                <label><input type="checkbox" id="showShadow" checked> Show Shadow</label>
                <label><input type="checkbox" id="showGrid"> Show Grid</label>
            </div>

            <input type="file" id="fileInput" accept=".sys" style="display:none" onchange="loadFile(this)">
            <button onclick="document.getElementById('fileInput').click()">Open File...</button>
            <button onclick="convertToSvg()">Convert to SVG</button>
            <button onclick="loadExample()">Load Example</button>
            <button onclick="downloadSvg()">Download SVG</button>

            <div id="error"></div>
        </div>

        <div class="panel output-panel">
            <h3>SVG Output</h3>
            <div class="zoom-controls">
                <select id="viewSelect" onchange="showView()"></select>
                <button onclick="zoomIn()">Zoom +</button>
                <button onclick="zoomOut()">Zoom -</button>
                <button onclick="zoomFit()">Fit</button>
                <span id="zoomLevel">100%</span>
            </div>
            <div id="svgOutput"></div>
        </div>
    </div>

    <script src="iec61499_network_to_svg.js"></script>
    <script src="iec61499_system_to_svg.js"></script>
    <script>
        // Type library and settings storage
        let typeLibXmls = {};
        let settingsIniText = null;
        let currentZoom = 1.0;

        // Views of the last conversion: [{view, name, svg}]
        let views = [];
        let systemTypeXmls = [];
        let systemName = '';

        const exampleXml = `<?xml version="1.0" encoding="UTF-8"?>
<System Name="Demo" Comment="Test system">
  <Application Name="Main" Comment="Counting">
    <SubAppNetwork>
      <FB Name="Tick" Type="Ticker" x="700" y="300"><Parameter Name="DT" Value="T#1s"/></FB>
      <FB Name="Add" Type="Adder" x="2000" y="300"><Parameter Name="IN2" Value="5"/></FB>
      <FB Name="Far" Type="Adder" x="3500" y="300"/>
      <FB Name="Loose" Type="Adder" x="3500" y="1500"/>
      <SubApp Name="Inline" x="2000" y="1500">
        <SubAppInterfaceList>
          <SubAppEventInputs><SubAppEvent Name="GO" Type="Event"/></SubAppEventInputs>
          <SubAppEventOutputs><SubAppEvent Name="OK" Type="Event"/></SubAppEventOutputs>
          <InputVars><VarDeclaration Name="X" Type="INT"/></InputVars>
        </SubAppInterfaceList>
        <SubAppNetwork>
          <FB Name="Hidden" Type="Adder" x="0" y="0"/>
          <EventConnections><Connection Source="GO" Destination="Hidden.REQ"/></EventConnections>
        </SubAppNetwork>
      </SubApp>
      <EventConnections>
        <Connection Source="Tick.EO" Destination="Add.REQ" dx1="300"/>
        <Connection Source="Add.CNF" Destination="Far.REQ" dx1="300"/>
        <Connection Source="Add.CNF" Destination="Inline.GO" dx1="300" dx2="300" dy="700"/>
        <Connection Source="Far.CNF" Destination="Loose.REQ" dx1="300" dx2="300" dy="700"/>
      </EventConnections>
      <DataConnections>
        <Connection Source="Add.OUT" Destination="Far.IN1" dx1="200"/>
      </DataConnections>
    </SubAppNetwork>
  </Application>
  <Application Name="Second">
    <SubAppNetwork>
      <FB Name="Tick" Type="Ticker" x="700" y="1500"/>
    </SubAppNetwork>
  </Application>
  <Device Name="PLC" Type="mini::MINI_DEV" x="500" y="1000">
    <Parameter Name="MGR_ID" Value="&quot;localhost:61499&quot;"/>
    <Parameter Name="EXTRA" Value="&quot;x&quot;"/>
    <Attribute Name="Color" Value="255,128,0"/>
    <Resource Name="RES1" Type="mini::MINI_RES" Comment="First">
      <FBNetwork>
        <FB Name="Tick" Type="Ticker" x="700" y="900"/>
        <EventConnections>
          <Connection Source="START.COLD" Destination="Main.Tick.START" dx1="100"/>
          <Connection Source="START.WARM" Destination="Tick.START" dx1="100"/>
        </EventConnections>
      </FBNetwork>
    </Resource>
    <Resource Name="RES2" Type="mini::MINI_RES"><FBNetwork/></Resource>
  </Device>
  <Device Name="Panel" Type="mini::MINI_DEV" x="6000" y="100">
    <Attribute Name="Color" Value="0,200,255"/>
    <Resource Name="RES" Type="mini::MINI_RES"><FBNetwork/></Resource>
  </Device>
  <Mapping From="Main.Tick" To="PLC.RES1"/>
  <Mapping From="Main.Add" To="PLC.RES1.Main.Add"/>
  <Mapping From="Main.Inline" To="PLC.RES1"/>
  <Mapping From="Main.Far" To="Panel.RES"/>
  <Mapping From="Second.Tick" To="PLC.RES1"/>
  <Segment Name="Net" Type="mini::Ethernet" x="600" y="300" dx1="2000">
    <Attribute Name="Color" Value="120,210,145"/>
  </Segment>
  <Link SegmentName="Net" CommResource="PLC"/>
  <Link SegmentName="Net" CommResource="Panel"/>
</System>`;

        function convertToSvg() {
            const xmlInput = document.getElementById('xmlInput').value;
            const errorDiv = document.getElementById('error');
            const svgOutput = document.getElementById('svgOutput');

            errorDiv.textContent = '';

            if (!xmlInput.trim()) {
                errorDiv.textContent = 'Please enter XML content';
                return;
            }

            try {
                const options = {
                    showShadow: document.getElementById('showShadow').checked,
                    showGrid: document.getElementById('showGrid').checked,
                    typeLibXmls: typeLibXmls,
                    systemTypeXmls: systemTypeXmls,
                    settingsIni: settingsIniText
                };

                views = convertSystemToSvgs(xmlInput, options);
                systemName = new DOMParser().parseFromString(xmlInput, 'text/xml').documentElement.getAttribute('Name');
                const select = document.getElementById('viewSelect');
                const previous = select.selectedIndex;
                const kinds = { app: 'Application', resource: 'Resource', sysconf: 'System configuration' };
                select.replaceChildren(...views.map(v => new Option(`${kinds[v.view]} ${v.name}`.trim())));
                select.selectedIndex = previous >= 0 && previous < views.length ? previous : 0;
                showView();
            } catch (e) {
                errorDiv.textContent = 'Error: ' + e.message;
                console.error(e);
            }
        }

        function showView() {
            document.getElementById('svgOutput').innerHTML = views[document.getElementById('viewSelect').selectedIndex].svg;
            currentZoom = 1.0;
            document.getElementById('zoomLevel').textContent = '100%';
        }

        function loadFile(input) {
            const file = input.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = function(e) {
                document.getElementById('xmlInput').value = e.target.result;
                convertToSvg();
            };
            reader.readAsText(file);
            input.value = '';
        }

        function loadTypeLibrary(input) {
            const files = input.files;
            if (!files || files.length === 0) return;

            typeLibXmls = {};
            systemTypeXmls = [];
            let loaded = 0;
            let total = 0;

            for (const file of files) {
                if (/\.(fbt|sub|adp|res|dev)$/i.test(file.name)) {
                    total++;
                    const reader = new FileReader();
                    reader.onload = function(e) {
                        const name = file.name.replace(/\.(fbt|sub|adp|res|dev)$/i, '');
                        if (/\.(res|dev)$/i.test(file.name)) systemTypeXmls.push(e.target.result);
                        else typeLibXmls[name] = e.target.result;

                        // Also index by relative path with :: separators
                        const relPath = file.webkitRelativePath || file.name;
                        const parts = relPath.split('/');
                        if (parts.length > 1 && !/\.(res|dev)$/i.test(file.name)) {
                            // Remove the top-level directory and file extension
                            const qualParts = parts.slice(1);
                            qualParts[qualParts.length - 1] = name;
                            typeLibXmls[qualParts.join('::')] = e.target.result;
                        }

                        loaded++;
                        document.getElementById('typeLibStatus').textContent =
                            `Loaded ${loaded}/${total} type definitions.`;

                        // Auto-convert when all files are loaded and there's XML input
                        if (loaded === total && document.getElementById('xmlInput').value.trim()) {
                            convertToSvg();
                        }
                    };
                    reader.readAsText(file);
                }
            }

            if (total === 0) {
                document.getElementById('typeLibStatus').textContent =
                    'No type files found in selected folder.';
            } else {
                document.getElementById('typeLibStatus').textContent =
                    `Loading ${total} type definitions...`;
            }
        }

        function loadSettings(input) {
            const file = input.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = function(e) {
                settingsIniText = e.target.result;
                document.getElementById('settingsStatus').textContent =
                    `Loaded settings from ${file.name}`;
                // Re-convert if there's XML input
                if (document.getElementById('xmlInput').value.trim()) {
                    convertToSvg();
                }
            };
            reader.readAsText(file);
            input.value = '';
        }

        function loadExample() {
            document.getElementById('xmlInput').value = exampleXml;
            convertToSvg();
        }

        function downloadSvg() {
            const view = views[document.getElementById('viewSelect').selectedIndex];
            if (!view) {
                document.getElementById('error').textContent = 'No SVG to download. Convert first.';
                return;
            }
            const url = URL.createObjectURL(new Blob([view.svg], { type: 'image/svg+xml' }));
            const a = document.createElement('a');
            a.href = url;
            a.download = systemSvgFileName(systemName, view);
            a.click();
            URL.revokeObjectURL(url);
        }

        function zoomIn() {
            currentZoom *= 1.25;
            applyZoom();
        }

        function zoomOut() {
            currentZoom *= 0.8;
            applyZoom();
        }

        function zoomFit() {
            currentZoom = 1.0;
            const svgOutput = document.getElementById('svgOutput');
            const svgElem = svgOutput.querySelector('svg');
            if (svgElem) {
                svgElem.style.width = '100%';
                svgElem.style.height = 'auto';
                svgElem.style.transform = '';
                svgElem.style.transformOrigin = '';
            }
            document.getElementById('zoomLevel').textContent = 'Fit';
        }

        function applyZoom() {
            const svgOutput = document.getElementById('svgOutput');
            const svgElem = svgOutput.querySelector('svg');
            if (svgElem) {
                svgElem.style.width = '';
                svgElem.style.height = '';
                svgElem.style.transform = `scale(${currentZoom})`;
                svgElem.style.transformOrigin = 'top left';
            }
            document.getElementById('zoomLevel').textContent = `${Math.round(currentZoom * 100)}%`;
        }

        // Load example on page load
        window.onload = loadExample;
    </script>
</body>
</html>
````

- [ ] **Step 2: Testseite im Browser prüfen**

`test_iec61499_system_to_svg.html` öffnen. Erwartet: sechs Einträge im Auswahlfeld, jede Ansicht wird gezeichnet, „Download SVG“ speichert unter `Demo.app.Main.svg` usw. Als Typbibliothek `tests/fixtures/lib` wählen: `START` zeigt COLD, WARM und STOP.

- [ ] **Step 3: Dokumentation ergänzen**

Patch `README.md`:

````diff
--- a/README.md
+++ b/README.md
@@ -1,6 +1,6 @@
 # IEC 61499 Function Block to SVG Converter
 
-Converts IEC 61499 function block XML definitions (`.fbt`, `.adp`, and `.sub` files) into SVG graphics styled like the [Eclipse 4diac IDE](https://eclipse.dev/4diac/).
+Converts IEC 61499 function block XML definitions (`.fbt`, `.adp`, and `.sub` files) and systems (`.sys` files) into SVG graphics styled like the [Eclipse 4diac IDE](https://eclipse.dev/4diac/).
 
 Available as both a **Python** script and a **JavaScript** module (browser + Node.js).
 
@@ -23,6 +23,12 @@
 - U-turn routing with dx1/dx2/dy bend hints from 4diac XML
 - Optional background grid with three hierarchy levels (dotted, dashed, thick dashed)
 - Configurable block sizes and margins via INI settings file
+
+### System Converter
+- Renders `.sys` files as separate SVGs: one per application, one per resource, and the system configuration
+- Marks mapped blocks with a bar in the device color
+- Shows connections to other resources as link symbols with their targets as tooltip
+- Grows the drawing area so that no block, label or line leaves the frame
 
 ### Common
 - Uses TGL fonts for authentic technical drawing style
@@ -124,6 +130,28 @@
 
 Requires `jsdom` (`npm install jsdom`).
 
+### System Converter
+
+Renders the applications, resources and the system configuration of a `.sys` file.
+
+```bash
+# All views into a directory
+python3 iec61499_system_to_svg.py Demo.sys -o out/ --type-lib /path/to/type/library
+
+# One view into a file
+python3 iec61499_system_to_svg.py Demo.sys --view resource --name PLC.RES1 -o res1.svg
+
+# All systems below a directory (Python only)
+python3 iec61499_system_to_svg.py /path/to/dir --batch -o out/
+
+# Node.js
+node iec61499_system_to_svg.js Demo.sys -o out/ --type-lib /path/to/type/library
+```
+
+`--view` takes `app`, `resource`, `sysconf` or `all` (default). `--name` selects one application (`App`) or resource (`Device.Resource`). Without `-o` the files are written next to the input: `<System>.app.<App>.svg`, `<System>.res.<Device>.<Resource>.svg` and `<System>.sysconf.svg`. The type library should also contain the `.res` and `.dev` types. `--stdout`, `--no-shadow`, `--grid` and `--settings` are supported as well.
+
+In a browser, open `test_iec61499_system_to_svg.html`.
+
 ### Settings File (`block_size_settings.ini`)
 
 Controls block rendering dimensions and type library paths for network diagrams:
@@ -155,6 +183,13 @@
 - **Python**: stdlib only (Python 3). Optional `Pillow` for accurate text measurement (`pip install Pillow`).
 - **Node.js**: Requires `jsdom` (`npm install jsdom`).
 
+## Tests
+
+```bash
+npm install --no-save jsdom   # without it the JavaScript tests are skipped
+python3 -m unittest discover -s tests
+```
+
 ## Fonts
 
 The `tgl/` directory contains TGL fonts (technical drawing standard) licensed under the [SIL Open Font License](tgl/Open%20Font%20License.txt). Install `TGL 0-17_std.ttf` (regular) and `TGL 0-16_std.ttf` (italic) for best results.
````

Patch `CLAUDE.md`:

````diff
--- a/CLAUDE.md
+++ b/CLAUDE.md
@@ -4,11 +4,12 @@
 
 ## Project Overview
 
-Converts IEC 61499 function block XML definitions (`.fbt`, `.adp`, `.sub`) into SVG graphics styled like Eclipse 4diac IDE. Dual Python/JavaScript implementations with mirror functionality.
+Converts IEC 61499 function block XML definitions (`.fbt`, `.adp`, `.sub`) and systems (`.sys`) into SVG graphics styled like Eclipse 4diac IDE. Dual Python/JavaScript implementations with mirror functionality.
 
-Two converter pipelines:
+Three converter pipelines:
 - **Single FB converter** (`iec61499_to_svg.py/.js`) — renders individual FB signatures with ports, labels, association lines
 - **Network converter** (`iec61499_network_to_svg.py/.js`) — renders internal network diagrams of composite FBs and SubApps with instances, connections, and interface sidebars
+- **System converter** (`iec61499_system_to_svg.py/.js`) — renders applications, resources and the system configuration of `.sys` files; reuses the network converter
 
 ## Commands
 
@@ -21,6 +22,12 @@
 # Network diagram
 python3 iec61499_network_to_svg.py input.fbt -o output.network.svg
 python3 iec61499_network_to_svg.py /path/to/dir --batch --type-lib /lib/path -o /output/dir
+
+# System views (app, resource, sysconf)
+python3 iec61499_system_to_svg.py input.sys -o /output/dir --type-lib /lib/path
+
+# Tests (JavaScript tests need jsdom)
+python3 -m unittest discover -s tests
 
 # JavaScript (Node.js, requires: npm install jsdom)
 node iec61499_to_svg.js input.fbt -o output.svg
@@ -47,6 +54,9 @@
 
 ### Network pipeline
 `NetworkParser.parse()` → `NetworkModel` → `TypeResolver.resolve()` fills instance interfaces from type library or infers from connections → `NetworkLayoutEngine.layout()` computes positions/sizes → `ConnectionRouter.route()` generates orthogonal paths → `NetworkSVGRenderer.render()` emits SVG.
+
+### System pipeline
+`SystemParser.parse()` → `SystemModel` → `NetworkViewBuilder` builds one `NetworkModel` per application or resource → `render_network_model()`. `SystemConfigRenderer` draws devices and segments. Mapped blocks in resource views have the internal name `App/FB`; `display_name` holds the label.
 
 ### Key data model classes
 - `Port`: name, port_type, comment, associated_vars
````

- [ ] **Step 4: Sichtprüfung mit echten Systemen**

Lokal vorhandene Systeme in ein Verzeichnis **außerhalb** des Repositorys rendern, darunter eines mit Verbindungen über Resource-Grenzen. Mit der 4diac IDE vergleichen: Struktur, Reihenfolge, Farben und Canvas-Positionen, nicht Textbreiten. Prüfen, dass nichts über den Rahmen ragt.

- [ ] **Step 5: Alle Tests ausführen**

```bash
python3 -m unittest discover -s tests
```

Erwartet: `OK`, keiner übersprungen

- [ ] **Step 6: Commit**

```bash
git add test_iec61499_system_to_svg.html README.md CLAUDE.md
```

```bash
git commit -m "Add system test page and documentation" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
```

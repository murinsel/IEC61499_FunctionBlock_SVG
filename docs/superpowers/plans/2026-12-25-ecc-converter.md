# ECC-Konverter – Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Aus einem Basic Function Block entsteht ein SVG seines ECC im Stil der 4diac IDE, in Python und JavaScript.

**Architecture:** Ein eigener Konverter liest das ECC, berechnet die Kurven nach den Regeln der IDE und zeichnet sie. Schrift, Textmessung, SVG-Kopf und Einstellungen kommen aus dem Netzwerk-Konverter, der unverändert bleibt.

**Tech Stack:** Python 3.9+ (Standardbibliothek, optional Pillow), JavaScript (Browser oder Node.js mit `jsdom`), `unittest`.

**Spezifikation:** `docs/superpowers/specs/2026-12-25-ecc-converter-design.md`

## Global Constraints

- Python und JavaScript liefern dieselbe Zeichnung; einzige Ausnahme im Funktionsumfang ist `--batch` (nur Python).
- Keine neuen Abhängigkeiten, auch nicht `drawsvg`. Kein Code aus dem Fork.
- Schrift TGL 0-17, `SCALE = 0.15`, Zeilenhöhe 17 px bei Schriftgröße 12.
- Die vorhandenen Konverter werden nicht geändert; ihre Ausgaben bleiben gleich.
- Fehler gehen nach stderr und führen zu Exit-Code 1.

## Hinweise zur Ausführung

- Branch: `ecc-converter`. „Datei“ heißt: mit genau diesem Inhalt anlegen. „Patch“ heißt: mit `git apply` vom Wurzelverzeichnis aus anwenden.
- Der Code in diesem Plan wurde vorab in einer Kopie ausgeführt; alle Tests liefen dort in beiden Sprachen durch.
- Unversionierte Bilder und `E_TRAIN.fbt` gehören dem Benutzer. Deshalb nie `git add .` verwenden.
- Ohne `jsdom` werden die JS-Tests **übersprungen, nicht bestanden**. Es ist auf diesem Rechner installiert.

## Dateien

| Datei | Aufgabe |
|---|---|
| `iec61499_ecc_to_svg.py` / `.js` | neu: ECC lesen, Linien berechnen, zeichnen, Kommandozeile |
| `test_iec61499_ecc_to_svg.html` | neu: Testseite im Browser |
| `tests/test_ecc.py`, `tests/fixtures/EccDemo.fbt` | neu: Prüfungen und Testbaustein |
| `tests/common.py`, `tests/run_js.js` | geändert: Aufruf des neuen Konverters |
| `.github/workflows/ci.yml`, `README.md`, `CLAUDE.md` | geändert: Prüfung und Beschreibung |

---

### Task 1: Prüfungen und Python-Konverter

**Files:**
- Create: `iec61499_ecc_to_svg.py`, `tests/test_ecc.py`, `tests/fixtures/EccDemo.fbt`
- Modify: `tests/common.py`, `tests/run_js.js`

**Interfaces:**
- Consumes: `NetworkSVGRenderer(show_shadow, settings=…)` mit `_measure_text(text)`, `_svg_header(x, y, w, h)`, `FONT_FAMILY`, `FONT_SIZE`; `_xml_escape`, `load_block_size_settings`, `BlockSizeSettings`, `__version__`
- Produces: `convert_ecc_to_svg(xml_text, settings=None, show_shadow=True) -> str`, `parse_ecc(xml_text) -> Ecc`, `NoEccError(ValueError)`; in den Tests `PythonConverter.ecc(xml, **options)` und `JsConverter.ecc(xml, show_shadow=True)`. SVG-Klassen: `state`, `state start`, `name`, `algorithm`, `event`, `transition`, `arrow`, `condition`, `number`; Gruppen `state_<Name>`.

- [ ] **Step 1: Testbaustein und Prüfungen anlegen**

Datei `tests/fixtures/EccDemo.fbt`:

````xml
<?xml version="1.0" encoding="UTF-8"?>
<FBType Name="EccDemo" Comment="Test block for the ECC converter">
  <InterfaceList>
    <EventInputs><Event Name="REQ" Type="Event"/><Event Name="STOP" Type="Event"/></EventInputs>
    <EventOutputs><Event Name="CNF" Type="Event"/></EventOutputs>
    <InputVars><VarDeclaration Name="CV" Type="INT"/></InputVars>
    <Sockets><AdapterDeclaration Name="Cmd" Type="ACmd"/></Sockets>
  </InterfaceList>
  <BasicFB>
    <ECC>
      <ECState Name="START" Comment="Initial" x="1000" y="1000"/>
      <ECState Name="Run" x="2600" y="300">
        <ECAction Algorithm="Count" Output="CNF"/>
        <ECAction Algorithm="Update"/>
        <ECAction Output="Cmd.DONE"/>
      </ECState>
      <ECState Name="Halt" x="2600" y="1700"><ECAction Algorithm="Reset" Output="CNF"/></ECState>
      <ECTransition Source="START" Destination="Run" Condition="REQ[CV &lt; 5]" x="1900" y="500"/>
      <ECTransition Source="START" Destination="Halt" Condition="STOP" x="1900" y="1600"/>
      <ECTransition Source="START" Destination="Halt" Condition="Cmd.REQ[Cmd.CODE = 1]" x="1500" y="1300"/>
      <ECTransition Source="Run" Destination="START" Condition="1" x="1700" y="900"/>
      <ECTransition Source="Halt" Destination="START" Condition="1" x="900" y="1800"/>
      <ECTransition Source="Halt" Destination="Halt" Condition="STOP" x="2650" y="2100"/>
    </ECC>
    <Algorithm Name="Count"><ST Text="CV := CV + 1;"/></Algorithm>
  </BasicFB>
</FBType>
````

Datei `tests/test_ecc.py`:

````python
"""ECC converter: states, transitions, order numbers and command line."""
import math
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, ROOT, SVG, JsConverter, PythonConverter, by_class, element, read, texts

DEMO = read("EccDemo.fbt")


def ecc(body: str) -> str:
    return f'<FBType Name="T"><BasicFB><ECC>{body}</ECC></BasicFB></FBType>'


def box(rect) -> tuple:
    return tuple(float(rect.get(k)) for k in ("x", "y", "width", "height"))


def name_box(svg: str, state: str) -> tuple:
    return box(next(r for r in element(svg, f"state_{state}") if r.get("class") == "name"))


def curves(svg: str) -> list:
    """The seven points of every transition."""
    return [[tuple(map(float, p.split(","))) for p in re.findall(r"-?[\d.]+,-?[\d.]+", e.get("d"))]
            for e in by_class(svg, "transition")]


def numbers(svg: str) -> list:
    return [(float(c.get("cx")), float(c.get("cy"))) for c in by_class(svg, "number")]


class EccChecks:
    def test_states_keep_their_positions(self):
        svg = self.ecc(DEMO)
        self.assertEqual(name_box(svg, "START")[:2], (150, 150))
        self.assertEqual(name_box(svg, "Run")[:2], (390, 45))

    def test_only_the_first_state_is_the_start_state(self):
        self.assertEqual([e.get("id") for e in by_class(self.ecc(DEMO), "state start")], ["state_START"])
        self.assertEqual([e.get("id") for e in by_class(self.ecc(DEMO), "state")], ["state_Run", "state_Halt"])

    def test_actions_show_algorithm_and_event_in_order(self):
        run = element(self.ecc(DEMO), "state_Run")
        self.assertEqual([t.text or "" for t in run.iter(SVG + "text")],
                         ["Count", "CNF", "Update", "", "", "Cmd.DONE", "Run"])

    def test_conditions_stand_on_the_stored_point(self):
        svg = self.ecc(DEMO)
        centers = [(b[0] + b[2] / 2, b[1] + b[3] / 2) for b in map(box, by_class(svg, "condition"))]
        self.assertAlmostEqual(centers[0][0], 1900 * 0.15, delta=0.02)
        self.assertAlmostEqual(centers[0][1], 500 * 0.15, delta=0.02)
        for text in ("REQ[CV < 5]", "Cmd.REQ[Cmd.CODE = 1]"):
            self.assertIn(text, texts(svg))

    def test_curves_pass_through_the_stored_point(self):
        self.assertEqual([c[3] for c in curves(self.ecc(DEMO))],
                         [(285, 75), (285, 240), (225, 195), (255, 135), (135, 270), (397.5, 315)])

    def test_curves_leave_the_state_at_a_right_angle(self):
        for points in curves(self.ecc(DEMO)):
            for end, handle in ((points[0], points[1]), (points[6], points[5])):
                self.assertTrue(end[0] == handle[0] or end[1] == handle[1], (end, handle))

    def test_no_line_starts_on_the_side_of_the_actions(self):
        svg = self.ecc(ecc('<ECState Name="A" x="0" y="0"><ECAction Output="E"/></ECState><ECState Name="B" x="2000" y="0"/>'
                           '<ECTransition Source="A" Destination="B" Condition="1" x="1000" y="60"/>'))
        x, y, w, h = name_box(svg, "A")
        start = curves(svg)[0][0]
        self.assertLess(start[0], x + w)
        self.assertIn(start[1], (y, y + h))

    def test_ends_on_the_same_edge_share_it(self):
        svg = self.ecc(DEMO)
        x, y, w, h = name_box(svg, "START")
        lines = curves(svg)
        on_bottom = sorted(p[0] for p in (lines[1][0], lines[2][0], lines[4][6]) if p[1] == y + h)
        self.assertEqual(len(on_bottom), 3)
        for i, position in enumerate(on_bottom, 1):
            self.assertAlmostEqual(position, x + i * w / 4, delta=0.02)

    def test_loop_connects_opposite_edges(self):
        svg = self.ecc(DEMO)
        _, y, _, h = name_box(svg, "Halt")
        self.assertEqual({curves(svg)[5][0][1], curves(svg)[5][6][1]}, {y, y + h})

    def test_numbers_only_with_several_outgoing_transitions(self):
        shown = [t for t in texts(self.ecc(DEMO))[-5:]]
        self.assertEqual(shown, ["1", "2", "3", "1", "2"])  # START has three, Halt two, Run one

    def test_numbers_cover_neither_each_other_nor_state_names(self):
        svg = self.ecc(DEMO)
        places = numbers(svg)
        for i, a in enumerate(places):
            for b in places[:i]:
                self.assertGreaterEqual(math.dist(a, b), 14)
            for state in ("START", "Run", "Halt"):
                x, y, w, h = name_box(svg, state)
                self.assertFalse(x - 6.9 < a[0] < x + w + 6.9 and y < a[1] < y + h, (state, a))

    def test_everything_is_inside_the_drawing(self):
        svg = self.ecc(DEMO)
        root = ET.fromstring(svg)
        left, top, width, height = map(float, root.get("viewBox").split())
        points = [p for c in curves(svg) for p in (c[0], c[3], c[6])] + numbers(svg)
        for r in root.iter(SVG + "rect"):
            x, y, w, h = box(r)
            points += [(x, y), (x + w, y + h)]
        for x, y in points:
            self.assertTrue(left - 0.1 <= x <= left + width + 0.1 and top - 0.1 <= y <= top + height + 0.1, (x, y))

    def test_shadow_can_be_switched_off(self):
        self.assertIn("dropShadow", self.ecc(DEMO))
        self.assertNotIn("dropShadow", self.ecc(DEMO, show_shadow=False))

    def test_unknown_state_is_reported_and_skipped(self):
        svg = self.ecc(ecc('<ECState Name="A" x="0" y="0"/><ECTransition Source="A" Destination="Gone" Condition="1"/>'))
        self.assertEqual(curves(svg), [])
        self.assertIn("A -> Gone", self.warnings)

    def test_block_without_ecc_is_an_error(self):
        for xml in ('<FBType Name="T"/>', ecc("")):
            with self.assertRaisesRegex(ValueError, "T has no ECC"):
                self.ecc(xml)


class PythonEcc(EccChecks, PythonConverter, unittest.TestCase):
    pass


class JsEcc(EccChecks, JsConverter, unittest.TestCase):
    def test_same_drawing_as_python(self):
        def drawing(svg):
            return svg[svg.index('  <g id="states">'):]
        self.assertEqual(drawing(self.ecc(DEMO)), drawing(PythonConverter().ecc(DEMO)))


class CommandLine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def run_tool(self, *args, language="py"):
        command = [sys.executable] if language == "py" else ["node"]
        return subprocess.run([*command, str(ROOT / f"iec61499_ecc_to_svg.{language}"), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8")

    def check_single_file(self, language):
        source = self.dir / "Demo.fbt"
        source.write_text(DEMO, encoding="utf-8")
        self.assertEqual(self.run_tool(source, language=language).returncode, 0)
        self.assertTrue((self.dir / "Demo.ecc.svg").exists())
        ET.fromstring(self.run_tool(source, "--stdout", language=language).stdout)
        source.write_text('<FBType Name="T"/>', encoding="utf-8")
        done = self.run_tool(source, language=language)
        self.assertEqual(done.returncode, 1)
        self.assertIn("T has no ECC", done.stderr)

    def test_python_single_file(self):
        self.check_single_file("py")

    @unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
    def test_js_single_file(self):
        self.check_single_file("js")

    def test_batch_keeps_folders_and_skips_blocks_without_ecc(self):
        for folder in ("a", "b"):
            (self.dir / "in" / folder).mkdir(parents=True)
            (self.dir / "in" / folder / "Demo.FBT").write_text(DEMO, encoding="utf-8")
        (self.dir / "in" / "Plain.fbt").write_text('<FBType Name="T"/>', encoding="utf-8")
        done = self.run_tool(self.dir / "in", "--batch", "-o", self.dir / "out")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        written = sorted(p.relative_to(self.dir / "out").as_posix() for p in (self.dir / "out").rglob("*.svg"))
        self.assertEqual(written, ["a/Demo.ecc.svg", "b/Demo.ecc.svg"])


if __name__ == "__main__":
    unittest.main()
````

Patch für die Testhelfer:

````diff
diff --git a/tests/common.py b/tests/common.py
index 0be9d59..d32764e 100644
--- a/tests/common.py
+++ b/tests/common.py
@@ -69,6 +69,15 @@ class PythonConverter:
         return {(v.view, v.name): v.svg for v in views}
 
 
+    def ecc(self, xml: str, **options) -> str:
+        import iec61499_ecc_to_svg as ecc
+        err = io.StringIO()
+        with contextlib.redirect_stderr(err):
+            svg = ecc.convert_ecc_to_svg(xml, net.BlockSizeSettings(), **options)
+        self.warnings = err.getvalue()
+        return svg
+
+
 @unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
 class JsConverter:
     language = "js"
@@ -86,6 +95,9 @@ class JsConverter:
     def system(self, xml: str, lib: Path = LIB, **options) -> dict:
         return {(v["view"], v["name"]): v["svg"] for v in self._run("system", xml, lib, **options)}
 
+    def ecc(self, xml: str, show_shadow: bool = True) -> str:
+        return self._run("ecc", xml, None, showShadow=show_shadow)
+
 
 def by_class(svg: str, name: str) -> list:
     return [e for e in ET.fromstring(svg).iter() if e.get("class") == name]
diff --git a/tests/run_js.js b/tests/run_js.js
index 755f996..aaa18a2 100644
--- a/tests/run_js.js
+++ b/tests/run_js.js
@@ -17,6 +17,8 @@ try {
         result = net.convertNetworkToSvg(job.xml, options);
     } else if (job.tool === 'single') {
         result = require(path.join(root, 'iec61499_to_svg.js')).convertFbtToSvg(job.xml, job.options);
+    } else if (job.tool === 'ecc') {
+        result = require(path.join(root, 'iec61499_ecc_to_svg.js')).convertEccToSvg(job.xml, options);
     } else {
         result = require(path.join(root, 'iec61499_system_to_svg.js')).convertSystemToSvgs(job.xml, options);
     }
````

- [ ] **Step 2: Prüfen, dass die Tests fehlschlagen**

````bash
python3 tests/test_ecc.py PythonEcc
````

Erwartet: FAILED mit `ModuleNotFoundError: No module named 'iec61499_ecc_to_svg'`.

- [ ] **Step 3: Python-Konverter anlegen**

Datei `iec61499_ecc_to_svg.py`:

````python
#!/usr/bin/env python3
"""
IEC 61499 ECC to SVG Converter

Renders the execution control chart (ECC) of a basic function block (.fbt)
in 4diac IDE style. States and transitions keep their positions from the file.
"""

import argparse
import math
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

from iec61499_network_to_svg import (
    __version__, BlockSizeSettings, NetworkSVGRenderer, _xml_escape, load_block_size_settings,
)

Point = Tuple[float, float]
Box = Tuple[float, float, float, float]  # x, y, width, height

NORMALS = {"top": (0, -1), "bottom": (0, 1), "left": (-1, 0), "right": (1, 0)}


class NoEccError(ValueError):
    """The file has no execution control chart."""


# ===========================================================================
# Data Model
# ===========================================================================

@dataclass
class State:
    name: str
    x: float
    y: float
    actions: List[Tuple[str, str]] = field(default_factory=list)  # (algorithm, output event)
    width: float = 0
    height: float = 0

    @property
    def center(self) -> Point:
        return self.x + self.width / 2, self.y + self.height / 2


@dataclass
class Transition:
    source: State
    destination: State
    condition: str
    x: float
    y: float
    number: int = 0  # position among the transitions of its source, 0 if it is the only one


@dataclass
class Ecc:
    states: List[State] = field(default_factory=list)  # the first one is the start state
    transitions: List[Transition] = field(default_factory=list)


def parse_ecc(xml_text) -> Ecc:
    """Read the ECC of a .fbt file. Positions stay in canvas units."""
    root = ET.fromstring(xml_text)
    elem = root.find(".//ECC")
    if elem is None or elem.find("ECState") is None:
        raise NoEccError(f"{root.get('Name', root.tag)} has no ECC")
    ecc = Ecc()
    by_name: Dict[str, State] = {}
    for s in elem.findall("ECState"):
        state = State(s.get("Name", ""), float(s.get("x") or 0), float(s.get("y") or 0),
                      [(a.get("Algorithm", ""), a.get("Output", "")) for a in s.findall("ECAction")])
        ecc.states.append(state)
        by_name[state.name] = state
    for t in elem.findall("ECTransition"):
        source, destination = t.get("Source", ""), t.get("Destination", "")
        if source not in by_name or destination not in by_name:
            print(f"Warning: transition {source} -> {destination} skipped, state not found", file=sys.stderr)
            continue
        ecc.transitions.append(Transition(by_name[source], by_name[destination], t.get("Condition", ""),
                                          float(t.get("x") or 0), float(t.get("y") or 0)))
    for state in ecc.states:
        outgoing = [t for t in ecc.transitions if t.source is state]
        if len(outgoing) > 1:
            for number, transition in enumerate(outgoing, 1):
                transition.number = number
    return ecc


# ===========================================================================
# Transition Routing (rules of the 4diac IDE)
# ===========================================================================

def _length(v: Point) -> float:
    return math.sqrt(v[0] * v[0] + v[1] * v[1])


def _unit(v: Point) -> Point:
    length = _length(v)
    return (v[0] / length, v[1] / length) if length >= 0.001 else (0.0, 0.0)


def _move(p: Point, direction: Point, distance: float) -> Point:
    return p[0] + direction[0] * distance, p[1] + direction[1] * distance


def bezier(p: List[Point], t: float) -> Point:
    """Point of a cubic Bezier curve."""
    u = 1 - t
    a, b, c, d = u * u * u, 3 * t * u * u, 3 * t * t * u, t * t * t
    return (a * p[0][0] + b * p[1][0] + c * p[2][0] + d * p[3][0],
            a * p[0][1] + b * p[1][1] + c * p[2][1] + d * p[3][1])


class TransitionRouter:
    """Computes the curve of a transition from its state edges through its stored point."""

    HANDLE_FACTOR, LOOP_FACTOR, MAX_HANDLE = 0.3, 1.1, 150

    def __init__(self, transitions: List[Transition]):
        self.transitions = transitions

    @staticmethod
    def edge(t: Transition, at_source: bool) -> str:
        """The edge of the state name on which a transition starts or ends."""
        state = t.source if at_source else t.destination
        cx, cy = state.center
        if t.source is t.destination:
            return "bottom" if (t.x < cx) == at_source else "top"
        dx, dy = t.x - cx, t.y - cy
        if abs(dy * state.width) > abs(dx * state.height):
            return "bottom" if dy > 0 else "top"
        if dx < 0:
            return "left"
        if state.actions:  # the actions cover the right edge
            return "bottom" if dy > 0 else "top"
        return "right"

    def anchor(self, t: Transition, at_source: bool) -> Point:
        """Ends on the same edge share it evenly, ordered by their stored points."""
        state = t.source if at_source else t.destination
        edge = self.edge(t, at_source)
        horizontal = edge in ("top", "bottom")
        ends = [(other.x if horizontal else other.y, end, other) for other in self.transitions
                for end in (False, True)
                if (other.source if end else other.destination) is state and self.edge(other, end) == edge]
        ends.sort(key=lambda e: (e[0], e[1]))
        index = next(i for i, e in enumerate(ends) if e[2] is t and e[1] == at_source)
        share = (index + 1) / (len(ends) + 1)
        if horizontal:
            return state.x + share * state.width, state.y + (state.height if edge == "bottom" else 0)
        return state.x + (state.width if edge == "right" else 0), state.y + share * state.height

    def route(self, t: Transition) -> List[Point]:
        """Seven points: two cubic Bezier curves that meet in the stored point."""
        middle = (t.x, t.y)
        start, end = self.anchor(t, True), self.anchor(t, False)
        first = (middle[0] - start[0], middle[1] - start[1])
        second = (end[0] - middle[0], end[1] - middle[1])
        if t.source is t.destination:
            reach = max(1, _length(first), _length(second))
            handle1 = handle2 = min(self.LOOP_FACTOR * reach, self.MAX_HANDLE)
            tangent = _unit((end[0] - start[0], end[1] - start[1]))
        else:
            handle1 = min(self.HANDLE_FACTOR * max(1, _length(first)), self.MAX_HANDLE)
            handle2 = min(self.HANDLE_FACTOR * max(1, _length(second)), self.MAX_HANDLE)
            a, b = _unit(first), _unit(second)
            tangent = _unit((a[0] + b[0], a[1] + b[1]))
            if tangent == (0.0, 0.0):
                tangent = b
        return [start, _move(start, NORMALS[self.edge(t, True)], handle1), _move(middle, tangent, -handle1),
                middle, _move(middle, tangent, handle2), _move(end, NORMALS[self.edge(t, False)], handle2), end]


# ===========================================================================
# SVG Renderer
# ===========================================================================

def _n(value: float) -> str:
    """Two decimals, rounded the same way in Python and JavaScript."""
    return f"{math.floor(value * 100 + 0.5) / 100:.2f}"


def _box_distance(p: Point, box: Box) -> float:
    x, y, w, h = box
    return _length((max(x - p[0], 0, p[0] - x - w), max(y - p[1], 0, p[1] - y - h)))


class EccRenderer:
    SCALE = 0.15
    MARGIN = 20
    PAD_X, PAD_Y = 6, 3            # around state names, algorithms and events
    LABEL_PAD_X, LABEL_PAD_Y = 4, 2
    SPINE, GAP, OVERLAP = 4, 1, 2  # bar left of the actions, gap between them, overlap with the name
    ARROW_LENGTH, ARROW_HALF = 7, 4
    NUMBER_RADIUS = 7

    STATE_COLOR, STATE_TEXT, SPINE_COLOR = "#4678BE", "#FFFFFF", "#5F91D2"
    ALGORITHM_COLOR, ALGORITHM_TEXT = "#D7E1EB", "#32323C"
    EVENT_COLOR, EVENT_TEXT = "#D7EBC3", "#2D3C23"
    TRANSITION_COLOR, TRANSITION_TEXT = "#AFB9C8", "#465064"

    def __init__(self, settings: BlockSizeSettings = None, show_shadow: bool = True):
        self.base = NetworkSVGRenderer(show_shadow=show_shadow, settings=settings)
        self.show_shadow = show_shadow
        self.font_size = self.base.FONT_SIZE
        self.line_height = self.font_size * 17 / 12
        self.boxes: List[Box] = []

    def _width(self, text: str) -> float:
        return self.base._measure_text(text) if text else 0

    def _rect(self, box: Box, fill: str, extra: str = "") -> str:
        x, y, w, h = box
        self.boxes.append(box)
        return f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" fill="{fill}"{extra}/>'

    def _text(self, x: float, y: float, text: str, fill: str, anchor: str = "start", size: float = None) -> str:
        size = size or self.font_size
        return (f'<text x="{_n(x)}" y="{_n(y + size * 0.35)}" font-family="{self.base.FONT_FAMILY}"'
                f' font-size="{_n(size)}" fill="{fill}" text-anchor="{anchor}">{_xml_escape(text)}</text>')

    # ----- States -----

    def _action_boxes(self, state: State) -> List[Tuple[Box, Box]]:
        """Boxes of algorithm and output event for every action."""
        algorithm_w = max((self._width(a) for a, _ in state.actions), default=0) + 2 * self.PAD_X
        event_w = max((self._width(e) for _, e in state.actions), default=0) + 2 * self.PAD_X
        x = state.x + state.width - self.OVERLAP + self.SPINE
        rows = []
        for i in range(len(state.actions)):
            y = state.y + i * (state.height + self.GAP)
            rows.append(((x, y, algorithm_w, state.height), (x + algorithm_w + self.GAP, y, event_w, state.height)))
        return rows

    def _render_state(self, state: State, is_start: bool) -> str:
        name_box = (state.x, state.y, state.width, state.height)
        parts = [f'    <g id="state_{_xml_escape(state.name)}" class="{"state start" if is_start else "state"}">']
        if self.show_shadow:
            parts.append("      " + self._rect(name_box, self.STATE_COLOR, ' filter="url(#dropShadow)"'))
        rows = self._action_boxes(state)
        if rows:
            left, last = state.x + state.width - self.OVERLAP, rows[-1][1]
            spine = (left, state.y, last[0] + last[2] - left, last[1] + last[3] - state.y)
            parts.append("      " + self._rect(spine, self.SPINE_COLOR))
        for (algorithm, event), (algorithm_box, event_box) in zip(state.actions, rows):
            middle = algorithm_box[1] + state.height / 2
            parts.append("      " + self._rect(algorithm_box, self.ALGORITHM_COLOR, ' class="algorithm"')
                         + self._text(algorithm_box[0] + self.PAD_X, middle, algorithm, self.ALGORITHM_TEXT))
            parts.append("      " + self._rect(event_box, self.EVENT_COLOR, ' class="event"')
                         + self._text(event_box[0] + self.PAD_X, middle, event, self.EVENT_TEXT))
        parts.append("      " + self._rect(name_box, self.STATE_COLOR, ' class="name"'))
        if is_start:
            inner = (state.x + 4, state.y + 4, state.width - 8, state.height - 8)
            parts.append("      " + self._rect(inner, self.ALGORITHM_COLOR))
        parts.append("      " + self._text(state.x + self.PAD_X, state.center[1], state.name,
                                           self.ALGORITHM_TEXT if is_start else self.STATE_TEXT))
        parts.append("    </g>")
        return "\n".join(parts)

    # ----- Transitions -----

    def _label_box(self, t: Transition) -> Box:
        w = self._width(t.condition) + 2 * self.LABEL_PAD_X
        h = self.line_height + 2 * self.LABEL_PAD_Y
        return t.x - w / 2, t.y - h / 2, w, h

    def _render_line(self, points: List[Point]) -> str:
        end, inward = points[6], _unit((points[5][0] - points[6][0], points[5][1] - points[6][1]))
        base = _move(end, inward, self.ARROW_LENGTH)
        side = (-inward[1], inward[0])
        arrow = [end, _move(base, side, self.ARROW_HALF), _move(base, side, -self.ARROW_HALF)]
        curve = [bezier(points[i:i + 4], k / 20) for i in (0, 3) for k in range(21)]
        self.boxes.extend((x, y, 0, 0) for x, y in curve + arrow)
        p = [f"{_n(x)},{_n(y)}" for x, y in points]
        return (f'    <path class="transition" d="M{p[0]} C{p[1]} {p[2]} {p[3]} C{p[4]} {p[5]} {p[6]}" fill="none"'
                f' stroke="{self.TRANSITION_COLOR}"/>\n    <polygon class="arrow" points="'
                + " ".join(f"{_n(x)},{_n(y)}" for x, y in arrow) + f'" fill="{self.TRANSITION_COLOR}"/>')

    def _number_position(self, points: List[Point], names: List[Box], labels: List[Box],
                         arrows: List[Point], numbers: List[Point]) -> Point:
        """First free place on the line, seen from the source state; else the one farthest from other numbers."""
        r = self.NUMBER_RADIUS
        best, best_gap = points[0], -1.0
        for k in range(1, 100):
            p = bezier(points[:4], k / 100)
            if (_length((p[0] - points[0][0], p[1] - points[0][1])) < r + 1
                    or any(_box_distance(p, box) < r for box in names)):
                continue
            gap = min([2 * r + 1] + [_length((p[0] - o[0], p[1] - o[1])) for o in numbers])
            if (gap == 2 * r + 1 and all(_box_distance(p, box) >= r for box in labels)
                    and all(_length((p[0] - a[0], p[1] - a[1])) >= r + self.ARROW_HALF for a in arrows)):
                return p
            if gap > best_gap:
                best, best_gap = p, gap
        return best

    def _render_number(self, number: int, p: Point) -> str:
        r = self.NUMBER_RADIUS
        self.boxes.append((p[0] - r, p[1] - r, 2 * r, 2 * r))
        return (f'    <circle class="number" cx="{_n(p[0])}" cy="{_n(p[1])}" r="{r}" fill="{self.TRANSITION_COLOR}"/>'
                + self._text(p[0], p[1], str(number), self.ALGORITHM_TEXT, "middle", self.font_size * 2 / 3))

    # ----- Diagram -----

    def render(self, ecc: Ecc) -> str:
        """Render an ECC as parsed; its positions are converted to pixels in place."""
        self.boxes = []
        for item in ecc.states + ecc.transitions:
            item.x *= self.SCALE
            item.y *= self.SCALE
        for state in ecc.states:
            state.width = self._width(state.name) + 2 * self.PAD_X
            state.height = self.line_height + 2 * self.PAD_Y

        router = TransitionRouter(ecc.transitions)
        routes = [router.route(t) for t in ecc.transitions]
        body = ['  <g id="states">']
        body += [self._render_state(s, i == 0) for i, s in enumerate(ecc.states)]
        names = list(self.boxes)
        labels: List[Box] = []
        body += ["  </g>", '  <g id="transitions">']
        body += [self._render_line(points) for points in routes]
        for t in ecc.transitions:
            box = self._label_box(t)
            if t.condition:
                labels.append(box)
                body.append("    " + self._rect(box, "#FFFFFF", ' class="condition" fill-opacity="0.82"')
                            + self._text(t.x, t.y, t.condition, self.TRANSITION_TEXT, "middle"))
        arrows = [_move(p[6], _unit((p[5][0] - p[6][0], p[5][1] - p[6][1])), self.ARROW_LENGTH / 2) for p in routes]
        numbers: List[Point] = []
        for t, points in zip(ecc.transitions, routes):
            if t.number:
                numbers.append(self._number_position(points, names, labels, arrows, numbers))
                body.append(self._render_number(t.number, numbers[-1]))
        body.append("  </g>")

        left, top = min(b[0] for b in self.boxes) - self.MARGIN, min(b[1] for b in self.boxes) - self.MARGIN
        width = max(b[0] + b[2] for b in self.boxes) + self.MARGIN - left
        height = max(b[1] + b[3] for b in self.boxes) + self.MARGIN - top
        background = (f'  <rect x="{_n(left)}" y="{_n(top)}" width="{_n(width)}" height="{_n(height)}"'
                      ' fill="#FFFFFF"/>')
        return "\n".join([self.base._svg_header(left, top, width, height), background] + body + ["</svg>"])


# ===========================================================================
# High-Level API and CLI
# ===========================================================================

def convert_ecc_to_svg(xml_text, settings: BlockSizeSettings = None, show_shadow: bool = True) -> str:
    """Convert the text of a .fbt file to an SVG of its ECC. Raises NoEccError without an ECC."""
    return EccRenderer(settings or load_block_size_settings(), show_shadow).render(parse_ecc(xml_text))


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert the ECC of IEC 61499 basic function blocks (.fbt) to SVG")
    parser.add_argument("input", help="Input .fbt file, or directory with --batch")
    parser.add_argument("-o", "--output", help="Output file, or directory with --batch")
    parser.add_argument("--stdout", action="store_true", help="Print the SVG")
    parser.add_argument("--batch", action="store_true", help="Convert all .fbt files with an ECC below a directory")
    parser.add_argument("--no-shadow", action="store_true", help="Disable drop shadow")
    parser.add_argument("--settings", help="Path to block_size_settings.ini (only [Font] is used)")
    parser.add_argument("--font", metavar="SPEC", help="CSS font-family stack or font file")
    parser.add_argument("--font-size", type=int, metavar="PX", help="Font size in pixels (default: 12)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()
    if args.batch and args.stdout:
        parser.error("--batch cannot be combined with --stdout")

    settings = load_block_size_settings(args.settings)
    settings.font = args.font or settings.font
    settings.font_size = args.font_size or settings.font_size
    source = Path(args.input)
    if args.batch and not source.is_dir():
        parser.error(f"{source} is not a directory")
    files = sorted(f for f in source.rglob("*") if f.suffix.lower() == ".fbt") if args.batch else [source]
    failed = False
    for path in files:
        if args.batch:
            target = Path(args.output or source) / path.relative_to(source).with_suffix(".ecc.svg")
        else:
            target = Path(args.output) if args.output else path.with_suffix(".ecc.svg")
        try:
            svg = convert_ecc_to_svg(path.read_bytes(), settings, not args.no_shadow)
            if args.stdout:
                print(svg)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(svg, encoding="utf-8")
            print(f"Written to {target}")
        except NoEccError as error:
            if not args.batch:
                print(f"Error: {path}: {error}", file=sys.stderr)
                failed = True
        except (OSError, ValueError, ET.ParseError) as error:
            print(f"Error: {path}: {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
````

- [ ] **Step 4: Tests ausführen, auch mit Python 3.9**

````bash
python3 tests/test_ecc.py PythonEcc CommandLine.test_python_single_file CommandLine.test_batch_keeps_folders_and_skips_blocks_without_ecc
/usr/bin/python3 tests/test_ecc.py PythonEcc
````

Erwartet: `Ran 17 tests … OK` und `Ran 15 tests … OK`.

- [ ] **Step 5: Commit**

````bash
git add iec61499_ecc_to_svg.py tests/test_ecc.py tests/fixtures/EccDemo.fbt tests/common.py tests/run_js.js
git commit -m "Add ECC converter (Python)" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
````

---

### Task 2: JavaScript-Konverter

**Files:**
- Create: `iec61499_ecc_to_svg.js`

**Interfaces:**
- Consumes: `NetworkSVGRenderer({showShadow, settings})` mit `_measureText`, `_svgHeader`; `_xmlEscape`, `loadBlockSizeSettings`, `VERSION`
- Produces: `convertEccToSvg(xmlText, {showShadow, settings, settingsIni}) -> string`, im Browser als globale Funktion

- [ ] **Step 1: Prüfen, dass die Tests fehlschlagen**

````bash
python3 tests/test_ecc.py JsEcc
````

Erwartet: FAILED mit `Cannot find module '…/iec61499_ecc_to_svg.js'`.

- [ ] **Step 2: Konverter anlegen**

Datei `iec61499_ecc_to_svg.js`:

````javascript
#!/usr/bin/env node
/**
 * IEC 61499 ECC to SVG Converter
 *
 * Renders the execution control chart (ECC) of a basic function block (.fbt)
 * in 4diac IDE style. States and transitions keep their positions from the
 * file. In the browser, load iec61499_network_to_svg.js first.
 */

(function () {
"use strict";

const isNode = typeof module !== 'undefined' && module.exports;
/* global BlockSizeSettings, NetworkSVGRenderer, _xmlEscape, loadBlockSizeSettings */
const net = isNode ? require('./iec61499_network_to_svg.js')
    : { BlockSizeSettings, NetworkSVGRenderer, _xmlEscape, loadBlockSizeSettings };

const NORMALS = { top: [0, -1], bottom: [0, 1], left: [-1, 0], right: [1, 0] };

// ===========================================================================
// Data Model
// ===========================================================================

function attr(elem, name) {
    return elem.getAttribute(name) || "";
}

function num(elem, name) {
    return parseFloat(attr(elem, name) || "0");
}

function childrenOf(elem, tag) {
    return Array.from(elem.children).filter(c => c.tagName === tag);
}

function center(state) {
    return [state.x + state.width / 2, state.y + state.height / 2];
}

/**
 * Read the ECC of a .fbt file. Positions stay in canvas units.
 * @returns {{states: Object[], transitions: Object[]}} the first state is the start state; the number of a
 *     transition is its position among the transitions of its source, 0 if it is the only one
 */
function parseEcc(xmlText) {
    const doc = new DOMParser().parseFromString(xmlText, "text/xml");
    if (doc.getElementsByTagName("parsererror").length > 0) throw new Error("Invalid XML");
    const root = doc.documentElement;
    const elem = root.getElementsByTagName("ECC")[0];
    if (!elem || childrenOf(elem, "ECState").length === 0) {
        throw new Error(`${attr(root, "Name") || root.tagName} has no ECC`);
    }
    const states = childrenOf(elem, "ECState").map(s => ({
        name: attr(s, "Name"), x: num(s, "x"), y: num(s, "y"), width: 0, height: 0,
        actions: childrenOf(s, "ECAction").map(a => [attr(a, "Algorithm"), attr(a, "Output")])
    }));
    const byName = new Map(states.map(s => [s.name, s]));
    const transitions = [];
    for (const t of childrenOf(elem, "ECTransition")) {
        const source = attr(t, "Source"), destination = attr(t, "Destination");
        if (!byName.has(source) || !byName.has(destination)) {
            console.warn(`Warning: transition ${source} -> ${destination} skipped, state not found`);
            continue;
        }
        transitions.push({ source: byName.get(source), destination: byName.get(destination),
            condition: attr(t, "Condition"), x: num(t, "x"), y: num(t, "y"), number: 0 });
    }
    for (const state of states) {
        const outgoing = transitions.filter(t => t.source === state);
        if (outgoing.length > 1) outgoing.forEach((t, i) => { t.number = i + 1; });
    }
    return { states, transitions };
}

// ===========================================================================
// Transition Routing (rules of the 4diac IDE)
// ===========================================================================

function length([x, y]) {
    return Math.sqrt(x * x + y * y);
}

function unit(v) {
    const len = length(v);
    return len >= 0.001 ? [v[0] / len, v[1] / len] : [0, 0];
}

function minus(a, b) {
    return [a[0] - b[0], a[1] - b[1]];
}

function move(p, direction, distance) {
    return [p[0] + direction[0] * distance, p[1] + direction[1] * distance];
}

// Point of a cubic Bezier curve.
function bezier(p, t) {
    const u = 1 - t;
    const a = u * u * u, b = 3 * t * u * u, c = 3 * t * t * u, d = t * t * t;
    return [0, 1].map(i => a * p[0][i] + b * p[1][i] + c * p[2][i] + d * p[3][i]);
}

// Computes the curve of a transition from its state edges through its stored point.
class TransitionRouter {
    constructor(transitions) {
        this.HANDLE_FACTOR = 0.3;
        this.LOOP_FACTOR = 1.1;
        this.MAX_HANDLE = 150;
        this.transitions = transitions;
    }

    // The edge of the state name on which a transition starts or ends.
    edge(t, atSource) {
        const state = atSource ? t.source : t.destination;
        const [cx, cy] = center(state);
        if (t.source === t.destination) return (t.x < cx) === atSource ? "bottom" : "top";
        const dx = t.x - cx, dy = t.y - cy;
        if (Math.abs(dy * state.width) > Math.abs(dx * state.height)) return dy > 0 ? "bottom" : "top";
        if (dx < 0) return "left";
        if (state.actions.length > 0) return dy > 0 ? "bottom" : "top";  // the actions cover the right edge
        return "right";
    }

    // Ends on the same edge share it evenly, ordered by their stored points.
    anchor(t, atSource) {
        const state = atSource ? t.source : t.destination;
        const edge = this.edge(t, atSource);
        const horizontal = edge === "top" || edge === "bottom";
        const ends = this.transitions.flatMap(other => [false, true]
            .filter(end => (end ? other.source : other.destination) === state && this.edge(other, end) === edge)
            .map(end => ({ position: horizontal ? other.x : other.y, end, other })));
        ends.sort((a, b) => a.position - b.position || a.end - b.end);
        const index = ends.findIndex(e => e.other === t && e.end === atSource);
        const share = (index + 1) / (ends.length + 1);
        if (horizontal) return [state.x + share * state.width, state.y + (edge === "bottom" ? state.height : 0)];
        return [state.x + (edge === "right" ? state.width : 0), state.y + share * state.height];
    }

    // Seven points: two cubic Bezier curves that meet in the stored point.
    route(t) {
        const middle = [t.x, t.y];
        const start = this.anchor(t, true), end = this.anchor(t, false);
        const first = minus(middle, start), second = minus(end, middle);
        let handle1, handle2, tangent;
        if (t.source === t.destination) {
            const reach = Math.max(1, length(first), length(second));
            handle1 = handle2 = Math.min(this.LOOP_FACTOR * reach, this.MAX_HANDLE);
            tangent = unit(minus(end, start));
        } else {
            handle1 = Math.min(this.HANDLE_FACTOR * Math.max(1, length(first)), this.MAX_HANDLE);
            handle2 = Math.min(this.HANDLE_FACTOR * Math.max(1, length(second)), this.MAX_HANDLE);
            const a = unit(first), b = unit(second);
            tangent = unit([a[0] + b[0], a[1] + b[1]]);
            if (tangent[0] === 0 && tangent[1] === 0) tangent = b;
        }
        return [start, move(start, NORMALS[this.edge(t, true)], handle1), move(middle, tangent, -handle1),
            middle, move(middle, tangent, handle2), move(end, NORMALS[this.edge(t, false)], handle2), end];
    }
}

// ===========================================================================
// SVG Renderer
// ===========================================================================

// Two decimals, rounded the same way in Python and JavaScript.
function n(value) {
    return (Math.floor(value * 100 + 0.5) / 100).toFixed(2);
}

function boxDistance(p, [x, y, w, h]) {
    return length([Math.max(x - p[0], 0, p[0] - x - w), Math.max(y - p[1], 0, p[1] - y - h)]);
}

class EccRenderer {
    constructor(options = {}) {
        this.SCALE = 0.15;
        this.MARGIN = 20;
        this.PAD_X = 6;          // around state names, algorithms and events
        this.PAD_Y = 3;
        this.LABEL_PAD_X = 4;
        this.LABEL_PAD_Y = 2;
        this.SPINE = 4;          // bar left of the actions
        this.GAP = 1;            // between the actions
        this.OVERLAP = 2;        // of the bar with the name
        this.ARROW_LENGTH = 7;
        this.ARROW_HALF = 4;
        this.NUMBER_RADIUS = 7;

        this.STATE_COLOR = "#4678BE";
        this.STATE_TEXT = "#FFFFFF";
        this.SPINE_COLOR = "#5F91D2";
        this.ALGORITHM_COLOR = "#D7E1EB";
        this.ALGORITHM_TEXT = "#32323C";
        this.EVENT_COLOR = "#D7EBC3";
        this.EVENT_TEXT = "#2D3C23";
        this.TRANSITION_COLOR = "#AFB9C8";
        this.TRANSITION_TEXT = "#465064";

        this.showShadow = options.showShadow !== false;
        this.base = new net.NetworkSVGRenderer({ showShadow: this.showShadow, settings: options.settings });
        this.fontSize = this.base.FONT_SIZE;
        this.lineHeight = this.fontSize * 17 / 12;
        this.boxes = [];
    }

    _width(text) {
        return text ? this.base._measureText(text) : 0;
    }

    _rect(box, fill, extra = "") {
        const [x, y, w, h] = box;
        this.boxes.push(box);
        return `<rect x="${n(x)}" y="${n(y)}" width="${n(w)}" height="${n(h)}" fill="${fill}"${extra}/>`;
    }

    _text(x, y, text, fill, anchor = "start", size = this.fontSize) {
        return `<text x="${n(x)}" y="${n(y + size * 0.35)}" font-family="${this.base.FONT_FAMILY}"`
            + ` font-size="${n(size)}" fill="${fill}" text-anchor="${anchor}">${net._xmlEscape(text)}</text>`;
    }

    // ----- States -----

    // Boxes of algorithm and output event for every action.
    _actionBoxes(state) {
        const algorithmW = Math.max(0, ...state.actions.map(([a]) => this._width(a))) + 2 * this.PAD_X;
        const eventW = Math.max(0, ...state.actions.map(([, e]) => this._width(e))) + 2 * this.PAD_X;
        const x = state.x + state.width - this.OVERLAP + this.SPINE;
        return state.actions.map((_, i) => {
            const y = state.y + i * (state.height + this.GAP);
            return [[x, y, algorithmW, state.height], [x + algorithmW + this.GAP, y, eventW, state.height]];
        });
    }

    _renderState(state, isStart) {
        const nameBox = [state.x, state.y, state.width, state.height];
        const parts = [`    <g id="state_${net._xmlEscape(state.name)}" class="${isStart ? "state start" : "state"}">`];
        if (this.showShadow) {
            parts.push("      " + this._rect(nameBox, this.STATE_COLOR, ' filter="url(#dropShadow)"'));
        }
        const rows = this._actionBoxes(state);
        if (rows.length > 0) {
            const left = state.x + state.width - this.OVERLAP, last = rows[rows.length - 1][1];
            const spine = [left, state.y, last[0] + last[2] - left, last[1] + last[3] - state.y];
            parts.push("      " + this._rect(spine, this.SPINE_COLOR));
        }
        state.actions.forEach(([algorithm, event], i) => {
            const [algorithmBox, eventBox] = rows[i];
            const middle = algorithmBox[1] + state.height / 2;
            parts.push("      " + this._rect(algorithmBox, this.ALGORITHM_COLOR, ' class="algorithm"')
                + this._text(algorithmBox[0] + this.PAD_X, middle, algorithm, this.ALGORITHM_TEXT));
            parts.push("      " + this._rect(eventBox, this.EVENT_COLOR, ' class="event"')
                + this._text(eventBox[0] + this.PAD_X, middle, event, this.EVENT_TEXT));
        });
        parts.push("      " + this._rect(nameBox, this.STATE_COLOR, ' class="name"'));
        if (isStart) {
            const inner = [state.x + 4, state.y + 4, state.width - 8, state.height - 8];
            parts.push("      " + this._rect(inner, this.ALGORITHM_COLOR));
        }
        parts.push("      " + this._text(state.x + this.PAD_X, center(state)[1], state.name,
            isStart ? this.ALGORITHM_TEXT : this.STATE_TEXT));
        parts.push("    </g>");
        return parts.join("\n");
    }

    // ----- Transitions -----

    _labelBox(t) {
        const w = this._width(t.condition) + 2 * this.LABEL_PAD_X;
        const h = this.lineHeight + 2 * this.LABEL_PAD_Y;
        return [t.x - w / 2, t.y - h / 2, w, h];
    }

    _renderLine(points) {
        const end = points[6], inward = unit(minus(points[5], end));
        const base = move(end, inward, this.ARROW_LENGTH);
        const side = [-inward[1], inward[0]];
        const arrow = [end, move(base, side, this.ARROW_HALF), move(base, side, -this.ARROW_HALF)];
        for (const i of [0, 3]) {
            for (let k = 0; k <= 20; k++) this.boxes.push([...bezier(points.slice(i, i + 4), k / 20), 0, 0]);
        }
        for (const corner of arrow) this.boxes.push([...corner, 0, 0]);
        const text = list => list.map(([x, y]) => `${n(x)},${n(y)}`);
        const p = text(points);
        return `    <path class="transition" d="M${p[0]} C${p[1]} ${p[2]} ${p[3]} C${p[4]} ${p[5]} ${p[6]}" fill="none"`
            + ` stroke="${this.TRANSITION_COLOR}"/>\n    <polygon class="arrow" points="`
            + `${text(arrow).join(" ")}" fill="${this.TRANSITION_COLOR}"/>`;
    }

    // First free place on the line, seen from the source state; else the one farthest from other numbers.
    _numberPosition(points, names, labels, arrows, numbers) {
        const r = this.NUMBER_RADIUS;
        let best = points[0], bestGap = -1;
        for (let k = 1; k < 100; k++) {
            const p = bezier(points.slice(0, 4), k / 100);
            if (length(minus(p, points[0])) < r + 1 || names.some(box => boxDistance(p, box) < r)) continue;
            const gap = Math.min(2 * r + 1, ...numbers.map(other => length(minus(p, other))));
            if (gap === 2 * r + 1 && labels.every(box => boxDistance(p, box) >= r)
                && arrows.every(a => length(minus(p, a)) >= r + this.ARROW_HALF)) return p;
            if (gap > bestGap) [best, bestGap] = [p, gap];
        }
        return best;
    }

    _renderNumber(number, p) {
        const r = this.NUMBER_RADIUS;
        this.boxes.push([p[0] - r, p[1] - r, 2 * r, 2 * r]);
        return `    <circle class="number" cx="${n(p[0])}" cy="${n(p[1])}" r="${r}" fill="${this.TRANSITION_COLOR}"/>`
            + this._text(p[0], p[1], String(number), this.ALGORITHM_TEXT, "middle", this.fontSize * 2 / 3);
    }

    // ----- Diagram -----

    // Render an ECC as parsed; its positions are converted to pixels in place.
    render(ecc) {
        this.boxes = [];
        for (const item of [...ecc.states, ...ecc.transitions]) {
            item.x *= this.SCALE;
            item.y *= this.SCALE;
        }
        for (const state of ecc.states) {
            state.width = this._width(state.name) + 2 * this.PAD_X;
            state.height = this.lineHeight + 2 * this.PAD_Y;
        }

        const router = new TransitionRouter(ecc.transitions);
        const routes = ecc.transitions.map(t => router.route(t));
        const body = ['  <g id="states">', ...ecc.states.map((s, i) => this._renderState(s, i === 0))];
        const names = [...this.boxes], labels = [];
        body.push("  </g>", '  <g id="transitions">', ...routes.map(points => this._renderLine(points)));
        for (const t of ecc.transitions) {
            const box = this._labelBox(t);
            if (t.condition) {
                labels.push(box);
                body.push("    " + this._rect(box, "#FFFFFF", ' class="condition" fill-opacity="0.82"')
                    + this._text(t.x, t.y, t.condition, this.TRANSITION_TEXT, "middle"));
            }
        }
        const arrows = routes.map(p => move(p[6], unit(minus(p[5], p[6])), this.ARROW_LENGTH / 2));
        const numbers = [];
        ecc.transitions.forEach((t, i) => {
            if (!t.number) return;
            numbers.push(this._numberPosition(routes[i], names, labels, arrows, numbers));
            body.push(this._renderNumber(t.number, numbers[numbers.length - 1]));
        });
        body.push("  </g>");

        const left = Math.min(...this.boxes.map(b => b[0])) - this.MARGIN;
        const top = Math.min(...this.boxes.map(b => b[1])) - this.MARGIN;
        const width = Math.max(...this.boxes.map(b => b[0] + b[2])) + this.MARGIN - left;
        const height = Math.max(...this.boxes.map(b => b[1] + b[3])) + this.MARGIN - top;
        const background = `  <rect x="${n(left)}" y="${n(top)}" width="${n(width)}" height="${n(height)}"`
            + ' fill="#FFFFFF"/>';
        return [this.base._svgHeader(left, top, width, height), background, ...body, "</svg>"].join("\n");
    }
}

// ===========================================================================
// High-Level API, Exports and Node.js CLI
// ===========================================================================

/**
 * Convert the text of a .fbt file to an SVG of its ECC. Throws if there is none.
 * @param {string} xmlText - Content of the .fbt file
 * @param {Object} options - showShadow, settings or settingsIni
 * @returns {string} SVG
 */
function convertEccToSvg(xmlText, options = {}) {
    const settings = options.settings || net.loadBlockSizeSettings(options.settingsIni);
    return new EccRenderer({ showShadow: options.showShadow, settings }).render(parseEcc(xmlText));
}

function main(argv) {
    const fs = require('fs');
    const path = require('path');
    const usage = 'Usage: node iec61499_ecc_to_svg.js input.fbt [-o output.svg] [--stdout] [--no-shadow]'
        + ' [--settings file.ini] [--font FAMILY] [--font-size PX] [--version]';
    if (argv.includes('--version')) {
        console.log(`iec61499_ecc_to_svg.js ${net.VERSION}`);
        return;
    }
    const args = { showShadow: true };
    const takeValue = { "-o": "output", "--output": "output", "--settings": "settings", "--font": "font", "--font-size": "fontSize" };
    for (let i = 0; i < argv.length; i++) {
        if (argv[i] in takeValue) {
            if (i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
            args[takeValue[argv[i]]] = argv[++i];
        } else if (argv[i] === "--stdout") args.stdout = true;
        else if (argv[i] === "--no-shadow") args.showShadow = false;
        else if (!argv[i].startsWith("-") && !args.input) args.input = argv[i];
        else throw new Error(`Unknown argument ${argv[i]}\n${usage}`);
    }
    if (!args.input) throw new Error(usage);

    if (typeof DOMParser === 'undefined') {
        const { JSDOM } = require('jsdom');
        global.DOMParser = new JSDOM().window.DOMParser;
    }
    const defaultIni = path.join(__dirname, 'block_size_settings.ini');
    const iniPath = args.settings || (fs.existsSync(defaultIni) ? defaultIni : null);
    const settings = net.loadBlockSizeSettings(iniPath ? fs.readFileSync(iniPath, 'utf-8') : null);
    if (args.font) settings.font = args.font;
    if (args.fontSize) settings.fontSize = parseInt(args.fontSize, 10);
    const svg = convertEccToSvg(fs.readFileSync(args.input, 'utf-8'), { showShadow: args.showShadow, settings });
    if (args.stdout) {
        console.log(svg);
        return;
    }
    const { dir, name } = path.parse(args.input);
    const target = args.output || path.join(dir, `${name}.ecc.svg`);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, svg, 'utf-8');
    console.log(`Written to ${target}`);
}

if (isNode) {
    module.exports = { convertEccToSvg, parseEcc, TransitionRouter, EccRenderer };
    if (require.main === module) {
        try {
            main(process.argv.slice(2));
        } catch (error) {
            console.error(`Error: ${error.message}`);
            process.exit(1);
        }
    }
} else {
    Object.assign(window, { convertEccToSvg });
}
})();
````

- [ ] **Step 3: Alle ECC-Tests und ESLint ausführen**

````bash
python3 tests/test_ecc.py
npx --yes eslint@8 iec61499_ecc_to_svg.js
````

Erwartet: `Ran 34 tests … OK` ohne `skipped`; ESLint ohne Fehler. `test_same_drawing_as_python` vergleicht die Zeichnung Byte für Byte.

- [ ] **Step 4: Commit**

````bash
git add iec61499_ecc_to_svg.js
git commit -m "Add ECC converter (JavaScript)" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
````

---

### Task 3: Testseite, CI und Beschreibung

**Files:**
- Create: `test_iec61499_ecc_to_svg.html`
- Modify: `.github/workflows/ci.yml`, `README.md`, `CLAUDE.md`

**Interfaces:**
- Consumes: `convertEccToSvg` aus Task 2

- [ ] **Step 1: Testseite anlegen**

Datei `test_iec61499_ecc_to_svg.html`:

````html
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>IEC 61499 ECC to SVG Converter</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; background-color: #f5f5f5; }
        h1 { color: #333; }
        .container { display: flex; gap: 20px; flex-wrap: wrap; }
        .panel { background: white; padding: 15px; border-radius: 8px; box-shadow: 0 2px 5px rgba(0,0,0,0.1); }
        .input-panel { flex: 1; min-width: 320px; }
        .output-panel { flex: 2; min-width: 320px; }
        textarea { width: 100%; height: 350px; font-family: monospace; font-size: 12px; box-sizing: border-box; }
        button { background-color: #4CAF50; color: white; padding: 10px 20px; border: none; border-radius: 4px;
                 cursor: pointer; margin: 10px 5px 10px 0; }
        button:hover { background-color: #45a049; }
        #svgOutput { overflow: auto; min-height: 400px; }
        #error { color: red; }
    </style>
</head>
<body>
    <h1>IEC 61499 ECC to SVG Converter</h1>
    <div class="container">
        <div class="panel input-panel">
            <h3>XML Input (.fbt)</h3>
            <textarea id="xmlInput" placeholder="Paste a basic function block here..."></textarea>
            <label><input type="checkbox" id="showShadow" checked onchange="convert()"> Show Shadow</label><br>
            <input type="file" id="fileInput" accept=".fbt" style="display:none" onchange="loadFile(this)">
            <button onclick="document.getElementById('fileInput').click()">Open File...</button>
            <button onclick="convert()">Convert to SVG</button>
            <button onclick="downloadSvg()">Download SVG</button>
            <div id="error"></div>
        </div>
        <div class="panel output-panel">
            <h3>SVG Output</h3>
            <div id="svgOutput"></div>
        </div>
    </div>

    <script src="iec61499_network_to_svg.js"></script>
    <script src="iec61499_ecc_to_svg.js"></script>
    <script>
        const byId = id => document.getElementById(id);
        let svg = '';

        byId('xmlInput').value = `<FBType Name="EccDemo">
  <BasicFB>
    <ECC>
      <ECState Name="START" x="1000" y="1000"/>
      <ECState Name="Run" x="2600" y="300">
        <ECAction Algorithm="Count" Output="CNF"/>
        <ECAction Output="Cmd.DONE"/>
      </ECState>
      <ECState Name="Halt" x="2600" y="1700"><ECAction Algorithm="Reset" Output="CNF"/></ECState>
      <ECTransition Source="START" Destination="Run" Condition="REQ[CV &lt; 5]" x="1900" y="500"/>
      <ECTransition Source="START" Destination="Halt" Condition="STOP" x="1900" y="1600"/>
      <ECTransition Source="Run" Destination="START" Condition="1" x="1700" y="900"/>
      <ECTransition Source="Halt" Destination="START" Condition="1" x="900" y="1800"/>
    </ECC>
  </BasicFB>
</FBType>`;

        function convert() {
            byId('error').textContent = '';
            byId('svgOutput').innerHTML = svg = '';
            try {
                svg = convertEccToSvg(byId('xmlInput').value, { showShadow: byId('showShadow').checked });
                byId('svgOutput').innerHTML = svg;
            } catch (e) {
                byId('error').textContent = 'Error: ' + e.message;
            }
        }

        function loadFile(input) {
            const file = input.files[0];
            if (!file) return;
            file.text().then(text => {
                byId('xmlInput').value = text;
                convert();
            });
            input.value = '';
        }

        function downloadSvg() {
            if (!svg) return;
            const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
            const a = document.createElement('a');
            a.href = url;
            a.download = 'ecc.svg';
            a.click();
            URL.revokeObjectURL(url);
        }

        window.onload = convert;
    </script>
</body>
</html>
````

- [ ] **Step 2: Im Browser prüfen**

Die Seite über einen lokalen Server öffnen (`python3 -m http.server 8791 --bind 127.0.0.1`). Erwartet: drei Zustände, vier Linien, zwei Nummern, keine Fehler in der Konsole. „Show Shadow“ schaltet den Schatten um. Server danach beenden.

- [ ] **Step 3: CI, README und CLAUDE.md ändern**

Patch:

````diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
index 3b6d15f..63fe2b0 100644
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -33,6 +33,7 @@ jobs:
           python -m py_compile iec61499_to_svg.py
           python -m py_compile iec61499_network_to_svg.py
           python -m py_compile iec61499_system_to_svg.py
+          python -m py_compile iec61499_ecc_to_svg.py
       - name: Render fixtures
         run: |
           python iec61499_to_svg.py tests/fixtures/ExampleFB.fbt -o /tmp/py_ExampleFB.svg
@@ -71,6 +72,7 @@ jobs:
           node --check iec61499_to_svg.js
           node --check iec61499_network_to_svg.js
           node --check iec61499_system_to_svg.js
+          node --check iec61499_ecc_to_svg.js
       - name: Render fixtures
         run: |
           node iec61499_to_svg.js tests/fixtures/ExampleFB.fbt -o /tmp/js_ExampleFB.svg
@@ -117,7 +119,7 @@ jobs:
         with:
           node-version: 22
       - name: Run ESLint
-        run: npx --yes eslint@8 iec61499_to_svg.js iec61499_network_to_svg.js
+        run: npx --yes eslint@8 iec61499_to_svg.js iec61499_network_to_svg.js iec61499_ecc_to_svg.js
 
   version-consistency:
     name: Version consistency (all 4 converters)
diff --git a/CLAUDE.md b/CLAUDE.md
index 15384ce..b1a0682 100644
--- a/CLAUDE.md
+++ b/CLAUDE.md
@@ -6,10 +6,11 @@ This file provides guidance to Claude Code (claude.ai/code) when working with co
 
 Converts IEC 61499 function block XML definitions (`.fbt`, `.adp`, `.sub`, `.fct`) and systems (`.sys`) into SVG graphics styled like Eclipse 4diac IDE. Dual Python/JavaScript implementations with mirror functionality.
 
-Three converter pipelines:
+Four converter pipelines:
 - **Single FB converter** (`iec61499_to_svg.py/.js`) — renders individual FB signatures with ports, labels, association lines
 - **Network converter** (`iec61499_network_to_svg.py/.js`) — renders internal network diagrams of composite FBs and SubApps with instances, connections, and interface sidebars
 - **System converter** (`iec61499_system_to_svg.py/.js`) — renders applications, resources and the system configuration of `.sys` files; reuses the network converter
+- **ECC converter** (`iec61499_ecc_to_svg.py/.js`) — renders the execution control chart of basic FBs; reuses fonts, text measurement and SVG header of the network converter
 
 ## Commands
 
@@ -26,6 +27,9 @@ python3 iec61499_network_to_svg.py /path/to/dir --batch --type-lib /lib/path -o
 # System views (app, resource, sysconf)
 python3 iec61499_system_to_svg.py input.sys -o /output/dir --type-lib /lib/path
 
+# ECC of a basic function block
+python3 iec61499_ecc_to_svg.py input.fbt -o output.svg
+
 # Tests (JavaScript tests need jsdom)
 python3 -m unittest discover -s tests
 
@@ -58,6 +62,9 @@ Input XML → Parser → Data Model → Type Resolver (network only) → Layout
 ### System pipeline
 `SystemParser.parse()` → `SystemModel` → `NetworkViewBuilder` builds one `NetworkModel` per application or resource → `render_network_model()`. `SystemConfigRenderer` draws devices and segments. Mapped blocks in resource views have the internal name `App/FB`; `display_name` holds the label.
 
+### ECC pipeline
+`parse_ecc()` → `Ecc` (states, transitions) → `TransitionRouter.route()` returns the seven points of two Bezier curves through the stored transition point (rules of `ECCTransitionRouter` and `ECStateConnectionAnchor` in the 4diac IDE) → `EccRenderer.render()`. Deliberate difference from the IDE: order numbers move along the line to a free place. Coordinates go through `_n()` so that both languages round alike.
+
 ### Key data model classes
 - `Port`: name, port_type, comment, associated_vars
 - `FunctionBlock`: complete FB signature with all port lists
diff --git a/README.md b/README.md
index 3cf73c9..28e63a9 100644
--- a/README.md
+++ b/README.md
@@ -34,6 +34,12 @@ Available as both a **Python** script and a **JavaScript** module (browser + Nod
 - Shows connections to other resources as link symbols with their targets as tooltip
 - Grows the drawing area so that no block, label or line leaves the frame
 
+### ECC Converter
+- Renders the execution control chart (ECC) of basic function blocks (`.fbt`)
+- Keeps the positions of states and transitions, with the curves and colors of the 4diac IDE
+- Shows algorithms, output events, conditions and the evaluation order of transitions
+- Moves the order numbers along their lines so that they stay readable
+
 ### Common
 - Uses TGL fonts for authentic technical drawing style
 - Dual Python/JavaScript implementations with identical output
@@ -173,6 +179,31 @@ node iec61499_system_to_svg.js Demo.sys -o out/ --type-lib /path/to/type/library
 
 In a browser, open `test_iec61499_system_to_svg.html`.
 
+### ECC Converter
+
+Renders the states and transitions of a basic function block.
+
+```bash
+# Single file; without -o the result is written to input.ecc.svg
+python3 iec61499_ecc_to_svg.py input.fbt -o output.svg
+
+# All basic function blocks below a directory (Python only)
+python3 iec61499_ecc_to_svg.py /path/to/dir --batch -o /output/dir
+
+# Node.js
+node iec61499_ecc_to_svg.js input.fbt -o output.svg
+```
+
+`--stdout`, `--no-shadow`, `--settings`, `--font`, `--font-size` and `--version` work as in the network converter. `--batch` skips blocks without an ECC.
+
+In a browser, open `test_iec61499_ecc_to_svg.html`, or load both scripts:
+
+```html
+<script src="iec61499_network_to_svg.js"></script>
+<script src="iec61499_ecc_to_svg.js"></script>
+<script>const svg = convertEccToSvg(xmlString, { showShadow: true });</script>
+```
+
 ### Settings File (`block_size_settings.ini`)
 
 Controls block rendering dimensions and type library paths for network diagrams:
````

- [ ] **Step 4: Commit**

````bash
git add test_iec61499_ecc_to_svg.html .github/workflows/ci.yml README.md CLAUDE.md
git commit -m "Add ECC test page and documentation" -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
````

---

### Task 4: Abgleich mit IDE und Standardbausteinen

**Files:** keine neuen; Korrekturen nur bei gefundenen Abweichungen, immer in beiden Sprachen und mit einer Prüfung in `tests/test_ecc.py`.

- [ ] **Step 1: Alle Standardbausteine zeichnen**

````bash
python3 iec61499_ecc_to_svg.py /Applications/4diac-ide.app/Contents/Eclipse/typelibrary --batch -o "$(mktemp -d)" | wc -l
````

Erwartet: 45 Dateien, keine Fehlermeldung.

- [ ] **Step 2: Mit der laufenden IDE vergleichen**

`E_CTUD`, `E_STOPWATCH` und `E_DEMUX` (jeweils Version 3.0.0) in der IDE öffnen, Reiter „ECC“, helles Theme, 100 % Zoom. Nichts speichern. Vergleichen:

| Punkt | Erwartet |
|---|---|
| Farben und Startzustand | wie Tabelle in Abschnitt 4 der Spezifikation |
| Kante, an der jede Linie beginnt und endet | gleich |
| Reihenfolge der Enden an einer Kante | gleich |
| Kurvenform, auch die Schleife an `Trig` in `E_STOPWATCH` | gleich |
| Nummern | gleiche Zahl an derselben Linie; der Platz weicht absichtlich ab |
| Textbreiten | nicht vergleichen (andere Schrift) |

- [ ] **Step 3: Alle Tests des Projekts ausführen, je Datei parallel**

````bash
for t in tests/test_*.py; do (python3 "$t" 2>&1 | tail -1 | sed "s|^|$t |") & done; wait
````

Erwartet: zehnmal `OK`, kein `skipped`.

- [ ] **Step 4: Bilder dem Benutzer zeigen**

Die drei Vergleichsbausteine als SVG zeigen. Die Bilder werden nicht committet. Push, Pull Request und Release erst nach Zustimmung.

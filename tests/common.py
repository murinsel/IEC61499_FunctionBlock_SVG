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

CHAR_WIDTH = 12 * 0.6  # width of one character without a font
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

    def network(self, xml: str, **options) -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.fbt"
            path.write_text(xml, encoding="utf-8")
            return net.convert_network_to_svg(str(path), type_lib=[str(LIB)], settings=net.BlockSizeSettings(), **options)

    def system(self, xml: str, lib: Path = LIB, **options) -> dict:
        """Return {(view, name): svg}; warnings are kept in self.warnings."""
        import iec61499_system_to_svg as system
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            views = system.convert_system_to_svgs(xml, [str(lib)] if lib else [], settings=net.BlockSizeSettings(), **options)
        self.warnings = err.getvalue()
        return {(v.view, v.name): v.svg for v in views}


    def ecc(self, xml: str, **options) -> str:
        import iec61499_ecc_to_svg as ecc
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            svg = ecc.convert_ecc_to_svg(xml, net.BlockSizeSettings(), **options)
        self.warnings = err.getvalue()
        return svg


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class JsConverter:
    language = "js"

    def _run(self, *args, **kwargs):
        done = run_js(*args, **kwargs)
        self.warnings = "\n".join(done["warnings"])
        if done["error"]:
            raise ValueError(done["error"])
        return done["result"]

    def network(self, xml: str, **options) -> str:
        return self._run("network", xml, **options)

    def system(self, xml: str, lib: Path = LIB, **options) -> dict:
        return {(v["view"], v["name"]): v["svg"] for v in self._run("system", xml, lib, **options)}

    def ecc(self, xml: str, show_shadow: bool = True) -> str:
        return self._run("ecc", xml, None, showShadow=show_shadow)


def by_class(svg: str, name: str) -> list:
    return [e for e in ET.fromstring(svg).iter() if e.get("class") == name]


def instance_ids(svg: str) -> list:
    return [e.get("id")[3:] for e in ET.fromstring(svg).iter(SVG + "g") if e.get("id", "").startswith("fb_")]


def element(svg: str, element_id: str) -> ET.Element:
    return next(e for e in ET.fromstring(svg).iter() if e.get("id") == element_id)


def titles(svg: str) -> dict:
    """Shortened texts and what they stand for."""
    found = {}
    for e in ET.fromstring(svg).iter(SVG + "text"):
        if e.find(SVG + "title") is not None:
            found[e.text] = e.find(SVG + "title").text
    return found


def texts(svg: str) -> list:
    return ["".join(part for child in e.iter() if child.tag != SVG + "title" for part in ([child.text or ""] + [c.tail or "" for c in child]))
            for e in ET.fromstring(svg).iter(SVG + "text")]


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

"""Single FB converter: escaping, functions and the socket view of adapters."""
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from common import JS_AVAILABLE, JsConverter, ROOT, SVG, texts

import iec61499_to_svg as single

ESCAPES = """<FBType Name="A&amp;B" Comment=""><VersionInfo Version="1&lt;2"/><InterfaceList>
<EventInputs><Event Name="REQ" Comment="if CV &lt;= 0"><With Var="IN"/></Event></EventInputs>
<EventOutputs><Event Name="CNF" Comment="a &amp; b"/></EventOutputs>
<InputVars><VarDeclaration Name="IN" Type="INT" Comment="x &lt; y"/></InputVars>
<OutputVars><VarDeclaration Name="OUT" Type="INT" Comment="&quot;q&quot; &gt; 1"/></OutputVars>
</InterfaceList><BasicFB/></FBType>"""

FUNCTION = """<Function Name="SCALE"><VersionInfo Version="1.0"/><InterfaceList>
<EventInputs><Event Name="REQ"><With Var="IN"/></Event></EventInputs>
<EventOutputs><Event Name="CNF"><With Var=""/></Event></EventOutputs>
<InputVars><VarDeclaration Name="IN" Type="REAL"/></InputVars>
<OutputVars><VarDeclaration Name="" Type="LREAL"/></OutputVars></InterfaceList></Function>"""

LABELS = """<FBType Name="LABELS"><InterfaceList>
<EventInputs><Event Name="REQ" Comment="Go"/></EventInputs>
<InputVars><VarDeclaration Name="IN" Type="LREAL" Comment="Value"/></InputVars>
<OutputVars><VarDeclaration Name="A" Type="STRING" Comment="Long"/><VarDeclaration Name="B" Type="INT" Comment="Short"/></OutputVars>
</InterfaceList><BasicFB/></FBType>"""

ADAPTER = """<AdapterType Name="AX"><InterfaceList>
<EventInputs><Event Name="EI1"/></EventInputs><EventOutputs><Event Name="EO1"/></EventOutputs>
<InputVars><VarDeclaration Name="DI1" Type="BOOL"/></InputVars>
<OutputVars><VarDeclaration Name="DO1" Type="INT"/></OutputVars></InterfaceList></AdapterType>"""


PORTS = """<FBType Name="LINES"><InterfaceList>
<EventInputs><Event Name="A"><With Var="X"/></Event><Event Name="B"><With Var="X"/><With Var="Y"/></Event><Event Name="C"/></EventInputs>
<EventOutputs><Event Name="D"/></EventOutputs>
<InputVars><VarDeclaration Name="X" Type="INT"/><VarDeclaration Name="Y" Type="INT"/><VarDeclaration Name="Z" Type="INT"/></InputVars>
<OutputVars><VarDeclaration Name="O" Type="INT"/></OutputVars>
<Sockets><AdapterDeclaration Name="S" Type="AX"/></Sockets><Plugs><AdapterDeclaration Name="P" Type="AX"/></Plugs>
</InterfaceList><BasicFB/></FBType>"""


def port_lines(svg: str) -> tuple:
    """Lengths of the horizontal lines left and right of the block, from top to bottom."""
    lines = {tuple(float(e.get(k)) for k in ("y1", "y2", "x1", "x2")) for e in ET.fromstring(svg).iter(SVG + "line")}
    level = sorted((y1, x1, x2) for y1, y2, x1, x2 in lines if y1 == y2)
    return [x1 - x2 for _, x1, x2 in level if x2 < x1], [x2 - x1 for _, x1, x2 in level if x2 > x1]


def right_side(svg: str) -> set:
    return {e.text for e in ET.fromstring(svg).iter(SVG + "text")
            if e.get("text-anchor") == "end" and e.text in ("EI1", "EO1", "DI1", "DO1")}


class SingleChecks:
    def test_lines_of_a_side_are_equally_long(self):
        self.assertEqual(port_lines(self.single(PORTS)), ([34] * 7, [20] * 3))

    def test_short_lines_end_behind_the_last_box(self):
        self.assertEqual(port_lines(self.single(PORTS, lines="short")), ([20, 34, 34, 34], []))

    def test_lines_do_not_change_the_size(self):
        full, short = (ET.fromstring(self.single(PORTS, lines=lines)) for lines in ("full", "short"))
        self.assertEqual(full.get("viewBox"), short.get("viewBox"))

    def test_line_for_an_unnamed_return_value(self):
        self.assertEqual([len(side) for side in port_lines(self.single(FUNCTION))], [2, 2])

    def test_line_colors_of_the_ide(self):
        svg = self.single(PORTS)
        lines = [(e.get("stroke"), e.get("stroke-width")) for e in ET.fromstring(svg).iter(SVG + "line")]
        self.assertEqual(Counter(lines), {("#63B31F", "2"): 4, ("#18519E", "2"): 4, ("#845DAF", "3"): 2, ("#DFD5EA", "1"): 2,
                                          ("#9BAA9B", "1"): 2})
        boxes = [e for e in ET.fromstring(svg).iter(SVG + "rect")]
        self.assertEqual([(e.get("fill"), e.get("stroke")) for e in boxes], [("#8CA58C", None)] * 5)

    def test_boxes_are_on_top_of_the_lines(self):
        tags = [e.tag.replace(SVG, "") for e in ET.fromstring(self.single(PORTS)).iter() if e.tag in (SVG + "line", SVG + "rect")]
        self.assertEqual(tags, sorted(tags))

    def test_type_name_color_of_the_ide(self):
        name = next(e for e in ET.fromstring(self.single(PORTS)).iter(SVG + "text") if e.text == "LINES")
        self.assertEqual(name.get("fill"), "#3C5A78")

    def test_block_color_of_the_ide(self):
        self.assertIn('fill="#F7FCFF"', self.single(PORTS))

    def test_free_text_is_escaped(self):
        shown = " ".join(texts(self.single(ESCAPES)))
        for text in ("A&B", "if CV <= 0", "a & b", "x < y", '"q" > 1'):
            self.assertIn(text, shown)

    def test_function_with_unnamed_return_value(self):
        shown = " ".join(texts(self.single(FUNCTION)))
        for text in ("SCALE", "F", "LREAL"):
            self.assertIn(text, shown.split())

    def test_socket_view_swaps_the_sides(self):
        self.assertEqual(right_side(self.single(ADAPTER)), {"EO1", "DO1"})
        self.assertEqual(right_side(self.single(ADAPTER, "socket")), {"EI1", "DI1"})

    def test_socket_view_only_affects_adapters(self):
        self.assertEqual(self.single(FUNCTION), self.single(FUNCTION, "socket"))


    def test_types_and_comments_in_columns(self):
        """As FBInterfaceRootFigure of the IDE: types next to the lines, comments 8 px behind the longest type."""
        svg = self.single(LABELS)
        found = {t.text: t for t in ET.fromstring(svg).iter(SVG + "text")}
        self.assertNotIn("\N{EN DASH}", svg)
        for types, comments, anchor, side in ((("Event", "LREAL"), ("Go", "Value"), "end", -1),
                                              (("STRING", "INT"), ("Long", "Short"), None, 1)):
            type_x = {float(found[t].get("x")) for t in types}
            comment_x = {float(found[c].get("x")) for c in comments}
            self.assertEqual((len(type_x), len(comment_x)), (1, 1), types)
            self.assertEqual({found[t].get("text-anchor") for t in types + comments}, {anchor})
            self.assertEqual({found[t].get("font-style") for t in types}, {"italic"})
            self.assertGreater((comment_x.pop() - type_x.pop()) * side, 8 + 5 * 3)

    def test_comment_column_without_types(self):
        found = {t.text: t for t in ET.fromstring(self.single(LABELS, types=False)).iter(SVG + "text")}
        self.assertEqual(float(found["Go"].get("x")), -25)
        self.assertNotIn("LREAL", found)

    def test_classic_style(self):
        """The look of version 1.6.0."""
        svg = self.single(PORTS, lines=None, style="classic")
        self.assertEqual(port_lines(svg), ([20, 34, 34, 34], []))
        root = ET.fromstring(svg)
        self.assertEqual({(e.get("stroke"), e.get("stroke-width")) for e in root.iter(SVG + "line")}, {("#000000", "1")})
        self.assertEqual({(e.get("fill"), e.get("stroke"), e.get("rx")) for e in root.iter(SVG + "rect")}, {("#FFFFFF", "#000000", None)})
        self.assertEqual(next(e for e in root.iter(SVG + "text") if e.text == "LINES").get("fill"), "#000000")
        for color in ("#F7FCFF", "#3C5A78"):
            self.assertNotIn(color, svg)
        labels = ["".join(e.itertext()) for e in ET.fromstring(self.single(LABELS, style="classic")).iter(SVG + "text")]
        self.assertIn("Go \N{EN DASH} Event", labels)
        self.assertIn("STRING \N{EN DASH} Long", labels)

    def test_port_lines_win_over_the_style(self):
        self.assertEqual(port_lines(self.single(PORTS, lines="full", style="classic")), ([34] * 7, [20] * 3))
        self.assertEqual(port_lines(self.single(PORTS, lines="short", style="current")), ([20, 34, 34, 34], []))

    def test_unknown_style(self):
        with self.assertRaisesRegex(ValueError, "style"):
            self.single(PORTS, style="old")


class PythonSingle(SingleChecks, unittest.TestCase):
    def single(self, xml: str, view: str = "plug", lines: str = None, style: str = "current", types: bool = True) -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.fbt"
            path.write_text(xml, encoding="utf-8")
            return single.convert_fbt_to_svg(str(path), adapter_view=view, port_lines=lines, style=style, show_types=types)


class JsSingle(SingleChecks, JsConverter, unittest.TestCase):
    def single(self, xml: str, view: str = "plug", lines: str = None, style: str = "current", types: bool = True) -> str:
        return self._run("single", xml, adapterView=view, portLines=lines, style=style, showTypes=types)


class PortLinesOption(unittest.TestCase):
    commands = [[sys.executable, "iec61499_to_svg.py"]] + ([["node", "iec61499_to_svg.js"]] if JS_AVAILABLE else [])

    def test_option(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "in.fbt", Path(folder) / "out.svg"
            source.write_text(PORTS, encoding="utf-8")
            for command in self.commands:
                for option, count in (([], 10), (["--port-lines", "full"], 10), (["--port-lines", "short"], 4)):
                    subprocess.run([*command, str(source), "-o", str(target), *option], check=True, capture_output=True, cwd=ROOT)
                    self.assertEqual(sum(map(len, port_lines(target.read_text(encoding="utf-8")))), count, (command, option))
                for wrong in (["--port-lines", "long"], ["--port-lines"]):
                    done = subprocess.run([*command, str(source), "-o", str(target), *wrong], capture_output=True, text=True, cwd=ROOT)
                    self.assertEqual(done.returncode, 2, (command, wrong))
                    self.assertIn("--port-lines", done.stderr)

    def test_style(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "in.fbt", Path(folder) / "out.svg"
            source.write_text(PORTS, encoding="utf-8")
            for command in self.commands:
                for option, count in ((["--style", "classic"], 4), (["--style", "current"], 10),
                                      (["--style", "classic", "--port-lines", "full"], 10)):
                    subprocess.run([*command, str(source), "-o", str(target), *option], check=True, capture_output=True, cwd=ROOT)
                    self.assertEqual(sum(map(len, port_lines(target.read_text(encoding="utf-8")))), count, (command, option))
                for wrong in (["--style", "old"], ["--style"]):
                    done = subprocess.run([*command, str(source), "-o", str(target), *wrong], capture_output=True, text=True, cwd=ROOT)
                    self.assertEqual(done.returncode, 2, (command, wrong))
                    self.assertIn("--style", done.stderr)

    def test_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "in.fbt").write_text(PORTS, encoding="utf-8")
            single.convert_batch(folder, folder, port_lines="short")
            self.assertEqual(len(port_lines((Path(folder) / "in.svg").read_text(encoding="utf-8"))[0]), 4)


if __name__ == "__main__":
    unittest.main()

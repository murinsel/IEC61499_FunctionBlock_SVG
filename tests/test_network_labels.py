"""Labels of the network diagram: escaping, multi-line comments, type files with uppercase extensions."""
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from common import CHAR_WIDTH, JsConverter, LIB, PythonConverter, SVG, element, frame, read, texts

LINES = ["First line", "second line " + "x" * 200, "third"]


def header_lines(svg: str) -> list:
    return [t for t in ET.fromstring(svg).iter(SVG + "text") if t.get("font-weight") == "bold" and t.get("fill") == "#333333"]


class LabelChecks:
    def test_port_names_are_escaped(self):
        svg = self.network(read("lib/Composite.fbt").replace(
            "<EventConnections>", '<FB Name="Odd" Type="Unknown" x="300" y="1500"><Parameter Name="A&amp;B" Value="1"/></FB>'
                                  "<EventConnections>"))
        self.assertIn("A&B", texts(svg))

    def test_parameter_values_are_shown_as_in_the_file(self):
        for value in ("TRUE", "5", "'/'", "Output_Q1", "INT#5", "T#1s"):
            with self.subTest(value):
                svg = self.network(read("lib/Composite.fbt").replace('Name="IN2" Value="5"', f'Name="IN2" Value="{value}"'))
                shown = [t.text for t in element(svg, "fb_Add").iter(SVG + "text") if float(t.get("x")) < 0]
                self.assertEqual(shown, [value])

    def test_empty_parameter_value_shows_the_default(self):
        svg = self.network(read("lib/Composite.fbt").replace('Name="IN2" Value="5"', 'Name="IN2" Value=""'))
        self.assertEqual([(t.text, t.get("font-style")) for t in element(svg, "fb_Add").iter(SVG + "text")
                          if float(t.get("x")) < 0], [("0", "italic")])

    def test_multi_line_comment(self):
        source = ET.fromstring(read("lib/Composite.fbt"))
        source.set("Comment", "\n ".join(LINES))
        self.assertEqual([t.text for t in header_lines(self.network(ET.tostring(source, encoding="unicode")))], LINES)

    def test_multi_line_comment_in_system_views(self):
        source = ET.fromstring(read("Demo.sys"))
        source.find("Application").set("Comment", "\n".join(LINES))
        source.set("Comment", "\n".join(["one", "two"]))
        views = self.system(ET.tostring(source, encoding="unicode"))
        app = views[("app", "Main")]
        lines = header_lines(app)
        self.assertEqual([lines[0].text, lines[2].text], ["Demo.Main - First line", "third"])
        self.assertRegex(lines[1].text, "^second line x+…$")  # only the long line is shortened
        right = frame(app)[2]
        for t in lines:
            self.assertLessEqual(float(t.get("x")) + len(t.text) * CHAR_WIDTH, right)
        # the header of the system configuration has a fixed height
        self.assertEqual([t.text for t in header_lines(views[("sysconf", "")])], ["Demo - one two"])

    def test_type_file_with_uppercase_extension(self):
        with tempfile.TemporaryDirectory() as folder:
            for f in LIB.iterdir():
                shutil.copy(f, Path(folder) / (f.stem + f.suffix.upper() if f.suffix == ".fbt" else f.name))
            tick = element(self.system(read("Demo.sys"), Path(folder))[("app", "Main")], "fb_Tick")
        expected = element(self.system(read("Demo.sys"))[("app", "Main")], "fb_Tick")
        self.assertEqual([t.text for t in tick.iter(SVG + "text")], [t.text for t in expected.iter(SVG + "text")])


class PythonLabels(LabelChecks, PythonConverter, unittest.TestCase):
    pass


class JsLabels(LabelChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()

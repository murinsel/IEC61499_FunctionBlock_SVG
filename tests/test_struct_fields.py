"""Struct fields (FB.Port.Field) get their own port below the port they belong to."""
import shutil
import tempfile
import unittest
from pathlib import Path

from common import JsConverter, LIB, PythonConverter, SVG, block_box, by_class, connection_lines, element, read

ROW = 17
INT, BOOL, REAL, STRING, OTHER = "#18519E", "#A3B08F", "#DBB418", "#BD8663", "#3366FF"


def network(blocks: str, connections: str = "", interface: str = "") -> str:
    return (f'<FBType Name="T"><InterfaceList>{interface}</InterfaceList><FBNetwork>{blocks}'
            f'<DataConnections>{connections}</DataConnections></FBNetwork></FBType>')


def block(name: str, params: dict = None, type_name: str = "StructPass", x: int = 300) -> str:
    inner = "".join(f'<Parameter Name="{k}" Value="{v}"/>' for k, v in (params or {}).items())
    return f'<FB Name="{name}" Type="{type_name}" x="{x}" y="300">{inner}</FB>'


def link(source: str, destination: str, dx1: int = 0) -> str:
    return f'<Connection Source="{source}" Destination="{destination}" dx1="{dx1}"/>'


def rows(svg: str, name: str) -> tuple:
    """Return the labels (text, y) inside the block on the left and right side, and the values left of it."""
    left, right, values = [], [], []
    for t in element(svg, f"fb_{name}").iter(SVG + "text"):
        entry = (t.text, float(t.get("y")))
        if t.get("text-anchor") == "end":
            (values if float(t.get("x")) < 0 else right).append(entry)
        elif float(t.get("x")) == 6:
            left.append(entry)
    return left, right, values


def colors(svg: str, name: str) -> dict:
    """Return label -> color of the port triangle in the same row."""
    left, right, _ = rows(svg, name)
    result = {}
    for polygon in element(svg, f"fb_{name}").iter(SVG + "polygon"):
        points = [tuple(map(float, p.split(","))) for p in polygon.get("points").split()]
        side = left if min(x for x, _ in points) == 0 else right
        middle = sum(y for _, y in points) / 3
        label = min(side, key=lambda entry: abs(entry[1] - 12 * 0.35 - middle))[0]
        result[label] = polygon.get("fill")
    return result


def names(entries: list) -> list:
    return [text for text, _ in entries]


class StructFieldChecks:
    def test_field_is_placed_below_its_port(self):
        left, right, _ = rows(self.network(network(block("M", {"OUT.id": "", "IN.id": "5"}))), "M")
        self.assertEqual(names(left), ["REQ", "IN", "IN.id", "K"])
        self.assertEqual(names(right), ["CNF", "OUT", "OUT.id", "OUT2"])
        self.assertAlmostEqual(left[2][1] - left[1][1], ROW, delta=0.11)

    def test_fields_keep_their_order(self):
        left, _, _ = rows(self.network(network(block("M", {"IN.b": "1", "IN.a": "2"}))), "M")
        self.assertEqual(names(left), ["REQ", "IN", "IN.b", "IN.a", "K"])

    def test_nested_field_shows_every_level(self):
        left, _, _ = rows(self.network(network(block("M", {"IN.a.x": "1", "IN.b": "2", "IN.a.y": "3"}))), "M")
        self.assertEqual(names(left), ["REQ", "IN", "IN.a", "IN.a.x", "IN.a.y", "IN.b", "K"])

    def test_values_are_shown_at_input_fields_only(self):
        left, _, values = rows(self.network(network(block("M", {"OUT.id": "7", "IN.id": "5", "K": "3"}))), "M")
        self.assertEqual(values, [("5", left[2][1]), ("3", left[3][1])])

    def test_block_grows_with_the_fields(self):
        plain = block_box(self.network(network(block("M"))), "M")
        fields = block_box(self.network(network(block("M", {"OUT.a_long_field_name": "", "OUT.b": ""}))), "M")
        self.assertEqual(fields[3] - plain[3], 2 * ROW)
        self.assertGreater(fields[2], plain[2])

    def test_connection_between_fields(self):
        svg = self.network(network(block("M") + block("N", x=2300), link("M.OUT.id", "N.IN.id", 100)))
        self.assertEqual(names(rows(svg, "M")[1]), ["CNF", "OUT", "OUT.id", "OUT2"])
        self.assertEqual(names(rows(svg, "N")[0]), ["REQ", "IN", "IN.id", "K"])
        lines = connection_lines(svg)
        self.assertEqual(len(lines), 1)
        for (x, y), name, column, side in ((lines[0][0], "M", 1, 1), (lines[0][-1], "N", 0, 0)):
            bx, by, width, _ = block_box(svg, name)
            self.assertAlmostEqual(x, bx + side * width, delta=0.11)
            self.assertAlmostEqual(y, by + rows(svg, name)[column][2][1] - 12 * 0.35, delta=0.11)

    def test_field_connection_uses_the_known_type(self):
        svg = self.network(network(block("M") + block("N", x=2300), link("M.OUT.id", "N.K", 100)))
        strokes = [e.get("stroke") for e in element(svg, "connections").iter(SVG + "polyline")]
        self.assertEqual(strokes, ["#18519E"])  # INT, a single line

    def test_field_connected_to_the_interface(self):
        interface = ('<InputVars><VarDeclaration Name="A" Type="INT"/></InputVars>'
                     '<OutputVars><VarDeclaration Name="R" Type="INT"/></OutputVars>')

        def turns(source, destination):
            svg = self.network(network(block("M", {"IN.id": "", "OUT.id": ""}), link(source, "R", 400)
                                       + link("A", destination, 300), interface))
            return [[x for x, _ in line] for line in connection_lines(svg)]
        fields = turns("M.OUT.id", "M.IN.id")
        self.assertEqual(len(fields), 2)
        self.assertEqual(fields, turns("M.OUT", "M.IN"))  # the same space for the lines

    def test_block_of_unknown_type(self):
        svg = self.network(network(block("U", {"OUT.id": "7", "IN.id": "5"}, "Unknown") + block("N", x=2300),
                                   link("U.OUT.id", "N.K")))
        left, right, values = rows(svg, "U")
        self.assertEqual((names(left), names(right), names(values)), (["IN", "IN.id"], ["OUT", "OUT.id"], ["5"]))

    def test_extra_ports_stay_on_their_block(self):
        svg = self.network(network(block("M", {"EXTRA": "1", "IN.id": "5"}) + block("N", x=2300)))
        self.assertEqual(names(rows(svg, "M")[0]), ["REQ", "IN", "IN.id", "K", "EXTRA"])
        self.assertEqual(names(rows(svg, "N")[0]), ["REQ", "IN", "K"])

    def test_field_color_comes_from_the_structure(self):
        ports = {"IN.id": INT, "IN.ok": BOOL, "IN.pos": OTHER, "IN.pos.x": REAL, "IN.pos.names": STRING, "IN.nope": OTHER}
        found = colors(self.network(network(block("M", dict.fromkeys(ports, "")))), "M")
        self.assertEqual({k: v for k, v in found.items() if k in ports}, ports)

    def test_field_color_of_a_generic_port(self):
        typed = block("M", {"OUT.ok": ""}, "AnyPass").replace("</FB>", '<Attribute Name="DataType" Value="Sample"/></FB>')
        self.assertEqual(colors(self.network(network(typed)), "M")["OUT.ok"], BOOL)

    def test_connection_color_comes_from_the_structure(self):
        for field, strokes in (("ok", [BOOL]), ("pos", [OTHER, "#CCD9FF"])):  # a structure is a double line
            with self.subTest(field):
                svg = self.network(network(block("M") + block("N", x=2300), link(f"M.OUT.{field}", "N.IN.nope", 100)))
                self.assertEqual([e.get("stroke") for e in element(svg, "connections").iter(SVG + "polyline")], strokes)

    def test_structure_does_not_hide_a_block_of_the_same_name(self):
        expected = self.system(read("Demo.sys"))[("app", "Main")]
        with tempfile.TemporaryDirectory() as folder:
            shutil.copytree(LIB, folder, dirs_exist_ok=True)
            (Path(folder) / "types").mkdir()
            shutil.copy(LIB / "Sample.dtp", Path(folder) / "types" / "Adder.DTP")
            self.assertEqual(self.system(read("Demo.sys"), Path(folder))[("app", "Main")], expected)

    def test_link_to_another_resource_at_a_field(self):
        system = read("Demo.sys").replace('Source="Add.OUT" Destination="Far.IN1"',
                                          'Source="Add.OUT.id" Destination="Far.IN1.id"')
        view = self.system(system)[("resource", "PLC.RES1")]
        self.assertIn("OUT.id", names(rows(view, "Main.Add")[1]))
        titles = [t.text for g in by_class(view, "port-link") for t in g.iter() if t.tag == SVG + "title"]
        self.assertIn("Panel.RES.Far.IN1.id", titles)


class PythonStructFields(StructFieldChecks, PythonConverter, unittest.TestCase):
    pass


class JsStructFields(StructFieldChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()

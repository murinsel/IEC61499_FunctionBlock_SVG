"""A type drawn as the inside of one instance, with the values of that instance."""
import unittest

from common import SVG, JsConverter, PythonConverter, element, read, texts

XML = read("lib/Composite.fbt").replace(
    '<VarDeclaration Name="VALUE" Type="INT"/>',
    '<VarDeclaration Name="VALUE" Type="INT"/><VarDeclaration Name="TIME" Type="TIME" InitialValue="T#7s"/>')
GRAY, BLACK = "#808080", "#000000"


class InsideChecks:
    def inside(self, **instance) -> tuple:
        svg = self.network(XML, instance=instance)
        ports = {g.get("data-port"): float(g.find(SVG + "text").get("y")) for g in element(svg, "interface_ports")}
        found = {t.text: t for t in element(svg, "interface_values")}
        return svg, ports, found

    def test_values_and_defaults(self):
        svg, ports, found = self.inside(parameters={"VALUE": "'<42>'", "OTHER": "1"}, connected=[])
        self.assertEqual({text: t.get("fill") for text, t in found.items()}, {"'<42>'": BLACK, "T#7s": GRAY})
        self.assertAlmostEqual(float(found["'<42>'"].get("y")), ports["VALUE"], 1)
        self.assertAlmostEqual(float(found["T#7s"].get("y")), ports["TIME"], 1)

    def test_connected_inputs_have_no_default(self):
        _, _, found = self.inside(parameters={}, connected=["TIME"])
        self.assertEqual(list(found), ["0"])

    def test_long_values_stay_in_the_picture(self):
        svg, _, found = self.inside(parameters={"VALUE": "x" * 25}, connected=["TIME"])
        import xml.etree.ElementTree as ET
        left = float(ET.fromstring(svg).get("viewBox").split()[0])
        self.assertLessEqual(left, float(found["x" * 25].get("x")) - 25 * 7)

    def test_the_type_alone_has_no_values(self):
        self.assertNotIn("interface_values", self.network(XML))
        self.assertNotIn("T#7s", texts(self.network(XML)))

    def test_blocks_have_their_type(self):
        svg = self.network(XML.replace('Type="Adder"', 'Type="some::Adder"'))
        self.assertEqual([element(svg, f"fb_{n}").get("data-type") for n in ("Tick", "Add")], ["Ticker", "some::Adder"])


class PythonInside(InsideChecks, PythonConverter, unittest.TestCase):
    pass


class JsInside(InsideChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()

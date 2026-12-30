"""Block geometry and type icons."""
import unittest

from common import JsConverter, PythonConverter, SVG, block_box, element, read


class BlockChecks:
    def test_block_without_data_ports_has_a_body(self):
        boot = '<FB Name="Boot" Type="E_RESTART" x="300" y="1500"/>'
        svg = self.network(read("lib/Composite.fbt").replace("<EventConnections>", boot + "<EventConnections>"))
        self.assertEqual(block_box(svg, "Boot")[3], (3 + 1) * 17 + 4 + 10)

    def test_block_colors_of_the_ide(self):
        svg = self.network("""<SubAppType Name="T"><SubAppNetwork><FB Name="F" Type="Unknown" x="0" y="0"/>
            <SubApp Name="Typed" Type="Unknown" x="2000" y="0"/><SubApp Name="Untyped" x="4000" y="0"/></SubAppNetwork></SubAppType>""")
        for name, color in (("F", "#F7FCFF"), ("Typed", "#F7FCFF"), ("Untyped", "#FCFAF5")):
            self.assertEqual(element(svg, f"fb_{name}").find(".//" + SVG + "path").get("fill"), color, name)

    def test_type_name_color_of_the_ide(self):
        group = element(self.network(read("lib/Composite.fbt")), "fb_Tick")
        self.assertEqual(next(t for t in group.iter(SVG + "text") if t.text == "Ticker").get("fill"), "#3C5A78")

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

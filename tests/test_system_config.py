"""System configuration view."""
import unittest

from common import CHAR_WIDTH, JsConverter, PythonConverter, SVG, by_class, element, frame, read, texts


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
        self.assertEqual(width, len("RES1:MINI_RES") * CHAR_WIDTH + 10 + 10)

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
        value_width = len('WSTRING#"localhost:61499"') * CHAR_WIDTH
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

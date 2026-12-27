"""Application view."""
import unittest

from common import (CHAR_WIDTH, JsConverter, PythonConverter, block_box, by_class, connection_lines, element, frame, instance_ids,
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
        self.assertLess(len(header) * CHAR_WIDTH, right - left)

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
        label = next(t for t in texts(svg) if t.startswith("'xxx"))
        self.assertGreaterEqual(block_box(svg, "Tick")[0] - 3 - len(label) * CHAR_WIDTH, frame(svg)[0] + 19.9)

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

    def test_names_with_markup_characters(self):
        name, type_name = 'A"<b>&', 'T&<"'
        entities = "A&quot;&lt;b&gt;&amp;"
        xml = read("Demo.sys").replace('<FB Name="Loose" Type="Adder"', f'<FB Name="{entities}" Type="T&amp;&lt;&quot;"')
        svg = self.app(xml=xml.replace('Destination="Loose.REQ"', f'Destination="{entities}.REQ"'))
        self.assertIn(name, instance_ids(svg))  # parsing also shows that the drawing is well formed
        self.assertIn(name, texts(svg))
        self.assertIn(type_name, texts(svg))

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

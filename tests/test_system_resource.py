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

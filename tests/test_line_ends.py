"""Lines, bands and ports carry their names, so that a page can find what belongs together."""
import unittest

from common import SVG, JsConverter, PythonConverter, element, read


def ends(svg: str, group: str) -> list:
    """(source, target, title, number of shapes) of each line."""
    return [(g.get("data-source"), g.get("data-target"), g.findtext(SVG + "title"), len(g) - 1)
            for g in element(svg, group).findall(SVG + "g")]


class LineEndChecks:
    def test_connections(self):
        svg = self.system(read("Demo.sys"), view="app")[("app", "Main")]
        found = ends(svg, "connections")
        self.assertTrue(found)
        for source, target, title, shapes in found:
            self.assertEqual(title, f"{source} → {target}")
            self.assertGreaterEqual(shapes, 1)
            for end in (source, target):
                block, port = end.rsplit(".", 1)
                self.assertIn(port, [g.get("data-port") for g in element(svg, f"fb_{block}").iter(SVG + "g")], end)

    def test_bands_and_their_labels(self):
        svg = self.system(read("Demo.sys"), view="app",
                          links=[{"source": "Main.Tick", "target": "Main.Loose", "label": "a & b"},
                                 {"source": "Main.Add", "target": "Main.Loose"}])[("app", "Main")]
        self.assertEqual(ends(svg, "links"), [("Tick", "Loose", "a & b: Tick → Loose", 2), ("Add", "Loose", "Add → Loose", 2)])
        self.assertEqual([(t.get("data-source"), t.get("data-target")) for t in element(svg, "link_labels")], [("Tick", "Loose")])


class PythonLineEnds(LineEndChecks, PythonConverter, unittest.TestCase):
    pass


class JsLineEnds(LineEndChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()

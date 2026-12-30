"""Links: data that flow without a connection, drawn as bands in the application view."""
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from common import (FIXTURES, JS_AVAILABLE, LIB, ROOT, SVG, JsConverter, PythonConverter, block_box, element, frame, read,
                    texts)
from iec61499_network_to_svg import LINK_STEPS, FBInstance, curve_point, link_curve  # noqa: E402

LINKS = [{"source": "Main.Tick", "target": "Main.Far", "label": "Results", "color": "#2E9E6B"},
         {"source": "Main.Loose", "target": "Main.Tick"},
         {"source": "Second.Tick", "target": "Second.Tick", "label": "Other"}]


def numbers(text: str) -> list:
    return [float(n) for n in re.findall(r"-?\d+\.?\d*", text)]


def course(d: str) -> list:
    """Points along a path of M and C."""
    points, at = [], None
    for command, values in ((m[0], numbers(m[1:])) for m in re.findall(r"[MC][^MC]*", d)):
        end = tuple(values[-2:])
        steps = [n / 40 for n in range(1, 41)]
        if command == "C":
            curve = [at, *zip(values[::2], values[1::2])]
            points += [curve_point(curve, t) for t in steps]
        else:
            points.append(end)
        at = end
    return points


def radius(a: tuple, b: tuple, c: tuple) -> float:
    """Of the circle through three points."""
    area = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) * 2
    return math.dist(a, b) * math.dist(b, c) * math.dist(a, c) / area if area > 1e-9 else math.inf


class LinkChecks:
    def app(self, links, name="Main", **options):
        return self.system(read("Demo.sys"), view="app", links=links, **options)[("app", name)]

    def test_without_links_nothing_changes(self):
        self.assertEqual(self.app([]), self.system(read("Demo.sys"), view="app")[("app", "Main")])

    def test_band_from_notch_to_notch(self):
        svg = self.app(LINKS[:1])
        (band,), (arrow,) = (element(svg, "links").findall(".//" + SVG + tag) for tag in ("path", "polygon"))
        points = numbers(band.get("d"))
        (tick_x, tick_y, tick_w, _), (far_x, far_y, _, _) = block_box(svg, "Tick"), block_box(svg, "Far")
        self.assertAlmostEqual(points[0], tick_x + tick_w - 9, delta=0.1)
        self.assertTrue(tick_y < points[1] < tick_y + 60)
        self.assertTrue(far_y < points[7] < far_y + 60)
        self.assertAlmostEqual(numbers(arrow.get("points"))[2], far_x + 7, delta=0.1)
        self.assertEqual((band.get("stroke"), arrow.get("fill")), ("#2E9E6B", "#2E9E6B"))
        self.assertIsNone(band.get("stroke-dasharray"))

    def test_bands_are_behind_connections_and_blocks_and_labels_on_top(self):
        order = [e.get("id") for e in ET.fromstring(self.app(LINKS)).findall(SVG + "g")]
        self.assertEqual([i for i in order if i in ("links", "connections", "instances", "link_labels")],
                         ["links", "connections", "instances", "link_labels"])

    def test_only_the_links_of_the_application(self):
        self.assertEqual(len(element(self.app(LINKS), "links").findall(".//" + SVG + "path")), 2)
        self.assertEqual([t for t in texts(self.app(LINKS)) if t in ("Results", "Other")], ["Results"])
        self.assertEqual(len(element(self.app(LINKS, "Second"), "links").findall(".//" + SVG + "path")), 1)

    def test_no_bands_in_other_views(self):
        for (view, name), svg in self.system(read("Demo.sys"), links=LINKS).items():
            self.assertEqual('id="links"' in svg, view == "app", (view, name))

    def test_unknown_block_is_a_warning(self):
        svg = self.app([{"source": "Main.Tick", "target": "Main.Nobody"}])
        self.assertNotIn('id="links"', svg)
        self.assertIn("skipping link Tick -> Nobody", self.warnings)

    def test_everything_stays_inside_the_frame(self):
        svg = self.app([{"source": "Main.Far", "target": "Main.Tick", "label": "Back"}])
        left, top, right, bottom = frame(svg)
        points = course(element(svg, "links").find(".//" + SVG + "path").get("d"))
        self.assertTrue(all(left < x - 6 and x + 6 < right for x, _ in points), (points, left, right))
        self.assertTrue(all(top < y - 6 and y + 6 < bottom for _, y in points), (points, top, bottom))

    def test_no_sharp_bends(self):
        pairs = [("Tick", "Far"), ("Far", "Tick"), ("Loose", "Tick"), ("Tick", "Loose"), ("Far", "Loose"), ("Loose", "Far"),
                 ("Inline", "Add"), ("Add", "Inline")]
        svg = self.app([{"source": f"Main.{a}", "target": f"Main.{b}"} for a, b in pairs])
        for pair, path in zip(pairs, element(svg, "links").findall(".//" + SVG + "path")):
            points = course(path.get("d"))
            for a, b, c in zip(points, points[1:], points[2:]):
                self.assertGreater(radius(a, b, c), 30, (pair, path.get("d")))
            # It leaves to the right and arrives from the left.
            for a, b in (points[:2], points[-2:]):
                self.assertLess(abs(math.atan2(b[1] - a[1], b[0] - a[0])), 0.2, (pair, path.get("d")))

    def test_label_beside_the_block_in_its_way(self):
        # the middle of the band from Tick to Far is where Add stands
        svg = self.app(LINKS[:1])
        label = element(svg, "link_labels").find(SVG + "text")
        x, y = float(label.get("x")), float(label.get("y"))
        ax, ay, aw, ah = block_box(svg, "Add")
        self.assertFalse(ax < x < ax + aw and ay < y < ay + ah)

    def test_text_is_escaped(self):
        svg = self.app([{"source": "Main.Tick", "target": "Main.Far", "label": "<a & b>", "color": '"/>'}])
        self.assertIn("<a & b>", texts(svg))
        self.assertEqual(element(svg, "links").find(".//" + SVG + "path").get("stroke"), '"/>')


class CurveAtAllDistances(unittest.TestCase):
    def test_wide_bends(self):
        def block(x, y):
            return FBInstance("B", render_x=x, render_y=y, block_width=100)
        for dx in range(-2500, 2501, 100):
            for dy in range(-2000, 2001, 100):
                path, points, _, _ = link_curve(block(0, 0), block(dx, dy))
                fine = course(path)
                smallest = min(radius(*p) for p in zip(fine, fine[1:], fine[2:]))
                self.assertGreater(smallest, 30, (dx, dy, path))
                self.assertEqual(len(points), LINK_STEPS + 1)

    def test_not_through_the_notches_of_a_block_between(self):
        source, between, target = (FBInstance(n, render_x=0, render_y=y, block_width=100, block_height=120)
                                   for n, y in (("A", 700), ("B", 350), ("C", 0)))
        points = link_curve(source, target, [source, between, target])[1]
        self.assertFalse([p for p in points if 0 < p[0] < 100 and 350 < p[1] < 470])
        points = link_curve(source, target, [source, target])[1]
        self.assertTrue([p for p in points if abs(p[0] - 41) < 1 and abs(p[1] - 350) < 1])


class PythonLinks(LinkChecks, PythonConverter, unittest.TestCase):
    pass


class JsLinks(LinkChecks, JsConverter, unittest.TestCase):
    def test_same_as_python(self):
        options = {"view": "app", "links": LINKS}
        js, python = self.system(read("Demo.sys"), **options), PythonConverter().system(read("Demo.sys"), **options)
        self.assertEqual(js.keys(), python.keys())
        for view in js:
            self.assertEqual(frame(js[view]), frame(python[view]))
            for group in ("links", "link_labels"):
                self.assertEqual(ET.tostring(element(js[view], group)), ET.tostring(element(python[view], group)))


class LinkCli(unittest.TestCase):
    commands = [[sys.executable, "iec61499_system_to_svg.py"]] + ([["node", "iec61499_system_to_svg.js"]] if JS_AVAILABLE else [])

    def test_links_from_a_file_in_every_theme(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "links.json"
            # Black has a dark counterpart; the color of a link has to stay as given.
            path.write_text(json.dumps([{**LINKS[0], "color": "#000000"}]), encoding="utf-8")
            for command in self.commands:
                for theme in ("light", "dark", "auto"):
                    done = subprocess.run([*command, str(FIXTURES / "Demo.sys"), "--view", "app", "--name", "Main", "--stdout",
                                           "--type-lib", str(LIB), "--links", str(path), "--theme", theme],
                                          capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    band = element(done.stdout, "links").find(".//" + SVG + "path")
                    self.assertEqual((band.get("stroke"), band.get("data-theme")), ("#000000", "fixed"), (command, theme))

    def test_a_file_that_is_no_list_of_links(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "links.json"
            for content in ('{"source": "Main.Tick"}', '[{"source": "Main.Tick"}]', '["Main.Tick"]', '[null]'):
                path.write_text(content, encoding="utf-8")
                for command in self.commands:
                    done = subprocess.run([*command, str(FIXTURES / "Demo.sys"), "--stdout", "--view", "app", "--name", "Main",
                                           "--links", str(path)], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
                    self.assertNotEqual(done.returncode, 0, (command, content))
                    self.assertIn("links.json: expected a list of links with source and target", done.stderr)
                    self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()

"""ECC converter: states, transitions, order numbers and command line."""
import math
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, ROOT, SVG, JsConverter, PythonConverter, by_class, element, read, texts

DEMO = read("EccDemo.fbt")


def ecc(body: str) -> str:
    return f'<FBType Name="T"><BasicFB><ECC>{body}</ECC></BasicFB></FBType>'


def box(rect) -> tuple:
    return tuple(float(rect.get(k)) for k in ("x", "y", "width", "height"))


def name_box(svg: str, state: str) -> tuple:
    return box(next(r for r in element(svg, f"state_{state}") if r.get("class") == "name"))


def curves(svg: str) -> list:
    """The seven points of every transition."""
    return [[tuple(map(float, p.split(","))) for p in re.findall(r"-?[\d.]+,-?[\d.]+", e.get("d"))]
            for e in by_class(svg, "transition")]


def numbers(svg: str) -> list:
    return [(float(c.get("cx")), float(c.get("cy"))) for c in by_class(svg, "number")]


class EccChecks:
    def test_states_keep_their_positions(self):
        svg = self.ecc(DEMO)
        self.assertEqual(name_box(svg, "START")[:2], (150, 150))
        self.assertEqual(name_box(svg, "Run")[:2], (390, 45))

    def test_only_the_first_state_is_the_start_state(self):
        self.assertEqual([e.get("id") for e in by_class(self.ecc(DEMO), "state start")], ["state_START"])
        self.assertEqual([e.get("id") for e in by_class(self.ecc(DEMO), "state")], ["state_Run", "state_Halt"])

    def test_actions_show_algorithm_and_event_in_order(self):
        run = element(self.ecc(DEMO), "state_Run")
        self.assertEqual([t.text or "" for t in run.iter(SVG + "text")],
                         ["Count", "CNF", "Update", "", "", "Cmd.DONE", "Run"])

    def test_conditions_stand_on_the_stored_point(self):
        svg = self.ecc(DEMO)
        centers = [(b[0] + b[2] / 2, b[1] + b[3] / 2) for b in map(box, by_class(svg, "condition"))]
        self.assertAlmostEqual(centers[0][0], 1900 * 0.15, delta=0.02)
        self.assertAlmostEqual(centers[0][1], 500 * 0.15, delta=0.02)
        for text in ("REQ[CV < 5]", "Cmd.REQ[Cmd.CODE = 1]"):
            self.assertIn(text, texts(svg))

    def test_curves_pass_through_the_stored_point(self):
        self.assertEqual([c[3] for c in curves(self.ecc(DEMO))],
                         [(285, 75), (285, 240), (225, 195), (255, 135), (135, 270), (397.5, 315)])

    def test_lines_are_two_pixels_wide_as_in_the_ide(self):
        self.assertEqual({e.get("stroke-width") for e in by_class(self.ecc(DEMO), "transition")}, {"2"})

    def test_curves_leave_the_state_at_a_right_angle(self):
        for points in curves(self.ecc(DEMO)):
            for end, handle in ((points[0], points[1]), (points[6], points[5])):
                self.assertTrue(end[0] == handle[0] or end[1] == handle[1], (end, handle))

    def test_no_line_starts_on_the_side_of_the_actions(self):
        svg = self.ecc(ecc('<ECState Name="A" x="0" y="0"><ECAction Output="E"/></ECState><ECState Name="B" x="2000" y="0"/>'
                           '<ECTransition Source="A" Destination="B" Condition="1" x="1000" y="60"/>'))
        x, y, w, h = name_box(svg, "A")
        start = curves(svg)[0][0]
        self.assertLess(start[0], x + w)
        self.assertIn(start[1], (y, y + h))

    def test_ends_on_the_same_edge_share_it(self):
        svg = self.ecc(DEMO)
        x, y, w, h = name_box(svg, "START")
        lines = curves(svg)
        on_bottom = sorted(p[0] for p in (lines[1][0], lines[2][0], lines[4][6]) if p[1] == y + h)
        self.assertEqual(len(on_bottom), 3)
        for i, position in enumerate(on_bottom, 1):
            self.assertAlmostEqual(position, x + i * w / 4, delta=0.02)

    def test_loop_connects_opposite_edges(self):
        svg = self.ecc(DEMO)
        _, y, _, h = name_box(svg, "Halt")
        self.assertEqual({curves(svg)[5][0][1], curves(svg)[5][6][1]}, {y, y + h})

    def test_numbers_only_with_several_outgoing_transitions(self):
        shown = [t for t in texts(self.ecc(DEMO))[-5:]]
        self.assertEqual(shown, ["1", "2", "3", "1", "2"])  # START has three, Halt two, Run one

    def test_numbers_cover_neither_each_other_nor_state_names(self):
        svg = self.ecc(DEMO)
        places = numbers(svg)
        for i, a in enumerate(places):
            for b in places[:i]:
                self.assertGreaterEqual(math.dist(a, b), 14)
            for state in ("START", "Run", "Halt"):
                x, y, w, h = name_box(svg, state)
                self.assertFalse(x - 6.9 < a[0] < x + w + 6.9 and y < a[1] < y + h, (state, a))

    def test_everything_is_inside_the_drawing(self):
        svg = self.ecc(DEMO)
        root = ET.fromstring(svg)
        left, top, width, height = map(float, root.get("viewBox").split())
        points = [p for c in curves(svg) for p in (c[0], c[3], c[6])] + numbers(svg)
        for r in root.iter(SVG + "rect"):
            x, y, w, h = box(r)
            points += [(x, y), (x + w, y + h)]
        for x, y in points:
            self.assertTrue(left - 0.1 <= x <= left + width + 0.1 and top - 0.1 <= y <= top + height + 0.1, (x, y))

    def test_shadow_can_be_switched_off(self):
        self.assertIn("dropShadow", self.ecc(DEMO))
        self.assertNotIn("dropShadow", self.ecc(DEMO, show_shadow=False))

    def test_unknown_state_is_reported_and_skipped(self):
        svg = self.ecc(ecc('<ECState Name="A" x="0" y="0"/><ECTransition Source="A" Destination="Gone" Condition="1"/>'))
        self.assertEqual(curves(svg), [])
        self.assertIn("A -> Gone", self.warnings)

    def test_block_without_ecc_is_an_error(self):
        for xml in ('<FBType Name="T"/>', ecc("")):
            with self.assertRaisesRegex(ValueError, "T has no ECC"):
                self.ecc(xml)


class PythonEcc(EccChecks, PythonConverter, unittest.TestCase):
    pass


class JsEcc(EccChecks, JsConverter, unittest.TestCase):
    def test_same_drawing_as_python(self):
        def drawing(svg):
            return svg[svg.index('  <g id="states">'):]
        self.assertEqual(drawing(self.ecc(DEMO)), drawing(PythonConverter().ecc(DEMO)))


class CommandLine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def run_tool(self, *args, language="py"):
        command = [sys.executable] if language == "py" else ["node"]
        return subprocess.run([*command, str(ROOT / f"iec61499_ecc_to_svg.{language}"), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8")

    def check_single_file(self, language):
        source = self.dir / "Demo.fbt"
        source.write_text(DEMO, encoding="utf-8")
        self.assertEqual(self.run_tool(source, language=language).returncode, 0)
        self.assertTrue((self.dir / "Demo.ecc.svg").exists())
        ET.fromstring(self.run_tool(source, "--stdout", language=language).stdout)
        source.write_text('<FBType Name="T"/>', encoding="utf-8")
        done = self.run_tool(source, language=language)
        self.assertEqual(done.returncode, 1)
        self.assertIn("T has no ECC", done.stderr)

    def test_python_single_file(self):
        self.check_single_file("py")

    @unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
    def test_js_single_file(self):
        self.check_single_file("js")

    def test_batch_keeps_folders_and_skips_blocks_without_ecc(self):
        for folder in ("a", "b"):
            (self.dir / "in" / folder).mkdir(parents=True)
            (self.dir / "in" / folder / "Demo.FBT").write_text(DEMO, encoding="utf-8")
        (self.dir / "in" / "Plain.fbt").write_text('<FBType Name="T"/>', encoding="utf-8")
        done = self.run_tool(self.dir / "in", "--batch", "-o", self.dir / "out")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        written = sorted(p.relative_to(self.dir / "out").as_posix() for p in (self.dir / "out").rglob("*.svg"))
        self.assertEqual(written, ["a/Demo.ecc.svg", "b/Demo.ecc.svg"])


if __name__ == "__main__":
    unittest.main()

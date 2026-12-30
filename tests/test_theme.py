"""--theme: dark and automatic colors of all converters."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, LIB, ROOT, SVG

from iec61499_network_to_svg import NetworkSVGRenderer
from iec61499_theme import DARK, PAGE, apply_theme

VIEWS = {
    "single": ("iec61499_to_svg", "ExampleFB.fbt", []),
    "single-classic": ("iec61499_to_svg", "ExampleFB.fbt", ["--style", "classic"]),
    "network-classic": ("iec61499_network_to_svg", "E_N_TABLE.fbt", ["--type-lib", LIB, "--style", "classic"]),
    "network": ("iec61499_network_to_svg", "E_N_TABLE.fbt", ["--type-lib", LIB]),
    "app": ("iec61499_system_to_svg", "Demo.sys", ["--type-lib", LIB, "--view", "app", "--name", "Main"]),
    "sysconf": ("iec61499_system_to_svg", "Demo.sys", ["--type-lib", LIB, "--view", "sysconf"]),
    "ecc": ("iec61499_ecc_to_svg", "EccDemo.fbt", []),
}
ICON_COLORS = {"#87CEEB", "#1565C0", "#3DA015", "#FF0000", "#8A8A8A", "#E3B341", "#9A7420"}  # same in both themes


def colors(svg: str) -> list:
    """(tag, attribute, color, fixed) of every colored element."""
    return [(e.tag.replace(SVG, ""), name, e.get(name), e.get("data-theme") == "fixed")
            for e in ET.fromstring(svg).iter() for name in ("fill", "stroke")
            if e.get(name) and e.get(name) != "none" and not e.get(name).startswith("url")]


class ThemeChecks:
    program, suffix = [sys.executable], ".py"

    @classmethod
    def render(cls, view: str, theme: str) -> str:
        tool, source, extra = VIEWS[view]
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "out.svg"
            subprocess.run([*cls.program, str(ROOT / (tool + cls.suffix)), str(FIXTURES / source), "-o", str(target),
                            *map(str, extra), *(["--theme", theme] if theme else [])],
                           check=True, capture_output=True)
            return target.read_text(encoding="utf-8")

    @classmethod
    def setUpClass(cls):
        jobs = [(view, theme) for view in VIEWS for theme in ("", "light", "dark", "auto")]
        with ThreadPoolExecutor(4) as pool:
            cls.svgs = dict(zip(jobs, pool.map(lambda job: cls.render(*job), jobs)))

    def test_light_is_the_default(self):
        for view in VIEWS:
            self.assertEqual(self.svgs[view, ""], self.svgs[view, "light"], view)

    def test_every_color_has_a_dark_counterpart(self):
        for view in VIEWS:
            for tag, _, color, fixed in colors(self.svgs[view, "light"]):
                self.assertTrue(fixed or color in ICON_COLORS or color in DARK or f"{tag}:{color}" in DARK,
                                (view, tag, color))

    def test_dark_replaces_all_but_fixed_colors(self):
        for view in VIEWS:
            light, dark = colors(self.svgs[view, "light"]), colors(self.svgs[view, "dark"])
            self.assertEqual(dark[0], ("rect", "fill", PAGE, False), view)
            for (tag, name, color, fixed), result in zip(light, dark[1:]):
                expected = color if fixed else DARK.get(f"{tag}:{color}") or DARK.get(color) or color
                self.assertEqual(result, (tag, name, expected, fixed), view)

    def test_colors_from_the_file_are_kept(self):
        for theme in ("light", "dark"):
            used = {color for _, _, color, _ in colors(self.svgs["sysconf", theme])}
            self.assertLessEqual({"#FF8000", "#00C8FF", "#78D291"}, used, theme)

    def test_auto_keeps_the_light_colors_and_lists_the_dark_ones(self):
        for view in VIEWS:
            auto = self.svgs[view, "auto"]
            self.assertEqual(colors(auto), colors(self.svgs[view, "light"]), view)
            rules = dict(re.findall(r'\.auto-theme (\w+\[\w+="[^"]+"\]):not\(\[data-theme\]\) \{ \w+: (#\w+); \}', auto))
            wanted = {f'{tag}[{name}="{color}"]': DARK.get(f"{tag}:{color}") or DARK[color]
                      for tag, name, color, fixed in colors(self.svgs[view, "light"])
                      if not fixed and color not in ICON_COLORS}
            self.assertEqual(rules, wanted, view)

    def test_unknown_theme_is_an_error(self):
        done = subprocess.run([*self.program, str(ROOT / f"iec61499_ecc_to_svg{self.suffix}"),
                               str(FIXTURES / "EccDemo.fbt"), "--stdout", "--theme", "blue"], capture_output=True)
        self.assertNotEqual(done.returncode, 0)


class PythonTheme(ThemeChecks, unittest.TestCase):
    def test_default_device_color_is_kept(self):
        """The default device color equals the block outline, which does change."""
        system = (FIXTURES / "Demo.sys").read_text(encoding="utf-8").replace("255,128,0", "160,160,160")
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "Demo.sys", Path(folder) / "out.svg"
            source.write_text(system, encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "iec61499_system_to_svg.py"), str(source), "--view", "sysconf",
                            "--type-lib", str(LIB), "--theme", "dark", "-o", str(target)], check=True, capture_output=True)
            self.assertIn(("rect", "fill", "#A0A0A0", True), colors(target.read_text(encoding="utf-8")))


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class JsTheme(ThemeChecks, unittest.TestCase):
    program, suffix = ["node"], ".js"

    def test_same_colors_as_python(self):
        for view in VIEWS:
            for theme in ("light", "dark"):
                self.assertEqual(colors(self.svgs[view, theme]), colors(PythonTheme.render(view, theme)), (view, theme))

    def test_same_lighter_colors_as_python(self):
        ports = ["#63B31F", "#A3B08F", "#82A3A9", "#18519E", "#DBB418", "#BD8663", "#3366FF", "#845DAF"]
        script = ("const {NetworkSVGRenderer} = require('./iec61499_network_to_svg.js');"
                  "const r = new NetworkSVGRenderer({});"
                  f"process.stdout.write(JSON.stringify({json.dumps(ports)}.map(c => r._lighterColor(c))));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=ROOT, check=True)
        lighter = json.loads(done.stdout)
        self.assertEqual(lighter, [NetworkSVGRenderer._lighter_color(c) for c in ports])
        self.assertLessEqual(set(lighter), set(DARK))

    def test_same_result_as_python(self):
        script = ("const {applyTheme} = require('./iec61499_theme.js');"
                  "const jobs = JSON.parse(require('fs').readFileSync(0, 'utf-8'));"
                  "process.stdout.write(JSON.stringify(jobs.map(([svg, theme]) => applyTheme(svg, theme))));")
        jobs = [(self.svgs[view, "light"], theme) for view in VIEWS for theme in ("light", "dark", "auto")]
        done = subprocess.run(["node", "-e", script], input=json.dumps(jobs), capture_output=True, text=True,
                              encoding="utf-8", cwd=ROOT, check=True)
        self.assertEqual(json.loads(done.stdout), [apply_theme(*job) for job in jobs])


if __name__ == "__main__":
    unittest.main()

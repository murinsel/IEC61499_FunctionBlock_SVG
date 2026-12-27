"""--embed-font: all converters write the TGL fonts into the SVG."""
import base64
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, LIB, ROOT

REGULAR, ITALIC = "TGL 0-17_std", "TGL 0-16_std"
EMBEDDED = re.compile(r'local\("([^"]+)"\), url\("data:font/ttf;base64,([^"]+)"\) format\("truetype"\)')

# tool: input, extra arguments, faces used by the drawing
TOOLS = {
    "iec61499_to_svg": ("EccDemo.fbt", [], {REGULAR, ITALIC}),
    "iec61499_network_to_svg": ("E_N_TABLE.fbt", ["--type-lib", LIB], {REGULAR, ITALIC}),
    "iec61499_system_to_svg": ("Demo.sys", ["--type-lib", LIB, "--view", "sysconf"], None),
    "iec61499_ecc_to_svg": ("EccDemo.fbt", [], {REGULAR}),
}


class EmbedFontChecks:
    program, suffix = [sys.executable], ".py"

    def convert(self, *options) -> dict:
        """Run every converter; return {tool: (svg, stderr)}."""
        def run(tool):
            source, extra, _ = TOOLS[tool]
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / "out.svg"
                done = subprocess.run([*self.program, str(ROOT / (tool + self.suffix)), str(FIXTURES / source),
                                       "-o", str(target), *map(str, extra), *options],
                                      capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(done.returncode, 0, done.stderr)
                return target.read_text(encoding="utf-8"), done.stderr
        with ThreadPoolExecutor(4) as pool:
            return dict(zip(TOOLS, pool.map(run, TOOLS)))

    def test_used_fonts_are_embedded_and_nothing_else_changes(self):
        plain, embedded = self.convert(), self.convert("--embed-font")
        for tool, (_, _, faces) in TOOLS.items():
            with self.subTest(tool=tool):
                self.assertNotIn("base64", plain[tool][0])
                svg, errors = embedded[tool]
                self.assertEqual(errors, "")
                ET.fromstring(svg)
                found = dict(EMBEDDED.findall(svg))
                self.assertIn(REGULAR, found)
                if faces:
                    self.assertEqual(set(found), faces)
                for face, data in found.items():
                    self.assertEqual(base64.b64decode(data), (ROOT / "tgl" / f"{face}.ttf").read_bytes())
                self.assertEqual(EMBEDDED.sub(r'local("\1")', svg), plain[tool][0])

    def test_other_fonts_are_reported_and_not_embedded(self):
        for tool, (svg, errors) in self.convert("--embed-font", "--font", "Menlo, monospace").items():
            with self.subTest(tool=tool):
                self.assertNotIn("base64", svg)
                self.assertIn("--embed-font", errors)


class PythonEmbedFont(EmbedFontChecks, unittest.TestCase):
    def test_batch(self):
        for tool in ("iec61499_to_svg", "iec61499_ecc_to_svg", "iec61499_network_to_svg", "iec61499_system_to_svg"):
            with self.subTest(tool=tool), tempfile.TemporaryDirectory() as folder:
                subprocess.run([sys.executable, str(ROOT / f"{tool}.py"), str(FIXTURES), "--batch", "--embed-font",
                                "-o", folder], capture_output=True)
                written = list(Path(folder).rglob("*.svg"))
                self.assertTrue(written)
                for path in written:
                    self.assertIn("base64", path.read_text(encoding="utf-8"), path)


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class JsEmbedFont(EmbedFontChecks, unittest.TestCase):
    program, suffix = ["node"], ".js"


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class FontsAsParameter(unittest.TestCase):
    def test_the_browser_gives_the_fonts_itself(self):
        script = ("const {embedFonts} = require('./iec61499_network_to_svg.js');"
                  """const svg = '<style>src: local("TGL 0-17_std");</style><text font-family="TGL 0-17_std"/>';"""
                  "process.stdout.write(embedFonts(svg, {'TGL 0-17_std': 'QUJD', 'TGL 0-16_std': 'REVG'}));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=ROOT, check=True)
        self.assertEqual(EMBEDDED.findall(done.stdout), [(REGULAR, "QUJD")])


if __name__ == "__main__":
    unittest.main()

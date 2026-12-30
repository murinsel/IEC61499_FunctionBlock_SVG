"""Drawing style of networks and systems: the current one of the 4diac IDE or the classic one of version 1.6.0."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, LIB, ROOT

import iec61499_network_to_svg as net

NEW_COLORS = ("#F7FCFF", "#FCFAF5", "#3C5A78")
COMMANDS = [("py", [sys.executable])] + ([("js", ["node"])] if JS_AVAILABLE else [])


class Style(unittest.TestCase):
    def run_tool(self, tool, language, runner, source, target, *options):
        return subprocess.run([*runner, f"iec61499_{tool}_to_svg.{language}", str(source), "-o", str(target), "--type-lib", str(LIB), *options],
                              capture_output=True, text=True, cwd=ROOT)

    def check_colors(self, svg, classic, message):
        for color in NEW_COLORS[:1] + NEW_COLORS[2:]:
            self.assertEqual(color in svg, not classic, (color, *message))
        self.assertFalse(classic and NEW_COLORS[1] in svg, message)

    def test_option_and_settings_file(self):
        with tempfile.TemporaryDirectory() as folder:
            ini, target = Path(folder) / "style.ini", Path(folder) / "out.svg"
            ini.write_text("[Style]\nname = classic\n", encoding="utf-8")
            for tool, source, view in (("network", LIB / "Composite.fbt", []), ("system", FIXTURES / "Demo.sys", ["--view", "app", "--name", "Main"])):
                for language, runner in COMMANDS:
                    for options, classic in (([], False), (["--style", "classic"], True), (["--settings", str(ini)], True),
                                             (["--settings", str(ini), "--style", "current"], False)):
                        done = self.run_tool(tool, language, runner, source, target, *view, *options)
                        self.assertEqual(done.returncode, 0, done.stderr)
                        self.check_colors(target.read_text(encoding="utf-8"), classic, (tool, language, options))

    def test_wrong_style(self):
        with tempfile.TemporaryDirectory() as folder:
            for language, runner in COMMANDS:
                for tool, source in (("network", LIB / "Composite.fbt"), ("system", FIXTURES / "Demo.sys")):
                    for options in (["--style", "old"], ["--style"]):
                        done = self.run_tool(tool, language, runner, source, Path(folder) / "out.svg", *options)
                        self.assertNotEqual(done.returncode, 0, (tool, language, options))
                        self.assertIn("style", done.stderr)

    def test_unknown_style_in_code(self):
        with self.assertRaisesRegex(ValueError, "style"):
            net.NetworkSVGRenderer(settings=net.BlockSizeSettings(style="old"))


if __name__ == "__main__":
    unittest.main()

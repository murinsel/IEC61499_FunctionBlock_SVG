"""Command line, type lookup, fonts, and Python against JavaScript."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from common import FIXTURES, JS_AVAILABLE, LIB, ROOT, SVG, JsConverter, PythonConverter, read

FILES = ["Demo.app.Main.svg", "Demo.app.Second.svg", "Demo.res.PLC.RES1.svg", "Demo.res.PLC.RES2.svg",
         "Demo.res.Panel.RES.svg", "Demo.sysconf.svg"]


class CliChecks:
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def run_cli(self, *args):
        return subprocess.run([*self.command, *map(str, args)], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)

    def test_writes_all_views_to_directory(self):
        done = self.run_cli(FIXTURES / "Demo.sys", "-o", self.dir / "out", "--type-lib", LIB)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(p.name for p in (self.dir / "out").iterdir()), sorted(FILES))

    def test_default_directory_is_that_of_the_input(self):
        shutil.copy(FIXTURES / "Demo.sys", self.dir)
        self.run_cli(self.dir / "Demo.sys", "--view", "sysconf")
        self.assertTrue((self.dir / "Demo.sysconf.svg").exists())

    def test_single_file_and_stdout(self):
        select = ["--view", "resource", "--name", "PLC.RES1", "--type-lib", LIB]
        done = self.run_cli(FIXTURES / "Demo.sys", *select, "-o", self.dir / "one.svg")
        self.assertEqual(done.returncode, 0, done.stderr)
        printed = self.run_cli(FIXTURES / "Demo.sys", *select, "--stdout").stdout
        self.assertEqual(printed.strip(), (self.dir / "one.svg").read_text(encoding="utf-8").strip())

    def test_single_file_needs_exactly_one_view(self):
        done = self.run_cli(FIXTURES / "Demo.sys", "-o", self.dir / "one.svg")
        self.assertEqual(done.returncode, 1)
        self.assertIn("6 views", done.stderr)
        self.assertEqual(self.run_cli(FIXTURES / "Demo.sys", "--stdout").returncode, 1)

    def test_version(self):
        done = self.run_cli("--version")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"iec61499_system_to_svg\.(py|js) \d+\.\d+")

    def test_font_options(self):
        svg = self.run_cli(FIXTURES / "Demo.sys", "--view", "sysconf", "--stdout", "--font", "monospace",
                           "--font-size", "10").stdout
        self.assertIn('font-family="monospace"', svg)
        self.assertIn('font-size="10"', svg)
        self.assertNotIn("TGL", svg)

    def test_errors_exit_with_one(self):
        for args in ([LIB / "Adder.fbt"], [self.dir / "missing.sys"], [FIXTURES / "Demo.sys", "--name", "Nope"]):
            with self.subTest(args):
                done = self.run_cli(*args)
                self.assertEqual(done.returncode, 1)
                self.assertIn("Error", done.stderr)


class PythonCli(CliChecks, unittest.TestCase):
    command = [sys.executable, "iec61499_system_to_svg.py"]

    def test_batch_continues_after_an_error(self):
        source = self.dir / "in"
        source.mkdir()
        (source / "A.sys").write_text("<System", encoding="utf-8")
        shutil.copy(FIXTURES / "Demo.sys", source / "B.sys")
        done = self.run_cli(source, "--batch", "-o", self.dir / "out")
        self.assertEqual(done.returncode, 1)
        self.assertIn("A.sys", done.stderr)
        self.assertEqual(len(list((self.dir / "out").iterdir())), 6)


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class JsCli(CliChecks, unittest.TestCase):
    command = ["node", "iec61499_system_to_svg.js"]


class TypeLookupChecks:
    """Two versions and a foreign package of the same device type."""

    def test_package_then_highest_version(self):
        with tempfile.TemporaryDirectory() as folder:
            for file, package, version, param in (("a", "mini", "1.9", "OLD"), ("b", "mini", "1.10", "NEW"),
                                                  ("c", "other", "9.0", "FOREIGN")):
                (Path(folder) / f"{file}.dev").write_text(
                    f'<DeviceType Name="MINI_DEV"><VersionInfo Version="{version}"/>'
                    f'<CompilerInfo packageName="{package}"/><VarDeclaration Name="{param}" Type="INT"/></DeviceType>',
                    encoding="utf-8")
            svg = self.system(read("Demo.sys"), lib=Path(folder), view="sysconf")[("sysconf", "")]
        self.assertIn(">NEW<", svg)
        self.assertNotIn(">OLD<", svg)
        self.assertNotIn(">FOREIGN<", svg)


class PythonTypeLookup(TypeLookupChecks, PythonConverter, unittest.TestCase):
    pass


class JsTypeLookup(TypeLookupChecks, JsConverter, unittest.TestCase):
    pass


class FontTest(PythonConverter, unittest.TestCase):
    def test_every_text_uses_a_tgl_font(self):
        for view, svg in self.system(read("Demo.sys")).items():
            for text in ET.fromstring(svg).iter(SVG + "text"):
                if text.get("font-family", "").startswith("'TGL 0-1"):
                    continue
                self.assertIn("".join(text.itertext()), ("A", "B", "C", "S", "Si"), view)  # type icon letters


def shape(svg: str) -> list:
    """Reduce an SVG to elements, attributes and texts, with numbers rounded."""
    def clean(value):
        return re.sub(r"-?\d+\.\d+", lambda m: f"{float(m.group()):.0f}", " ".join(value.split()))
    root = ET.fromstring(svg)
    return [(e.tag, sorted((k, clean(v)) for k, v in e.attrib.items() if k in ("id", "class", "fill", "stroke")),
             (e.text or "").strip()) for e in root.iter() if not e.tag.endswith("style")]


@unittest.skipUnless(JS_AVAILABLE, "needs node and jsdom")
class PythonAgainstJs(unittest.TestCase):
    def test_same_elements_texts_and_colors(self):
        python, js = PythonConverter().system(read("Demo.sys")), JsConverter().system(read("Demo.sys"))
        self.assertEqual(list(python), list(js))
        for view in python:
            with self.subTest(view):
                self.assertEqual(shape(python[view]), shape(js[view]))


if __name__ == "__main__":
    unittest.main()

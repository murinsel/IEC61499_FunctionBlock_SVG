"""Composite and SubApp views must not change as long as no line leaves the frame.

The references are SHA-256 sums of the SVG text, so no graphics are stored.
"""
import hashlib
import json
import sys
import unittest

from common import FIXTURES, JsConverter, PythonConverter, read

NAMES = ("Composite.fbt", "Typed.sub")
REFERENCES = FIXTURES / "network_references.json"


def checksum(converter, name: str) -> str:
    svg = converter.network(read(f"lib/{name}")).replace(' data-theme="fixed"', "")  # invisible marker for --theme
    return hashlib.sha256(svg.encode("utf-8")).hexdigest()


class RegressionChecks:
    def test_output_is_byte_identical(self):
        references = json.loads(REFERENCES.read_text(encoding="utf-8"))
        for name in NAMES:
            with self.subTest(name):
                self.assertEqual(checksum(self, name), references[f"{name}.{self.language}"])


class PythonRegression(RegressionChecks, PythonConverter, unittest.TestCase):
    pass


class JsRegression(RegressionChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    if "--write" in sys.argv:  # only on purpose: replaces the references
        sums = {f"{name}.{c.language}": checksum(c, name) for c in (PythonConverter(), JsConverter()) for name in NAMES}
        REFERENCES.write_text(json.dumps(sums, indent=2) + "\n", encoding="utf-8")
    else:
        unittest.main()

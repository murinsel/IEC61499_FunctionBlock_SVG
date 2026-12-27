"""Shortened texts carry the full text as their title."""
import unittest
import xml.etree.ElementTree as ET

from common import JS_AVAILABLE, SVG, JsConverter, PythonConverter, element, read, texts, titles

VALUE = "'a &lt;long&gt; value &amp; more than fits'"


def demo() -> str:
    text = read("Demo.sys").replace('Name="IN2" Value="5"', f'Name="IN2" Value="{VALUE}"', 1)
    text = text.replace('Name="EXTRA" Value="&quot;x&quot;"', 'Name="MGR_ID2" Value="x"', 1)
    text = text.replace('Value="&quot;localhost:61499&quot;"', f'Value="{VALUE}"', 1)
    return text.replace('<FB Name="Loose" Type="Adder"', '<FB Name="Loose" Type="some::package::AVeryLongTypeName"', 1)


class ShortTextChecks:
    full = "'a <long> value & more than fits'"

    def test_value_and_type(self):
        found = titles(self.system(demo(), view="app")[("app", "Main")])
        self.assertEqual(found[self.full[:25] + "…"], self.full)
        self.assertEqual(found["AVeryLongTypeNa…"], "some::package::AVeryLongTypeName")

    def test_parameter_of_a_device(self):
        found = titles(self.system(demo(), view="sysconf")[("sysconf", "")])
        self.assertEqual(found, {self.full[:25] + "…": self.full})

    def test_port(self):
        xml = read("Demo.sys").replace('<VarDeclaration Name="X" Type="INT"/>', '<VarDeclaration Name="ALongInputOfTheBlock" Type="INT"/>', 1)
        xml = xml.replace('</InputVars>', '</InputVars><OutputVars><VarDeclaration Name="ALongOutputOfTheBlock" Type="INT"/></OutputVars>', 1)
        found = titles(self.system(xml, view="app")[("app", "Main")])
        self.assertEqual(found, {"ALongInputOf…": "ALongInputOfTheBlock", "ALongOutputO…": "ALongOutputOfTheBlock"})

    def test_what_fits_has_no_title(self):
        svg = self.system(read("Demo.sys"), view="app")[("app", "Main")]
        for text, full in titles(svg).items():
            self.assertTrue(text.endswith("…") and full.startswith(text[:-1]), text)
        self.assertIn("Tick", texts(svg))
        self.assertIsNone(next(e for e in element(svg, "fb_Tick").iter(SVG + "text") if e.text == "Tick").find(SVG + "title"))


class PythonShortTexts(ShortTextChecks, PythonConverter, unittest.TestCase):
    pass


class JsShortTexts(ShortTextChecks, JsConverter, unittest.TestCase):
    def test_same_as_python(self):
        js, python = self.system(demo()), PythonConverter().system(demo())
        self.assertEqual({k: titles(v) for k, v in js.items()}, {k: titles(v) for k, v in python.items()})


if __name__ == "__main__":
    unittest.main()

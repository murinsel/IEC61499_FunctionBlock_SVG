"""Default values at the inputs that have neither a value nor a connection."""
import tempfile
import unittest
from pathlib import Path

from common import SVG, JsConverter, PythonConverter, element, read

LIMITS = """<FBType Name="Limits"><InterfaceList>
  <EventInputs><Event Name="REQ" Type="Event"/></EventInputs>
  <InputVars>
    <VarDeclaration Name="LOW" Type="LREAL"/>
    <VarDeclaration Name="HIGH" Type="LTIME" InitialValue="LT#40ms"/>
    <VarDeclaration Name="TEXT" Type="WSTRING" InitialValue="&quot;a &lt; b&quot;"/>
    <VarDeclaration Name="LIST" Type="INT" ArraySize="3"/>
    <VarDeclaration Name="ANYTHING" Type="ANY"/>
    <VarDeclaration Name="EMPTY" Type="BOOL"/>
  </InputVars>
</InterfaceList></FBType>"""
SYSTEM = """<System Name="S"><Application Name="A"><SubAppNetwork>
  <FB Name="Limits" Type="Limits" x="500" y="500"><Parameter Name="EMPTY" Value=""/></FB>
</SubAppNetwork></Application></System>"""

UPRIGHT, SLANTED = "TGL 0-17_std", "TGL 0-16_std"


def values(svg: str, block: str) -> list:
    """The texts left of the block: (text, color, font). The font of a default is slanted by itself, like that of the
    type name; a font-style on top would slant it twice."""
    found = [t for t in element(svg, f"fb_{block}").iter(SVG + "text") if t.get("x") == "-3"]
    assert not any(t.get("font-style") for t in found)
    return [(t.text, t.get("fill"), t.get("font-family").split(",")[0].strip("'")) for t in found]


class DefaultChecks:
    def app(self, xml=None, **options):
        views = self.system(xml or read("Demo.sys"), view="app", **options)
        return views[("app", "A" if xml else "Main")]

    def test_only_inputs_without_value_and_connection(self):
        svg = self.app()
        gray = ("0", "#808080", SLANTED)
        self.assertEqual(values(svg, "Tick"), [("T#1s", "#000000", UPRIGHT)])
        self.assertEqual(values(svg, "Add"), [("5", "#000000", UPRIGHT), gray])
        self.assertEqual(values(svg, "Far"), [gray])  # IN1 is connected
        self.assertEqual(values(svg, "Loose"), [gray, gray])

    def test_connection_to_another_resource_counts(self):
        svg = self.system(read("Demo.sys"), view="resource")[("resource", "Panel.RES")]
        self.assertEqual(len([v for v in values(svg, "Main.Far") if v[1] == "#808080"]), 1)

    def test_value_of_the_type_before_that_of_the_data_type(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "Limits.fbt").write_text(LIMITS, encoding="utf-8")
            svg = self.app(SYSTEM, lib=Path(folder))
        self.assertEqual([v[0] for v in values(svg, "Limits")], ["0.0", "LT#40ms", '"a < b"', "FALSE"])
        self.assertTrue(all(v[1:] == ("#808080", SLANTED) for v in values(svg, "Limits")))


class PythonDefaults(DefaultChecks, PythonConverter, unittest.TestCase):
    pass


class JsDefaults(DefaultChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()

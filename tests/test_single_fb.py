"""Single FB converter: escaping, functions and the socket view of adapters."""
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from common import JsConverter, SVG, texts

import iec61499_to_svg as single

ESCAPES = """<FBType Name="A&amp;B" Comment=""><VersionInfo Version="1&lt;2"/><InterfaceList>
<EventInputs><Event Name="REQ" Comment="if CV &lt;= 0"><With Var="IN"/></Event></EventInputs>
<EventOutputs><Event Name="CNF" Comment="a &amp; b"/></EventOutputs>
<InputVars><VarDeclaration Name="IN" Type="INT" Comment="x &lt; y"/></InputVars>
<OutputVars><VarDeclaration Name="OUT" Type="INT" Comment="&quot;q&quot; &gt; 1"/></OutputVars>
</InterfaceList><BasicFB/></FBType>"""

FUNCTION = """<Function Name="SCALE"><VersionInfo Version="1.0"/><InterfaceList>
<EventInputs><Event Name="REQ"><With Var="IN"/></Event></EventInputs>
<EventOutputs><Event Name="CNF"><With Var=""/></Event></EventOutputs>
<InputVars><VarDeclaration Name="IN" Type="REAL"/></InputVars>
<OutputVars><VarDeclaration Name="" Type="LREAL"/></OutputVars></InterfaceList></Function>"""

ADAPTER = """<AdapterType Name="AX"><InterfaceList>
<EventInputs><Event Name="EI1"/></EventInputs><EventOutputs><Event Name="EO1"/></EventOutputs>
<InputVars><VarDeclaration Name="DI1" Type="BOOL"/></InputVars>
<OutputVars><VarDeclaration Name="DO1" Type="INT"/></OutputVars></InterfaceList></AdapterType>"""


def right_side(svg: str) -> set:
    return {e.text for e in ET.fromstring(svg).iter(SVG + "text")
            if e.get("text-anchor") == "end" and e.text in ("EI1", "EO1", "DI1", "DO1")}


class SingleChecks:
    def test_free_text_is_escaped(self):
        shown = " ".join(texts(self.single(ESCAPES)))
        for text in ("A&B", "if CV <= 0", "a & b", "x < y", '"q" > 1'):
            self.assertIn(text, shown)

    def test_function_with_unnamed_return_value(self):
        shown = " ".join(texts(self.single(FUNCTION)))
        for text in ("SCALE", "F", "LREAL"):
            self.assertIn(text, shown.split())

    def test_socket_view_swaps_the_sides(self):
        self.assertEqual(right_side(self.single(ADAPTER)), {"EO1", "DO1"})
        self.assertEqual(right_side(self.single(ADAPTER, "socket")), {"EI1", "DI1"})

    def test_socket_view_only_affects_adapters(self):
        self.assertEqual(self.single(FUNCTION), self.single(FUNCTION, "socket"))


class PythonSingle(SingleChecks, unittest.TestCase):
    def single(self, xml: str, view: str = "plug") -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.fbt"
            path.write_text(xml, encoding="utf-8")
            return single.convert_fbt_to_svg(str(path), adapter_view=view)


class JsSingle(SingleChecks, JsConverter, unittest.TestCase):
    def single(self, xml: str, view: str = "plug") -> str:
        return self._run("single", xml, adapterView=view)


if __name__ == "__main__":
    unittest.main()

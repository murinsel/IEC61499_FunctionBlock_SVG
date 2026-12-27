"""A block at y = 255 + 100 * n stands level with the interface ports, so lines can run straight."""
import re
import unittest

from common import JsConverter, PythonConverter

TYPE = """<?xml version="1.0" encoding="UTF-8"?>
<SubAppType Name="Straight" Comment="">
  <SubAppInterfaceList><SubAppEventInputs>{ports}</SubAppEventInputs></SubAppInterfaceList>
  <SubAppNetwork>
    <FB Name="Block" Type="Unknown" x="2000" y="{y}"/>
    <EventConnections><Connection Source="P{port}" Destination="Block.REQ"/></EventConnections>
  </SubAppNetwork>
</SubAppType>
"""


class RowChecks:
    def heights(self, port: int, y: int):
        ports = "".join(f'<SubAppEvent Name="P{i}"/>' for i in range(6))
        svg = self.network(TYPE.format(ports=ports, port=port, y=y))
        points = re.search(rf'data-source="P{port}".*?points="([^"]*)"', svg, re.S)[1]
        return {round(float(p.split(",")[1]), 1) for p in points.split()}

    def test_line_is_straight(self):
        for port in (0, 3):
            with self.subTest(port=port):
                self.assertEqual(len(self.heights(port, 255 + 100 * port)), 1)

    def test_other_height_bends(self):
        self.assertGreater(len(self.heights(3, 255)), 1)


class PythonRows(RowChecks, PythonConverter, unittest.TestCase):
    pass


class JsRows(RowChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()

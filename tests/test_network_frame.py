"""The network converter rejects systems and keeps lines inside the frame."""
import unittest

from common import JsConverter, PythonConverter, connection_lines, frame, read


class NetworkChecks:
    def test_system_file_names_the_new_script(self):
        with self.assertRaisesRegex(ValueError, "iec61499_system_to_svg"):
            self.network(read("Demo.sys"))

    def test_frame_grows_vertically_around_lines(self):
        route = 'Destination="Add.REQ" dx1="300"'
        for dy in ("-4000", "6000"):
            with self.subTest(dy=dy):
                xml = read("lib/Composite.fbt")
                self.assertIn(route, xml)
                svg = self.network(xml.replace(route, f'{route} dx2="300" dy="{dy}"'))
                left, top, right, bottom = frame(svg)
                ys = [y for line in connection_lines(svg) for _, y in line]
                self.assertGreaterEqual(min(ys), top + 19.9)
                self.assertLessEqual(max(ys), bottom - 19.9)


class PythonNetwork(NetworkChecks, PythonConverter, unittest.TestCase):
    pass


class JsNetwork(NetworkChecks, JsConverter, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()

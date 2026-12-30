"""Groups: the frames of the 4diac IDE around blocks that belong together."""
import re
import unittest
import xml.etree.ElementTree as ET

from common import JS_AVAILABLE, SVG, JsConverter, PythonConverter, block_box, element, frame, read, texts

NOTE = '<Group Name="Note" Comment="one&#10;two" x="6000" y="0" width="1500" height="1000" locked="false"/>'


def grouped(head: str = NOTE) -> str:
    """Demo.sys with Tick and Inline in a group that keeps them where they were."""
    text = read("Demo.sys")
    group = '<Group Name="Cell_1" Comment="Cell &lt;1&gt;" x="300" y="-200" width="3000" height="3000"/>'
    member = '<Attribute Name="GroupName" Type="STRING" Value="Cell_1"/>'
    text = text.replace("<SubAppNetwork>", "<SubAppNetwork>" + group + head, 1)
    text = text.replace('<FB Name="Tick" Type="Ticker" x="700" y="300">', '<FB Name="Tick" Type="Ticker" x="300" y="200">' + member, 1)
    return text.replace('<SubApp Name="Inline" x="2000" y="1500">', '<SubApp Name="Inline" x="1600" y="1400">' + member, 1)


def group_box(svg: str, name: str) -> tuple:
    """Return left, top, right, bottom."""
    group = element(svg, f"group_{name}")
    x, y = map(float, re.findall(r"-?[\d.]+", group.get("transform")))
    numbers = [float(n) for n in re.findall(r"-?[\d.]+", group.find(SVG + "path").get("d"))]
    return x, y, x + max(numbers), y + max(numbers[-14:])


class GroupChecks:
    def app(self, xml, **options):
        return self.system(xml, view="app", **options)[("app", "Main")]

    def test_blocks_stay_where_they_are_in_the_network(self):
        plain, svg = self.app(read("Demo.sys")), self.app(grouped(""))
        def distance(picture, name):
            return [round(a - b, 1) for a, b in zip(block_box(picture, name)[:2], block_box(picture, "Far")[:2])]
        for name in ("Tick", "Inline"):
            self.assertEqual(distance(svg, name), distance(plain, name))

    def test_blocks_lie_in_their_group_below_the_head(self):
        svg = self.app(grouped())
        left, top, right, bottom = group_box(svg, "Cell_1")
        for name in ("Tick", "Inline"):
            x, y, w, h = block_box(svg, name)
            self.assertTrue(left < x and x + w < right and top + 43 < y and y + h < bottom, name)
        x, y, _, _ = block_box(svg, "Far")
        self.assertGreater(x, right)

    def test_name_and_comment(self):
        svg = self.app(grouped())
        self.assertTrue({"Cell_1", "Cell <1>", "Note", "one", "two"} <= set(texts(svg)))
        name = element(svg, "group_Cell_1").find(SVG + "text")
        self.assertEqual((name.text, name.get("font-weight")), ("Cell_1", "bold"))

    def test_behind_links_connections_and_blocks(self):
        links = [{"source": "Main.Tick", "target": "Main.Far"}]
        order = [e.get("id") for e in ET.fromstring(self.app(grouped(), links=links)).findall(SVG + "g")]
        self.assertEqual([i for i in order if i in ("groups", "links", "connections", "instances")],
                         ["groups", "links", "connections", "instances"])

    def test_inside_the_frame(self):
        svg = self.app(grouped())
        left, top, right, bottom = frame(svg)
        for name in ("Cell_1", "Note"):
            box = group_box(svg, name)
            self.assertTrue(left < box[0] and top < box[1] and box[2] < right and box[3] < bottom, name)

    def test_unknown_group_changes_nothing(self):
        lost = read("Demo.sys").replace('y="300"/>', 'y="300"><Attribute Name="GroupName" Value="Gone"/></FB>', 1)
        self.assertEqual(self.app(lost), self.app(read("Demo.sys")))

    def test_resource_shows_the_blocks_without_the_group(self):
        views = self.system(grouped())
        for (view, name), svg in views.items():
            self.assertEqual('id="groups"' in svg, (view, name) == ("app", "Main"), (view, name))


class PythonGroups(GroupChecks, PythonConverter, unittest.TestCase):
    pass


class JsGroups(GroupChecks, JsConverter, unittest.TestCase):
    def test_same_as_python(self):
        js, python = self.app(grouped()), PythonConverter().system(grouped(), view="app")[("app", "Main")]
        self.assertEqual(frame(js), frame(python))
        self.assertEqual(ET.tostring(element(js, "groups")), ET.tostring(element(python, "groups")))


if __name__ == "__main__":
    unittest.main()

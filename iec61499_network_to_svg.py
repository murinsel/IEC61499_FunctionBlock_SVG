#!/usr/bin/env python3
"""
IEC 61499 Function Block Network to SVG Converter

Renders the internal network of composite FBs and SubApps as SVG
diagrams in the style of 4diac IDE's network view.

Shows FB instances as boxes with event/data/adapter connections routed between them.
"""

__version__ = "1.5.0"

import xml.etree.ElementTree as ET
import argparse
import base64
import configparser
import sys
import math
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Sequence, Tuple

# Try to import Pillow for accurate text measurement
try:
    from PIL import ImageFont
    PILLOW_AVAILABLE = True
except ImportError:
    PILLOW_AVAILABLE = False


# ---------------------------------------------------------------------------
# Font resolution
#
# A font spec is either a path to a font file (optionally "path#index" to pick
# a face out of a .ttc collection) or a CSS font-family stack such as
# "Menlo, Consolas, monospace". For a stack, the first family name is resolved
# against the installed system fonts so Pillow can measure text in the same
# font the SVG will actually be rendered with; a mismatch between the measuring
# font and the rendering font is what makes labels overflow their canvas.
# ---------------------------------------------------------------------------

_SYSTEM_FONT_DIRS = [
    os.path.expanduser("~/Library/Fonts"),          # macOS, per user
    "/Library/Fonts",                               # macOS, system-wide
    "/System/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
    os.path.expanduser("~/.fonts"),                 # Linux
    os.path.expanduser("~/.local/share/fonts"),
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "C:\\Windows\\Fonts",                           # Windows
]

_FONT_EXTENSIONS = (".ttf", ".ttc", ".otf", ".otc")

# Fonts are measured at this multiple of the nominal size and scaled back down,
# to recover the fractional glyph advances Pillow's basic layout rounds away.
MEASURE_SUPERSAMPLE = 16
# No bold face is loaded for measuring; bold glyphs are about 10 % wider than regular ones,
# so bold text is measured conservatively as the regular width times this factor.
BOLD_WIDTH_FACTOR = 1.1

# (family_lower, want_italic) -> (path, index) or None
_font_lookup_cache: Dict[tuple, Optional[tuple]] = {}


def _first_family(stack: str) -> str:
    """The first family name of a CSS font-family stack, unquoted."""
    first = stack.split(",")[0].strip()
    if len(first) >= 2 and first[0] == first[-1] and first[0] in "\"'":
        first = first[1:-1]
    return first.strip()


def _face_is_italic(style: str) -> bool:
    lowered = (style or "").lower()
    return "italic" in lowered or "oblique" in lowered


def find_system_font(family: str, want_italic: bool = False) -> Optional[tuple]:
    """Locate an installed font by family name. Returns (path, face_index)."""
    if not PILLOW_AVAILABLE or not family:
        return None
    key = (family.lower(), want_italic)
    if key in _font_lookup_cache:
        return _font_lookup_cache[key]

    fallback = None  # right family, wrong slant - better than nothing
    result = None
    for directory in _SYSTEM_FONT_DIRS:
        if result:
            break
        if not os.path.isdir(directory):
            continue
        for root, _dirs, files in os.walk(directory):
            if result:
                break
            for name in sorted(files):
                if not name.lower().endswith(_FONT_EXTENSIONS):
                    continue
                path = os.path.join(root, name)
                for index in range(16):  # .ttc collections hold several faces
                    try:
                        probe = ImageFont.truetype(path, 12, index=index)
                        face_family, face_style = probe.getname()
                    except Exception:
                        break
                    if (face_family or "").lower() == family.lower():
                        if _face_is_italic(face_style) == want_italic:
                            result = (path, index)
                            break
                        if fallback is None:
                            fallback = (path, index)
                if result:
                    break

    resolved = result or fallback
    _font_lookup_cache[key] = resolved
    return resolved


def load_font_from_spec(spec: str, size: int, want_italic: bool = False):
    """Load a Pillow font for a spec that is a file path or a family stack."""
    if not PILLOW_AVAILABLE or not spec:
        return None
    path, index = spec, 0
    if "#" in spec:
        head, _, tail = spec.rpartition("#")
        if tail.isdigit():
            path, index = head, int(tail)
    if os.path.isfile(path):
        try:
            return ImageFont.truetype(path, size, index=index)
        except Exception:
            return None
    located = find_system_font(_first_family(spec), want_italic)
    if located:
        try:
            return ImageFont.truetype(located[0], size, index=located[1])
        except Exception:
            return None
    return None


def css_family_for_spec(spec: str, want_italic: bool = False) -> str:
    """The CSS font-family value for a spec.

    A family stack is passed through untouched so callers can supply their own
    fallbacks. A file path is replaced by the font's internal family name, since
    a filesystem path is meaningless to an SVG renderer.
    """
    path = spec.split("#")[0] if "#" in spec else spec
    if os.path.isfile(path):
        font = load_font_from_spec(spec, 12, want_italic)
        if font:
            try:
                family = font.getname()[0]
                if family:
                    return f'"{family}", sans-serif'
            except Exception:
                pass
        return Path(path).stem
    return spec



# ===========================================================================
# Block Size Settings (4diac IDE defaults)
# ===========================================================================

@dataclass
class BlockSizeSettings:
    """4diac IDE Block Size settings that control label truncation and margins."""
    max_value_label_size: int = 25
    max_type_label_size: int = 15
    min_pin_label_size: int = 0
    max_pin_label_size: int = 12
    min_interface_bar_size: int = 0
    max_interface_bar_size: int = 40
    max_hidden_connection_label_size: int = 15
    # Block margins (in pixels)
    margin_top_bottom: int = 0
    margin_left_right: int = 0
    # Type library root directories (from INI file)
    type_lib_paths: list = None
    # Font overrides. A spec is a CSS font-family stack ("Menlo, monospace") or
    # a path to a font file ("path/Menlo.ttc#0" selects a face in a collection).
    # None keeps the bundled TGL defaults.
    font: Optional[str] = None
    font_italic: Optional[str] = None
    font_size: Optional[int] = None

    def __post_init__(self):
        if self.type_lib_paths is None:
            self.type_lib_paths = []


def load_block_size_settings(path: str = None) -> BlockSizeSettings:
    """Load block size settings from an INI file.

    Falls back to defaults if file not found or on parse error.
    """
    settings = BlockSizeSettings()
    settings.type_lib_paths = []
    if path is None:
        # Look for block_size_settings.ini next to this script
        path = str(Path(__file__).parent / "block_size_settings.ini")
    if not Path(path).exists():
        return settings
    cp = configparser.ConfigParser()
    cp.read(path)
    if "BlockSize" in cp:
        section = cp["BlockSize"]
        for fld in ("max_value_label_size", "max_type_label_size",
                     "min_pin_label_size", "max_pin_label_size",
                     "min_interface_bar_size", "max_interface_bar_size",
                     "max_hidden_connection_label_size"):
            if fld in section:
                setattr(settings, fld, int(section[fld]))
    if "BlockMargins" in cp:
        section = cp["BlockMargins"]
        if "top_bottom" in section:
            settings.margin_top_bottom = int(section["top_bottom"])
        if "left_right" in section:
            settings.margin_left_right = int(section["left_right"])
    if "TypeLibrary" in cp:
        section = cp["TypeLibrary"]
        # Read path, path2, path3, ... entries
        for key in sorted(section.keys()):
            if key.startswith("path"):
                p = section[key].strip()
                if p:
                    settings.type_lib_paths.append(p)
    if "Font" in cp:
        section = cp["Font"]
        if section.get("family", "").strip():
            settings.font = section["family"].strip()
        if section.get("family_italic", "").strip():
            settings.font_italic = section["family_italic"].strip()
        if section.get("size", "").strip():
            settings.font_size = int(section["size"].strip())
    return settings


# Advance widths of the type icon letters in TGL 0-17, in em. The letters are
# placed by their left edge because macOS shifts text-anchor="middle" by 1px.
ICON_LETTER_WIDTHS = {"A": 0.610, "B": 0.603, "C": 0.579, "S": 0.610, "Si": 0.808}


# Line height of the header comment relative to the font size (15 px at the default size 12)
COMMENT_LINE_HEIGHT_FACTOR = 1.25


def _comment_lines(comment: str) -> List[str]:
    """Split a Comment attribute into display lines for the diagram header.

    A comment may contain line breaks (``&#10;`` in the XML, as written by the
    4diac IDE); leading whitespace of a continuation line is dropped.
    """
    lines = [line.strip() for line in comment.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _truncate_label(text: str, max_len: int) -> str:
    """Truncate a label and append '...' if it exceeds max_len characters.

    If max_len <= 0, no truncation is applied.
    """
    if max_len <= 0 or len(text) <= max_len:
        return text
    return text[:max_len] + "…"


def _ends_of(source: str, target: str, label: str = "") -> Tuple[str, str]:
    """The ends of a line for scripts, as attributes, and as text under the pointer, as a title."""
    start, end = _xml_escape(source), _xml_escape(target)
    prefix = f"{_xml_escape(label)}: " if label else ""
    return f'data-source="{start}" data-target="{end}"', f"<title>{prefix}{start} → {end}</title>"


def _short_text(text: str, max_len: int, full: str = "") -> str:
    """Content of a <text>. A shortened one has the full text as its title: viewers show it under the pointer."""
    short = _truncate_label(text, max_len)
    return _xml_escape(short) + ("" if short == text else f"<title>{_xml_escape(full or text)}</title>")


def _split_endpoint(endpoint: str) -> List[str]:
    """Split Instance.Port or Instance.Port.Field into [instance, port path]; an interface port stays alone."""
    return endpoint.split(".", 1)


def _xml_escape(text: str) -> str:
    """Escape text for safe embedding in SVG/XML."""
    return (text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;"))


# ===========================================================================
# Data Model
# ===========================================================================

@dataclass
class Port:
    """Represents an event, data, or adapter port."""
    name: str
    port_type: str = ""
    comment: str = ""
    associated_vars: list = field(default_factory=list)  # WITH associations (event→data var names)
    initial_value: str = ""  # set by the type


# Values of the data types, written like the 4diac IDE does.
TYPE_DEFAULTS = {
    "BOOL": "FALSE", "BYTE": "16#00", "WORD": "16#0000", "DWORD": "16#00000000", "LWORD": "16#0000000000000000",
    "SINT": "0", "INT": "0", "DINT": "0", "LINT": "0", "USINT": "0", "UINT": "0", "UDINT": "0", "ULINT": "0",
    "REAL": "0.0", "LREAL": "0.0", "STRING": "''", "WSTRING": '""', "TIME": "T#0s", "LTIME": "LT#0s",
    "DATE": "D#1970-01-01", "LDATE": "LD#1970-01-01", "TIME_OF_DAY": "TOD#00:00:00", "LTIME_OF_DAY": "LTOD#00:00:00",
    "DATE_AND_TIME": "DT#1970-01-01-00:00:00", "LDATE_AND_TIME": "LDT#1970-01-01-00:00:00",
}
DEFAULT_VALUE_COLOR = "#808080"


@dataclass
class FBInstance:
    """Represents an FB or SubApp instance in the network."""
    name: str
    type_name: str = ""
    x: float = 0
    y: float = 0
    is_subapp: bool = False
    is_adapter: bool = False
    adapter_kind: str = ""       # "plug" or "socket"
    event_inputs: List[Port] = field(default_factory=list)
    event_outputs: List[Port] = field(default_factory=list)
    data_inputs: List[Port] = field(default_factory=list)
    data_outputs: List[Port] = field(default_factory=list)
    plugs: List[Port] = field(default_factory=list)
    sockets: List[Port] = field(default_factory=list)
    parameters: Dict[str, str] = field(default_factory=dict)
    fb_type: str = ""            # "BasicFB", "CompositeFB", "SubApp", "Adapter", etc.

    # Computed layout fields
    block_width: float = 0
    figure_width: float = 0      # max(instance_name_width, block_width)
    block_height: float = 0
    render_x: float = 0         # Final rendered x position
    render_y: float = 0         # Final rendered y position
    event_section_height: float = 0
    data_section_height: float = 0
    name_section_top: float = 0
    name_section_bottom: float = 0
    adapter_section_top: float = 0
    adapter_section_height: float = 0
    port_positions: Dict[str, Tuple[float, float]] = field(default_factory=dict)

    # Set by the system converter only
    display_name: str = ""       # label, when name is an internal key such as "App/FB"
    mapping_color: str = ""      # device color; draws the mapping bar
    is_type_fb: bool = False     # FB owned by the resource type; draws the lock
    interface_fixed: bool = False  # ports already set, skip type resolution
    port_links: Dict[str, List[str]] = field(default_factory=dict)  # port -> remote endpoints
    connected_inputs: set = field(default_factory=set)  # data inputs with a connection, here or to another resource

    @property
    def label(self) -> str:
        return self.display_name or self.name


def _input_values(inst: FBInstance) -> List[Tuple[str, str, bool]]:
    """Return what stands left of the inputs as (port, value, is default).

    These are the values set at the instance, and the defaults of the inputs that have neither a value nor a connection.
    """
    names = {p.name for p in inst.event_inputs + inst.data_inputs}
    values = [(name, value, False) for name, value in inst.parameters.items()
              if not name.startswith("__") and name in names and value]
    for port in inst.data_inputs:
        value = port.initial_value or TYPE_DEFAULTS.get(port.port_type)
        if value and not inst.parameters.get(port.name) and port.name not in inst.connected_inputs:
            values.append((port.name, value, True))
    return values


@dataclass
class Connection:
    """Represents a connection between ports in the network."""
    source: str
    destination: str
    dx1: float = 0
    dx2: float = 0
    dy: float = 0
    conn_type: str = "data"      # "event", "data", or "adapter"


@dataclass
class InterfacePort:
    """Port on the SubApp/Composite boundary (left/right edges)."""
    name: str
    port_type: str = ""
    direction: str = "input"     # "input" (left) or "output" (right)
    category: str = "data"       # "event", "data", or "adapter"
    initial_value: str = ""      # set by the type
    render_x: float = 0
    render_y: float = 0


@dataclass
class Group:
    """A <Group>: the frame the 4diac IDE draws around blocks that belong together."""
    name: str
    comment: str = ""
    x: float = 0
    y: float = 0
    width: float = 0
    height: float = 0
    # Layout fields, in pixels
    render_x: float = 0
    render_y: float = 0
    render_width: float = 0
    render_height: float = 0
    name_width: float = 0

    @property
    def head_height(self) -> float:
        """Head in canvas units: the name, half a line, the comment, half a line."""
        return (2 + max(len(_comment_lines(self.comment)), 1)) * 100


@dataclass
class NetworkModel:
    """Complete network model."""
    name: str = ""
    comment: str = ""
    root_type: str = ""          # "SubAppType", "FBType", "Application", "Resource", "SystemConfiguration"
    instances: List[FBInstance] = field(default_factory=list)
    groups: List[Group] = field(default_factory=list)
    connections: List[Connection] = field(default_factory=list)
    interface_ports: List[InterfacePort] = field(default_factory=list)
    interface_values: List[Tuple[str, str, bool]] = field(default_factory=list)  # see _interface_values
    # Sidebar geometry (set by layout engine)
    input_sidebar_width: float = 0
    output_sidebar_width: float = 0
    input_sidebar_rect: Optional[Tuple[float, float, float, float]] = None   # (x, y, w, h)
    output_sidebar_rect: Optional[Tuple[float, float, float, float]] = None  # (x, y, w, h)
    # Header and border geometry (set by layout engine)
    header_rect: Optional[Tuple[float, float, float, float]] = None          # (x, y, w, h)
    outer_border_rect: Optional[Tuple[float, float, float, float]] = None    # (x, y, w, h)
    # Canvas-to-pixel mapping (set by layout engine)
    canvas_origin_x: float = 0   # pixel x corresponding to canvas x=0
    canvas_origin_y: float = 0   # pixel y corresponding to canvas y=0
    extra_svg: str = ""          # pre-rendered content drawn inside the frame
    links: List[dict] = field(default_factory=list)  # source, target, label, color: instance names, drawn as bands


def _interface_values(model: NetworkModel, instance: dict) -> List[Tuple[str, str, bool]]:
    """_input_values for a type that is shown as the inside of one instance.

    `instance` holds the values set at it, "parameters", and the names of its inputs with a connection, "connected".
    """
    def inputs(category: str) -> list:
        return [p for p in model.interface_ports if p.direction == "input" and p.category == category]
    outside = FBInstance(name="", event_inputs=inputs("event"), data_inputs=inputs("data"),
                         parameters=instance.get("parameters", {}), connected_inputs=set(instance.get("connected", ())))
    return _input_values(outside)


# ===========================================================================
# Network Parser
# ===========================================================================

class NetworkParser:
    """Parses IEC 61499 XML to extract the internal network structure."""

    def parse(self, xml_source) -> NetworkModel:
        """Parse XML from file path or string."""
        if isinstance(xml_source, str) and ('<' in xml_source):
            root = ET.fromstring(xml_source)
        else:
            tree = ET.parse(xml_source)
            root = tree.getroot()

        if root.tag == "SubAppType":
            return self._parse_subapp_type(root)
        elif root.tag == "FBType":
            return self._parse_fb_type(root)
        elif root.tag == "System":
            raise ValueError("System files are handled by iec61499_system_to_svg.py")
        else:
            raise ValueError(f"Unknown root element: {root.tag}")

    def _parse_subapp_type(self, root: ET.Element) -> NetworkModel:
        model = NetworkModel(
            name=root.get("Name", "Unknown"),
            comment=root.get("Comment", ""),
            root_type="SubAppType"
        )

        # Parse interface ports
        iface = root.find("SubAppInterfaceList")
        if iface is not None:
            self._parse_subapp_interface(iface, model)

        # Parse network
        network = root.find("SubAppNetwork")
        if network is not None:
            self._parse_network_contents(network, model)

        return model

    def _parse_fb_type(self, root: ET.Element) -> NetworkModel:
        """Parse a composite FBType with FBNetwork."""
        # Check if this is actually a composite FB
        fb_network = root.find("FBNetwork")
        comp_fb = root.find("CompositeFB")
        if fb_network is None and comp_fb is None:
            raise ValueError("FBType has no FBNetwork or CompositeFB — not a composite FB")

        model = NetworkModel(
            name=root.get("Name", "Unknown"),
            comment=root.get("Comment", ""),
            root_type="FBType"
        )

        # Parse interface ports
        iface = root.find("InterfaceList")
        if iface is not None:
            self._parse_fbtype_interface(iface, model)

        # Parse network
        network = fb_network if fb_network is not None else comp_fb
        if network is not None:
            self._parse_network_contents(network, model)

        return model

    def _parse_subapp_interface(self, iface: ET.Element, model: NetworkModel):
        """Parse SubAppInterfaceList to extract boundary ports."""
        # Event inputs
        for section in iface.findall("SubAppEventInputs"):
            for ev in section.findall("SubAppEvent"):
                model.interface_ports.append(InterfacePort(
                    name=ev.get("Name", ""),
                    port_type=ev.get("Type", "Event"),
                    direction="input",
                    category="event"
                ))

        # Event outputs
        for section in iface.findall("SubAppEventOutputs"):
            for ev in section.findall("SubAppEvent"):
                model.interface_ports.append(InterfacePort(
                    name=ev.get("Name", ""),
                    port_type=ev.get("Type", "Event"),
                    direction="output",
                    category="event"
                ))

        # Data inputs
        for section in iface.findall("InputVars"):
            for var in section.findall("VarDeclaration"):
                model.interface_ports.append(InterfacePort(
                    name=var.get("Name", ""),
                    port_type=var.get("Type", ""),
                    direction="input",
                    category="data",
                    initial_value=var.get("InitialValue", "")
                ))

        # Data outputs
        for section in iface.findall("OutputVars"):
            for var in section.findall("VarDeclaration"):
                model.interface_ports.append(InterfacePort(
                    name=var.get("Name", ""),
                    port_type=var.get("Type", ""),
                    direction="output",
                    category="data"
                ))

        # Adapter sockets → input interface ports (in sidebar)
        for section in iface.findall("Sockets"):
            for adp in section.findall("AdapterDeclaration"):
                model.interface_ports.append(InterfacePort(
                    name=adp.get("Name", ""),
                    port_type=adp.get("Type", ""),
                    direction="input",
                    category="adapter"
                ))

        # Adapter plugs → output interface ports (in sidebar)
        for section in iface.findall("Plugs"):
            for adp in section.findall("AdapterDeclaration"):
                model.interface_ports.append(InterfacePort(
                    name=adp.get("Name", ""),
                    port_type=adp.get("Type", ""),
                    direction="output",
                    category="adapter"
                ))

    def _parse_fbtype_interface(self, iface: ET.Element, model: NetworkModel):
        """Parse InterfaceList for a composite FBType."""
        # Event inputs
        for section in iface.findall("EventInputs"):
            for ev in section.findall("Event"):
                model.interface_ports.append(InterfacePort(
                    name=ev.get("Name", ""),
                    port_type=ev.get("Type", "Event"),
                    direction="input",
                    category="event"
                ))

        # Event outputs
        for section in iface.findall("EventOutputs"):
            for ev in section.findall("Event"):
                model.interface_ports.append(InterfacePort(
                    name=ev.get("Name", ""),
                    port_type=ev.get("Type", "Event"),
                    direction="output",
                    category="event"
                ))

        # Data inputs
        for section in iface.findall("InputVars"):
            for var in section.findall("VarDeclaration"):
                model.interface_ports.append(InterfacePort(
                    name=var.get("Name", ""),
                    port_type=var.get("Type", ""),
                    direction="input",
                    category="data",
                    initial_value=var.get("InitialValue", "")
                ))

        # Data outputs
        for section in iface.findall("OutputVars"):
            for var in section.findall("VarDeclaration"):
                model.interface_ports.append(InterfacePort(
                    name=var.get("Name", ""),
                    port_type=var.get("Type", ""),
                    direction="output",
                    category="data"
                ))

        # Plugs → adapter instances in the network
        for section in iface.findall("Plugs"):
            for adp in section.findall("AdapterDeclaration"):
                inst = FBInstance(
                    name=adp.get("Name", ""),
                    type_name=adp.get("Type", ""),
                    x=float(adp.get("x", "0")),
                    y=float(adp.get("y", "0")),
                    is_adapter=True,
                    adapter_kind="plug",
                    fb_type="Adapter"
                )
                model.instances.append(inst)

        # Sockets → adapter instances in the network
        for section in iface.findall("Sockets"):
            for adp in section.findall("AdapterDeclaration"):
                inst = FBInstance(
                    name=adp.get("Name", ""),
                    type_name=adp.get("Type", ""),
                    x=float(adp.get("x", "0")),
                    y=float(adp.get("y", "0")),
                    is_adapter=True,
                    adapter_kind="socket",
                    fb_type="Adapter"
                )
                model.instances.append(inst)

    def _parse_network_contents(self, network: ET.Element, model: NetworkModel):
        """Parse FB/SubApp instances, groups and connections from network element."""
        for elem in network.findall("Group"):
            x, y, width, height = (float(elem.get(key) or "0") for key in ("x", "y", "width", "height"))
            model.groups.append(Group(elem.get("Name", ""), elem.get("Comment", ""), x, y, width, height))

        def place_in_group(elem: ET.Element, inst: FBInstance):
            """A block in a group has its position from the corner of the area below the head, one line from the left side."""
            member = next((a.get("Value", "") for a in elem.findall("Attribute") if a.get("Name") == "GroupName"), None)
            group = next((g for g in model.groups if g.name == member), None)
            if group:
                inst.x += group.x + 100
                inst.y += group.y + group.head_height

        # Parse FB instances
        for fb_elem in network.findall("FB"):
            inst = FBInstance(
                name=fb_elem.get("Name", ""),
                type_name=fb_elem.get("Type", ""),
                x=float(fb_elem.get("x", "0")),
                y=float(fb_elem.get("y", "0")),
            )
            # Parse parameters
            for param in fb_elem.findall("Parameter"):
                inst.parameters[param.get("Name", "")] = param.get("Value", "")
            # Check for DataType attribute (type override)
            for attr in fb_elem.findall("Attribute"):
                if attr.get("Name") == "DataType":
                    inst.parameters["__DataType__"] = attr.get("Value", "")
            place_in_group(fb_elem, inst)
            model.instances.append(inst)

        # Parse SubApp instances
        for sub_elem in network.findall("SubApp"):
            inst = FBInstance(
                name=sub_elem.get("Name", ""),
                type_name=sub_elem.get("Type", ""),
                x=float(sub_elem.get("x", "0")),
                y=float(sub_elem.get("y", "0")),
                is_subapp=True,
                fb_type="SubApp"
            )
            for param in sub_elem.findall("Parameter"):
                inst.parameters[param.get("Name", "")] = param.get("Value", "")
            place_in_group(sub_elem, inst)
            model.instances.append(inst)

        # Parse connections
        for ec in network.findall("EventConnections"):
            for conn in ec.findall("Connection"):
                model.connections.append(Connection(
                    source=conn.get("Source", ""),
                    destination=conn.get("Destination", ""),
                    dx1=float(conn.get("dx1", "0")),
                    dx2=float(conn.get("dx2", "0")),
                    dy=float(conn.get("dy", "0")),
                    conn_type="event"
                ))

        for dc in network.findall("DataConnections"):
            for conn in dc.findall("Connection"):
                model.connections.append(Connection(
                    source=conn.get("Source", ""),
                    destination=conn.get("Destination", ""),
                    dx1=float(conn.get("dx1", "0")),
                    dx2=float(conn.get("dx2", "0")),
                    dy=float(conn.get("dy", "0")),
                    conn_type="data"
                ))

        for ac in network.findall("AdapterConnections"):
            for conn in ac.findall("Connection"):
                model.connections.append(Connection(
                    source=conn.get("Source", ""),
                    destination=conn.get("Destination", ""),
                    dx1=float(conn.get("dx1", "0")),
                    dx2=float(conn.get("dx2", "0")),
                    dy=float(conn.get("dy", "0")),
                    conn_type="adapter"
                ))


# ===========================================================================
# Type Resolver
# ===========================================================================

def _insert_field_ports(ports: List[Port], path: str):
    """Add a port for every level of a struct field path, below the port or field it belongs to."""
    levels = path.split(".")
    for depth in range(1, len(levels) + 1):
        name, parent = ".".join(levels[:depth]), ".".join(levels[:depth - 1])
        if any(p.name == name for p in ports):
            continue
        family = [i for i, p in enumerate(ports) if parent and f"{p.name}.".startswith(f"{parent}.")]
        ports.insert(family[-1] + 1 if family else len(ports), Port(name=name))


class TypeResolver:
    """Resolves FB instance interfaces from type library or connection inference."""

    def __init__(self, type_lib_paths: List[str] = None):
        self.type_lib_paths = type_lib_paths or []
        self._type_cache: Dict[str, dict] = {}
        self._file_index: Dict[str, str] = {}  # type_name → file_path
        self._index_built = False

    def _build_file_index(self):
        """Build an index of type names to file paths."""
        if self._index_built:
            return
        for lib_path in self.type_lib_paths:
            lib = Path(lib_path)
            if not lib.exists():
                continue
            valid_exts = {'.fbt', '.sub', '.adp', '.dtp'}
            for f in lib.rglob('*'):
                # Case-insensitive extension match: 4diac IDE itself writes some
                # type files (.SUB, .FBT) with uppercase extensions, which a plain
                # '*.sub'/'*.fbt' glob silently misses on case-sensitive filesystems.
                if not f.is_file() or f.suffix.lower() not in valid_exts:
                    continue
                # Index by filename (without extension). Data types keep ".dtp", because
                # a structure may have the same name as a block.
                name = f.stem + (".dtp" if f.suffix.lower() == ".dtp" else "")
                self._file_index[name] = str(f)
                # Also index by relative path with :: separators
                try:
                    rel = f.relative_to(lib)
                    # Convert path to :: namespace: iec61499/events/E_SWITCH.fbt → iec61499::events::E_SWITCH
                    parts = list(rel.parts)
                    parts[-1] = name
                    qualified = "::".join(parts)
                    self._file_index[qualified] = str(f)
                except ValueError:
                    pass
        self._index_built = True

    def resolve(self, model: NetworkModel):
        """Resolve interfaces for all instances in the model."""
        self._build_file_index()

        for inst in model.instances:
            if not inst.interface_fixed:
                if inst.is_adapter:
                    self._resolve_adapter_instance(inst, model)
                else:
                    self._resolve_instance(inst, model)
            self._add_struct_fields(inst, model)
            self._set_field_types(inst)
            inst.connected_inputs = set(inst.port_links)
        by_name = {inst.name: inst for inst in model.instances}
        for conn in model.connections:
            name, *port = _split_endpoint(conn.destination)
            if conn.conn_type == "data" and port and name in by_name:
                by_name[name].connected_inputs.add(port[0])

    def _add_struct_fields(self, inst: FBInstance, model: NetworkModel):
        """Give struct fields used by parameters and connections (Port.Field) their own ports, like the 4diac IDE."""
        for path in list(inst.parameters) + list(inst.port_links):
            if "." not in path or path.startswith("__"):
                continue
            base = path.split(".")[0]
            is_output = (any(p.name == base for p in inst.data_outputs)
                         and not any(p.name == base for p in inst.data_inputs))
            _insert_field_ports(inst.data_outputs if is_output else inst.data_inputs, path)
        for conn in model.connections:
            if conn.conn_type != "data":
                continue
            for endpoint, ports in ((conn.source, inst.data_outputs), (conn.destination, inst.data_inputs)):
                name, *path = _split_endpoint(endpoint)
                if name == inst.name and path and "." in path[0]:
                    _insert_field_ports(ports, path[0])

    def _set_field_types(self, inst: FBInstance):
        """Look up the types of struct fields in the data types (.dtp); unknown ones stay empty."""
        for ports in (inst.data_inputs, inst.data_outputs):
            types = {p.name: p.port_type for p in ports}
            for port in ports:  # a field always follows the port or field it belongs to
                parent, _, member = port.name.rpartition(".")
                if not parent:
                    continue
                parent_type = types.get(parent, "")
                if parent_type.startswith("ANY"):  # generic block: the instance names the structure
                    parent_type = inst.parameters.get("__DataType__", "")
                port.port_type = types[port.name] = self._struct_members(parent_type).get(member.lower(), "")

    def _struct_members(self, type_name: str) -> Dict[str, str]:
        """Return member name (lower case) -> type of a structure."""
        key = f"{type_name}.dtp"
        if key not in self._type_cache:
            members = {}
            path = self._file_index.get(key) or self._file_index.get(key.split("::")[-1])
            if path:
                try:
                    for var in ET.parse(path).getroot().findall("StructuredType/VarDeclaration"):
                        members[var.get("Name", "").lower()] = self._build_type_string(var)
                except (OSError, ET.ParseError):
                    pass
            self._type_cache[key] = members
        return self._type_cache[key]

    def _resolve_instance(self, inst: FBInstance, model: NetworkModel):
        """Resolve a single FB/SubApp instance interface."""
        # Tier 1: Filesystem lookup
        iface = self._lookup_type(inst.type_name)
        if iface:
            inst.event_inputs = list(iface.get('event_inputs', []))
            inst.event_outputs = list(iface.get('event_outputs', []))
            inst.data_inputs = list(iface.get('data_inputs', []))
            inst.data_outputs = list(iface.get('data_outputs', []))
            inst.plugs = list(iface.get('plugs', []))
            inst.sockets = list(iface.get('sockets', []))
            if not inst.fb_type:
                inst.fb_type = iface.get('fb_type', 'BasicFB')
            # Supplement with connection-referenced ports not in type definition
            # (handles mapped/renamed ports on SubApp instances)
            self._supplement_from_connections(inst, model)
            return

        # Tier 2: Connection inference
        self._infer_from_connections(inst, model)

    def _resolve_adapter_instance(self, inst: FBInstance, model: NetworkModel):
        """Resolve adapter instance interface from .adp file."""
        iface = self._lookup_type(inst.type_name)
        if iface:
            # For adapters, the interface is swapped based on plug/socket
            if inst.adapter_kind == "plug":
                # Plug: socket-side faces inward
                # Adapter file defines from socket perspective:
                #   EventInputs = events coming IN to socket
                #   EventOutputs = events going OUT from socket
                # For a plug, these are reversed in the network view
                inst.event_inputs = list(iface.get('event_outputs', []))
                inst.event_outputs = list(iface.get('event_inputs', []))
                inst.data_inputs = list(iface.get('data_outputs', []))
                inst.data_outputs = list(iface.get('data_inputs', []))
            else:
                # Socket: socket-side interface directly
                inst.event_inputs = list(iface.get('event_inputs', []))
                inst.event_outputs = list(iface.get('event_outputs', []))
                inst.data_inputs = list(iface.get('data_inputs', []))
                inst.data_outputs = list(iface.get('data_outputs', []))
            inst.fb_type = "Adapter"
            return

        # Fallback: infer from connections
        self._infer_from_connections(inst, model)

    def _lookup_type(self, type_name: str) -> Optional[dict]:
        """Look up a type definition from the file index."""
        if type_name in self._type_cache:
            return self._type_cache[type_name]

        # Try full qualified name first
        file_path = self._file_index.get(type_name)
        if not file_path:
            # Try short name (after last ::)
            short_name = type_name.split("::")[-1] if "::" in type_name else type_name
            file_path = self._file_index.get(short_name)

        if not file_path:
            return None

        try:
            tree = ET.parse(file_path)
            root = tree.getroot()
            iface = self._extract_interface(root)
            self._type_cache[type_name] = iface
            return iface
        except Exception:
            return None

    def _extract_interface(self, root: ET.Element) -> dict:
        """Extract interface from a parsed XML root."""
        result = {
            'event_inputs': [],
            'event_outputs': [],
            'data_inputs': [],
            'data_outputs': [],
            'plugs': [],
            'sockets': [],
            'fb_type': 'BasicFB'
        }

        # Determine FB type
        if root.tag == "AdapterType":
            result['fb_type'] = 'Adapter'
        elif root.tag == "SubAppType":
            result['fb_type'] = 'SubApp'
        elif root.tag == "FBType":
            if root.find("BasicFB") is not None:
                result['fb_type'] = 'BasicFB'
            elif root.find("CompositeFB") is not None or root.find("FBNetwork") is not None:
                result['fb_type'] = 'CompositeFB'
            elif root.find("SimpleFB") is not None:
                result['fb_type'] = 'SimpleFB'
            else:
                result['fb_type'] = 'ServiceInterfaceFB'

        # Find interface list
        iface = root.find("InterfaceList")
        if iface is None:
            iface = root.find("SubAppInterfaceList")
        if iface is None:
            return result

        # Event inputs
        for section_tag in ["EventInputs", "SubAppEventInputs"]:
            for section in iface.findall(section_tag):
                for ev in section.findall("Event") + section.findall("SubAppEvent"):
                    with_vars = [w.get("Var", "") for w in ev.findall("With") if w.get("Var")]
                    result['event_inputs'].append(Port(
                        name=ev.get("Name", ""),
                        port_type=ev.get("Type", "Event"),
                        comment=ev.get("Comment", ""),
                        associated_vars=with_vars,
                    ))

        # Event outputs
        for section_tag in ["EventOutputs", "SubAppEventOutputs"]:
            for section in iface.findall(section_tag):
                for ev in section.findall("Event") + section.findall("SubAppEvent"):
                    with_vars = [w.get("Var", "") for w in ev.findall("With") if w.get("Var")]
                    result['event_outputs'].append(Port(
                        name=ev.get("Name", ""),
                        port_type=ev.get("Type", "Event"),
                        comment=ev.get("Comment", ""),
                        associated_vars=with_vars,
                    ))

        # Data inputs
        for section in iface.findall("InputVars"):
            for var in section.findall("VarDeclaration"):
                result['data_inputs'].append(Port(
                    name=var.get("Name", ""),
                    port_type=self._build_type_string(var),
                    comment=var.get("Comment", ""),
                    initial_value=var.get("InitialValue", "")
                ))

        # Data outputs
        for section in iface.findall("OutputVars"):
            for var in section.findall("VarDeclaration"):
                result['data_outputs'].append(Port(
                    name=var.get("Name", ""),
                    port_type=self._build_type_string(var),
                    comment=var.get("Comment", "")
                ))

        # Plugs
        for section in iface.findall("Plugs"):
            for adp in section.findall("AdapterDeclaration"):
                result['plugs'].append(Port(
                    name=adp.get("Name", ""),
                    port_type=adp.get("Type", ""),
                    comment=adp.get("Comment", "")
                ))

        # Sockets
        for section in iface.findall("Sockets"):
            for adp in section.findall("AdapterDeclaration"):
                result['sockets'].append(Port(
                    name=adp.get("Name", ""),
                    port_type=adp.get("Type", ""),
                    comment=adp.get("Comment", "")
                ))

        return result

    def _build_type_string(self, var_elem: ET.Element) -> str:
        """Build type string from VarDeclaration, including array dimensions."""
        base_type = var_elem.get("Type", "")
        array_size = var_elem.get("ArraySize", "")
        if array_size:
            if array_size == "*":
                return f"ARRAY [*] OF {base_type}"
            elif ".." in array_size:
                return f"ARRAY [{array_size}] OF {base_type}"
            else:
                try:
                    return f"ARRAY [0..{int(array_size)-1}] OF {base_type}"
                except ValueError:
                    return f"ARRAY [{array_size}] OF {base_type}"
        return base_type

    def _infer_from_connections(self, inst: FBInstance, model: NetworkModel):
        """Infer ports from connection endpoints."""
        event_in_names = []
        event_out_names = []
        data_in_names = []
        data_out_names = []

        for conn in model.connections:
            src_parts = _split_endpoint(conn.source)
            dst_parts = _split_endpoint(conn.destination)

            # Source: FBName.PortName → output port
            if len(src_parts) == 2 and src_parts[0] == inst.name:
                port_name = src_parts[1].split(".")[0]
                if conn.conn_type == "event":
                    if port_name not in event_out_names:
                        event_out_names.append(port_name)
                elif conn.conn_type == "data":
                    if port_name not in data_out_names:
                        data_out_names.append(port_name)

            # Destination: FBName.PortName → input port
            if len(dst_parts) == 2 and dst_parts[0] == inst.name:
                port_name = dst_parts[1].split(".")[0]
                if conn.conn_type == "event":
                    if port_name not in event_in_names:
                        event_in_names.append(port_name)
                elif conn.conn_type == "data":
                    if port_name not in data_in_names:
                        data_in_names.append(port_name)

        # Add parameter ports that aren't already in data_in_names
        for param_name in inst.parameters:
            if not param_name.startswith("__") and "." not in param_name and param_name not in data_in_names and param_name not in event_in_names:
                data_in_names.append(param_name)

        inst.event_inputs = [Port(name=n, port_type="Event") for n in event_in_names]
        inst.event_outputs = [Port(name=n, port_type="Event") for n in event_out_names]
        inst.data_inputs = [Port(name=n) for n in data_in_names]
        inst.data_outputs = [Port(name=n) for n in data_out_names]

        if not inst.fb_type:
            inst.fb_type = "SubApp" if inst.is_subapp else "BasicFB"

    def _supplement_from_connections(self, inst: FBInstance, model: NetworkModel):
        """Handle mapped/renamed ports on SubApp instances.

        When an FB is instantiated inside a SubApp, 4diac may map/rename ports.
        The connections use the mapped names which differ from the type definition.
        For each port category, if any connection-referenced port is missing from
        the type definition, replace that category entirely with connection-inferred
        ports (the type's port names don't match the instance's actual ports).
        """
        conn_ei, conn_eo, conn_di, conn_do = [], [], [], []

        for conn in model.connections:
            src_parts = _split_endpoint(conn.source)
            dst_parts = _split_endpoint(conn.destination)

            if len(src_parts) == 2 and src_parts[0] == inst.name:
                port_name = src_parts[1].split(".")[0]
                if conn.conn_type == "event":
                    if port_name not in conn_eo:
                        conn_eo.append(port_name)
                elif conn.conn_type == "data":
                    if port_name not in conn_do:
                        conn_do.append(port_name)

            if len(dst_parts) == 2 and dst_parts[0] == inst.name:
                port_name = dst_parts[1].split(".")[0]
                if conn.conn_type == "event":
                    if port_name not in conn_ei:
                        conn_ei.append(port_name)
                elif conn.conn_type == "data":
                    if port_name not in conn_di:
                        conn_di.append(port_name)

        # For each category: if any connection port is missing from type def,
        # replace that category with connection-inferred ports
        type_ei = {p.name for p in inst.event_inputs}
        type_eo = {p.name for p in inst.event_outputs}
        type_di = {p.name for p in inst.data_inputs}
        type_do = {p.name for p in inst.data_outputs}

        if any(n not in type_ei for n in conn_ei):
            inst.event_inputs = [Port(name=n, port_type="Event") for n in conn_ei]
        if any(n not in type_eo for n in conn_eo):
            inst.event_outputs = [Port(name=n, port_type="Event") for n in conn_eo]
        if any(n not in type_di for n in conn_di):
            inst.data_inputs = [Port(name=n) for n in conn_di]
        if any(n not in type_do for n in conn_do):
            inst.data_outputs = [Port(name=n) for n in conn_do]

        # Add parameter ports not already present
        existing_di = {p.name for p in inst.data_inputs}
        existing_ei = {p.name for p in inst.event_inputs}
        for param_name in inst.parameters:
            if not param_name.startswith("__") and "." not in param_name and param_name not in existing_di and param_name not in existing_ei:
                inst.data_inputs.append(Port(name=param_name))
                existing_di.add(param_name)


# ===========================================================================
# Layout Engine
# ===========================================================================

class NetworkLayoutEngine:
    """Computes positions and sizes for all network elements."""

    # Layout constants – calibrated to match 4diac IDE at 100 % zoom
    # Visual lineHeight = 17 (TGL 0-17_std @ 12pt port-to-port spacing)
    # Coordinate SCALE = 0.15 (Menlo-12 lineHeight=15: 15/100 = 0.15, confirmed
    #   by retina measurement: all 9 pairwise Y-axis checks give exactly 0.15)
    PORT_ROW_HEIGHT = 17
    BLOCK_PADDING = 10
    NAME_SECTION_HEIGHT = 14  # notch height matching 4diac IDE
    BLOCK_MARGIN_PX = 2       # SWT GridLayout margins: marginHeight=1 per section, net +2
    INSTANCE_LABEL_HEIGHT = 15  # Coordinate-system lineHeight (Menlo-12: 15px)
    CONNECTOR_WIDTH = 10
    TRIANGLE_WIDTH = 5
    TRIANGLE_HEIGHT = 10
    FONT_SIZE = 12
    MARGIN = 60           # Margin around the diagram for interface ports
    EMPTY_BODY_EXTRA = 10  # extra height of the lower part when it has no ports
    SCALE = 0.15          # 4diac canvas units → SVG pixels (lineHeight/100 = 15/100)
    MAPPING_BAR_HEIGHT = 7
    FRAME_CLEARANCE = 20  # minimum distance between content and frame
    SYSTEM_VIEWS = ("Application", "Resource")

    def __init__(self, settings: BlockSizeSettings = None):
        self.settings = settings or BlockSizeSettings()
        if self.settings.font_size:
            self.FONT_SIZE = self.settings.font_size
        self._font = None
        self._font_italic = None
        self._init_fonts()

    def _open_font(self, path: str, index: int = 0):
        """Open a face for measurement at MEASURE_SUPERSAMPLE times nominal size.

        Pillow's basic layout rounds each glyph advance to a whole pixel, and
        over a long label the error accumulates until text overruns the space
        the layout reserved for it. See MEASURE_SUPERSAMPLE.
        """
        return ImageFont.truetype(path, self.FONT_SIZE * MEASURE_SUPERSAMPLE, index=index)

    def _init_fonts(self):
        """Initialize fonts for text measurement."""
        if not PILLOW_AVAILABLE:
            return

        # An explicit font override wins: measure in the same font the SVG
        # declares, so computed widths match what actually gets rendered.
        size = self.FONT_SIZE * MEASURE_SUPERSAMPLE
        if self.settings.font:
            self._font = load_font_from_spec(self.settings.font, size, want_italic=False)
        if self.settings.font_italic:
            self._font_italic = load_font_from_spec(self.settings.font_italic, size,
                                                    want_italic=True)
        elif self.settings.font:
            self._font_italic = load_font_from_spec(self.settings.font, size,
                                                    want_italic=True) or self._font
        if self._font:
            if self._font_italic is None:
                self._font_italic = self._font
            return

        home = os.path.expanduser("~")
        script_dir = os.path.dirname(os.path.abspath(__file__))
        tgl_dir = os.path.join(script_dir, "tgl")
        font_candidates = [
            f"{home}/Library/Fonts/TGL 0-17.ttf",
            f"{home}/Library/Fonts/TGL 0-17_std.ttf",
            f"{home}/Library/Fonts/TGL 0-17 alt.ttf",
            f"{home}/Library/Fonts/TGL 0-17 alt_std.ttf",
            os.path.join(tgl_dir, "TGL 0-17.ttf"),
            os.path.join(tgl_dir, "TGL 0-17_std.ttf"),
            "/Library/Fonts/TGL 0-17.ttf",
            "/Library/Fonts/TGL 0-17 alt.ttf",
            "/Library/Fonts/Times New Roman.ttf",
            "/System/Library/Fonts/Times.ttc",
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman.ttf",
            "C:\\Windows\\Fonts\\times.ttf",
        ]
        italic_candidates = [
            f"{home}/Library/Fonts/TGL 0-16.ttf",
            f"{home}/Library/Fonts/TGL 0-16_std.ttf",
            os.path.join(tgl_dir, "TGL 0-16.ttf"),
            os.path.join(tgl_dir, "TGL 0-16_std.ttf"),
            "/Library/Fonts/TGL 0-16.ttf",
            "/Library/Fonts/Times New Roman Italic.ttf",
            "/System/Library/Fonts/Times.ttc",
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Italic.ttf",
            "C:\\Windows\\Fonts\\timesi.ttf",
        ]
        for fp in font_candidates:
            try:
                self._font = self._open_font(fp)
                break
            except:
                continue
        for fp in italic_candidates:
            try:
                self._font_italic = self._open_font(fp)
                break
            except:
                continue
        if self._font_italic is None and self._font is not None:
            self._font_italic = self._font

    def _measure_text(self, text: str, italic: bool = False, bold: bool = False) -> float:
        if PILLOW_AVAILABLE and self._font:
            font = self._font_italic if italic and self._font_italic else self._font
            # Advance width, not ink extent; fonts are opened supersampled.
            width = font.getlength(text) / MEASURE_SUPERSAMPLE
        else:
            width = len(text) * self.FONT_SIZE * 0.6
        return width * BOLD_WIDTH_FACTOR if bold else width

    def layout(self, model: NetworkModel):
        """Compute all positions and sizes."""
        # Size each instance
        for inst in model.instances:
            self._size_instance(inst)

        # Position instances using XML coordinates
        self._position_instances(model)

        # Compute port absolute positions
        for inst in model.instances:
            self._compute_port_positions(inst)

        # Position interface ports
        self._position_interface_ports(model)

        # Compute header and outer border
        self._compute_header_and_border(model)
        self._fit_border_to_content(model)
        if model.root_type in self.SYSTEM_VIEWS:
            self.fit_header_text(model)

    def _size_instance(self, inst: FBInstance):
        """Calculate block dimensions for an instance."""
        num_event_inputs = len(inst.event_inputs)
        num_event_outputs = len(inst.event_outputs)
        num_data_inputs = len(inst.data_inputs)
        num_data_outputs = len(inst.data_outputs)
        num_sockets = len(inst.sockets)
        num_plugs = len(inst.plugs)

        num_event_rows = max(num_event_inputs, num_event_outputs, 1)
        num_data_rows = max(num_data_inputs, num_data_outputs)
        num_adapter_rows = max(num_sockets, num_plugs)

        # Visual block height matches the SWT GridLayout preferred size:
        #   (port_rows + 1) * lineHeight + BLOCK_MARGIN_PX
        # The +1 accounts for the notch/name section (one lineHeight).
        # The BLOCK_MARGIN_PX (2) comes from SWT GridLayout margins
        # (marginHeight=1 per section, verticalSpacing=-1 between sections).
        port_rows = num_event_rows + num_data_rows + num_adapter_rows
        inst.block_height = (port_rows + 1) * self.PORT_ROW_HEIGHT + self.BLOCK_MARGIN_PX + 2  # +2 bottom padding
        if inst.mapping_color:
            inst.block_height += self.MAPPING_BAR_HEIGHT

        inst.event_section_height = num_event_rows * self.PORT_ROW_HEIGHT + 4  # +2 top + 2 bottom padding
        inst.data_section_height = (num_data_rows * self.PORT_ROW_HEIGHT + 1) if num_data_rows > 0 else 0  # +1 top padding
        inst.adapter_section_height = num_adapter_rows * self.PORT_ROW_HEIGHT if num_adapter_rows > 0 else 0
        if num_data_rows + num_adapter_rows == 0:
            inst.block_height += self.EMPTY_BODY_EXTRA

        # Width calculation
        # Instance name is rendered ABOVE the block, so it doesn't constrain block width.
        # Name section shows only the type name with icon.
        short_type = inst.type_name.split("::")[-1] if "::" in inst.type_name else inst.type_name
        short_type = _truncate_label(short_type, self.settings.max_type_label_size)
        notch = 9              # 4diac FB_NOTCH_INSET = 9
        icon_w = 16             # 4diac standard SWT icon size 16x16
        gap_icon_text = 2       # 4diac setIconTextGap(2)
        type_width = self._measure_text(short_type, italic=True)
        name_section_width = notch + 3 + icon_w + gap_icon_text + type_width + 3 + notch  # 3 = GridLayout marginWidth

        triangle_space = self.TRIANGLE_WIDTH + 1 + 1.5
        adapter_space = self.TRIANGLE_WIDTH * 2 + 1 + 1.5

        # Minimum pin label width in pixels (from min_pin_label_size setting)
        min_pin_w = self._measure_text("W" * self.settings.min_pin_label_size) if self.settings.min_pin_label_size > 0 else 0

        max_left = 0
        for port in inst.event_inputs + inst.data_inputs:
            pw = triangle_space + max(min_pin_w, self._measure_text(_truncate_label(port.name, self.settings.max_pin_label_size)))
            max_left = max(max_left, pw)
        for port in inst.sockets:
            pw = adapter_space + max(min_pin_w, self._measure_text(_truncate_label(port.name, self.settings.max_pin_label_size)))
            max_left = max(max_left, pw)

        max_right = 0
        for port in inst.event_outputs + inst.data_outputs:
            pw = triangle_space + max(min_pin_w, self._measure_text(_truncate_label(port.name, self.settings.max_pin_label_size)))
            max_right = max(max_right, pw)
        for port in inst.plugs:
            pw = adapter_space + max(min_pin_w, self._measure_text(_truncate_label(port.name, self.settings.max_pin_label_size)))
            max_right = max(max_right, pw)

        min_center_gap = 8
        ports_width = max_left + min_center_gap + max_right

        inst.block_width = max(name_section_width, ports_width)

        # Figure width includes the instance name label (may be wider than block)
        instance_name_width = self._measure_text(inst.label, italic=False) + 4  # small padding
        if inst.is_type_fb:
            instance_name_width += 2 * 14  # lock icon; doubled because the name stays centered
        inst.figure_width = max(instance_name_width, inst.block_width)

        inst.name_section_top = inst.event_section_height
        inst.name_section_bottom = inst.event_section_height + self.NAME_SECTION_HEIGHT
        inst.adapter_section_top = inst.name_section_bottom + inst.data_section_height

    def _position_instances(self, model: NetworkModel):
        """Map XML canvas coordinates to SVG render positions."""
        elements = model.instances + model.groups
        if not elements:
            return

        # Find coordinate bounds
        min_x = min(e.x for e in elements)
        min_y = min(e.y for e in elements)

        # Apply scale and offset.
        # In 4diac IDE, (x, y) is the top-left of the entire figure including the
        # instance name label above the block body.  We offset render_y downward
        # by INSTANCE_LABEL_HEIGHT so render_x/render_y point to the block body
        # top-left.  When the instance name is wider than the block, the block body
        # is centered within the figure — offset render_x accordingly.
        for inst in model.instances:
            inst.render_x = (inst.x - min_x) * self.SCALE + self.MARGIN
            inst.render_x += (inst.figure_width - inst.block_width) / 2
            inst.render_y = (inst.y - min_y) * self.SCALE + self.MARGIN
            inst.render_y += self.INSTANCE_LABEL_HEIGHT
        for group in model.groups:
            group.render_x = (group.x - min_x) * self.SCALE + self.MARGIN
            group.render_y = (group.y - min_y) * self.SCALE + self.MARGIN
            group.render_width = group.width * self.SCALE
            group.render_height = group.height * self.SCALE
            group.name_width = self._measure_text(group.name, bold=True) + 10

        # Store the mapping from canvas origin (0, 0) to pixel coordinates.
        # This is needed by the connection router: for interface→FB connections,
        # dx1 is an absolute canvas-x coordinate of the turn point (not relative
        # to the interface port's rendered pixel position).
        model.canvas_origin_x = self.MARGIN - min_x * self.SCALE
        model.canvas_origin_y = self.MARGIN - min_y * self.SCALE

    def _compute_port_positions(self, inst: FBInstance):
        """Compute absolute (x, y) for each port on an instance."""
        # Event inputs (left side) – centered in each row
        y = 2 + self.PORT_ROW_HEIGHT / 2  # 2px top padding
        for port in inst.event_inputs:
            abs_x = inst.render_x
            abs_y = inst.render_y + y
            inst.port_positions[port.name] = (abs_x, abs_y)
            y += self.PORT_ROW_HEIGHT

        # Event outputs (right side)
        y = 2 + self.PORT_ROW_HEIGHT / 2  # 2px top padding
        for port in inst.event_outputs:
            abs_x = inst.render_x + inst.block_width
            abs_y = inst.render_y + y
            inst.port_positions[port.name] = (abs_x, abs_y)
            y += self.PORT_ROW_HEIGHT

        # Data inputs (left side)
        base_y = inst.name_section_bottom
        y = base_y + 1 + self.PORT_ROW_HEIGHT / 2  # 1px top padding
        for port in inst.data_inputs:
            abs_x = inst.render_x
            abs_y = inst.render_y + y
            inst.port_positions[port.name] = (abs_x, abs_y)
            y += self.PORT_ROW_HEIGHT

        # Data outputs (right side)
        y = base_y + 1 + self.PORT_ROW_HEIGHT / 2  # 1px top padding
        for port in inst.data_outputs:
            abs_x = inst.render_x + inst.block_width
            abs_y = inst.render_y + y
            inst.port_positions[port.name] = (abs_x, abs_y)
            y += self.PORT_ROW_HEIGHT

        # Adapter sockets (left side)
        if inst.sockets:
            adapter_base = inst.adapter_section_top
            y = adapter_base + self.PORT_ROW_HEIGHT / 2
            for port in inst.sockets:
                abs_x = inst.render_x
                abs_y = inst.render_y + y
                inst.port_positions[port.name] = (abs_x, abs_y)
                y += self.PORT_ROW_HEIGHT

        # Adapter plugs (right side)
        if inst.plugs:
            adapter_base = inst.adapter_section_top
            y = adapter_base + self.PORT_ROW_HEIGHT / 2
            for port in inst.plugs:
                abs_x = inst.render_x + inst.block_width
                abs_y = inst.render_y + y
                inst.port_positions[port.name] = (abs_x, abs_y)
                y += self.PORT_ROW_HEIGHT

    def _position_interface_ports(self, model: NetworkModel):
        """Position interface ports in light-blue sidebar areas on left/right edges.

        Ports are evenly spaced vertically within the sidebar, which spans
        the full height of the diagram content area.
        """
        if not model.instances and not model.interface_ports:
            return

        # Group interface ports by direction
        inputs = [p for p in model.interface_ports if p.direction == "input"]
        outputs = [p for p in model.interface_ports if p.direction == "output"]

        # Measure sidebar widths: text + gap + symbol, minimal outer margin
        sidebar_outer_margin = 1   # 1px margin at outer border edge
        sidebar_gap = 1            # 1px gap between text and symbol
        tri_w = self.TRIANGLE_WIDTH
        adapter_sym_w = self.TRIANGLE_WIDTH * 2  # adapter socket/plug symbol is wider
        max_iface = self.settings.max_interface_bar_size
        input_sidebar_w = 0
        input_sym_w = tri_w  # track widest symbol needed
        for p in inputs:
            tw = self._measure_text(_truncate_label(p.name, max_iface))
            input_sidebar_w = max(input_sidebar_w, tw)
            if p.category == "adapter":
                input_sym_w = max(input_sym_w, adapter_sym_w)
        input_sidebar_w += sidebar_outer_margin + sidebar_gap + input_sym_w if inputs else 0

        output_sidebar_w = 0
        output_sym_w = tri_w
        for p in outputs:
            tw = self._measure_text(_truncate_label(p.name, max_iface))
            output_sidebar_w = max(output_sidebar_w, tw)
            if p.category == "adapter":
                output_sym_w = max(output_sym_w, adapter_sym_w)
        output_sidebar_w += sidebar_outer_margin + sidebar_gap + output_sym_w if outputs else 0

        # Clamp sidebar widths to min/max interface bar size
        min_iface_w = self._measure_text("W" * self.settings.min_interface_bar_size) if self.settings.min_interface_bar_size > 0 else 0
        if inputs and input_sidebar_w < min_iface_w + sidebar_outer_margin + sidebar_gap + tri_w:
            input_sidebar_w = min_iface_w + sidebar_outer_margin + sidebar_gap + tri_w
        if outputs and output_sidebar_w < min_iface_w + sidebar_outer_margin + sidebar_gap + tri_w:
            output_sidebar_w = min_iface_w + sidebar_outer_margin + sidebar_gap + tri_w

        # Store sidebar dimensions for use by renderer and bounds calculation
        model.input_sidebar_width = input_sidebar_w
        model.output_sidebar_width = output_sidebar_w

        # Find instance area bounds
        if model.instances:
            inst_min_x = min(inst.render_x for inst in model.instances)
            inst_max_x = max(inst.render_x + inst.block_width for inst in model.instances)
            inst_min_y = min(inst.render_y - self.INSTANCE_LABEL_HEIGHT - 4 for inst in model.instances)  # label above
            inst_max_y = max(inst.render_y + inst.block_height for inst in model.instances)
        else:
            inst_min_x, inst_max_x = self.MARGIN, self.MARGIN + 200
            inst_min_y, inst_max_y = self.MARGIN, self.MARGIN + 200
        for g in model.groups:
            inst_min_x = min(inst_min_x, g.render_x)
            inst_max_x = max(inst_max_x, g.render_x + g.render_width)
            inst_min_y = min(inst_min_y, g.render_y)
            inst_max_y = max(inst_max_y, g.render_y + g.render_height)

        # Position sidebars based on dx1-derived turn points.
        #
        # Input (left) sidebar:
        #   turn_x = sidebar_right + dx1 * SCALE
        #   Each turn must fit before its destination FB, giving a per-connection
        #   constraint: sidebar_right < dest_FB_left - dx1 * SCALE.
        #   We use the tightest constraint (minimum) and apply a 0.88 factor
        #   to match 4diac IDE, which lets the largest turns extend slightly
        #   past the closest FB (drawn behind it).
        #
        # Output (right) sidebar:
        #   turn_x = src_port_x + dx1 * SCALE
        #   The sidebar must be to the RIGHT of ALL turn points.
        #   We take the maximum turn_x and add padding.
        input_port_names = {p.name for p in inputs}
        output_port_names = {p.name for p in outputs}
        instance_map_tmp = {inst.name: inst for inst in model.instances}

        # --- Input (left) sidebar positioning ---
        # The sidebar must be left of all connection turn points that run between
        # it and the leftmost blocks.  For each interface→FB connection, the turn
        # point is at sidebar_right + dx1 * SCALE.  We only consider connections
        # whose turn point would actually fall left of the destination FB (i.e.
        # dx1 * SCALE < dest_render_x - sidebar_right).  Since we don't know
        # sidebar_right yet, we filter by dx1 * SCALE < dest_render_x - inst_min_x
        # (turn point is left of the dest FB relative to the network left edge).
        # Only consider turn points that fall between the sidebar and the
        # destination FB.  The turn point is at sidebar_right + dx1_px; it must
        # be left of the destination FB: dx1_px < dest_render_x - sidebar_right.
        # Since sidebar_right ≈ inst_min_x - gap, we approximate the filter as:
        # the turn point should be closer to the sidebar than to the dest FB,
        # i.e. dx1_px < half the distance from inst_min_x to dest FB.
        max_turn_offset = 0.0
        for conn in model.connections:
            src_parts = _split_endpoint(conn.source)
            if len(src_parts) == 1 and src_parts[0] in input_port_names and conn.dx1 != 0:
                dx1_px = conn.dx1 * self.SCALE
                dst_parts = _split_endpoint(conn.destination)
                if len(dst_parts) == 2:
                    dst_inst = instance_map_tmp.get(dst_parts[0])
                    if dst_inst:
                        dist_to_dest = dst_inst.render_x - inst_min_x
                        if dx1_px <= dist_to_dest * 0.5:
                            max_turn_offset = max(max_turn_offset, dx1_px)

        sidebar_padding_left = 20
        sidebar_gap_left = max_turn_offset + sidebar_padding_left
        input_sidebar_right = inst_min_x - sidebar_gap_left

        # Check if any connection turn points from the sidebar would overshoot
        # past their destination FB.  This happens when the leftmost FB has
        # large dx1 values — the turn point lands inside or past the FB.
        # In that case, shift all instances right to create room (like 4diac IDE).
        max_overshoot = 0.0
        for conn in model.connections:
            src_parts = _split_endpoint(conn.source)
            if len(src_parts) == 1 and src_parts[0] in input_port_names and conn.dx1 != 0:
                dx1_px = conn.dx1 * self.SCALE
                dst_parts = _split_endpoint(conn.destination)
                if len(dst_parts) == 2:
                    dst_inst = instance_map_tmp.get(dst_parts[0])
                    if dst_inst:
                        turn_x = input_sidebar_right + dx1_px
                        overshoot = turn_x - dst_inst.render_x
                        if overshoot > 0:
                            max_overshoot = max(max_overshoot, overshoot)

        if max_overshoot > 0:
            # Add padding so the turn point is clearly left of the FB
            shift = max_overshoot + 91
            for inst in model.instances:
                inst.render_x += shift
                # Update port positions
                for pname in inst.port_positions:
                    px, py = inst.port_positions[pname]
                    inst.port_positions[pname] = (px + shift, py)
            for group in model.groups:
                group.render_x += shift
            inst_min_x += shift
            inst_max_x += shift
            model.canvas_origin_x += shift

        input_sidebar_left = input_sidebar_right - input_sidebar_w

        # --- Output (right) sidebar positioning ---
        # Find the maximum turn-point offset (measured rightward from inst_max_x)
        # for FB→interface connections.  Only consider turn points that fall
        # between the source FB and a reasonable sidebar position (i.e. the turn
        # point doesn't route far back into the network to the left).
        max_right_turn_offset = 0.0
        for conn in model.connections:
            dst_parts = _split_endpoint(conn.destination)
            if len(dst_parts) == 1 and dst_parts[0] in output_port_names and conn.dx1 != 0:
                src_parts = _split_endpoint(conn.source)
                if len(src_parts) == 2:
                    src_inst = instance_map_tmp.get(src_parts[0])
                    if src_inst:
                        port_name = src_parts[1]
                        if port_name in src_inst.port_positions:
                            src_x = src_inst.port_positions[port_name][0]
                            dx1_px = conn.dx1 * self.SCALE
                            turn_x = src_x + dx1_px
                            offset_from_right = turn_x - inst_max_x
                            if offset_from_right > 0:
                                max_right_turn_offset = max(max_right_turn_offset, offset_from_right)

        sidebar_padding_right = 20
        sidebar_gap_right = max_right_turn_offset + sidebar_padding_right
        output_sidebar_left = inst_max_x + sidebar_gap_right
        output_sidebar_right = output_sidebar_left + output_sidebar_w

        # Sidebar vertical extent: starts above the topmost instance area
        sidebar_row_h = 17  # spacing for sidebar port names (= lineHeight for TGL 0-17 @ 12pt)
        top_pad = 29  # space above first port: int(lineHeight * 1.75) = int(17 * 1.75)
        sidebar_top = inst_min_y - 58

        input_sidebar_h = (len(inputs) * sidebar_row_h + top_pad) if inputs else 0
        output_sidebar_h = (len(outputs) * sidebar_row_h + top_pad) if outputs else 0

        # Sidebar must be at least as tall as the instance area
        content_h = inst_max_y + 10 - sidebar_top
        input_sidebar_h = max(input_sidebar_h, content_h)
        output_sidebar_h = max(output_sidebar_h, content_h)

        # Store sidebar geometry for renderer
        model.input_sidebar_rect = (input_sidebar_left, sidebar_top,
                                     input_sidebar_w, input_sidebar_h) if inputs else None
        model.output_sidebar_rect = (output_sidebar_left, sidebar_top,
                                      output_sidebar_w, output_sidebar_h) if outputs else None

        # Position input ports: start at top with line spacing
        if inputs:
            for i, port in enumerate(inputs):
                port.render_x = input_sidebar_right
                port.render_y = sidebar_top + top_pad + i * sidebar_row_h

        # Position output ports: start at top with line spacing
        if outputs:
            for i, port in enumerate(outputs):
                port.render_x = output_sidebar_left
                port.render_y = sidebar_top + top_pad + i * sidebar_row_h

    def _compute_header_and_border(self, model: NetworkModel):
        """Compute the header section and outer border rectangle.

        The header shows the Comment text at the top of the diagram.
        The outer border frames the entire diagram (header + sidebars + network area).
        Sidebars are adjusted to span from header separator to border bottom.
        """
        HEADER_HEIGHT = 25   # Height of the header bar (margin + text + margin)
        # One extra text line per line break in the comment
        comment_lines = _comment_lines(model.comment)
        if len(comment_lines) > 1:
            HEADER_HEIGHT += (len(comment_lines) - 1) * self.FONT_SIZE * COMMENT_LINE_HEIGHT_FACTOR

        # Determine the full horizontal and vertical extent (sidebars + instances)
        all_x = []
        all_y = []

        label_above = self.INSTANCE_LABEL_HEIGHT + 4  # label height + padding above label
        for inst in model.instances:
            all_x.extend(self._instance_x_extent(inst))
            all_y.extend([inst.render_y - label_above, inst.render_y + inst.block_height])
        for g in model.groups:
            all_x.extend([g.render_x, g.render_x + g.render_width])
            all_y.extend([g.render_y, g.render_y + g.render_height])

        if model.input_sidebar_rect:
            sx, sy, sw, sh = model.input_sidebar_rect
            all_x.extend([sx, sx + sw])
            all_y.extend([sy, sy + sh])
        if model.output_sidebar_rect:
            sx, sy, sw, sh = model.output_sidebar_rect
            all_x.extend([sx, sx + sw])
            all_y.extend([sy, sy + sh])

        if not all_x:
            if model.root_type in self.SYSTEM_VIEWS:
                model.header_rect = (0, 0, 1112, HEADER_HEIGHT)
                model.outer_border_rect = (0, 0, 1112, 574)
            return

        content_left = min(all_x)
        content_right = max(all_x)
        content_top = min(all_y)
        content_bottom = max(all_y)

        border_pad_v = 117  # vertical padding (top/bottom) between content extent and header/border

        # 4diac IDE enforces a minimum network area size (2224×1148 retina → 1112×574 CSS px).
        # This is the INNER area between sidebars and below the header.
        MIN_NETWORK_WIDTH = 1112
        MIN_NETWORK_HEIGHT = 574

        # Compute the inner network area (between sidebar edges)
        input_sw = 0
        output_sw = 0
        if model.input_sidebar_rect:
            input_sw = model.input_sidebar_rect[2]  # width
        if model.output_sidebar_rect:
            output_sw = model.output_sidebar_rect[2]  # width
        network_left = content_left + input_sw
        network_right = content_right - output_sw
        network_w = network_right - network_left
        network_h = content_bottom - content_top + 2 * border_pad_v + HEADER_HEIGHT  # include header + padding

        # The comment lines (drawn bold) must fit into the header; widen the network
        # area instead of letting the text be clipped by the viewBox. System views
        # shorten the text instead (fit_header_text).
        if comment_lines and model.root_type not in self.SYSTEM_VIEWS:
            comment_w = max(self._measure_text(line, bold=True) for line in comment_lines) + 10
            MIN_NETWORK_WIDTH = max(MIN_NETWORK_WIDTH, comment_w - input_sw - output_sw)

        if network_w < MIN_NETWORK_WIDTH:
            extra = MIN_NETWORK_WIDTH - network_w
            shift_x = extra / 2
            # Center FB instances within the expanded network area
            for inst in model.instances:
                inst.render_x += shift_x
                for pname in inst.port_positions:
                    px, py = inst.port_positions[pname]
                    inst.port_positions[pname] = (px + shift_x, py)
            for group in model.groups:
                group.render_x += shift_x
            model.canvas_origin_x += shift_x
            # Expand content_right to accommodate the wider network area + output sidebar
            content_right = content_left + input_sw + MIN_NETWORK_WIDTH + output_sw
            # Reposition output sidebar to the new right edge
            if model.output_sidebar_rect:
                sx, sy, sw, sh = model.output_sidebar_rect
                model.output_sidebar_rect = (content_right - sw, sy, sw, sh)
                for ip in model.interface_ports:
                    if ip.direction == "output":
                        ip.render_x = content_right - sw
        if network_h < MIN_NETWORK_HEIGHT:
            extra = MIN_NETWORK_HEIGHT - network_h
            content_bottom += extra

        # Outer border rectangle — sidebars form the left/right edges
        border_x = content_left
        border_w = content_right - content_left

        # Header rectangle is at the top, full width
        header_x = border_x
        header_y = content_top - border_pad_v - HEADER_HEIGHT
        header_w = border_w
        header_h = HEADER_HEIGHT

        model.header_rect = (header_x, header_y, header_w, header_h)

        # Outer border encompasses header + content
        border_y = header_y
        border_h = (content_bottom + border_pad_v) - header_y

        model.outer_border_rect = (border_x, border_y, border_w, border_h)

        # Adjust sidebars to span from header separator to border bottom
        header_bottom = header_y + header_h
        sidebar_bottom = border_y + border_h
        if model.input_sidebar_rect:
            sx, sy, sw, sh = model.input_sidebar_rect
            model.input_sidebar_rect = (sx, header_bottom, sw, sidebar_bottom - header_bottom)
        if model.output_sidebar_rect:
            sx, sy, sw, sh = model.output_sidebar_rect
            model.output_sidebar_rect = (sx, header_bottom, sw, sidebar_bottom - header_bottom)

        # Reposition interface port labels relative to header_bottom so they
        # stay near the top of the sidebar regardless of border_pad_v.
        sidebar_row_h = 17
        label_top_pad = 35  # gap from header separator to first label
        inputs = [p for p in model.interface_ports if p.direction == "input"]
        outputs = [p for p in model.interface_ports if p.direction == "output"]
        for i, port in enumerate(inputs):
            port.render_y = header_bottom + label_top_pad + i * sidebar_row_h
        for i, port in enumerate(outputs):
            port.render_y = header_bottom + label_top_pad + i * sidebar_row_h


    def _instance_x_extent(self, inst: FBInstance) -> Tuple[float, float]:
        """Horizontal extent (left, right) of an instance including what is
        drawn outside the block body: the centered instance name (may be
        wider than the block) and the parameter value labels drawn
        right-aligned to the left of the input pins."""
        name_overhang = (inst.figure_width - inst.block_width) / 2
        left = inst.render_x - name_overhang
        right = inst.render_x + inst.block_width + name_overhang
        for _, value, is_default in _input_values(inst):
            display_value = _truncate_label(value, self.settings.max_value_label_size)
            # Matches _render_parameter_labels: text-anchor="end" at x=-3
            left = min(left, inst.render_x - 3 - self._measure_text(display_value, is_default))
        return left, right

    def fit_header_text(self, model: NetworkModel):
        """Shorten the header text so that it stays inside the frame."""
        available = model.header_rect[2] - 10
        lines = []
        for line in _comment_lines(model.comment):
            text = line
            while text and self._measure_text(text, bold=True) > available:
                text = text[:-1]
            lines.append(line if text == line else text[:-1] + "…")
        model.comment = "\n".join(lines)

    def _fit_border_to_content(self, model: NetworkModel):
        """Extend the frame where connections or labels would cross it.

        Nothing is moved. Composite and SubApp views only grow vertically and
        only when a line really crosses the frame, because their sidebars are
        tied to the left and right edges.
        """
        if not model.outer_border_rect or not model.instances:
            return
        system_view = model.root_type in self.SYSTEM_VIEWS
        xs, ys = [], []

        router = ConnectionRouter()
        instance_map = {inst.name: inst for inst in model.instances}
        interface_map = {ip.name: ip for ip in model.interface_ports}
        for conn in model.connections:
            for px, py in router.route(conn, model, instance_map, interface_map):
                xs.append(px)
                ys.append(py)

        for link in model.links:
            for px, py in link_curve(instance_map[link["source"]], instance_map[link["target"]], model.instances)[1]:
                xs.extend((px - LINK_WIDTH / 2, px + LINK_WIDTH / 2))
                ys.extend((py - LINK_WIDTH / 2, py + LINK_WIDTH / 2))

        if system_view:
            for inst in model.instances:
                xs.extend(self._instance_x_extent(inst))
                for name in inst.port_links:
                    if name in inst.port_positions:
                        px, _ = inst.port_positions[name]
                        xs.append(px - 20 if px == inst.render_x else px + 17)
        for g in model.groups:
            xs.extend((g.render_x, g.render_x + g.render_width))
            ys.extend((g.render_y, g.render_y + g.render_height))
        if not ys:
            ys = [inst.render_y for inst in model.instances]

        trigger = self.FRAME_CLEARANCE if system_view else 0
        x, y, w, h = model.outer_border_rect
        header_h = model.header_rect[3]
        left, right, top, bottom = x, x + w, y + header_h, y + h
        if min(ys) < top + trigger:
            top = min(ys) - self.FRAME_CLEARANCE
        if max(ys) > bottom - trigger:
            bottom = max(ys) + self.FRAME_CLEARANCE
        if system_view:
            left = min(left, min(xs) - self.FRAME_CLEARANCE)
            right = max(right, max(xs) + self.FRAME_CLEARANCE)

        model.header_rect = (left, top - header_h, right - left, header_h)
        model.outer_border_rect = (left, top - header_h, right - left, bottom - top + header_h)
        if model.input_sidebar_rect:
            sx, _, sw, _ = model.input_sidebar_rect
            model.input_sidebar_rect = (sx, top, sw, bottom - top)
        if model.output_sidebar_rect:
            sx, _, sw, _ = model.output_sidebar_rect
            model.output_sidebar_rect = (sx, top, sw, bottom - top)

    def get_diagram_bounds(self, model: NetworkModel) -> Tuple[float, float, float, float]:
        """Get the bounding box of the entire diagram (min_x, min_y, max_x, max_y)."""
        all_x = []
        all_y = []

        # Use the outer border if available (it encompasses everything)
        if model.outer_border_rect:
            bx, by, bw, bh = model.outer_border_rect
            return bx, by, bx + bw, by + bh

        for inst in model.instances:
            all_x.extend(self._instance_x_extent(inst))
            all_y.extend([inst.render_y - self.INSTANCE_LABEL_HEIGHT - 4, inst.render_y + inst.block_height])  # label above

        # Include sidebar rectangles in bounds
        if model.input_sidebar_rect:
            sx, sy, sw, sh = model.input_sidebar_rect
            all_x.extend([sx, sx + sw])
            all_y.extend([sy, sy + sh])
        if model.output_sidebar_rect:
            sx, sy, sw, sh = model.output_sidebar_rect
            all_x.extend([sx, sx + sw])
            all_y.extend([sy, sy + sh])

        if not all_x:
            return 0, 0, 100, 100

        return min(all_x), min(all_y), max(all_x), max(all_y)


# ===========================================================================
# Links
# ===========================================================================

# Data can flow between two blocks without a connection, by an address or a name. A band shows that: wide, pale and
# behind everything else, so that nobody takes it for a connection. Dashed lines are none either: in the 4diac IDE
# they are connections that cannot be fulfilled.
LINK_WIDTH = 12
LINK_ARROW = 16
LINK_COLOR = "#5B8DEF"
LINK_STEPS = 40


def link_curve(source: FBInstance, target: FBInstance, blocks: Sequence[FBInstance] = ()
               ) -> Tuple[str, List[Tuple[float, float]], Tuple[float, float], float]:
    """Return the course of a band: path data, points along it, its end and the tip of the arrow.

    Both ends are in the notches beside the type name: no pin, no parameter and no connection is there.
    Like a wire in Grasshopper it leaves and arrives level and swings between. To the right that is one Bezier curve.
    With the target below or behind, one curve would have kinks: there it is two halves. They meet halfway or, if blocks
    are in the way there, at another height: a band that is level with the notches of a block would seem to end in it.
    """
    y1, y2 = (i.render_y + (i.name_section_top + i.name_section_bottom) / 2 for i in (source, target))
    x1 = source.render_x + source.block_width - 9
    tip = target.render_x + 7
    x2 = tip - LINK_ARROW
    dx, down, dy = x2 - x1, -1 if y2 < y1 else 1, abs(y2 - y1)
    back = max(0, -dx)

    def halves(share: float, handles, angle: float) -> list:
        """share: part of the height that the first half takes; handles: at the end and in the middle of a half."""
        mx, my, cos, sin = (x1 + x2) / 2, y1 + (y2 - y1) * share, math.cos(angle), down * math.sin(angle)
        (outer1, inner1), (outer2, inner2) = handles(share * dy), handles((1 - share) * dy)
        return [[(x1, y1), (x1 + outer1, y1), (mx - inner1 * cos, my - inner1 * sin), (mx, my)],
                [(mx, my), (mx + inner2 * cos, my + inner2 * sin), (x2 - outer2, y2), (x2, y2)]]

    def points_of(curves: list) -> list:
        steps = LINK_STEPS // len(curves)
        return [(x1, y1)] + [curve_point(curve, n / steps) for curve in curves for n in range(1, steps + 1)]

    others = [b for b in blocks if b is not source and b is not target]

    def hits(curves: list) -> int:
        return sum(any(b.render_x < x < b.render_x + b.block_width and b.render_y - 20 < y < b.render_y + b.block_height + 6
                       for b in others) for x, y in points_of(curves))

    if dx >= max(100, dy / 4):
        bend = math.hypot(dx, dy) / 2
        curves = [[(x1, y1), (x1 + bend, y1), (x2 - bend, y2), (x2, y2)]]
    elif dy < 240 + 0.4 * back:
        # Nearly level: a loop on each side, steep in the middle. The numbers give wide bends at all distances.
        curves = halves(0.5, lambda _: (395 + 0.07 * back, 460 + 1.04 * back), 1.63)
    else:
        curves = min((halves(share, lambda height: (height * 2 / 3, height * 2 / 3 + 0.45 * back), math.pi)
                      for share in (0.5, 0.45, 0.55, 0.4, 0.6, 0.35, 0.65)), key=hits)
    path = f"M {x1:.1f},{y1:.1f}" + "".join(" C " + " ".join(f"{x:.1f},{y:.1f}" for x, y in c[1:]) for c in curves)
    return path, points_of(curves), (x2, y2), tip


def curve_point(points: List[Tuple[float, float]], t: float) -> Tuple[float, float]:
    weights = [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t ** 2 * (1 - t), t ** 3]
    return tuple(sum(w * p[axis] for w, p in zip(weights, points)) for axis in (0, 1))


# ===========================================================================
# Connection Router
# ===========================================================================

class ConnectionRouter:
    """Routes connections using Manhattan (orthogonal) paths with dx1/dx2/dy hints."""

    SCALE = NetworkLayoutEngine.SCALE  # Must match layout engine scale

    def __init__(self):
        pass

    def route(self, conn: Connection, model: NetworkModel,
              instance_map: Dict[str, FBInstance],
              interface_map: Dict[str, InterfacePort]) -> List[Tuple[float, float]]:
        """Compute the waypoints for a connection."""
        src_pos = self._resolve_endpoint(conn.source, instance_map, interface_map, is_source=True)
        dst_pos = self._resolve_endpoint(conn.destination, instance_map, interface_map, is_source=False)

        if src_pos is None or dst_pos is None:
            return []

        x1, y1 = src_pos
        x2, y2 = dst_pos

        # Check if source or destination is an interface port
        src_parts = _split_endpoint(conn.source)
        dst_parts = _split_endpoint(conn.destination)
        src_is_iface = len(src_parts) == 1 and src_parts[0] in interface_map
        dst_is_iface = len(dst_parts) == 1 and dst_parts[0] in interface_map

        # Interface-to-FB or FB-to-interface connections
        # For interface→FB: dx1 is the offset (in canvas units) from the
        # interface port's rendered position to the turn point.
        # For FB→interface: dx1 is a normal offset from the source FB port.
        if src_is_iface and not dst_is_iface:
            # Interface port (left sidebar) → FB input port
            dx1 = conn.dx1 * self.SCALE
            if abs(y1 - y2) < 1 and dx1 == 0:
                points = [(x1, y1), (x2, y2)]
            elif dx1 != 0:
                turn_x = x1 + dx1
                points = [(x1, y1), (turn_x, y1), (turn_x, y2), (x2, y2)]
            else:
                # No hint – place turn midway
                turn_x = (x1 + x2) / 2
                points = [(x1, y1), (turn_x, y1), (turn_x, y2), (x2, y2)]
            return self._simplify_points(points)

        if dst_is_iface and not src_is_iface:
            # FB output port → interface port (right sidebar)
            dx1 = conn.dx1 * self.SCALE
            if abs(y1 - y2) < 1 and dx1 == 0:
                points = [(x1, y1), (x2, y2)]
            elif dx1 != 0:
                turn_x = x1 + dx1
                points = [(x1, y1), (turn_x, y1), (turn_x, y2), (x2, y2)]
            else:
                turn_x = (x1 + x2) / 2
                points = [(x1, y1), (turn_x, y1), (turn_x, y2), (x2, y2)]
            return self._simplify_points(points)

        # Scale the routing hints — use proportional placement
        # dx1/dx2/dy are in canvas units; we scale them the same as positions
        dx1 = conn.dx1 * self.SCALE
        dx2 = conn.dx2 * self.SCALE
        dy = conn.dy * self.SCALE

        # Enforce minimum routing distances so lines remain visible
        MIN_ROUTE_DX = 30  # minimum horizontal detour in pixels
        MIN_ROUTE_DY = 20  # minimum vertical detour in pixels

        points = []

        if dy == 0:
            # Simple route: horizontal → vertical → horizontal (3 segments)
            if dx1 != 0:
                mid_x = x1 + dx1
                # Ensure mid_x is at least MIN_ROUTE_DX from source
                if abs(dx1) < MIN_ROUTE_DX:
                    mid_x = x1 + (MIN_ROUTE_DX if dx1 > 0 else -MIN_ROUTE_DX)
                points = [(x1, y1), (mid_x, y1), (mid_x, y2), (x2, y2)]
            else:
                # Direct: just go horizontal then vertical
                mid_x = (x1 + x2) / 2
                if abs(y1 - y2) < 1:
                    # Same height: straight line
                    points = [(x1, y1), (x2, y2)]
                else:
                    points = [(x1, y1), (mid_x, y1), (mid_x, y2), (x2, y2)]
        else:
            # U-turn / complex route with dy (5 or 6 segments)
            # dx1 = horizontal offset from SOURCE port to first vertical segment
            # dx2 = horizontal offset from DESTINATION port to second vertical segment
            # dy  = vertical offset from source to the horizontal crossover
            if dx2 != 0:
                # Full 5-segment U-turn route:
                #   src → right by dx1 → down/up by dy → left toward dest → down to dest → dest
                seg1_x = x1 + dx1                  # first vertical segment x
                seg_y  = y1 + dy                    # horizontal crossover y
                seg2_x = x2 - dx2                   # second vertical segment x (offset LEFT from dest)
                points = [(x1, y1), (seg1_x, y1), (seg1_x, seg_y),
                          (seg2_x, seg_y), (seg2_x, y2), (x2, y2)]
            else:
                # 3-segment with dy indicating vertical offset
                seg1_x = x1 + dx1
                seg_y = y1 + dy
                points = [(x1, y1), (seg1_x, y1), (seg1_x, seg_y),
                          (x2, seg_y), (x2, y2)]

        # Clean up: remove duplicate adjacent points and collinear points
        return self._simplify_points(points)

    def _resolve_endpoint(self, endpoint: str,
                          instance_map: Dict[str, FBInstance],
                          interface_map: Dict[str, InterfacePort],
                          is_source: bool) -> Optional[Tuple[float, float]]:
        """Resolve a connection endpoint to (x, y) coordinates."""
        parts = _split_endpoint(endpoint)
        if len(parts) == 2:
            fb_name, port_name = parts
            inst = instance_map.get(fb_name)
            if inst and port_name in inst.port_positions:
                return inst.port_positions[port_name]
            return None
        elif len(parts) == 1:
            # Interface port
            iport = interface_map.get(parts[0])
            if iport:
                return (iport.render_x, iport.render_y)
            return None
        return None

    def _simplify_points(self, points: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
        """Remove redundant points (duplicates and collinear)."""
        if len(points) < 2:
            return points

        result = [points[0]]
        for i in range(1, len(points)):
            if abs(points[i][0] - result[-1][0]) > 0.1 or abs(points[i][1] - result[-1][1]) > 0.1:
                result.append(points[i])

        # Remove collinear points
        if len(result) < 3:
            return result

        simplified = [result[0]]
        for i in range(1, len(result) - 1):
            x0, y0 = simplified[-1]
            x1, y1 = result[i]
            x2, y2 = result[i + 1]
            # Check if collinear
            if not (abs(x0 - x1) < 0.1 and abs(x1 - x2) < 0.1) and \
               not (abs(y0 - y1) < 0.1 and abs(y1 - y2) < 0.1):
                simplified.append(result[i])
        simplified.append(result[-1])

        return simplified


# ===========================================================================
# SVG Renderer
# ===========================================================================

class NetworkSVGRenderer:
    """Renders the network model as SVG."""

    # Fonts
    FONT_FAMILY = "'TGL 0-17_std', 'TGL 0-17', 'Times New Roman', Times, serif"
    FONT_FAMILY_ITALIC = "'TGL 0-16_std', 'TGL 0-16', 'Times New Roman', Times, serif"
    FONT_SIZE = 12

    FONT_FACE_STYLE = '''
  <style>
    @font-face {
      font-family: "TGL 0-17_std";
      src: local("TGL 0-17_std");
      font-style: normal;
      font-weight: normal;
    }
    @font-face {
      font-family: "TGL 0-17";
      src: local("TGL 0-17"), local("TGL 0-17 alt");
      font-style: normal;
      font-weight: normal;
    }
    @font-face {
      font-family: "TGL 0-16_std";
      src: local("TGL 0-16_std");
      font-style: normal;
      font-weight: normal;
    }
    @font-face {
      font-family: "TGL 0-16";
      src: local("TGL 0-16");
      font-style: normal;
      font-weight: normal;
    }
  </style>'''

    # Colors (from 4diac IDE)
    BLOCK_STROKE_COLOR = "#A0A0A0"
    EVENT_PORT_COLOR = "#63B31F"
    BOOL_PORT_COLOR = "#A3B08F"
    ANY_BIT_PORT_COLOR = "#82A3A9"
    ANY_INT_PORT_COLOR = "#18519E"
    ANY_REAL_PORT_COLOR = "#DBB418"
    STRING_PORT_COLOR = "#BD8663"
    DATA_PORT_COLOR = "#3366FF"
    ADAPTER_PORT_COLOR = "#845DAF"

    STRING_TYPES = {"STRING", "WSTRING", "ANY_STRING", "ANY_CHARS", "CHAR", "WCHAR"}
    INT_TYPES = {"INT", "UINT", "SINT", "USINT", "DINT", "UDINT", "LINT", "ULINT", "ANY_INT", "ANY_NUM"}
    REAL_TYPES = {"REAL", "LREAL", "ANY_REAL"}
    BIT_TYPES = {"BYTE", "WORD", "DWORD", "LWORD", "ANY_BIT"}

    # Layout – must match NetworkLayoutEngine constants
    PORT_ROW_HEIGHT = 17
    BLOCK_PADDING = 10
    NAME_SECTION_HEIGHT = 14  # notch height matching 4diac IDE
    TRIANGLE_WIDTH = 5
    TRIANGLE_HEIGHT = 10

    # Connection diagonal endpoint length
    CONN_DIAG_LEN = 4

    def __init__(self, show_shadow: bool = True, show_grid: bool = False, settings: BlockSizeSettings = None):
        self.show_shadow = show_shadow
        self.show_grid = show_grid
        self.settings = settings or BlockSizeSettings()

        # Font overrides shadow the class constants, so every f-string that
        # reads self.FONT_FAMILY / self.FONT_SIZE picks them up unchanged.
        if self.settings.font_size:
            self.FONT_SIZE = self.settings.font_size
        if self.settings.font:
            self.FONT_FAMILY = css_family_for_spec(self.settings.font, want_italic=False)
            if not self.settings.font_italic:
                self.FONT_FAMILY_ITALIC = self.FONT_FAMILY
        if self.settings.font_italic:
            self.FONT_FAMILY_ITALIC = css_family_for_spec(self.settings.font_italic,
                                                          want_italic=True)
        if self.settings.font or self.settings.font_italic:
            # The @font-face block only maps the TGL faces; drop it once TGL is
            # no longer referenced, or it misdirects the renderer.
            if "tgl" not in (self.FONT_FAMILY + self.FONT_FAMILY_ITALIC).lower():
                self.FONT_FACE_STYLE = ""

        # Load font for text measurement (same as layout engine)
        self._font = None
        self._font_italic = None
        self._init_fonts()

    def _open_font(self, path: str, index: int = 0):
        """Open a face for measurement at MEASURE_SUPERSAMPLE times nominal size."""
        return ImageFont.truetype(path, self.FONT_SIZE * MEASURE_SUPERSAMPLE, index=index)

    def _init_fonts(self):
        """Initialize fonts for text measurement."""
        if not PILLOW_AVAILABLE:
            return

        # An explicit font override wins - measure what will be rendered.
        size = self.FONT_SIZE * MEASURE_SUPERSAMPLE
        if self.settings.font:
            self._font = load_font_from_spec(self.settings.font, size, want_italic=False)
        if self.settings.font_italic:
            self._font_italic = load_font_from_spec(self.settings.font_italic, size,
                                                    want_italic=True)
        elif self.settings.font:
            self._font_italic = load_font_from_spec(self.settings.font, size,
                                                    want_italic=True) or self._font
        if self._font:
            if self._font_italic is None:
                self._font_italic = self._font
            return

        home = os.path.expanduser("~")
        script_dir = os.path.dirname(os.path.abspath(__file__))
        tgl_dir = os.path.join(script_dir, "tgl")
        font_candidates = [
            f"{home}/Library/Fonts/TGL 0-17.ttf",
            f"{home}/Library/Fonts/TGL 0-17_std.ttf",
            f"{home}/Library/Fonts/TGL 0-17 alt.ttf",
            f"{home}/Library/Fonts/TGL 0-17 alt_std.ttf",
            os.path.join(tgl_dir, "TGL 0-17.ttf"),
            os.path.join(tgl_dir, "TGL 0-17_std.ttf"),
            "/Library/Fonts/TGL 0-17.ttf",
            "/Library/Fonts/TGL 0-17 alt.ttf",
            "/Library/Fonts/Times New Roman.ttf",
            "/System/Library/Fonts/Times.ttc",
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman.ttf",
            "C:\\Windows\\Fonts\\times.ttf",
        ]
        italic_candidates = [
            f"{home}/Library/Fonts/TGL 0-16.ttf",
            f"{home}/Library/Fonts/TGL 0-16_std.ttf",
            os.path.join(tgl_dir, "TGL 0-16.ttf"),
            os.path.join(tgl_dir, "TGL 0-16_std.ttf"),
            "/Library/Fonts/TGL 0-16.ttf",
            "/Library/Fonts/Times New Roman Italic.ttf",
            "/System/Library/Fonts/Times.ttc",
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Italic.ttf",
            "C:\\Windows\\Fonts\\timesi.ttf",
        ]
        for fp in font_candidates:
            try:
                self._font = self._open_font(fp)
                break
            except:
                continue
        for fp in italic_candidates:
            try:
                self._font_italic = self._open_font(fp)
                break
            except:
                continue
        if self._font_italic is None and self._font is not None:
            self._font_italic = self._font

    def _measure_text(self, text: str, italic: bool = False) -> float:
        """Measure text width for layout calculations."""
        if PILLOW_AVAILABLE and self._font:
            font = self._font_italic if italic and self._font_italic else self._font
            # Advance width, not ink extent; fonts are opened supersampled.
            return font.getlength(text) / MEASURE_SUPERSAMPLE
        else:
            return len(text) * self.FONT_SIZE * 0.6

    def _get_port_color(self, port_type: str) -> str:
        t = port_type
        if t.startswith("ARRAY "):
            of_idx = t.rfind(" OF ")
            if of_idx >= 0:
                t = t[of_idx + 4:]
        if t == "BOOL":
            return self.BOOL_PORT_COLOR
        elif t in self.STRING_TYPES:
            return self.STRING_PORT_COLOR
        elif t in self.INT_TYPES:
            return self.ANY_INT_PORT_COLOR
        elif t in self.REAL_TYPES:
            return self.ANY_REAL_PORT_COLOR
        elif t in self.BIT_TYPES:
            return self.ANY_BIT_PORT_COLOR
        else:
            return self.DATA_PORT_COLOR

    ANY_TYPES = {"ANY", "ANY_ELEMENTARY", "ANY_MAGNITUDE", "ANY_NUM",
                 "ANY_REAL", "ANY_INT", "ANY_BIT", "ANY_STRING", "ANY_CHARS",
                 "ANY_DATE", "ANY_DURATION", "ANY_STRUCT"}

    # All primitive IEC 61499 types (non-struct)
    PRIMITIVE_TYPES = ({"BOOL", "Event", "TIME", "LTIME", "DATE", "LDATE",
                        "TIME_OF_DAY", "LTOD", "DATE_AND_TIME", "LDT"}
                       | STRING_TYPES | INT_TYPES | REAL_TYPES | BIT_TYPES | ANY_TYPES)

    @staticmethod
    def _lighter_color(hex_color: str) -> str:
        """Compute a lighter variant of a hex color (4diac HSL lightness * 1.667)."""
        hex_color = hex_color.lstrip("#")
        r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
        # RGB to HSL
        r1, g1, b1 = r / 255.0, g / 255.0, b / 255.0
        cmax, cmin = max(r1, g1, b1), min(r1, g1, b1)
        delta = cmax - cmin
        l = (cmax + cmin) / 2.0
        if delta == 0:
            h = s = 0.0
        else:
            s = delta / (1 - abs(2 * l - 1))
            if cmax == r1:
                h = 60 * (((g1 - b1) / delta) % 6)
            elif cmax == g1:
                h = 60 * ((b1 - r1) / delta + 2)
            else:
                h = 60 * ((r1 - g1) / delta + 4)
        # Increase lightness by factor 1.667 (matching 4diac's 1/0.6),
        # capped at 0.9 to avoid pure white inner lines in SVG
        l = min(0.9, l * (1.0 / 0.6))
        # HSL to RGB
        c = (1 - abs(2 * l - 1)) * s
        x = c * (1 - abs((h / 60) % 2 - 1))
        m = l - c / 2
        if h < 60:
            r1, g1, b1 = c, x, 0
        elif h < 120:
            r1, g1, b1 = x, c, 0
        elif h < 180:
            r1, g1, b1 = 0, c, x
        elif h < 240:
            r1, g1, b1 = 0, x, c
        elif h < 300:
            r1, g1, b1 = x, 0, c
        else:
            r1, g1, b1 = c, 0, x
        # Round half up like Math.round in the JavaScript version
        ro = min(255, int((r1 + m) * 255 + 0.5))
        go = min(255, int((g1 + m) * 255 + 0.5))
        bo = min(255, int((b1 + m) * 255 + 0.5))
        return f"#{ro:02X}{go:02X}{bo:02X}"

    def _is_struct_type(self, port_type: str) -> bool:
        """Check if a port type is a structured (non-primitive) type."""
        if not port_type:
            return False
        return port_type not in self.PRIMITIVE_TYPES

    def _is_double_line_connection(self, conn: Connection, model: NetworkModel,
                                    instance_map: Dict[str, FBInstance]) -> bool:
        """Check if a connection should be rendered as a double-line (adapter or struct)."""
        if conn.conn_type == "adapter":
            return True
        if conn.conn_type == "data":
            src_type = self._resolve_port_type(conn.source, model, instance_map)
            if self._is_struct_type(src_type):
                return True
            dst_type = self._resolve_port_type(conn.destination, model, instance_map)
            if self._is_struct_type(dst_type):
                return True
        return False

    def _resolve_port_type(self, endpoint: str, model: NetworkModel,
                           instance_map: Dict[str, FBInstance]) -> str:
        """Resolve the data type of a connection endpoint (source or destination)."""
        parts = _split_endpoint(endpoint)
        if len(parts) == 2:
            fb_name, port_name = parts
            inst = instance_map.get(fb_name)
            if inst:
                for p in inst.data_outputs + inst.data_inputs:
                    if p.name == port_name:
                        return p.port_type
        elif len(parts) == 1:
            for ip in model.interface_ports:
                if ip.name == parts[0]:
                    return ip.port_type
        return ""

    def _get_connection_color(self, conn: Connection, model: NetworkModel,
                               instance_map: Dict[str, FBInstance]) -> str:
        """Determine the color for a connection.

        For data connections, prefer the source port type.  If the source
        type is generic (ANY, ANY_*), fall back to the destination type so
        that the connection uses the concrete colour.
        """
        if conn.conn_type == "event":
            return self.EVENT_PORT_COLOR
        elif conn.conn_type == "adapter":
            return self.ADAPTER_PORT_COLOR
        else:
            src_type = self._resolve_port_type(conn.source, model, instance_map)
            if src_type and src_type not in self.ANY_TYPES:
                return self._get_port_color(src_type)
            # Source is generic/unknown — try destination type
            dst_type = self._resolve_port_type(conn.destination, model, instance_map)
            if dst_type and dst_type not in self.ANY_TYPES:
                return self._get_port_color(dst_type)
            # Both generic — use source color if available, else fallback
            if src_type:
                return self._get_port_color(src_type)
            return self.DATA_PORT_COLOR

    def render(self, model: NetworkModel, layout: NetworkLayoutEngine) -> str:
        """Render the complete network as SVG."""
        parts = []

        # Build lookup maps
        instance_map = {inst.name: inst for inst in model.instances}
        interface_map = {ip.name: ip for ip in model.interface_ports}

        # Get diagram bounds
        min_x, min_y, max_x, max_y = layout.get_diagram_bounds(model)
        # The values of the instance stand left of the frame.
        values = model.interface_values if model.input_sidebar_rect else []
        min_x = min([min_x] + [model.input_sidebar_rect[0] - 3 - self._measure_text(
            _truncate_label(value, self.settings.max_value_label_size)) for _, value, _ in values])
        padding = 7
        vb_x = min_x - padding
        vb_y = min_y - padding
        vb_w = (max_x - min_x) + padding * 2
        vb_h = (max_y - min_y) + padding * 2

        # SVG header
        parts.append(self._svg_header(vb_x, vb_y, vb_w, vb_h))

        # White background
        parts.append(f'  <rect x="{vb_x:.1f}" y="{vb_y:.1f}" width="{vb_w:.1f}" height="{vb_h:.1f}" fill="white"/>')

        # Grid settings (pattern rendered later once content area is known)
        _grid_minor = 100 * layout.SCALE if self.show_grid else 0
        _grid_major = _grid_minor * 5
        _grid_super = _grid_minor * 10

        # Render outer border
        if model.outer_border_rect:
            bx, by, bw, bh = model.outer_border_rect
            parts.append(f'  <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}"'
                        f' fill="none" stroke="{self.BLOCK_STROKE_COLOR}" stroke-width="2"/>')

        # Render header section
        if model.header_rect:
            hx, hy, hw, hh = model.header_rect
            # Header background
            parts.append(f'  <rect x="{hx:.1f}" y="{hy:.1f}" width="{hw:.1f}" height="{hh:.1f}"'
                        f' fill="white" stroke="none"/>')
            # Header separator line (at bottom of header, inside the header area)
            sep_y = hy + hh - 0.5
            parts.append(f'  <line x1="{hx:.1f}" y1="{sep_y:.1f}" x2="{hx + hw:.1f}" y2="{sep_y:.1f}"'
                        f' stroke="{self.BLOCK_STROKE_COLOR}" stroke-width="1"/>')
            # Comment text
            if model.comment:
                text_x = hx + 5
                lines = _comment_lines(model.comment)
                line_h = self.FONT_SIZE * COMMENT_LINE_HEIGHT_FACTOR
                # Vertically centered block of lines; a single line sits at the center as before
                first_y = hy + hh / 2 - (len(lines) - 1) * line_h / 2 + self.FONT_SIZE * 0.35
                for n, line in enumerate(lines):
                    # Escape XML entities in comment
                    comment_text = (line
                        .replace("&", "&amp;")
                        .replace("<", "&lt;")
                        .replace(">", "&gt;")
                        .replace('"', "&quot;"))
                    parts.append(f'  <text x="{text_x:.1f}" y="{first_y + n * line_h:.1f}"'
                                f' font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"'
                                f' font-weight="bold" fill="#333333">{comment_text}</text>')

        # Render sidebar backgrounds (behind everything else)
        parts.append('  <g id="sidebars">')
        if model.input_sidebar_rect:
            sx, sy, sw, sh = model.input_sidebar_rect
            parts.append(f'    <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" height="{sh:.1f}"'
                        f' fill="#EEF5FF" stroke="none"/>')
            # Vertical separator at right edge of input sidebar
            sep_x = sx + sw
            parts.append(f'    <line x1="{sep_x:.1f}" y1="{sy:.1f}" x2="{sep_x:.1f}" y2="{sy + sh:.1f}"'
                        f' stroke="{self.BLOCK_STROKE_COLOR}" stroke-width="0.5"/>')
        if model.output_sidebar_rect:
            sx, sy, sw, sh = model.output_sidebar_rect
            parts.append(f'    <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" height="{sh:.1f}"'
                        f' fill="#EEF5FF" stroke="none"/>')
            # Vertical separator at left edge of output sidebar
            parts.append(f'    <line x1="{sx:.1f}" y1="{sy:.1f}" x2="{sx:.1f}" y2="{sy + sh:.1f}"'
                        f' stroke="{self.BLOCK_STROKE_COLOR}" stroke-width="0.5"/>')
        parts.append('  </g>')

        # Render grid in the network content area (after header/sidebars)
        if self.show_grid:
            # Compute content area: outer border minus header and sidebars
            if model.outer_border_rect:
                gx, gy, gw, gh = model.outer_border_rect
                if model.header_rect:
                    _, _, _, hh = model.header_rect
                    gy = gy + hh
                    gh = gh - hh
                if model.input_sidebar_rect:
                    _, _, isw, _ = model.input_sidebar_rect
                    gx = gx + isw
                    gw = gw - isw
                if model.output_sidebar_rect:
                    _, _, osw, _ = model.output_sidebar_rect
                    gw = gw - osw
            else:
                gx, gy, gw, gh = vb_x, vb_y, vb_w, vb_h
            # Pattern origin aligned to content area top-left
            # Tile = 10 minor cells; minor=dotted, every 5th=dashed, every 10th=thicker dashed
            # Grid offsets: 10th horizontal line at 7th position, 10th vertical line at 2nd
            _h_off = 1  # horizontal (y) offset for the 10th-line
            _v_off = 7  # vertical (x) offset for the 10th-line
            parts.append(f'  <defs>')
            parts.append(f'    <pattern id="grid" x="{gx:.1f}" y="{gy:.1f}" width="{_grid_super:.2f}" height="{_grid_super:.2f}" patternUnits="userSpaceOnUse">')
            for i in range(10):
                pos = i * _grid_minor
                # Horizontal lines (y positions) — offset by _h_off
                grid_idx_h = (i - _h_off) % 10
                if grid_idx_h == 0:
                    parts.append(f'      <line x1="0" y1="{pos:.2f}" x2="{_grid_super:.2f}" y2="{pos:.2f}" stroke="#C0C0C0" stroke-width="1.5" stroke-dasharray="6,3"/>')
                elif grid_idx_h == 5:
                    parts.append(f'      <line x1="0" y1="{pos:.2f}" x2="{_grid_super:.2f}" y2="{pos:.2f}" stroke="#C0C0C0" stroke-width="1" stroke-dasharray="4,3"/>')
                else:
                    parts.append(f'      <line x1="0" y1="{pos:.2f}" x2="{_grid_super:.2f}" y2="{pos:.2f}" stroke="#C0C0C0" stroke-width="0.5" stroke-dasharray="1,3"/>')
                # Vertical lines (x positions) — offset by _v_off
                grid_idx_v = (i - _v_off) % 10
                if grid_idx_v == 0:
                    parts.append(f'      <line x1="{pos:.2f}" y1="0" x2="{pos:.2f}" y2="{_grid_super:.2f}" stroke="#C0C0C0" stroke-width="1.5" stroke-dasharray="6,3"/>')
                elif grid_idx_v == 5:
                    parts.append(f'      <line x1="{pos:.2f}" y1="0" x2="{pos:.2f}" y2="{_grid_super:.2f}" stroke="#C0C0C0" stroke-width="1" stroke-dasharray="4,3"/>')
                else:
                    parts.append(f'      <line x1="{pos:.2f}" y1="0" x2="{pos:.2f}" y2="{_grid_super:.2f}" stroke="#C0C0C0" stroke-width="0.5" stroke-dasharray="1,3"/>')
            parts.append(f'    </pattern>')
            parts.append(f'  </defs>')
            parts.append(f'  <rect x="{gx:.1f}" y="{gy:.1f}" width="{gw:.1f}" height="{gh:.1f}" fill="url(#grid)"/>')

        # Assign interface indices for staggered routing of interface connections
        left_idx = 0
        right_idx = 0
        for conn in model.connections:
            src_parts = _split_endpoint(conn.source)
            dst_parts = _split_endpoint(conn.destination)
            if len(src_parts) == 1 and src_parts[0] in interface_map:
                conn._iface_index = left_idx
                left_idx += 1
            elif len(dst_parts) == 1 and dst_parts[0] in interface_map:
                conn._iface_index = right_idx
                right_idx += 1

        if model.groups:
            parts.append(self._render_groups(model))

        if model.links:
            parts.append(self._render_links(model, instance_map))

        # Render connections first (behind blocks)
        router = ConnectionRouter()
        parts.append('  <g id="connections">')
        for conn in model.connections:
            waypoints = router.route(conn, model, instance_map, interface_map)
            if waypoints:
                color = self._get_connection_color(conn, model, instance_map)
                double = self._is_double_line_connection(conn, model, instance_map)
                attributes, title = _ends_of(conn.source, conn.destination)
                parts.append(f'    <g {attributes}>{title}')
                parts.append(self._render_connection(waypoints, color, double_line=double))
                parts.append('    </g>')
        parts.append('  </g>')

        # Render interface ports
        parts.append('  <g id="interface_ports">')
        for ip in model.interface_ports:
            parts.append(self._port_group(ip, self._render_interface_port(ip, model)))
        parts.append('  </g>')
        if values:
            parts.append('  <g id="interface_values">')
            for name, value, is_default in values:
                parts.append(self._render_value(value, is_default, model.input_sidebar_rect[0] - 3, interface_map[name].render_y))
            parts.append('  </g>')

        # Render FB instance blocks (on top of connections)
        parts.append('  <g id="instances">')
        for inst in model.instances:
            parts.append(self._render_instance(inst))
        parts.append('  </g>')

        if any(link.get("label") for link in model.links):
            parts.append(self._render_link_labels(model, layout, instance_map))

        if model.extra_svg:
            parts.append(model.extra_svg)

        parts.append('</svg>')
        return "\n".join(parts)

    def _svg_header(self, vb_x: float, vb_y: float, vb_w: float, vb_h: float) -> str:
        shadow_defs = ""
        if self.show_shadow:
            shadow_defs = '''
  <defs>
    <filter id="dropShadow" x="-20%" y="-20%" width="140%" height="140%">
      <feGaussianBlur in="SourceAlpha" stdDeviation="3" result="blur"/>
      <feOffset in="blur" dx="1" dy="1" result="offsetBlur"/>
      <feFlood flood-color="#000000" flood-opacity="0.5" result="shadowColor"/>
      <feComposite in="shadowColor" in2="offsetBlur" operator="in" result="shadow"/>
      <feMerge>
        <feMergeNode in="shadow"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>'''

        return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg"
     viewBox="{vb_x:.1f} {vb_y:.1f} {vb_w:.1f} {vb_h:.1f}"
     width="{vb_w:.0f}" height="{vb_h:.0f}">{self.FONT_FACE_STYLE}{shadow_defs}'''

    # ----- Groups -----

    def _render_groups(self, model: NetworkModel) -> str:
        """Like GroupFigure of the 4diac IDE: a tab with the name on top of the area, below it the comment over a line.

        The measures are those of the figure at the line height of the canvas, 15 pixels.
        """
        r = 3
        filter_attr = ' filter="url(#dropShadow)"' if self.show_shadow else ''
        parts = ['  <g id="groups">']
        for group in model.groups:
            lines = _comment_lines(group.comment)
            w, h = max(group.render_width - 5, 2 * r), max(group.render_height - 7, 20)
            tab = min(group.name_width, w)
            # A tab nearly as wide as the area has no room for the corner beside it.
            shoulder = (f"L {tab:.1f} 13" if tab > w - r else
                        f"L {tab:.1f} 12 L {w - r:.1f} 12 A {r} {r} 0 0 1 {w:.1f} {12 + r}")
            outline = (f"M {r} 0 L {tab - r:.1f} 0 A {r} {r} 0 0 1 {tab:.1f} {r} {shoulder}"
                       f" L {w:.1f} {h - r:.1f} A {r} {r} 0 0 1 {w - r:.1f} {h:.1f}"
                       f" L {r} {h:.1f} A {r} {r} 0 0 1 0 {h - r:.1f} L 0 {r} A {r} {r} 0 0 1 {r} 0 Z")

            def text(content: str, y: float, weight: str) -> str:
                return (f'      <text x="5" y="{y:.1f}" font-family="{self.FONT_FAMILY}"'
                        f' font-size="{self.FONT_SIZE}"{weight} fill="#000000">{_xml_escape(content)}</text>')

            line_y = 12 + 7.5 + 15 * max(len(lines), 1)
            parts.append(f'    <g id="group_{_xml_escape(group.name)}"'
                         f' transform="translate({group.render_x + 2:.1f}, {group.render_y + 2:.1f})">')
            parts.append(f'      <path d="{outline}" fill="#FFFFFF" stroke="{self.BLOCK_STROKE_COLOR}" stroke-width="1"{filter_attr}/>')
            parts.append(text(group.name, 10.5, ' font-weight="bold"'))
            for n, line in enumerate(lines):
                parts.append(text(line, 12 + 7.5 + 15 * n + 11, ""))
            parts.append(f'      <line x1="5" y1="{line_y:.1f}" x2="{w - 5:.1f}" y2="{line_y:.1f}" stroke="#333333" stroke-width="1"/>')
            parts.append('    </g>')
        parts.append('  </g>')
        return "\n".join(parts)

    # ----- Links -----

    def _render_links(self, model: NetworkModel, instance_map: dict) -> str:
        """The colors come from the caller and are the same in every theme."""
        parts = ['  <g id="links">']
        for link in model.links:
            path, _, (x, y), tip = link_curve(instance_map[link["source"]], instance_map[link["target"]], model.instances)
            color = _xml_escape(link.get("color") or LINK_COLOR)
            attributes, title = _ends_of(link["source"], link["target"], link.get("label") or "")
            parts.append(f'    <g {attributes}>{title}')
            parts.append(f'    <path d="{path}" fill="none" stroke="{color}" stroke-width="{LINK_WIDTH}" stroke-opacity="0.3" data-theme="fixed"/>')
            parts.append(f'    <polygon points="{x:.1f},{y - 8:.1f} {tip:.1f},{y:.1f} {x:.1f},{y + 8:.1f}" fill="{color}" fill-opacity="0.6" data-theme="fixed"/>')
            parts.append('    </g>')
        parts.append('  </g>')
        return "\n".join(parts)

    def _render_link_labels(self, model: NetworkModel, layout: NetworkLayoutEngine, instance_map: dict) -> str:
        """On top, each at the first place along its band that is free of blocks and other labels."""
        taken = []
        for inst in model.instances:
            left, right = layout._instance_x_extent(inst)
            taken.append((left, inst.render_y - layout.INSTANCE_LABEL_HEIGHT, right, inst.render_y + inst.block_height))
        parts = ['  <g id="link_labels">']
        for link in model.links:
            if not link.get("label"):
                continue
            _, points, _, _ = link_curve(instance_map[link["source"]], instance_map[link["target"]], model.instances)
            half = self._measure_text(link["label"]) / 2 + 3
            boxes = [(x - half, y - 9, x + half, y + 9)
                     for x, y in (points[round(t * LINK_STEPS)] for t in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8))]
            box = next((b for b in boxes if not any(b[0] < o[2] and b[2] > o[0] and b[1] < o[3] and b[3] > o[1]
                                                    for o in taken)), boxes[0])
            taken.append(box)
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + self.FONT_SIZE * 0.35
            attributes, _ = _ends_of(link["source"], link["target"])
            parts.append(f'    <text {attributes} x="{x:.1f}" y="{y:.1f}" font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}" fill="#333333" stroke="white" stroke-width="4" paint-order="stroke" text-anchor="middle">{_xml_escape(link["label"])}</text>')
        parts.append('  </g>')
        return "\n".join(parts)

    # ----- Instance Block Rendering -----

    def _render_instance(self, inst: FBInstance) -> str:
        """Render a complete FB instance block."""
        parts = []
        x = inst.render_x
        y = inst.render_y

        element_id = _xml_escape(inst.name.replace("/", "."))
        parts.append(f'    <g id="fb_{element_id}" data-type="{_xml_escape(inst.type_name)}" transform="translate({x:.1f}, {y:.1f})">')

        # Block outline
        parts.append(self._render_block_outline(inst))
        if inst.mapping_color:
            parts.append(self._render_mapping_bar(inst))

        # Name section
        parts.append(self._render_name_section(inst))

        # Event ports
        parts.append(self._render_event_ports(inst))

        # Data ports
        parts.append(self._render_data_ports(inst))

        # Parameter value labels (literals on input ports)
        parts.append(self._render_parameter_labels(inst))

        # Adapter ports
        parts.append(self._render_adapter_ports(inst))

        # Instance name above the block
        parts.append(self._render_instance_label(inst))
        if inst.is_type_fb:
            parts.append(self._render_lock(inst))
        for port_name, targets in inst.port_links.items():
            parts.append(self._render_port_link(inst, port_name, targets))

        parts.append('    </g>')
        return "\n".join(parts)

    def _render_block_outline(self, inst: FBInstance) -> str:
        notch = 9   # 4diac FB_NOTCH_INSET = 9
        r = 3       # 4diac CORNER_DIM = 6 (diameter), radius = 3
        et = inst.event_section_height
        nb = inst.name_section_bottom
        w = inst.block_width
        h = inst.block_height

        path_d = f"""M {r} 0
            L {w - r} 0
            A {r} {r} 0 0 1 {w} {r}
            L {w} {et - r}
            A {r} {r} 0 0 1 {w - r} {et}
            L {w - notch} {et}
            L {w - notch} {nb}
            L {w - r} {nb}
            A {r} {r} 0 0 1 {w} {nb + r}
            L {w} {h - r}
            A {r} {r} 0 0 1 {w - r} {h}
            L {r} {h}
            A {r} {r} 0 0 1 0 {h - r}
            L 0 {nb + r}
            A {r} {r} 0 0 1 {r} {nb}
            L {notch} {nb}
            L {notch} {et}
            L {r} {et}
            A {r} {r} 0 0 1 0 {et - r}
            L 0 {r}
            A {r} {r} 0 0 1 {r} 0
            Z"""

        filter_attr = ' filter="url(#dropShadow)"' if self.show_shadow else ''

        return f'''      <path d="{path_d}"
            fill="#FFFFFF" stroke="{self.BLOCK_STROKE_COLOR}" stroke-width="1.5"
            stroke-linejoin="round"{filter_attr}/>'''

    def _icon_letter_width(self, letter: str, size: int) -> float:
        """Advance width of a type icon letter; measured when another font is configured."""
        if "tgl" in self.FONT_FAMILY.lower():
            return ICON_LETTER_WIDTHS[letter] * size
        return self._measure_text(letter) * size / self.FONT_SIZE

    def _render_name_section(self, inst: FBInstance) -> str:
        """Render name section with icon and type name only (instance name is above the block)."""
        center_y = inst.name_section_top + self.NAME_SECTION_HEIGHT / 2
        w = inst.block_width

        # Short type name (after last ::), truncated per settings
        local_type = inst.type_name.split("::")[-1]
        short_type = _truncate_label(local_type, self.settings.max_type_label_size)

        # FB type icon letter
        if inst.fb_type == "Adapter":
            icon_letter = "A"
        elif inst.fb_type == "BasicFB":
            icon_letter = "B"
        elif inst.fb_type == "CompositeFB":
            icon_letter = "C"
        elif inst.fb_type == "ServiceInterfaceFB":
            icon_letter = "Si"
        elif inst.fb_type == "SubApp":
            icon_letter = "S"  # Will use graphic instead
        else:
            icon_letter = "B"

        # Icon dimensions (4diac standard SWT icon 16x16)
        icon_w = 16
        icon_h = 16
        icon_notch_depth = 1.5
        icon_r = 1

        # Calculate content width to center icon + type name between notches
        notch = 9              # 4diac FB_NOTCH_INSET = 9
        gap_icon_text = 2      # 4diac setIconTextGap(2)
        type_width = self._measure_text(short_type, italic=True)
        total_content_width = icon_w + gap_icon_text + type_width
        # Center within the area between the two notch indents
        content_start_x = notch + ((w - 2 * notch) - total_content_width) / 2

        # Icon position (centered together with type name)
        icon_x = content_start_x
        icon_y = center_y - icon_h / 2

        icon_notch_top = icon_y + icon_h / 4
        icon_notch_bottom = icon_notch_top + icon_h / 6

        icon_path = f"""M {icon_x + icon_r} {icon_y}
            L {icon_x + icon_w - icon_r} {icon_y}
            A {icon_r} {icon_r} 0 0 1 {icon_x + icon_w} {icon_y + icon_r}
            L {icon_x + icon_w} {icon_notch_top}
            L {icon_x + icon_w - icon_notch_depth} {icon_notch_top}
            L {icon_x + icon_w - icon_notch_depth} {icon_notch_bottom}
            L {icon_x + icon_w} {icon_notch_bottom}
            L {icon_x + icon_w} {icon_y + icon_h - icon_r}
            A {icon_r} {icon_r} 0 0 1 {icon_x + icon_w - icon_r} {icon_y + icon_h}
            L {icon_x + icon_r} {icon_y + icon_h}
            A {icon_r} {icon_r} 0 0 1 {icon_x} {icon_y + icon_h - icon_r}
            L {icon_x} {icon_notch_bottom}
            L {icon_x + icon_notch_depth} {icon_notch_bottom}
            L {icon_x + icon_notch_depth} {icon_notch_top}
            L {icon_x} {icon_notch_top}
            L {icon_x} {icon_y + icon_r}
            A {icon_r} {icon_r} 0 0 1 {icon_x + icon_r} {icon_y}
            Z"""

        # Icon content
        if inst.fb_type == "SubApp":
            # SubApp icon: two mini FBs connected
            mini_w = 5.5
            mini_h = 7
            gap = 3
            pair_w = mini_w * 2 + gap
            pair_x = icon_x + (icon_w - pair_w) / 2
            pair_y = icon_y + icon_h - mini_h - 1.5

            left_path = self._mini_fb_path(pair_x, pair_y, mini_w, mini_h)
            right_path = self._mini_fb_path(pair_x + mini_w + gap, pair_y, mini_w, mini_h)

            conn_x1 = pair_x + mini_w
            conn_x2 = pair_x + mini_w + gap
            event_conn_y = pair_y + mini_h * 0.12
            data_conn_y = pair_y + mini_h * 0.7

            icon_content = f'''
      <path d="{left_path}" fill="#1565C0" stroke="none"/>
      <path d="{right_path}" fill="#1565C0" stroke="none"/>
      <line x1="{conn_x1}" y1="{event_conn_y}" x2="{conn_x2}" y2="{event_conn_y}"
            stroke="#3DA015" stroke-width="1.2"/>
      <line x1="{conn_x1}" y1="{data_conn_y}" x2="{conn_x2}" y2="{data_conn_y}"
            stroke="#FF0000" stroke-width="1.2"/>'''
        else:
            icon_content = f'''
      <text x="{icon_x + (icon_w - self._icon_letter_width(icon_letter, 10)) / 2:.2f}" y="{center_y + 4}"
            font-family="{self.FONT_FAMILY}" font-size="10" font-weight="bold"
            fill="#000000" data-theme="fixed">{icon_letter}</text>'''

        # Type name text position (after icon)
        text_x = icon_x + icon_w + gap_icon_text

        return f'''      <!-- Name Section -->
      <path d="{icon_path}"
            fill="#87CEEB" stroke="#1565C0" stroke-width="1"/>{icon_content}
      <text x="{text_x}" y="{center_y + 4}"
            font-family="{self.FONT_FAMILY_ITALIC}" font-size="{self.FONT_SIZE}"
            fill="#000000">{_short_text(local_type, self.settings.max_type_label_size, inst.type_name)}</text>'''

    @staticmethod
    def _mini_fb_path(x: float, y: float, w: float, h: float) -> str:
        nd = w * 0.15
        nh = h / 6
        nt = y + h / 4
        nb = nt + nh
        r = 0.5
        return (
            f"M {x + r} {y}"
            f" L {x + w - r} {y}"
            f" A {r} {r} 0 0 1 {x + w} {y + r}"
            f" L {x + w} {nt}"
            f" L {x + w - nd} {nt}"
            f" L {x + w - nd} {nb}"
            f" L {x + w} {nb}"
            f" L {x + w} {y + h - r}"
            f" A {r} {r} 0 0 1 {x + w - r} {y + h}"
            f" L {x + r} {y + h}"
            f" A {r} {r} 0 0 1 {x} {y + h - r}"
            f" L {x} {nb}"
            f" L {x + nd} {nb}"
            f" L {x + nd} {nt}"
            f" L {x} {nt}"
            f" L {x} {y + r}"
            f" A {r} {r} 0 0 1 {x + r} {y}"
            f" Z"
        )

    def _render_instance_label(self, inst: FBInstance) -> str:
        """Render the instance name label above the block."""
        # Instance name centered above the block, slightly above the top edge
        label_x = inst.block_width / 2
        label_y = -5  # Above the block top edge

        return f'''      <!-- Instance Name -->
      <text x="{label_x}" y="{label_y}"
            font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
            fill="#000000" text-anchor="middle">{_xml_escape(inst.label)}</text>'''

    def _render_mapping_bar(self, inst: FBInstance) -> str:
        """Bar in the device color along the bottom edge of a mapped block."""
        i, r = 0.75, 2.25  # stay inside the 1.5px block outline
        top = inst.block_height - 7
        right, bottom = inst.block_width - i, inst.block_height - i
        return (f'      <path class="mapping-bar" d="M {i} {top:.1f} L {right:.2f} {top:.1f}'
                f' L {right:.2f} {bottom - r:.2f} A {r} {r} 0 0 1 {right - r:.2f} {bottom:.2f}'
                f' L {i + r} {bottom:.2f} A {r} {r} 0 0 1 {i} {bottom - r:.2f} Z"'
                f' fill="{inst.mapping_color}" data-theme="fixed"/>')

    def _render_lock(self, inst: FBInstance) -> str:
        """Lock left of the instance name: the FB belongs to the resource type."""
        x = inst.block_width / 2 - self._measure_text(inst.label) / 2 - 12
        return (f'      <g class="type-lock" transform="translate({x:.1f}, -15)">'
                f'<path d="M 2 5 V 3.5 A 2.5 2.5 0 0 1 7 3.5 V 5" fill="none" stroke="#8A8A8A" stroke-width="1.3"/>'
                f'<rect x="0.5" y="5" width="8" height="6" rx="1" fill="#E3B341" stroke="#9A7420" stroke-width="0.7"/></g>')

    def _render_port_link(self, inst: FBInstance, port_name: str, targets: List[str]) -> str:
        """Chain icon at a port whose connection leads to another resource."""
        if port_name not in inst.port_positions:
            return ""
        px, py = inst.port_positions[port_name]
        x = -20 if px == inst.render_x else inst.block_width + 1
        y = py - inst.render_y - 8
        title = _xml_escape("\n".join(targets))
        return (f'      <g class="port-link" transform="translate({x:.1f}, {y:.1f})"><title>{title}</title>'
                f'<rect width="16" height="16" fill="#FFFFFF" fill-opacity="0"/>'
                f'<g fill="none" stroke="#4A6FA5" stroke-width="1.6">'
                f'<rect x="1.5" y="5.5" width="7.5" height="5" rx="2.5"/>'
                f'<rect x="7" y="5.5" width="7.5" height="5" rx="2.5"/></g></g>')

    def _render_event_ports(self, inst: FBInstance) -> str:
        parts = []

        # Event inputs (left side) – centered in each row
        y = 2 + self.PORT_ROW_HEIGHT / 2  # 2px top padding
        for port in inst.event_inputs:
            parts.append(self._port_group(port, self._render_port_left(port, y, self.EVENT_PORT_COLOR, is_event=True)))
            y += self.PORT_ROW_HEIGHT

        # Event outputs (right side)
        y = 2 + self.PORT_ROW_HEIGHT / 2  # 2px top padding
        for port in inst.event_outputs:
            parts.append(self._port_group(port, self._render_port_right(port, y, inst.block_width, self.EVENT_PORT_COLOR, is_event=True)))
            y += self.PORT_ROW_HEIGHT

        return "\n".join(parts)

    def _render_data_ports(self, inst: FBInstance) -> str:
        parts = []
        base_y = inst.name_section_bottom

        # Data inputs (left side)
        y = base_y + 1 + self.PORT_ROW_HEIGHT / 2  # 1px top padding
        for port in inst.data_inputs:
            color = self._get_port_color(port.port_type)
            parts.append(self._port_group(port, self._render_port_left(port, y, color)))
            y += self.PORT_ROW_HEIGHT

        # Data outputs (right side)
        y = base_y + 1 + self.PORT_ROW_HEIGHT / 2  # 1px top padding
        for port in inst.data_outputs:
            color = self._get_port_color(port.port_type)
            parts.append(self._port_group(port, self._render_port_right(port, y, inst.block_width, color)))
            y += self.PORT_ROW_HEIGHT

        return "\n".join(parts)

    def _render_parameter_labels(self, inst: FBInstance) -> str:
        """Render the values on input ports: set ones upright, defaults gray and italic like in the 4diac IDE."""
        values = _input_values(inst)
        if not values:
            return ""

        parts = []

        # Build port name → local y lookup for all input ports
        port_y_map: Dict[str, float] = {}
        # Event inputs
        y = 2 + self.PORT_ROW_HEIGHT / 2  # 2px top padding
        for port in inst.event_inputs:
            port_y_map[port.name] = y
            y += self.PORT_ROW_HEIGHT
        # Data inputs
        y = inst.name_section_bottom + 1 + self.PORT_ROW_HEIGHT / 2  # 1px top padding
        for port in inst.data_inputs:
            port_y_map[port.name] = y
            y += self.PORT_ROW_HEIGHT

        for name, value, is_default in values:
            parts.append(self._render_value(value, is_default, -3, port_y_map[name]))

        return "\n".join(parts)

    def _render_value(self, value: str, is_default: bool, x: float, y: float) -> str:
        return (f'      <text x="{x}" y="{y + self.FONT_SIZE * 0.35:.1f}"'
                f' font-family="{self.FONT_FAMILY_ITALIC if is_default else self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"'
                f' fill="{DEFAULT_VALUE_COLOR if is_default else "#000000"}"'
                f' text-anchor="end">{_short_text(value, self.settings.max_value_label_size)}</text>')

    def _render_adapter_ports(self, inst: FBInstance) -> str:
        if not inst.sockets and not inst.plugs:
            return ""

        parts = []
        base_y = inst.adapter_section_top

        # Sockets (left)
        y = base_y + self.PORT_ROW_HEIGHT / 2
        for port in inst.sockets:
            parts.append(self._port_group(port, self._render_socket_port(port, y)))
            y += self.PORT_ROW_HEIGHT

        # Plugs (right)
        y = base_y + self.PORT_ROW_HEIGHT / 2
        for port in inst.plugs:
            parts.append(self._port_group(port, self._render_plug_port(port, y, inst.block_width)))
            y += self.PORT_ROW_HEIGHT

        return "\n".join(parts)

    @staticmethod
    def _port_group(port: Port, drawn: str) -> str:
        return f'      <g data-port="{_xml_escape(port.name)}">\n{drawn}\n      </g>'

    def _render_port_left(self, port: Port, y: float, color: str, is_event: bool = False) -> str:
        tw = self.TRIANGLE_WIDTH
        th = self.TRIANGLE_HEIGHT

        tri_y = y
        tri_x = 0  # base aligned with left FB border
        tri_points = f"{tri_x},{tri_y - th/2} {tri_x + tw},{tri_y} {tri_x},{tri_y + th/2}"

        text_x = tri_x + tw + 1
        text_y = y + self.FONT_SIZE * 0.35

        display_name = _short_text(port.name, self.settings.max_pin_label_size)
        return f'''      <polygon points="{tri_points}" fill="{color}"/>
      <text x="{text_x}" y="{text_y}" font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
            fill="#000000">{display_name}</text>'''

    def _render_port_right(self, port: Port, y: float, block_width: float, color: str, is_event: bool = False) -> str:
        tw = self.TRIANGLE_WIDTH
        th = self.TRIANGLE_HEIGHT

        tri_y = y
        tri_x = block_width - tw  # tip at right FB border
        tri_points = f"{tri_x},{tri_y - th/2} {tri_x + tw},{tri_y} {tri_x},{tri_y + th/2}"

        text_x = tri_x - 1
        text_y = y + self.FONT_SIZE * 0.35

        display_name = _short_text(port.name, self.settings.max_pin_label_size)
        return f'''      <polygon points="{tri_points}" fill="{color}"/>
      <text x="{text_x}" y="{text_y}" font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
            fill="#000000" text-anchor="end">{display_name}</text>'''

    def _render_socket_port(self, port: Port, y: float) -> str:
        rect_w = self.TRIANGLE_WIDTH * 2
        rect_h = self.TRIANGLE_HEIGHT

        sym_y = y
        rect_x = 0  # aligned with left FB border
        rect_y = sym_y - rect_h / 2

        notch_start = rect_x + rect_w / 2
        notch_width = rect_w / 4
        notch_depth = rect_h / 6

        path_d = f"""M {rect_x} {rect_y}
            L {notch_start} {rect_y}
            L {notch_start} {rect_y + notch_depth}
            L {notch_start + notch_width} {rect_y + notch_depth}
            L {notch_start + notch_width} {rect_y}
            L {rect_x + rect_w} {rect_y}
            L {rect_x + rect_w} {rect_y + rect_h}
            L {notch_start + notch_width} {rect_y + rect_h}
            L {notch_start + notch_width} {rect_y + rect_h - notch_depth}
            L {notch_start} {rect_y + rect_h - notch_depth}
            L {notch_start} {rect_y + rect_h}
            L {rect_x} {rect_y + rect_h}
            Z"""

        text_x = rect_x + rect_w + 3
        text_y = y + self.FONT_SIZE * 0.35

        display_name = _short_text(port.name, self.settings.max_pin_label_size)
        return f'''      <path d="{path_d}" fill="none" stroke="{self.ADAPTER_PORT_COLOR}" stroke-width="1"/>
      <text x="{text_x}" y="{text_y}" font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
            fill="#000000">{display_name}</text>'''

    def _render_plug_port(self, port: Port, y: float, block_width: float) -> str:
        rect_w = self.TRIANGLE_WIDTH * 2
        rect_h = self.TRIANGLE_HEIGHT

        sym_y = y
        rect_x = block_width - rect_w  # aligned with right FB border
        rect_y = sym_y - rect_h / 2

        notch_start = rect_x + rect_w / 4
        notch_width = rect_w / 4
        notch_depth = rect_h / 6

        path_d = f"""M {rect_x} {rect_y}
            L {notch_start} {rect_y}
            L {notch_start} {rect_y + notch_depth}
            L {notch_start + notch_width} {rect_y + notch_depth}
            L {notch_start + notch_width} {rect_y}
            L {rect_x + rect_w} {rect_y}
            L {rect_x + rect_w} {rect_y + rect_h}
            L {notch_start + notch_width} {rect_y + rect_h}
            L {notch_start + notch_width} {rect_y + rect_h - notch_depth}
            L {notch_start} {rect_y + rect_h - notch_depth}
            L {notch_start} {rect_y + rect_h}
            L {rect_x} {rect_y + rect_h}
            Z"""

        text_x = rect_x - 3
        text_y = y + self.FONT_SIZE * 0.35

        display_name = _short_text(port.name, self.settings.max_pin_label_size)
        return f'''      <path d="{path_d}" fill="{self.ADAPTER_PORT_COLOR}"/>
      <text x="{text_x}" y="{text_y}" font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
            fill="#000000" text-anchor="end">{display_name}</text>'''

    # ----- Connection Rendering -----

    def _bevel_waypoints(self, waypoints: List[Tuple[float, float]],
                         bevel_radius: float = 5) -> List[Tuple[float, float]]:
        """Insert 45-degree bevel points at each direction change in the waypoints.

        At each corner, the incoming and outgoing segments are shortened by
        bevel_radius, and a diagonal segment connects them.
        """
        if len(waypoints) <= 2:
            return list(waypoints)

        result = [waypoints[0]]

        for i in range(1, len(waypoints) - 1):
            px, py = waypoints[i - 1]
            cx, cy = waypoints[i]
            nx, ny = waypoints[i + 1]

            # Incoming direction
            in_dx = cx - px
            in_dy = cy - py
            in_len = (in_dx * in_dx + in_dy * in_dy) ** 0.5

            # Outgoing direction
            out_dx = nx - cx
            out_dy = ny - cy
            out_len = (out_dx * out_dx + out_dy * out_dy) ** 0.5

            # Only bevel if both segments are long enough and direction actually changes
            r = min(bevel_radius, in_len * 0.4, out_len * 0.4) if in_len > 0 and out_len > 0 else 0

            if r > 0.5 and (abs(in_dx * out_dy - in_dy * out_dx) > 0.01):
                # Normalize directions
                in_ux = in_dx / in_len
                in_uy = in_dy / in_len
                out_ux = out_dx / out_len
                out_uy = out_dy / out_len

                # Bevel start: step back from corner along incoming direction
                bx1 = cx - in_ux * r
                by1 = cy - in_uy * r
                # Bevel end: step forward from corner along outgoing direction
                bx2 = cx + out_ux * r
                by2 = cy + out_uy * r

                result.append((bx1, by1))
                result.append((bx2, by2))
            else:
                result.append((cx, cy))

        result.append(waypoints[-1])
        return result

    def _render_connection(self, waypoints: List[Tuple[float, float]], color: str,
                            double_line: bool = False) -> str:
        """Render a connection as a polyline with 45-degree bevels and diagonal endpoint stubs.

        When double_line=True, renders a thick outer line with a lighter inner line
        on top (matching 4diac IDE's adapter/struct connection style).
        """
        if len(waypoints) < 2:
            return ""

        # Apply bevels at direction changes
        beveled = self._bevel_waypoints(waypoints)

        # Build polyline points
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in beveled)

        if double_line:
            lighter = self._lighter_color(color)
            outer = f'    <polyline points="{pts}" fill="none" stroke="{color}" stroke-width="3" stroke-linejoin="round"/>'
            inner = f'    <polyline points="{pts}" fill="none" stroke="{lighter}" stroke-width="1" stroke-linejoin="round"/>'
            return outer + "\n" + inner
        return f'    <polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.5" stroke-linejoin="round"/>'

    # ----- Interface Port Rendering -----

    def _render_interface_port(self, ip: InterfacePort, model: NetworkModel) -> str:
        """Render an interface port inside its sidebar area.

        Input ports: triangle at right edge (inside sidebar), name to the left
        Output ports: triangle at left edge (inside sidebar), name to the right
        Adapter ports use socket/plug symbols instead of triangles.
        The symbol and label are entirely within the blue sidebar area.
        """
        x = ip.render_x
        y = ip.render_y

        # Determine color
        if ip.category == "event":
            color = self.EVENT_PORT_COLOR
        elif ip.category == "adapter":
            color = self.ADAPTER_PORT_COLOR
        else:
            color = self._get_port_color(ip.port_type)

        tw = self.TRIANGLE_WIDTH
        th = self.TRIANGLE_HEIGHT
        display_name = _short_text(ip.name, self.settings.max_interface_bar_size)
        text_y = y + self.FONT_SIZE * 0.35  # vertically center text with symbol

        # Adapter ports use socket/plug symbols
        if ip.category == "adapter":
            return self._render_interface_adapter_port(ip, x, y, text_y, display_name)

        if ip.direction == "input":
            # x = right edge of input sidebar
            # Triangle pointing right, entirely inside the sidebar
            tri_x = x - tw  # triangle base is inside the sidebar
            tri_points = f"{tri_x},{y - th/2} {x},{y} {tri_x},{y + th/2}"
            # Text inside sidebar, to the left of triangle
            text_x = tri_x - 1
            text_anchor = "end"
        else:
            # x = left edge of output sidebar
            # Triangle pointing left, entirely inside the sidebar
            tri_x = x + tw  # triangle base is inside the sidebar
            tri_points = f"{tri_x},{y - th/2} {x},{y} {tri_x},{y + th/2}"
            # Text inside sidebar, to the right of triangle
            text_x = tri_x + 1
            text_anchor = "start"

        return f'''    <polygon points="{tri_points}" fill="{color}"/>
    <text x="{text_x}" y="{text_y:.1f}" font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
          fill="#000000" text-anchor="{text_anchor}">{display_name}</text>'''

    def _render_interface_adapter_port(self, ip: InterfacePort,
                                        x: float, y: float,
                                        text_y: float, display_name: str) -> str:
        """Render an adapter interface port with socket/plug symbol in the sidebar.

        Input adapters (sockets): symbol at right edge, text to the left.
        Output adapters (plugs): symbol at left edge, text to the right.
        """
        rect_w = self.TRIANGLE_WIDTH * 2
        rect_h = self.TRIANGLE_HEIGHT
        color = self.ADAPTER_PORT_COLOR

        if ip.direction == "input":
            # Socket symbol at right edge of input sidebar (filled, mirrored)
            # x = right edge of sidebar; symbol right edge aligns with x
            # Notch on left half (mirrored from FB socket which has notch on right half)
            rect_x = x - rect_w
            rect_y = y - rect_h / 2
            notch_start = rect_x + rect_w / 4
            notch_width = rect_w / 4
            notch_depth = rect_h / 6

            path_d = (f"M {rect_x} {rect_y} L {notch_start} {rect_y} "
                       f"L {notch_start} {rect_y + notch_depth} "
                       f"L {notch_start + notch_width} {rect_y + notch_depth} "
                       f"L {notch_start + notch_width} {rect_y} "
                       f"L {rect_x + rect_w} {rect_y} "
                       f"L {rect_x + rect_w} {rect_y + rect_h} "
                       f"L {notch_start + notch_width} {rect_y + rect_h} "
                       f"L {notch_start + notch_width} {rect_y + rect_h - notch_depth} "
                       f"L {notch_start} {rect_y + rect_h - notch_depth} "
                       f"L {notch_start} {rect_y + rect_h} "
                       f"L {rect_x} {rect_y + rect_h} Z")

            text_x = rect_x - 3
            text_anchor = "end"
            fill = color
            stroke = ""
        else:
            # Plug symbol at left edge of output sidebar (outline, mirrored)
            # x = left edge of sidebar; symbol left edge aligns with x
            # Notch on right half (mirrored from FB plug which has notch on left half)
            rect_x = x
            rect_y = y - rect_h / 2
            notch_start = rect_x + rect_w / 2
            notch_width = rect_w / 4
            notch_depth = rect_h / 6

            path_d = (f"M {rect_x} {rect_y} L {notch_start} {rect_y} "
                       f"L {notch_start} {rect_y + notch_depth} "
                       f"L {notch_start + notch_width} {rect_y + notch_depth} "
                       f"L {notch_start + notch_width} {rect_y} "
                       f"L {rect_x + rect_w} {rect_y} "
                       f"L {rect_x + rect_w} {rect_y + rect_h} "
                       f"L {notch_start + notch_width} {rect_y + rect_h} "
                       f"L {notch_start + notch_width} {rect_y + rect_h - notch_depth} "
                       f"L {notch_start} {rect_y + rect_h - notch_depth} "
                       f"L {notch_start} {rect_y + rect_h} "
                       f"L {rect_x} {rect_y + rect_h} Z")

            text_x = rect_x + rect_w + 3
            text_anchor = "start"
            fill = "none"
            stroke = f' stroke="{color}" stroke-width="1"'

        return f'''    <path d="{path_d}" fill="{fill}"{stroke}/>
    <text x="{text_x}" y="{text_y:.1f}" font-family="{self.FONT_FAMILY}" font-size="{self.FONT_SIZE}"
          fill="#000000" text-anchor="{text_anchor}">{display_name}</text>'''


# ===========================================================================
# High-Level API
# ===========================================================================

def render_network_model(model: NetworkModel, resolver: TypeResolver, settings: BlockSizeSettings,
                         show_shadow: bool = True, show_grid: bool = False) -> str:
    """Resolve types, lay out and render an already parsed network."""
    resolver.resolve(model)
    layout = NetworkLayoutEngine(settings=settings)
    layout.layout(model)
    renderer = NetworkSVGRenderer(show_shadow=show_shadow, show_grid=show_grid, settings=settings)
    return renderer.render(model, layout)


def embed_fonts(svg: str) -> str:
    """Write the bundled TGL fonts the drawing uses into its @font-face rules.

    Without this the fonts must be installed, and Safari ignores even those.
    """
    style, _, body = svg.partition("</style>")
    embedded = False
    for face in ("TGL 0-17_std", "TGL 0-16_std"):
        source = f'src: local("{face}")'
        if source in style and face in body:
            data = base64.b64encode((Path(__file__).parent / "tgl" / f"{face}.ttf").read_bytes()).decode("ascii")
            style = style.replace(source, f'{source}, url("data:font/ttf;base64,{data}") format("truetype")')
            embedded = True
    if not embedded:
        print("Warning: --embed-font has no effect, the drawing does not use the bundled TGL fonts", file=sys.stderr)
        return svg
    return f"{style}</style>{body}"


def convert_network_to_svg(xml_source, output_path: str = None,
                           type_lib = None,
                           show_shadow: bool = True,
                           show_grid: bool = False,
                           settings: BlockSizeSettings = None,
                           embed_font: bool = False,
                           theme: str = "light",
                           instance: dict = None) -> str:
    """Convert an IEC 61499 network XML to SVG.

    Args:
        xml_source: File path or XML string
        output_path: Optional output file path
        type_lib: Type library root directory or list of directories
        show_shadow: Enable drop shadow
        settings: Block size settings (default: load from block_size_settings.ini)
        embed_font: Write the bundled TGL fonts into the SVG
        theme: "light", "dark" or "auto" (follows the viewer)
        instance: Shows the type as the inside of one instance, with its values: see _interface_values

    Returns:
        SVG string
    """
    if settings is None:
        settings = load_block_size_settings()

    # Parse
    parser = NetworkParser()
    model = parser.parse(xml_source)
    if instance is not None:
        model.interface_values = _interface_values(model, instance)

    # Resolve types
    if isinstance(type_lib, list):
        type_lib_paths = list(type_lib)
    elif type_lib:
        type_lib_paths = [type_lib]
    else:
        type_lib_paths = []
    # Also try the directory containing the input file
    if isinstance(xml_source, str) and not ('<' in xml_source):
        input_dir = str(Path(xml_source).parent)
        if input_dir not in type_lib_paths:
            type_lib_paths.append(input_dir)

    svg = render_network_model(model, TypeResolver(type_lib_paths), settings, show_shadow, show_grid)
    if embed_font:
        svg = embed_fonts(svg)
    if theme != "light":
        from iec61499_theme import apply_theme
        svg = apply_theme(svg, theme)

    # Write output
    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(svg)

    return svg


def convert_batch(input_dir: str, output_dir: str,
                  type_lib = None,
                  show_shadow: bool = True,
                  show_grid: bool = False,
                  recursive: bool = True,
                  settings: BlockSizeSettings = None,
                  embed_font: bool = False,
                  theme: str = "light") -> int:
    """Batch convert all network files in a directory."""
    input_path = Path(input_dir)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    count = 0
    for ext in ['*.fbt', '*.sub']:
        pattern = f"**/{ext}" if recursive else ext
        for f in input_path.glob(pattern):
            try:
                # Check if the file actually contains a network
                tree = ET.parse(str(f))
                root = tree.getroot()
                has_network = False
                if root.tag == "SubAppType" and root.find("SubAppNetwork") is not None:
                    has_network = True
                elif root.tag == "FBType" and (root.find("FBNetwork") is not None or root.find("CompositeFB") is not None):
                    has_network = True

                if not has_network:
                    continue

                relative = f.relative_to(input_path)
                svg_file = output_path / relative.with_suffix('.network.svg')
                svg_file.parent.mkdir(parents=True, exist_ok=True)

                convert_network_to_svg(str(f), str(svg_file),
                                      type_lib=type_lib,
                                      show_shadow=show_shadow,
                                      show_grid=show_grid,
                                      settings=settings,
                                      embed_font=embed_font,
                                      theme=theme)
                count += 1
            except Exception as e:
                print(f"Error converting {f}: {e}", file=sys.stderr)

    return count


# ===========================================================================
# CLI
# ===========================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Convert IEC 61499 Function Block Network to SVG (4diac network view style)"
    )
    parser.add_argument("input", help="Input .fbt/.sub file or directory")
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    parser.add_argument("-o", "--output", help="Output SVG file or directory")
    parser.add_argument("--type-lib", action="append", default=[], help="Type library root directory (can be specified multiple times)")
    parser.add_argument("--stdout", action="store_true", help="Print SVG to stdout")
    parser.add_argument("--batch", action="store_true", help="Batch convert directory")
    parser.add_argument("--no-recursive", action="store_true", help="Don't recurse in batch mode")
    parser.add_argument("--no-shadow", action="store_true", help="Disable drop shadow")
    parser.add_argument("--grid", action="store_true", help="Show background grid")
    parser.add_argument("--settings", help="Path to block_size_settings.ini file")
    parser.add_argument("--font", metavar="SPEC",
                        help="Font for regular text: a CSS font-family stack "
                             "(e.g. \"Menlo, Consolas, monospace\") or a path to a font "
                             "file (\"path/Menlo.ttc#0\" selects a face in a collection). "
                             "Default: the bundled TGL stack. Overrides [Font] in the "
                             "settings file.")
    parser.add_argument("--font-italic", metavar="SPEC",
                        help="Font for italic text (type names). Same format as --font. "
                             "Defaults to --font when only that is given.")
    parser.add_argument("--font-size", type=int, metavar="PX",
                        help="Font size in pixels (default: 12)")
    parser.add_argument("--theme", choices=["light", "dark", "auto"], default="light",
                        help="light (default), dark, or auto: one SVG that follows the viewer's setting")
    parser.add_argument("--embed-font", action="store_true",
                        help="Write the bundled TGL fonts into the SVG (about 100 KB each), "
                             "so that it looks right without installed fonts")

    args = parser.parse_args()
    input_path = Path(args.input)

    if not input_path.exists():
        print(f"Error: Input path not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    show_shadow = not args.no_shadow
    show_grid = args.grid
    settings = load_block_size_settings(args.settings)

    # CLI font options override whatever the settings file supplied
    if args.font:
        settings.font = args.font
    if args.font_italic:
        settings.font_italic = args.font_italic
    if args.font_size:
        settings.font_size = args.font_size

    # Merge type library paths: INI defaults + CLI --type-lib arguments
    type_lib_paths = list(settings.type_lib_paths or [])
    for p in (args.type_lib or []):
        if p not in type_lib_paths:
            type_lib_paths.append(p)

    if args.batch or input_path.is_dir():
        output_dir = args.output or str(input_path) + "_network_svg"
        count = convert_batch(str(input_path), output_dir,
                            type_lib=type_lib_paths,
                            show_shadow=show_shadow,
                            show_grid=show_grid,
                            recursive=not args.no_recursive,
                            settings=settings,
                            embed_font=args.embed_font,
                            theme=args.theme)
        print(f"Converted {count} network files to {output_dir}")
    elif args.stdout:
        svg = convert_network_to_svg(str(input_path),
                                     type_lib=type_lib_paths,
                                     show_shadow=show_shadow,
                                     show_grid=show_grid,
                                     settings=settings,
                                     embed_font=args.embed_font,
                                     theme=args.theme)
        print(svg)
    else:
        output_path = args.output or str(input_path.with_suffix('.network.svg'))
        convert_network_to_svg(str(input_path), output_path,
                              type_lib=type_lib_paths,
                              show_shadow=show_shadow,
                              show_grid=show_grid,
                              settings=settings,
                              embed_font=args.embed_font,
                              theme=args.theme)
        print(f"Written to {output_path}")


if __name__ == "__main__":
    main()

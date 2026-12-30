#!/usr/bin/env python3
"""
IEC 61499 System to SVG Converter

Renders the applications, resources and the system configuration of a .sys
file as separate SVGs in 4diac IDE style.
"""

import argparse
import colorsys
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from iec61499_theme import THEMES, apply_theme
from iec61499_network_to_svg import (STYLES, 
    __version__,
    BlockSizeSettings, Connection, FBInstance, NetworkLayoutEngine, NetworkModel,
    NetworkParser, NetworkSVGRenderer, Port, TypeResolver,
    _comment_lines, _short_text, _truncate_label, _xml_escape, embed_fonts, load_block_size_settings,
    render_network_model,
)

DEFAULT_COLOR = "#A0A0A0"
VIEWS = ("app", "resource", "sysconf")


def _warn(message: str):
    print(f"Warning: {message}", file=sys.stderr)


def _short(type_name: str) -> str:
    return type_name.split("::")[-1]


def _parse_color(elem: ET.Element) -> str:
    for attr in elem.findall("Attribute"):
        if attr.get("Name") == "Color":
            match = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*", attr.get("Value", ""))
            if match and all(int(v) <= 255 for v in match.groups()):
                return "#" + "".join(f"{int(v):02X}" for v in match.groups())
    return DEFAULT_COLOR


def darker_color(hex_color: str) -> str:
    """Scale HSL lightness by 0.6, the counterpart of the renderer's _lighter_color."""
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return "#" + "".join(f"{int(v * 255 + 0.5):02X}" for v in colorsys.hls_to_rgb(h, l * 0.6, s))


# ===========================================================================
# Data Model
# ===========================================================================

@dataclass
class Application:
    name: str
    comment: str
    network: Optional[ET.Element]


@dataclass
class Resource:
    name: str
    type_name: str
    comment: str
    network: Optional[ET.Element]


@dataclass
class Device:
    name: str
    type_name: str
    x: float
    y: float
    color: str
    parameters: Dict[str, str] = field(default_factory=dict)
    resources: List[Resource] = field(default_factory=list)


@dataclass
class Segment:
    name: str
    type_name: str
    x: float
    y: float
    width: float
    color: str


@dataclass
class MappingTarget:
    color: str
    resource: str = ""           # "Device.Resource"; empty for segments


@dataclass
class SystemModel:
    name: str
    comment: str
    applications: List[Application] = field(default_factory=list)
    devices: List[Device] = field(default_factory=list)
    segments: List[Segment] = field(default_factory=list)
    links: List[Tuple[str, str]] = field(default_factory=list)        # (segment, device)
    mappings: Dict[str, MappingTarget] = field(default_factory=dict)  # "App.FB" -> target


# ===========================================================================
# Parser
# ===========================================================================

class SystemParser:
    """Parses a .sys file and validates its cross references."""

    def parse(self, xml_text) -> SystemModel:
        root = ET.fromstring(xml_text)
        if root.tag != "System":
            raise ValueError(f"Not a system file: root element is {root.tag}")
        system = SystemModel(root.get("Name", "Unknown"), root.get("Comment", ""))

        for app in root.findall("Application"):
            system.applications.append(Application(
                app.get("Name", ""), app.get("Comment", ""), app.find("SubAppNetwork")))
        for dev in root.findall("Device"):
            device = Device(dev.get("Name", ""), dev.get("Type", ""),
                            float(dev.get("x", "0")), float(dev.get("y", "0")), _parse_color(dev))
            for param in dev.findall("Parameter"):
                device.parameters[param.get("Name", "")] = param.get("Value", "")
            for res in dev.findall("Resource"):
                device.resources.append(Resource(
                    res.get("Name", ""), res.get("Type", ""), res.get("Comment", ""), res.find("FBNetwork")))
            system.devices.append(device)
        for seg in root.findall("Segment"):
            system.segments.append(Segment(
                seg.get("Name", ""), seg.get("Type", ""), float(seg.get("x", "0")),
                float(seg.get("y", "0")), float(seg.get("dx1", "0")), _parse_color(seg)))

        self._parse_links(root, system)
        self._parse_mappings(root, system)
        return system

    def _parse_links(self, root: ET.Element, system: SystemModel):
        segments = {s.name for s in system.segments}
        devices = {d.name for d in system.devices}
        for link in root.findall("Link"):
            segment, device = link.get("SegmentName", ""), link.get("CommResource", "")
            if segment in segments and device in devices:
                system.links.append((segment, device))
            else:
                _warn(f"ignoring link {segment} - {device}: unknown segment or device")

    def _parse_mappings(self, root: ET.Element, system: SystemModel):
        elements = set()
        for app in system.applications:
            if app.network is not None:
                for elem in app.network.findall("FB") + app.network.findall("SubApp"):
                    elements.add(f"{app.name}.{elem.get('Name', '')}")
        targets = {s.name: MappingTarget(s.color) for s in system.segments}
        for device in system.devices:
            for resource in device.resources:
                key = f"{device.name}.{resource.name}"
                targets[key] = MappingTarget(device.color, key)
        for mapping in root.findall("Mapping"):
            source, dest = mapping.get("From", ""), mapping.get("To", "")
            parts = dest.split(".")
            target = targets.get(".".join(parts[:2])) or targets.get(parts[0])
            if source in elements and target:
                system.mappings[source] = target
            else:
                _warn(f"ignoring mapping {source} -> {dest}: unknown element or target")


class SystemTypeIndex:
    """Finds resource and device types among the contents of .res and .dev files."""

    def __init__(self, xml_texts):
        self._types: Dict[Tuple[str, str], list] = {}
        for text in xml_texts:
            try:
                root = ET.fromstring(text)
            except ET.ParseError:
                continue
            info = root.find("CompilerInfo")
            package = info.get("packageName", "") if info is not None else ""
            version = max((self._version(v.get("Version", "")) for v in root.findall("VersionInfo")), default=())
            self._types.setdefault((root.tag, root.get("Name", "")), []).append((package, version, root))

    @staticmethod
    def _version(text: str) -> Tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", text))

    def find(self, tag: str, type_name: str) -> Optional[ET.Element]:
        package, _, name = type_name.rpartition("::")
        candidates = self._types.get((tag, name), [])
        if not candidates:
            return None
        return max(candidates, key=lambda c: (c[0] == package, c[1]))[2]


# ===========================================================================
# Network Views
# ===========================================================================

class NetworkViewBuilder:
    """Translates applications and resources into network models."""

    def __init__(self, system: SystemModel, types: SystemTypeIndex):
        self.system = system
        self.types = types

    @staticmethod
    def _title(path: str, comment: str) -> str:
        return f"{path} - {comment}" if comment else path

    @staticmethod
    def _load(network: Optional[ET.Element]) -> NetworkModel:
        model = NetworkModel()
        if network is None:
            return model
        NetworkParser()._parse_network_contents(network, model)
        inline = {e.get("Name"): e for e in network.findall("SubApp")
                  if not e.get("Type") and e.find("SubAppInterfaceList") is not None}
        extractor = TypeResolver()
        for inst in model.instances:
            if inst.is_subapp and inst.name in inline:
                iface = extractor._extract_interface(inline[inst.name])
                for key in ("event_inputs", "event_outputs", "data_inputs", "data_outputs", "plugs", "sockets"):
                    setattr(inst, key, iface[key])
                inst.interface_fixed = True
        return model

    @staticmethod
    def _split(endpoint: str) -> Tuple[str, str]:
        name, _, port = endpoint.partition(".")
        return name, port

    def build_app(self, app: Application, links: List[dict] = ()) -> NetworkModel:
        model = self._load(app.network)
        model.name, model.root_type = app.name, "Application"
        model.comment = self._title(f"{self.system.name}.{app.name}", app.comment)
        for inst in model.instances:
            target = self.system.mappings.get(f"{app.name}.{inst.name}")
            if target:
                inst.mapping_color = target.color
        names = {inst.name for inst in model.instances}
        model.connections = [c for c in model.connections if self._known(c, names, model.comment)]
        model.links = self._links_of(app, links, names)
        return model

    @staticmethod
    def _links_of(app: Application, links: List[dict], names: set) -> List[dict]:
        """Links name their blocks "App.Block"; those of other applications are left out."""
        front, result = f"{app.name}.", []
        for link in links:
            if not (link["source"].startswith(front) and link["target"].startswith(front)):
                continue
            source, target = link["source"][len(front):], link["target"][len(front):]
            if source in names and target in names:
                result.append({**link, "source": source, "target": target})
            else:
                _warn(f"{app.name}: skipping link {source} -> {target}: unknown block")
        return result

    def _known(self, conn: Connection, names: set, where: str) -> bool:
        for endpoint in (conn.source, conn.destination):
            if self._split(endpoint)[0] not in names:
                _warn(f"{where}: skipping connection {conn.source} -> {conn.destination}: unknown endpoint")
                return False
        return True

    def build_resource(self, device: Device, resource: Resource) -> NetworkModel:
        path = f"{device.name}.{resource.name}"
        model = NetworkModel(name=resource.name, root_type="Resource")
        model.comment = self._title(f"{self.system.name}.{path}", resource.comment)

        local = self._load(resource.network)
        for inst in self._type_instances(resource, local, model):
            inst.is_type_fb = True
            model.instances.append(inst)
        model.instances.extend(local.instances)

        app_connections = []
        for app in self.system.applications:
            app_connections.extend(self._add_mapped(app, path, model))

        names = {inst.name for inst in model.instances}
        for conn in local.connections:
            conn.source = self._local_endpoint(conn.source, names)
            conn.destination = self._local_endpoint(conn.destination, names)
            model.connections.append(conn)
        model.connections = [c for c in model.connections if self._known(c, names, path)]
        model.connections.extend(app_connections)
        return model

    def _type_instances(self, resource: Resource, local: NetworkModel, model: NetworkModel) -> List[FBInstance]:
        root = self.types.find("ResourceType", resource.type_name)
        if root is not None:
            typed = self._load(root.find("FBNetwork"))
            model.connections.extend(typed.connections)
            return typed.instances
        _warn(f"resource type {resource.type_name} not found")
        uses_start = any(self._split(e)[0] == "START"
                         for c in local.connections for e in (c.source, c.destination))
        if not uses_start or any(i.name == "START" for i in local.instances):
            return []
        return [FBInstance(
            name="START", type_name="E_RESTART", x=100, fb_type="ServiceInterfaceFB", interface_fixed=True,
            event_outputs=[Port(n, "Event") for n in ("COLD", "WARM", "STOP")])]

    def _add_mapped(self, app: Application, path: str, model: NetworkModel) -> List[Connection]:
        """Add the FBs mapped to this resource and return the connections among them."""
        network = self._load(app.network)
        targets = {i.name: self.system.mappings.get(f"{app.name}.{i.name}") for i in network.instances}
        mapped = {}
        for inst in network.instances:
            target = targets[inst.name]
            if target and target.resource == path:
                mapped[inst.name] = inst
                inst.display_name = inst.name
                inst.name = f"{app.name}/{inst.name}"
                inst.mapping_color = target.color
                model.instances.append(inst)

        inner = []
        for conn in network.connections:
            (src, src_port), (dst, dst_port) = self._split(conn.source), self._split(conn.destination)
            if src in mapped and dst in mapped:
                conn.source = f"{app.name}/{conn.source}"
                conn.destination = f"{app.name}/{conn.destination}"
                inner.append(conn)
                continue
            for here, port, there, there_port in ((src, src_port, dst, dst_port), (dst, dst_port, src, src_port)):
                target = targets.get(there)
                if here in mapped and target and target.resource:
                    mapped[here].port_links.setdefault(port, []).append(
                        f"{target.resource}.{there}.{there_port}")
        return inner

    @staticmethod
    def _local_endpoint(endpoint: str, names: set) -> str:
        """Rewrite App.FB.Port to App/FB.Port; local FB.Port stays as it is."""
        parts = endpoint.split(".")
        if len(parts) >= 3 and f"{parts[0]}/{parts[1]}" in names:
            return f"{parts[0]}/{parts[1]}." + ".".join(parts[2:])
        return endpoint


# ===========================================================================
# System Configuration View
# ===========================================================================

Box = Tuple[float, float, float, float]  # x, y, w, h


def link_points(device: Box, segment: Box) -> List[Tuple[float, float]]:
    """Route a link from the segment to the device border like 4diac's LinkConnectionRouter."""
    dx, dy, dw, dh = device
    sx, sy, sw, sh = segment
    cx, cy, mx, my = dx + dw / 2, dy + dh / 2, sx + sw / 2, sy + sh / 2
    reach = max(abs(mx - cx) / dw, abs(my - cy) / dh)
    end = (cx + (mx - cx) * 0.5 / reach, cy + (my - cy) * 0.5 / reach) if reach else (cx, dy)
    if end[0] < sx:
        return [(sx, my), (end[0], my), end]
    if end[0] > sx + sw:
        return [(sx + sw, my), (end[0], my), end]
    return [(end[0], sy + sh if cy > my else sy), end]


class SystemConfigRenderer:
    """Renders devices, resources, segments and links."""

    LINE_HEIGHT = 17
    MIN_WIDTH, MIN_HEIGHT = 1112, 574
    HEADER_HEIGHT, PAD_V, CLEARANCE = 25, 117, 20

    def __init__(self, types: SystemTypeIndex, settings: BlockSizeSettings,
                 show_shadow: bool = True, show_grid: bool = False):
        self.types = types
        self.settings = settings
        self.layout = NetworkLayoutEngine(settings=settings)
        self.renderer = NetworkSVGRenderer(show_shadow=show_shadow, show_grid=show_grid, settings=settings)
        self.shadow = ' filter="url(#dropShadow)"' if show_shadow else ""

    def _text(self, x: float, y: float, text: str, anchor: str = "start",
              italic: bool = False, bold: bool = False, fixed: bool = False, max_len: int = 0) -> str:
        """Fixed text keeps its color in the dark theme because it stands on a color from the file."""
        family = self.renderer.FONT_FAMILY_ITALIC if italic else self.renderer.FONT_FAMILY
        weight = ' font-weight="bold"' if bold else ""
        keep = ' data-theme="fixed"' if fixed else ""
        return (f'<text x="{x:.1f}" y="{y + self.renderer.FONT_SIZE * 0.35:.1f}" font-family="{family}"'
                f' font-size="{self.renderer.FONT_SIZE}"{weight} fill="#000000" text-anchor="{anchor}"{keep}>'
                f'{_short_text(text, max_len)}</text>')

    def _width(self, text: str, italic: bool = False) -> float:
        return self.layout._measure_text(text, italic=italic)

    def _device_ports(self, device: Device) -> List[Port]:
        root = self.types.find("DeviceType", device.type_name)
        ports = []
        if root is None:
            _warn(f"device type {device.type_name} not found")
        else:
            ports = [Port(v.get("Name", ""), v.get("Type", "")) for v in root.iter("VarDeclaration")]
        known = {p.name for p in ports}
        return ports + [Port(name, "WSTRING") for name in device.parameters if name not in known]

    def _name_and_type(self, x: float, y: float, name: str, type_name: str, bold: bool) -> str:
        """Render 'name : type' starting at x."""
        name_w, colon_w = self._width(name), self._width(":")
        return "".join([
            self._text(x, y, name, bold=bold, fixed=True),
            self._text(x + name_w + 5, y, ":", fixed=True),
            self._text(x + name_w + 10 + colon_w, y, type_name, italic=True, fixed=True)])

    def _name_and_type_width(self, name: str, type_name: str) -> float:
        return self._width(name) + 10 + self._width(":") + self._width(type_name, italic=True)

    def _render_segment(self, segment: Segment, box: Box) -> str:
        x, y, w, h = box
        type_name = _short(segment.type_name)
        text_x = x + (w - self._name_and_type_width(segment.name, type_name)) / 2
        return (f'    <g id="segment_{_xml_escape(segment.name)}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}"'
                f' height="{h:.1f}" rx="6" fill="{segment.color}" data-theme="fixed"{self.shadow}/>'
                f'{self._name_and_type(text_x, y + h / 2, segment.name, type_name, True)}</g>')

    def _device_size(self, device: Device, ports: List[Port]) -> Tuple[float, float]:
        lh = self.LINE_HEIGHT
        width = max([self._width(device.name), self._width(_short(device.type_name), italic=True) + 10]
                    + [self._width(p.name) + 12 for p in ports]
                    + [self._name_and_type_width(r.name, _short(r.type_name)) + 10 for r in device.resources])
        height = (lh + 11) + (lh * len(ports) + 1) + (lh + 4) * len(device.resources)
        return width, height

    def _param_text(self, device: Device, port: Port) -> str:
        return _truncate_label(device.parameters.get(port.name, ""), self.settings.max_value_label_size)

    def _render_device(self, device: Device, ports: List[Port], box: Box) -> str:
        lh = self.LINE_HEIGHT
        x, y, w, h = box
        line = f'stroke="{darker_color(device.color)}" stroke-width="1" data-theme="fixed"/>'
        parts = [f'    <g id="device_{_xml_escape(device.name)}">',
                 self._text(x + w / 2, y - lh / 2, device.name, "middle", bold=True),
                 f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3"'
                 f' fill="{device.color}" data-theme="fixed"{self.shadow}/>',
                 self._text(x + w / 2, y + lh / 2, _short(device.type_name), "middle", italic=True, fixed=True)]
        cur = y + lh + 10
        parts.append(f'<line x1="{x:.1f}" y1="{cur + 0.5:.1f}" x2="{x + w:.1f}" y2="{cur + 0.5:.1f}" {line}')
        cur += 1
        for port in ports:
            mid = cur + lh / 2
            color = self.renderer._get_port_color(port.port_type)
            parts.append(f'<polygon points="{x:.1f},{mid - 5:.1f} {x + 5:.1f},{mid:.1f} {x:.1f},{mid + 5:.1f}"'
                         f' fill="{color}" data-theme="fixed"/>')
            parts.append(self._text(x + 6, mid, port.name, fixed=True))
            value = device.parameters.get(port.name)
            if value:
                parts.append(self._text(x - 3, mid, value, "end", max_len=self.settings.max_value_label_size))
            cur += lh
        parts.append(f'<line x1="{x:.1f}" y1="{cur + 0.5:.1f}" x2="{x + w:.1f}" y2="{cur + 0.5:.1f}" {line}')
        cur += 1
        for resource in device.resources:
            parts.append(self._name_and_type(x + 5, cur + (lh + 4) / 2, resource.name,
                                             _short(resource.type_name), False))
            cur += lh + 4
        parts.append("</g>")
        return "".join(parts)

    def render(self, system: SystemModel) -> str:
        scale, lh = self.layout.SCALE, self.LINE_HEIGHT
        body, xs, ys = [], [], []
        segment_boxes, device_boxes = {}, {}

        for segment in system.segments:
            segment_boxes[segment.name] = (segment.x * scale, segment.y * scale, segment.width * scale, lh + 12)
        for device in system.devices:
            ports = self._device_ports(device)
            width, height = self._device_size(device, ports)
            x, y = device.x * scale, device.y * scale + lh
            device_boxes[device.name] = (x, y - lh, width, height + lh)
            body.append(self._render_device(device, ports, (x, y, width, height)))
            xs.extend(x - 3 - self._width(self._param_text(device, p)) for p in ports)

        colors = {s.name: s.color for s in system.segments}
        links = []
        for segment_name, device_name in system.links:
            points = link_points(device_boxes[device_name], segment_boxes[segment_name])
            xs.extend(p[0] for p in points)
            ys.extend(p[1] for p in points)
            pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
            links.append(f'    <polyline class="link" points="{pts}" fill="none"'
                         f' stroke="{colors[segment_name]}" stroke-width="3" data-theme="fixed"/>')
        segments = [self._render_segment(s, segment_boxes[s.name]) for s in system.segments]
        for x, y, w, h in list(segment_boxes.values()) + list(device_boxes.values()):
            xs.extend([x, x + w])
            ys.extend([y, y + h])

        model = NetworkModel(name=system.name, root_type="SystemConfiguration")
        model.comment = " ".join(_comment_lines(NetworkViewBuilder._title(system.name, system.comment)))
        model.extra_svg = "\n".join(['  <g id="system_configuration">'] + links + segments + body + ["  </g>"])
        left, right, top, bottom = min(xs, default=0), max(xs, default=0), min(ys, default=0), max(ys, default=0)
        width = max(right - left + 2 * self.CLEARANCE, self.MIN_WIDTH)
        height = max(bottom - top + 2 * self.PAD_V + self.HEADER_HEIGHT, self.MIN_HEIGHT)
        frame_x, frame_y = (left + right - width) / 2, top - self.PAD_V - self.HEADER_HEIGHT
        model.header_rect = (frame_x, frame_y, width, self.HEADER_HEIGHT)
        model.outer_border_rect = (frame_x, frame_y, width, height)
        self.layout.fit_header_text(model)
        return self.renderer.render(model, self.layout)


# ===========================================================================
# High-Level API
# ===========================================================================

@dataclass
class SystemView:
    view: str    # "app", "resource" or "sysconf"
    name: str    # "App", "Device.Resource" or ""
    svg: str


def convert_system_to_svgs(xml_text, type_lib_paths: List[str] = None, view: str = "all", name: str = None,
                           settings: BlockSizeSettings = None, show_shadow: bool = True,
                           show_grid: bool = False, links: List[dict] = ()) -> List[SystemView]:
    """Convert the text of a .sys file to one SVG per selected view.

    links: data that flow without a connection, drawn as bands in the application views. Each is a dict with
    source and target ("App.Block") and optionally label and color ("#RRGGBB").
    """
    settings = settings or load_block_size_settings()
    paths = list(type_lib_paths or [])
    system = SystemParser().parse(xml_text)
    types = SystemTypeIndex(f.read_bytes() for p in paths for ext in ("*.res", "*.dev")
                            for f in sorted(Path(p).rglob(ext)))
    builder = NetworkViewBuilder(system, types)
    jobs = [("app", a.name, lambda a=a: builder.build_app(a, links)) for a in system.applications]
    jobs += [("resource", f"{d.name}.{r.name}", lambda d=d, r=r: builder.build_resource(d, r))
             for d in system.devices for r in d.resources]
    jobs.append(("sysconf", "", None))

    selected = [j for j in jobs if view in ("all", j[0]) and (name is None or j[1] == name)]
    if name is not None and not selected:
        available = ", ".join(j[1] for j in jobs if j[1] and view in ("all", j[0]))
        raise ValueError(f"No view named '{name}'. Available: {available}")

    resolver = TypeResolver(paths)
    result = []
    for kind, view_name, build in selected:
        if build is None:
            svg = SystemConfigRenderer(types, settings, show_shadow, show_grid).render(system)
        else:
            resolver._type_cache.clear()  # resolving extends cached port lists; keep views independent
            svg = render_network_model(build(), resolver, settings, show_shadow, show_grid)
        result.append(SystemView(kind, view_name, svg))
    return result


def output_name(system_name: str, view: SystemView) -> str:
    kind = {"app": "app", "resource": "res", "sysconf": "sysconf"}[view.view]
    return ".".join(p for p in (system_name, kind, view.name) if p) + ".svg"


# ===========================================================================
# CLI
# ===========================================================================

def read_links(path: str) -> List[dict]:
    links = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(links, list) or not all(
            isinstance(link, dict) and all(isinstance(link.get(end), str) for end in ("source", "target")) for link in links):
        raise ValueError(f"{path}: expected a list of links with source and target")
    return links


def convert_file(path: Path, args, settings: BlockSizeSettings, type_libs: List[str]):
    libs = type_libs + [str(path.parent)] if str(path.parent) not in type_libs else type_libs
    text = path.read_bytes()
    links = read_links(args.links) if args.links else []
    views = convert_system_to_svgs(text, libs, args.view, args.name, settings, not args.no_shadow, args.grid,
                                   links)
    if args.embed_font:
        views = [SystemView(v.view, v.name, embed_fonts(v.svg)) for v in views]
    views = [SystemView(v.view, v.name, apply_theme(v.svg, args.theme)) for v in views]
    single_file = args.output and args.output.lower().endswith(".svg")
    if (args.stdout or single_file) and len(views) != 1:
        raise ValueError(f"{len(views)} views selected; use --view/--name to select exactly one")
    if args.stdout:
        print(views[0].svg)
        return
    if single_file:
        targets = [(Path(args.output), views[0])]
    else:
        out_dir = Path(args.output) if args.output else path.parent
        system_name = ET.fromstring(text).get("Name", path.stem)
        targets = [(out_dir / output_name(system_name, v), v) for v in views]
    for target, view in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(view.svg, encoding="utf-8")
        print(f"Written to {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert IEC 61499 systems (.sys) to SVG")
    parser.add_argument("input", help="Input .sys file, or directory with --batch")
    parser.add_argument("-o", "--output", help="Output directory, or .svg file for a single view")
    parser.add_argument("--view", choices=VIEWS + ("all",), default="all")
    parser.add_argument("--name", help="Only this view: App or Device.Resource")
    parser.add_argument("--type-lib", action="append", default=[], help="Type library root (repeatable)")
    parser.add_argument("--links", metavar="FILE", help="JSON list of links to draw as bands, see README")
    parser.add_argument("--stdout", action="store_true", help="Print the single selected SVG")
    parser.add_argument("--batch", action="store_true", help="Convert all .sys files below a directory")
    parser.add_argument("--no-shadow", action="store_true", help="Disable drop shadow")
    parser.add_argument("--grid", action="store_true", help="Show background grid")
    parser.add_argument("--settings", help="Path to block_size_settings.ini")
    parser.add_argument("--font", metavar="SPEC", help="CSS font-family stack or font file for regular text")
    parser.add_argument("--font-italic", metavar="SPEC", help="Same for italic text (default: --font if given)")
    parser.add_argument("--font-size", type=int, metavar="PX", help="Font size in pixels (default: 12)")
    parser.add_argument("--style", choices=STYLES,
                        help="current (default): like the 4diac IDE. classic: the look of version 1.6.0. "
                             "Overrides [Style] in the settings file")
    parser.add_argument("--theme", choices=THEMES, default="light",
                        help="light (default), dark, or auto: one SVG that follows the viewer's setting")
    parser.add_argument("--embed-font", action="store_true",
                        help="Write the bundled TGL fonts into the SVG (about 100 KB each), "
                             "so that it looks right without installed fonts")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()

    settings = load_block_size_settings(args.settings)
    settings.font = args.font or settings.font
    settings.font_italic = args.font_italic or settings.font_italic
    settings.font_size = args.font_size or settings.font_size
    settings.style = args.style or settings.style
    type_libs = list(dict.fromkeys((settings.type_lib_paths or []) + args.type_lib))
    source = Path(args.input)
    if args.batch and (args.stdout or (args.output or "").lower().endswith(".svg")):
        parser.error("--batch needs an output directory")
    files = sorted(source.rglob("*.sys")) if args.batch else [source]
    failed = False
    for path in files:
        try:
            convert_file(path, args, settings, type_libs)
        except (OSError, ValueError, ET.ParseError) as error:
            print(f"Error: {path}: {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

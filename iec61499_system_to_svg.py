#!/usr/bin/env python3
"""
IEC 61499 System to SVG Converter

Renders the applications, resources and the system configuration of a .sys
file as separate SVGs in 4diac IDE style.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from iec61499_network_to_svg import (
    BlockSizeSettings, Connection, FBInstance, NetworkModel, NetworkParser, Port,
    TypeResolver, load_block_size_settings, render_network_model,
)

DEFAULT_COLOR = "#A0A0A0"
VIEWS = ("app", "resource", "sysconf")


def _warn(message: str):
    print(f"Warning: {message}", file=sys.stderr)


def _parse_color(elem: ET.Element) -> str:
    for attr in elem.findall("Attribute"):
        if attr.get("Name") == "Color":
            match = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*", attr.get("Value", ""))
            if match and all(int(v) <= 255 for v in match.groups()):
                return "#" + "".join(f"{int(v):02X}" for v in match.groups())
    return DEFAULT_COLOR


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

    def build_app(self, app: Application) -> NetworkModel:
        model = self._load(app.network)
        model.name, model.root_type = app.name, "Application"
        model.comment = self._title(f"{self.system.name}.{app.name}", app.comment)
        for inst in model.instances:
            target = self.system.mappings.get(f"{app.name}.{inst.name}")
            if target:
                inst.mapping_color = target.color
        names = {inst.name for inst in model.instances}
        model.connections = [c for c in model.connections if self._known(c, names, model.comment)]
        return model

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
# High-Level API
# ===========================================================================

@dataclass
class SystemView:
    view: str    # "app", "resource" or "sysconf"
    name: str    # "App", "Device.Resource" or ""
    svg: str


def convert_system_to_svgs(xml_text, type_lib_paths: List[str] = None, view: str = "all", name: str = None,
                           settings: BlockSizeSettings = None, show_shadow: bool = True,
                           show_grid: bool = False) -> List[SystemView]:
    """Convert the text of a .sys file to one SVG per selected view."""
    settings = settings or load_block_size_settings()
    paths = list(type_lib_paths or [])
    system = SystemParser().parse(xml_text)
    types = SystemTypeIndex(f.read_bytes() for p in paths for ext in ("*.res", "*.dev")
                            for f in sorted(Path(p).rglob(ext)))
    builder = NetworkViewBuilder(system, types)
    jobs = [("app", a.name, lambda a=a: builder.build_app(a)) for a in system.applications]
    jobs += [("resource", f"{d.name}.{r.name}", lambda d=d, r=r: builder.build_resource(d, r))
             for d in system.devices for r in d.resources]

    selected = [j for j in jobs if view in ("all", j[0]) and (name is None or j[1] == name)]
    if name is not None and not selected:
        available = ", ".join(j[1] for j in jobs if j[1] and view in ("all", j[0]))
        raise ValueError(f"No view named '{name}'. Available: {available}")

    resolver = TypeResolver(paths)
    result = []
    for kind, view_name, build in selected:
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

def convert_file(path: Path, args, settings: BlockSizeSettings, type_libs: List[str]):
    libs = type_libs + [str(path.parent)] if str(path.parent) not in type_libs else type_libs
    text = path.read_bytes()
    views = convert_system_to_svgs(text, libs, args.view, args.name, settings, not args.no_shadow, args.grid)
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
    parser.add_argument("--stdout", action="store_true", help="Print the single selected SVG")
    parser.add_argument("--batch", action="store_true", help="Convert all .sys files below a directory")
    parser.add_argument("--no-shadow", action="store_true", help="Disable drop shadow")
    parser.add_argument("--grid", action="store_true", help="Show background grid")
    parser.add_argument("--settings", help="Path to block_size_settings.ini")
    args = parser.parse_args()

    settings = load_block_size_settings(args.settings)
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

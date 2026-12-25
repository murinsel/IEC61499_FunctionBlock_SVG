#!/usr/bin/env python3
"""
IEC 61499 ECC to SVG Converter

Renders the execution control chart (ECC) of a basic function block (.fbt)
in 4diac IDE style. States and transitions keep their positions from the file.
"""

import argparse
import math
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

from iec61499_theme import THEMES, apply_theme
from iec61499_network_to_svg import (
    __version__, BlockSizeSettings, NetworkSVGRenderer, _xml_escape, embed_fonts, load_block_size_settings,
)

Point = Tuple[float, float]
Box = Tuple[float, float, float, float]  # x, y, width, height

NORMALS = {"top": (0, -1), "bottom": (0, 1), "left": (-1, 0), "right": (1, 0)}


class NoEccError(ValueError):
    """The file has no execution control chart."""


# ===========================================================================
# Data Model
# ===========================================================================

@dataclass
class State:
    name: str
    x: float
    y: float
    actions: List[Tuple[str, str]] = field(default_factory=list)  # (algorithm, output event)
    width: float = 0
    height: float = 0

    @property
    def center(self) -> Point:
        return self.x + self.width / 2, self.y + self.height / 2


@dataclass
class Transition:
    source: State
    destination: State
    condition: str
    x: float
    y: float
    number: int = 0  # position among the transitions of its source, 0 if it is the only one


@dataclass
class Ecc:
    states: List[State] = field(default_factory=list)  # the first one is the start state
    transitions: List[Transition] = field(default_factory=list)


def parse_ecc(xml_text) -> Ecc:
    """Read the ECC of a .fbt file. Positions stay in canvas units."""
    root = ET.fromstring(xml_text)
    elem = root.find(".//ECC")
    if elem is None or elem.find("ECState") is None:
        raise NoEccError(f"{root.get('Name', root.tag)} has no ECC")
    ecc = Ecc()
    by_name: Dict[str, State] = {}
    for s in elem.findall("ECState"):
        state = State(s.get("Name", ""), float(s.get("x") or 0), float(s.get("y") or 0),
                      [(a.get("Algorithm", ""), a.get("Output", "")) for a in s.findall("ECAction")])
        ecc.states.append(state)
        by_name[state.name] = state
    for t in elem.findall("ECTransition"):
        source, destination = t.get("Source", ""), t.get("Destination", "")
        if source not in by_name or destination not in by_name:
            print(f"Warning: transition {source} -> {destination} skipped, state not found", file=sys.stderr)
            continue
        ecc.transitions.append(Transition(by_name[source], by_name[destination], t.get("Condition", ""),
                                          float(t.get("x") or 0), float(t.get("y") or 0)))
    for state in ecc.states:
        outgoing = [t for t in ecc.transitions if t.source is state]
        if len(outgoing) > 1:
            for number, transition in enumerate(outgoing, 1):
                transition.number = number
    return ecc


# ===========================================================================
# Transition Routing (rules of the 4diac IDE)
# ===========================================================================

def _length(v: Point) -> float:
    return math.sqrt(v[0] * v[0] + v[1] * v[1])


def _unit(v: Point) -> Point:
    length = _length(v)
    return (v[0] / length, v[1] / length) if length >= 0.001 else (0.0, 0.0)


def _move(p: Point, direction: Point, distance: float) -> Point:
    return p[0] + direction[0] * distance, p[1] + direction[1] * distance


def bezier(p: List[Point], t: float) -> Point:
    """Point of a cubic Bezier curve."""
    u = 1 - t
    a, b, c, d = u * u * u, 3 * t * u * u, 3 * t * t * u, t * t * t
    return (a * p[0][0] + b * p[1][0] + c * p[2][0] + d * p[3][0],
            a * p[0][1] + b * p[1][1] + c * p[2][1] + d * p[3][1])


class TransitionRouter:
    """Computes the curve of a transition from its state edges through its stored point."""

    HANDLE_FACTOR, LOOP_FACTOR, MAX_HANDLE = 0.3, 1.1, 150

    def __init__(self, transitions: List[Transition]):
        self.transitions = transitions

    @staticmethod
    def edge(t: Transition, at_source: bool) -> str:
        """The edge of the state name on which a transition starts or ends."""
        state = t.source if at_source else t.destination
        cx, cy = state.center
        if t.source is t.destination:
            return "bottom" if (t.x < cx) == at_source else "top"
        dx, dy = t.x - cx, t.y - cy
        if abs(dy * state.width) > abs(dx * state.height):
            return "bottom" if dy > 0 else "top"
        if dx < 0:
            return "left"
        if state.actions:  # the actions cover the right edge
            return "bottom" if dy > 0 else "top"
        return "right"

    def anchor(self, t: Transition, at_source: bool) -> Point:
        """Ends on the same edge share it evenly, ordered by their stored points."""
        state = t.source if at_source else t.destination
        edge = self.edge(t, at_source)
        horizontal = edge in ("top", "bottom")
        ends = [(other.x if horizontal else other.y, end, other) for other in self.transitions
                for end in (False, True)
                if (other.source if end else other.destination) is state and self.edge(other, end) == edge]
        ends.sort(key=lambda e: (e[0], e[1]))
        index = next(i for i, e in enumerate(ends) if e[2] is t and e[1] == at_source)
        share = (index + 1) / (len(ends) + 1)
        if horizontal:
            return state.x + share * state.width, state.y + (state.height if edge == "bottom" else 0)
        return state.x + (state.width if edge == "right" else 0), state.y + share * state.height

    def route(self, t: Transition) -> List[Point]:
        """Seven points: two cubic Bezier curves that meet in the stored point."""
        middle = (t.x, t.y)
        start, end = self.anchor(t, True), self.anchor(t, False)
        first = (middle[0] - start[0], middle[1] - start[1])
        second = (end[0] - middle[0], end[1] - middle[1])
        if t.source is t.destination:
            reach = max(1, _length(first), _length(second))
            handle1 = handle2 = min(self.LOOP_FACTOR * reach, self.MAX_HANDLE)
            tangent = _unit((end[0] - start[0], end[1] - start[1]))
        else:
            handle1 = min(self.HANDLE_FACTOR * max(1, _length(first)), self.MAX_HANDLE)
            handle2 = min(self.HANDLE_FACTOR * max(1, _length(second)), self.MAX_HANDLE)
            a, b = _unit(first), _unit(second)
            tangent = _unit((a[0] + b[0], a[1] + b[1]))
            if tangent == (0.0, 0.0):
                tangent = b
        return [start, _move(start, NORMALS[self.edge(t, True)], handle1), _move(middle, tangent, -handle1),
                middle, _move(middle, tangent, handle2), _move(end, NORMALS[self.edge(t, False)], handle2), end]


# ===========================================================================
# SVG Renderer
# ===========================================================================

def _n(value: float) -> str:
    """Two decimals, rounded the same way in Python and JavaScript."""
    return f"{math.floor(value * 100 + 0.5) / 100:.2f}"


def _box_distance(p: Point, box: Box) -> float:
    x, y, w, h = box
    return _length((max(x - p[0], 0, p[0] - x - w), max(y - p[1], 0, p[1] - y - h)))


class EccRenderer:
    SCALE = 0.15
    MARGIN = 20
    PAD_X, PAD_Y = 6, 3            # around state names, algorithms and events
    LABEL_PAD_X, LABEL_PAD_Y = 4, 2
    SPINE, GAP, OVERLAP = 4, 1, 2  # bar left of the actions, gap between them, overlap with the name
    ARROW_LENGTH, ARROW_HALF = 7, 4
    NUMBER_RADIUS = 7

    STATE_COLOR, STATE_TEXT, SPINE_COLOR = "#4678BE", "#FFFFFF", "#5F91D2"
    ALGORITHM_COLOR, ALGORITHM_TEXT = "#D7E1EB", "#32323C"
    EVENT_COLOR, EVENT_TEXT = "#D7EBC3", "#2D3C23"
    TRANSITION_COLOR, TRANSITION_TEXT = "#AFB9C8", "#465064"

    def __init__(self, settings: BlockSizeSettings = None, show_shadow: bool = True):
        self.base = NetworkSVGRenderer(show_shadow=show_shadow, settings=settings)
        self.show_shadow = show_shadow
        self.font_size = self.base.FONT_SIZE
        self.line_height = self.font_size * 17 / 12
        self.boxes: List[Box] = []

    def _width(self, text: str) -> float:
        return self.base._measure_text(text) if text else 0

    def _rect(self, box: Box, fill: str, extra: str = "") -> str:
        x, y, w, h = box
        self.boxes.append(box)
        return f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" fill="{fill}"{extra}/>'

    def _text(self, x: float, y: float, text: str, fill: str, anchor: str = "start", size: float = None,
              extra: str = "") -> str:
        size = size or self.font_size
        return (f'<text x="{_n(x)}" y="{_n(y + size * 0.35)}" font-family="{self.base.FONT_FAMILY}"'
                f' font-size="{_n(size)}" fill="{fill}" text-anchor="{anchor}"{extra}>{_xml_escape(text)}</text>')

    # ----- States -----

    def _action_boxes(self, state: State) -> List[Tuple[Box, Box]]:
        """Boxes of algorithm and output event for every action."""
        algorithm_w = max((self._width(a) for a, _ in state.actions), default=0) + 2 * self.PAD_X
        event_w = max((self._width(e) for _, e in state.actions), default=0) + 2 * self.PAD_X
        x = state.x + state.width - self.OVERLAP + self.SPINE
        rows = []
        for i in range(len(state.actions)):
            y = state.y + i * (state.height + self.GAP)
            rows.append(((x, y, algorithm_w, state.height), (x + algorithm_w + self.GAP, y, event_w, state.height)))
        return rows

    def _render_state(self, state: State, is_start: bool) -> str:
        name_box = (state.x, state.y, state.width, state.height)
        parts = [f'    <g id="state_{_xml_escape(state.name)}" class="{"state start" if is_start else "state"}">']
        if self.show_shadow:
            parts.append("      " + self._rect(name_box, self.STATE_COLOR, ' filter="url(#dropShadow)"'))
        rows = self._action_boxes(state)
        if rows:
            left, last = state.x + state.width - self.OVERLAP, rows[-1][1]
            spine = (left, state.y, last[0] + last[2] - left, last[1] + last[3] - state.y)
            parts.append("      " + self._rect(spine, self.SPINE_COLOR))
        for (algorithm, event), (algorithm_box, event_box) in zip(state.actions, rows):
            middle = algorithm_box[1] + state.height / 2
            parts.append("      " + self._rect(algorithm_box, self.ALGORITHM_COLOR, ' class="algorithm"')
                         + self._text(algorithm_box[0] + self.PAD_X, middle, algorithm, self.ALGORITHM_TEXT))
            parts.append("      " + self._rect(event_box, self.EVENT_COLOR, ' class="event"')
                         + self._text(event_box[0] + self.PAD_X, middle, event, self.EVENT_TEXT))
        parts.append("      " + self._rect(name_box, self.STATE_COLOR, ' class="name"'))
        if is_start:
            inner = (state.x + 4, state.y + 4, state.width - 8, state.height - 8)
            parts.append("      " + self._rect(inner, self.ALGORITHM_COLOR))
        parts.append("      " + self._text(state.x + self.PAD_X, state.center[1], state.name,
                                           self.ALGORITHM_TEXT if is_start else self.STATE_TEXT))
        parts.append("    </g>")
        return "\n".join(parts)

    # ----- Transitions -----

    def _label_box(self, t: Transition) -> Box:
        w = self._width(t.condition) + 2 * self.LABEL_PAD_X
        h = self.line_height + 2 * self.LABEL_PAD_Y
        return t.x - w / 2, t.y - h / 2, w, h

    def _render_line(self, points: List[Point]) -> str:
        end, inward = points[6], _unit((points[5][0] - points[6][0], points[5][1] - points[6][1]))
        base = _move(end, inward, self.ARROW_LENGTH)
        side = (-inward[1], inward[0])
        arrow = [end, _move(base, side, self.ARROW_HALF), _move(base, side, -self.ARROW_HALF)]
        curve = [bezier(points[i:i + 4], k / 20) for i in (0, 3) for k in range(21)]
        self.boxes.extend((x, y, 0, 0) for x, y in curve + arrow)
        p = [f"{_n(x)},{_n(y)}" for x, y in points]
        return (f'    <path class="transition" d="M{p[0]} C{p[1]} {p[2]} {p[3]} C{p[4]} {p[5]} {p[6]}" fill="none"'
                f' stroke="{self.TRANSITION_COLOR}" stroke-width="2"/>\n    <polygon class="arrow" points="'
                + " ".join(f"{_n(x)},{_n(y)}" for x, y in arrow) + f'" fill="{self.TRANSITION_COLOR}"/>')

    def _number_position(self, points: List[Point], names: List[Box], labels: List[Box],
                         arrows: List[Point], numbers: List[Point]) -> Point:
        """First free place on the line, seen from the source state; else the one farthest from other numbers."""
        r = self.NUMBER_RADIUS
        best, best_gap = points[0], -1.0
        for k in range(1, 100):
            p = bezier(points[:4], k / 100)
            if (_length((p[0] - points[0][0], p[1] - points[0][1])) < r + 1
                    or any(_box_distance(p, box) < r for box in names)):
                continue
            gap = min([2 * r + 1] + [_length((p[0] - o[0], p[1] - o[1])) for o in numbers])
            if (gap == 2 * r + 1 and all(_box_distance(p, box) >= r for box in labels)
                    and all(_length((p[0] - a[0], p[1] - a[1])) >= r + self.ARROW_HALF for a in arrows)):
                return p
            if gap > best_gap:
                best, best_gap = p, gap
        return best

    def _render_number(self, number: int, p: Point) -> str:
        r = self.NUMBER_RADIUS
        self.boxes.append((p[0] - r, p[1] - r, 2 * r, 2 * r))
        return (f'    <circle class="number" cx="{_n(p[0])}" cy="{_n(p[1])}" r="{r}" fill="{self.TRANSITION_COLOR}"/>'
                + self._text(p[0], p[1], str(number), self.ALGORITHM_TEXT, "middle", self.font_size * 2 / 3,
                             ' data-theme="fixed"'))

    # ----- Diagram -----

    def render(self, ecc: Ecc) -> str:
        """Render an ECC as parsed; its positions are converted to pixels in place."""
        self.boxes = []
        for item in ecc.states + ecc.transitions:
            item.x *= self.SCALE
            item.y *= self.SCALE
        for state in ecc.states:
            state.width = self._width(state.name) + 2 * self.PAD_X
            state.height = self.line_height + 2 * self.PAD_Y

        router = TransitionRouter(ecc.transitions)
        routes = [router.route(t) for t in ecc.transitions]
        body = ['  <g id="states">']
        body += [self._render_state(s, i == 0) for i, s in enumerate(ecc.states)]
        names = list(self.boxes)
        labels: List[Box] = []
        body += ["  </g>", '  <g id="transitions">']
        body += [self._render_line(points) for points in routes]
        for t in ecc.transitions:
            box = self._label_box(t)
            if t.condition:
                labels.append(box)
                body.append("    " + self._rect(box, "#FFFFFF", ' class="condition" fill-opacity="0.82"')
                            + self._text(t.x, t.y, t.condition, self.TRANSITION_TEXT, "middle"))
        arrows = [_move(p[6], _unit((p[5][0] - p[6][0], p[5][1] - p[6][1])), self.ARROW_LENGTH / 2) for p in routes]
        numbers: List[Point] = []
        for t, points in zip(ecc.transitions, routes):
            if t.number:
                numbers.append(self._number_position(points, names, labels, arrows, numbers))
                body.append(self._render_number(t.number, numbers[-1]))
        body.append("  </g>")

        left, top = min(b[0] for b in self.boxes) - self.MARGIN, min(b[1] for b in self.boxes) - self.MARGIN
        width = max(b[0] + b[2] for b in self.boxes) + self.MARGIN - left
        height = max(b[1] + b[3] for b in self.boxes) + self.MARGIN - top
        background = (f'  <rect x="{_n(left)}" y="{_n(top)}" width="{_n(width)}" height="{_n(height)}"'
                      ' fill="#FFFFFF"/>')
        return "\n".join([self.base._svg_header(left, top, width, height), background] + body + ["</svg>"])


# ===========================================================================
# High-Level API and CLI
# ===========================================================================

def convert_ecc_to_svg(xml_text, settings: BlockSizeSettings = None, show_shadow: bool = True) -> str:
    """Convert the text of a .fbt file to an SVG of its ECC. Raises NoEccError without an ECC."""
    return EccRenderer(settings or load_block_size_settings(), show_shadow).render(parse_ecc(xml_text))


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert the ECC of IEC 61499 basic function blocks (.fbt) to SVG")
    parser.add_argument("input", help="Input .fbt file, or directory with --batch")
    parser.add_argument("-o", "--output", help="Output file, or directory with --batch")
    parser.add_argument("--stdout", action="store_true", help="Print the SVG")
    parser.add_argument("--batch", action="store_true", help="Convert all .fbt files with an ECC below a directory")
    parser.add_argument("--no-shadow", action="store_true", help="Disable drop shadow")
    parser.add_argument("--settings", help="Path to block_size_settings.ini (only [Font] is used)")
    parser.add_argument("--font", metavar="SPEC", help="CSS font-family stack or font file")
    parser.add_argument("--font-size", type=int, metavar="PX", help="Font size in pixels (default: 12)")
    parser.add_argument("--theme", choices=THEMES, default="light",
                        help="light (default), dark, or auto: one SVG that follows the viewer's setting")
    parser.add_argument("--embed-font", action="store_true",
                        help="Write the bundled TGL fonts into the SVG (about 100 KB each), "
                             "so that it looks right without installed fonts")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()
    if args.batch and args.stdout:
        parser.error("--batch cannot be combined with --stdout")

    settings = load_block_size_settings(args.settings)
    settings.font = args.font or settings.font
    settings.font_size = args.font_size or settings.font_size
    source = Path(args.input)
    if args.batch and not source.is_dir():
        parser.error(f"{source} is not a directory")
    files = sorted(f for f in source.rglob("*") if f.suffix.lower() == ".fbt") if args.batch else [source]
    failed = False
    for path in files:
        if args.batch:
            target = Path(args.output or source) / path.relative_to(source).with_suffix(".ecc.svg")
        else:
            target = Path(args.output) if args.output else path.with_suffix(".ecc.svg")
        try:
            svg = convert_ecc_to_svg(path.read_bytes(), settings, not args.no_shadow)
            if args.embed_font:
                svg = embed_fonts(svg)
            svg = apply_theme(svg, args.theme)
            if args.stdout:
                print(svg)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(svg, encoding="utf-8")
            print(f"Written to {target}")
        except NoEccError as error:
            if not args.batch:
                print(f"Error: {path}: {error}", file=sys.stderr)
                failed = True
        except (OSError, ValueError, ET.ParseError) as error:
            print(f"Error: {path}: {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

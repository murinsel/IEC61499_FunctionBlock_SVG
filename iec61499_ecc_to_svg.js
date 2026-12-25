#!/usr/bin/env node
/**
 * IEC 61499 ECC to SVG Converter
 *
 * Renders the execution control chart (ECC) of a basic function block (.fbt)
 * in 4diac IDE style. States and transitions keep their positions from the
 * file. In the browser, load iec61499_network_to_svg.js first.
 */

(function () {
"use strict";

const isNode = typeof module !== 'undefined' && module.exports;
/* global BlockSizeSettings, NetworkSVGRenderer, _xmlEscape, loadBlockSizeSettings */
const net = isNode ? require('./iec61499_network_to_svg.js')
    : { BlockSizeSettings, NetworkSVGRenderer, _xmlEscape, loadBlockSizeSettings };

const NORMALS = { top: [0, -1], bottom: [0, 1], left: [-1, 0], right: [1, 0] };

// ===========================================================================
// Data Model
// ===========================================================================

function attr(elem, name) {
    return elem.getAttribute(name) || "";
}

function num(elem, name) {
    return parseFloat(attr(elem, name) || "0");
}

function childrenOf(elem, tag) {
    return Array.from(elem.children).filter(c => c.tagName === tag);
}

function center(state) {
    return [state.x + state.width / 2, state.y + state.height / 2];
}

/**
 * Read the ECC of a .fbt file. Positions stay in canvas units.
 * @returns {{states: Object[], transitions: Object[]}} the first state is the start state; the number of a
 *     transition is its position among the transitions of its source, 0 if it is the only one
 */
function parseEcc(xmlText) {
    const doc = new DOMParser().parseFromString(xmlText, "text/xml");
    if (doc.getElementsByTagName("parsererror").length > 0) throw new Error("Invalid XML");
    const root = doc.documentElement;
    const elem = root.getElementsByTagName("ECC")[0];
    if (!elem || childrenOf(elem, "ECState").length === 0) {
        throw new Error(`${attr(root, "Name") || root.tagName} has no ECC`);
    }
    const states = childrenOf(elem, "ECState").map(s => ({
        name: attr(s, "Name"), x: num(s, "x"), y: num(s, "y"), width: 0, height: 0,
        actions: childrenOf(s, "ECAction").map(a => [attr(a, "Algorithm"), attr(a, "Output")])
    }));
    const byName = new Map(states.map(s => [s.name, s]));
    const transitions = [];
    for (const t of childrenOf(elem, "ECTransition")) {
        const source = attr(t, "Source"), destination = attr(t, "Destination");
        if (!byName.has(source) || !byName.has(destination)) {
            console.warn(`Warning: transition ${source} -> ${destination} skipped, state not found`);
            continue;
        }
        transitions.push({ source: byName.get(source), destination: byName.get(destination),
            condition: attr(t, "Condition"), x: num(t, "x"), y: num(t, "y"), number: 0 });
    }
    for (const state of states) {
        const outgoing = transitions.filter(t => t.source === state);
        if (outgoing.length > 1) outgoing.forEach((t, i) => { t.number = i + 1; });
    }
    return { states, transitions };
}

// ===========================================================================
// Transition Routing (rules of the 4diac IDE)
// ===========================================================================

function length([x, y]) {
    return Math.sqrt(x * x + y * y);
}

function unit(v) {
    const len = length(v);
    return len >= 0.001 ? [v[0] / len, v[1] / len] : [0, 0];
}

function minus(a, b) {
    return [a[0] - b[0], a[1] - b[1]];
}

function move(p, direction, distance) {
    return [p[0] + direction[0] * distance, p[1] + direction[1] * distance];
}

// Point of a cubic Bezier curve.
function bezier(p, t) {
    const u = 1 - t;
    const a = u * u * u, b = 3 * t * u * u, c = 3 * t * t * u, d = t * t * t;
    return [0, 1].map(i => a * p[0][i] + b * p[1][i] + c * p[2][i] + d * p[3][i]);
}

// Computes the curve of a transition from its state edges through its stored point.
class TransitionRouter {
    constructor(transitions) {
        this.HANDLE_FACTOR = 0.3;
        this.LOOP_FACTOR = 1.1;
        this.MAX_HANDLE = 150;
        this.transitions = transitions;
    }

    // The edge of the state name on which a transition starts or ends.
    edge(t, atSource) {
        const state = atSource ? t.source : t.destination;
        const [cx, cy] = center(state);
        if (t.source === t.destination) return (t.x < cx) === atSource ? "bottom" : "top";
        const dx = t.x - cx, dy = t.y - cy;
        if (Math.abs(dy * state.width) > Math.abs(dx * state.height)) return dy > 0 ? "bottom" : "top";
        if (dx < 0) return "left";
        if (state.actions.length > 0) return dy > 0 ? "bottom" : "top";  // the actions cover the right edge
        return "right";
    }

    // Ends on the same edge share it evenly, ordered by their stored points.
    anchor(t, atSource) {
        const state = atSource ? t.source : t.destination;
        const edge = this.edge(t, atSource);
        const horizontal = edge === "top" || edge === "bottom";
        const ends = this.transitions.flatMap(other => [false, true]
            .filter(end => (end ? other.source : other.destination) === state && this.edge(other, end) === edge)
            .map(end => ({ position: horizontal ? other.x : other.y, end, other })));
        ends.sort((a, b) => a.position - b.position || a.end - b.end);
        const index = ends.findIndex(e => e.other === t && e.end === atSource);
        const share = (index + 1) / (ends.length + 1);
        if (horizontal) return [state.x + share * state.width, state.y + (edge === "bottom" ? state.height : 0)];
        return [state.x + (edge === "right" ? state.width : 0), state.y + share * state.height];
    }

    // Seven points: two cubic Bezier curves that meet in the stored point.
    route(t) {
        const middle = [t.x, t.y];
        const start = this.anchor(t, true), end = this.anchor(t, false);
        const first = minus(middle, start), second = minus(end, middle);
        let handle1, handle2, tangent;
        if (t.source === t.destination) {
            const reach = Math.max(1, length(first), length(second));
            handle1 = handle2 = Math.min(this.LOOP_FACTOR * reach, this.MAX_HANDLE);
            tangent = unit(minus(end, start));
        } else {
            handle1 = Math.min(this.HANDLE_FACTOR * Math.max(1, length(first)), this.MAX_HANDLE);
            handle2 = Math.min(this.HANDLE_FACTOR * Math.max(1, length(second)), this.MAX_HANDLE);
            const a = unit(first), b = unit(second);
            tangent = unit([a[0] + b[0], a[1] + b[1]]);
            if (tangent[0] === 0 && tangent[1] === 0) tangent = b;
        }
        return [start, move(start, NORMALS[this.edge(t, true)], handle1), move(middle, tangent, -handle1),
            middle, move(middle, tangent, handle2), move(end, NORMALS[this.edge(t, false)], handle2), end];
    }
}

// ===========================================================================
// SVG Renderer
// ===========================================================================

// Two decimals, rounded the same way in Python and JavaScript.
function n(value) {
    return (Math.floor(value * 100 + 0.5) / 100).toFixed(2);
}

function boxDistance(p, [x, y, w, h]) {
    return length([Math.max(x - p[0], 0, p[0] - x - w), Math.max(y - p[1], 0, p[1] - y - h)]);
}

class EccRenderer {
    constructor(options = {}) {
        this.SCALE = 0.15;
        this.MARGIN = 20;
        this.PAD_X = 6;          // around state names, algorithms and events
        this.PAD_Y = 3;
        this.LABEL_PAD_X = 4;
        this.LABEL_PAD_Y = 2;
        this.SPINE = 4;          // bar left of the actions
        this.GAP = 1;            // between the actions
        this.OVERLAP = 2;        // of the bar with the name
        this.ARROW_LENGTH = 7;
        this.ARROW_HALF = 4;
        this.NUMBER_RADIUS = 7;

        this.STATE_COLOR = "#4678BE";
        this.STATE_TEXT = "#FFFFFF";
        this.SPINE_COLOR = "#5F91D2";
        this.ALGORITHM_COLOR = "#D7E1EB";
        this.ALGORITHM_TEXT = "#32323C";
        this.EVENT_COLOR = "#D7EBC3";
        this.EVENT_TEXT = "#2D3C23";
        this.TRANSITION_COLOR = "#AFB9C8";
        this.TRANSITION_TEXT = "#465064";

        this.showShadow = options.showShadow !== false;
        this.base = new net.NetworkSVGRenderer({ showShadow: this.showShadow, settings: options.settings });
        this.fontSize = this.base.FONT_SIZE;
        this.lineHeight = this.fontSize * 17 / 12;
        this.boxes = [];
    }

    _width(text) {
        return text ? this.base._measureText(text) : 0;
    }

    _rect(box, fill, extra = "") {
        const [x, y, w, h] = box;
        this.boxes.push(box);
        return `<rect x="${n(x)}" y="${n(y)}" width="${n(w)}" height="${n(h)}" fill="${fill}"${extra}/>`;
    }

    _text(x, y, text, fill, anchor = "start", size = this.fontSize, extra = "") {
        return `<text x="${n(x)}" y="${n(y + size * 0.35)}" font-family="${this.base.FONT_FAMILY}"`
            + ` font-size="${n(size)}" fill="${fill}" text-anchor="${anchor}"${extra}>${net._xmlEscape(text)}</text>`;
    }

    // ----- States -----

    // Boxes of algorithm and output event for every action.
    _actionBoxes(state) {
        const algorithmW = Math.max(0, ...state.actions.map(([a]) => this._width(a))) + 2 * this.PAD_X;
        const eventW = Math.max(0, ...state.actions.map(([, e]) => this._width(e))) + 2 * this.PAD_X;
        const x = state.x + state.width - this.OVERLAP + this.SPINE;
        return state.actions.map((_, i) => {
            const y = state.y + i * (state.height + this.GAP);
            return [[x, y, algorithmW, state.height], [x + algorithmW + this.GAP, y, eventW, state.height]];
        });
    }

    _renderState(state, isStart) {
        const nameBox = [state.x, state.y, state.width, state.height];
        const parts = [`    <g id="state_${net._xmlEscape(state.name)}" class="${isStart ? "state start" : "state"}">`];
        if (this.showShadow) {
            parts.push("      " + this._rect(nameBox, this.STATE_COLOR, ' filter="url(#dropShadow)"'));
        }
        const rows = this._actionBoxes(state);
        if (rows.length > 0) {
            const left = state.x + state.width - this.OVERLAP, last = rows[rows.length - 1][1];
            const spine = [left, state.y, last[0] + last[2] - left, last[1] + last[3] - state.y];
            parts.push("      " + this._rect(spine, this.SPINE_COLOR));
        }
        state.actions.forEach(([algorithm, event], i) => {
            const [algorithmBox, eventBox] = rows[i];
            const middle = algorithmBox[1] + state.height / 2;
            parts.push("      " + this._rect(algorithmBox, this.ALGORITHM_COLOR, ' class="algorithm"')
                + this._text(algorithmBox[0] + this.PAD_X, middle, algorithm, this.ALGORITHM_TEXT));
            parts.push("      " + this._rect(eventBox, this.EVENT_COLOR, ' class="event"')
                + this._text(eventBox[0] + this.PAD_X, middle, event, this.EVENT_TEXT));
        });
        parts.push("      " + this._rect(nameBox, this.STATE_COLOR, ' class="name"'));
        if (isStart) {
            const inner = [state.x + 4, state.y + 4, state.width - 8, state.height - 8];
            parts.push("      " + this._rect(inner, this.ALGORITHM_COLOR));
        }
        parts.push("      " + this._text(state.x + this.PAD_X, center(state)[1], state.name,
            isStart ? this.ALGORITHM_TEXT : this.STATE_TEXT));
        parts.push("    </g>");
        return parts.join("\n");
    }

    // ----- Transitions -----

    _labelBox(t) {
        const w = this._width(t.condition) + 2 * this.LABEL_PAD_X;
        const h = this.lineHeight + 2 * this.LABEL_PAD_Y;
        return [t.x - w / 2, t.y - h / 2, w, h];
    }

    _renderLine(points) {
        const end = points[6], inward = unit(minus(points[5], end));
        const base = move(end, inward, this.ARROW_LENGTH);
        const side = [-inward[1], inward[0]];
        const arrow = [end, move(base, side, this.ARROW_HALF), move(base, side, -this.ARROW_HALF)];
        for (const i of [0, 3]) {
            for (let k = 0; k <= 20; k++) this.boxes.push([...bezier(points.slice(i, i + 4), k / 20), 0, 0]);
        }
        for (const corner of arrow) this.boxes.push([...corner, 0, 0]);
        const text = list => list.map(([x, y]) => `${n(x)},${n(y)}`);
        const p = text(points);
        return `    <path class="transition" d="M${p[0]} C${p[1]} ${p[2]} ${p[3]} C${p[4]} ${p[5]} ${p[6]}" fill="none"`
            + ` stroke="${this.TRANSITION_COLOR}" stroke-width="2"/>\n    <polygon class="arrow" points="`
            + `${text(arrow).join(" ")}" fill="${this.TRANSITION_COLOR}"/>`;
    }

    // First free place on the line, seen from the source state; else the one farthest from other numbers.
    _numberPosition(points, names, labels, arrows, numbers) {
        const r = this.NUMBER_RADIUS;
        let best = points[0], bestGap = -1;
        for (let k = 1; k < 100; k++) {
            const p = bezier(points.slice(0, 4), k / 100);
            if (length(minus(p, points[0])) < r + 1 || names.some(box => boxDistance(p, box) < r)) continue;
            const gap = Math.min(2 * r + 1, ...numbers.map(other => length(minus(p, other))));
            if (gap === 2 * r + 1 && labels.every(box => boxDistance(p, box) >= r)
                && arrows.every(a => length(minus(p, a)) >= r + this.ARROW_HALF)) return p;
            if (gap > bestGap) [best, bestGap] = [p, gap];
        }
        return best;
    }

    _renderNumber(number, p) {
        const r = this.NUMBER_RADIUS;
        this.boxes.push([p[0] - r, p[1] - r, 2 * r, 2 * r]);
        return `    <circle class="number" cx="${n(p[0])}" cy="${n(p[1])}" r="${r}" fill="${this.TRANSITION_COLOR}"/>`
            + this._text(p[0], p[1], String(number), this.ALGORITHM_TEXT, "middle", this.fontSize * 2 / 3,
                ' data-theme="fixed"');
    }

    // ----- Diagram -----

    // Render an ECC as parsed; its positions are converted to pixels in place.
    render(ecc) {
        this.boxes = [];
        for (const item of [...ecc.states, ...ecc.transitions]) {
            item.x *= this.SCALE;
            item.y *= this.SCALE;
        }
        for (const state of ecc.states) {
            state.width = this._width(state.name) + 2 * this.PAD_X;
            state.height = this.lineHeight + 2 * this.PAD_Y;
        }

        const router = new TransitionRouter(ecc.transitions);
        const routes = ecc.transitions.map(t => router.route(t));
        const body = ['  <g id="states">', ...ecc.states.map((s, i) => this._renderState(s, i === 0))];
        const names = [...this.boxes], labels = [];
        body.push("  </g>", '  <g id="transitions">', ...routes.map(points => this._renderLine(points)));
        for (const t of ecc.transitions) {
            const box = this._labelBox(t);
            if (t.condition) {
                labels.push(box);
                body.push("    " + this._rect(box, "#FFFFFF", ' class="condition" fill-opacity="0.82"')
                    + this._text(t.x, t.y, t.condition, this.TRANSITION_TEXT, "middle"));
            }
        }
        const arrows = routes.map(p => move(p[6], unit(minus(p[5], p[6])), this.ARROW_LENGTH / 2));
        const numbers = [];
        ecc.transitions.forEach((t, i) => {
            if (!t.number) return;
            numbers.push(this._numberPosition(routes[i], names, labels, arrows, numbers));
            body.push(this._renderNumber(t.number, numbers[numbers.length - 1]));
        });
        body.push("  </g>");

        const left = Math.min(...this.boxes.map(b => b[0])) - this.MARGIN;
        const top = Math.min(...this.boxes.map(b => b[1])) - this.MARGIN;
        const width = Math.max(...this.boxes.map(b => b[0] + b[2])) + this.MARGIN - left;
        const height = Math.max(...this.boxes.map(b => b[1] + b[3])) + this.MARGIN - top;
        const background = `  <rect x="${n(left)}" y="${n(top)}" width="${n(width)}" height="${n(height)}"`
            + ' fill="#FFFFFF"/>';
        return [this.base._svgHeader(left, top, width, height), background, ...body, "</svg>"].join("\n");
    }
}

// ===========================================================================
// High-Level API, Exports and Node.js CLI
// ===========================================================================

/**
 * Convert the text of a .fbt file to an SVG of its ECC. Throws if there is none.
 * @param {string} xmlText - Content of the .fbt file
 * @param {Object} options - showShadow, settings or settingsIni
 * @returns {string} SVG
 */
function convertEccToSvg(xmlText, options = {}) {
    const settings = options.settings || net.loadBlockSizeSettings(options.settingsIni);
    return new EccRenderer({ showShadow: options.showShadow, settings }).render(parseEcc(xmlText));
}

function main(argv) {
    const fs = require('fs');
    const path = require('path');
    const usage = 'Usage: node iec61499_ecc_to_svg.js input.fbt [-o output.svg] [--stdout] [--no-shadow]'
        + ' [--settings file.ini] [--font FAMILY] [--font-size PX] [--embed-font] [--theme light|dark|auto] [--version]';
    if (argv.includes('--version')) {
        console.log(`iec61499_ecc_to_svg.js ${net.VERSION}`);
        return;
    }
    const args = { showShadow: true, theme: "light" };
    const takeValue = { "-o": "output", "--output": "output", "--settings": "settings", "--font": "font", "--font-size": "fontSize",
        "--theme": "theme" };
    for (let i = 0; i < argv.length; i++) {
        if (argv[i] in takeValue) {
            if (i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
            args[takeValue[argv[i]]] = argv[++i];
        } else if (argv[i] === "--stdout") args.stdout = true;
        else if (argv[i] === "--embed-font") args.embedFont = true;
        else if (argv[i] === "--no-shadow") args.showShadow = false;
        else if (!argv[i].startsWith("-") && !args.input) args.input = argv[i];
        else throw new Error(`Unknown argument ${argv[i]}\n${usage}`);
    }
    if (!args.input) throw new Error(usage);

    if (typeof DOMParser === 'undefined') {
        const { JSDOM } = require('jsdom');
        global.DOMParser = new JSDOM().window.DOMParser;
    }
    const defaultIni = path.join(__dirname, 'block_size_settings.ini');
    const iniPath = args.settings || (fs.existsSync(defaultIni) ? defaultIni : null);
    const settings = net.loadBlockSizeSettings(iniPath ? fs.readFileSync(iniPath, 'utf-8') : null);
    if (args.font) settings.font = args.font;
    if (args.fontSize) settings.fontSize = parseInt(args.fontSize, 10);
    let svg = convertEccToSvg(fs.readFileSync(args.input, 'utf-8'), { showShadow: args.showShadow, settings });
    if (args.embedFont) svg = net.embedFonts(svg);
    svg = require('./iec61499_theme.js').applyTheme(svg, args.theme);
    if (args.stdout) {
        console.log(svg);
        return;
    }
    const { dir, name } = path.parse(args.input);
    const target = args.output || path.join(dir, `${name}.ecc.svg`);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, svg, 'utf-8');
    console.log(`Written to ${target}`);
}

if (isNode) {
    module.exports = { convertEccToSvg, parseEcc, TransitionRouter, EccRenderer };
    if (require.main === module) {
        try {
            main(process.argv.slice(2));
        } catch (error) {
            console.error(`Error: ${error.message}`);
            process.exit(1);
        }
    }
} else {
    Object.assign(window, { convertEccToSvg });
}
})();

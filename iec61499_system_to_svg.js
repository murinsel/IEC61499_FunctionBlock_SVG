#!/usr/bin/env node
/**
 * IEC 61499 System to SVG Converter
 *
 * Renders the applications, resources and the system configuration of a .sys
 * file as separate SVGs in 4diac IDE style. In the browser, load
 * iec61499_network_to_svg.js first.
 */

(function () {
"use strict";

const isNode = typeof module !== 'undefined' && module.exports;
const net = isNode ? require('./iec61499_network_to_svg.js') : {
    BlockSizeSettings, FBInstance, NetworkLayoutEngine, NetworkModel, NetworkParser, NetworkSVGRenderer,
    Port, TypeResolver, _commentLines, _shortText, _truncateLabel, _xmlEscape, loadBlockSizeSettings, renderNetworkModel
};

const DEFAULT_COLOR = "#A0A0A0";
const VIEWS = ["app", "resource", "sysconf"];

function warn(message) {
    console.warn(`Warning: ${message}`);
}

function shortName(typeName) {
    return typeName.split("::").pop();
}

function attr(elem, name) {
    return elem.getAttribute(name) || "";
}

function num(elem, name) {
    return parseFloat(attr(elem, name) || "0");
}

function childrenOf(elem, tag) {
    return Array.from(elem.children).filter(c => c.tagName === tag);
}

function childOf(elem, tag) {
    return childrenOf(elem, tag)[0] || null;
}

function parseXml(text) {
    const doc = new DOMParser().parseFromString(text, "text/xml");
    if (doc.getElementsByTagName("parsererror").length > 0) throw new Error("Invalid XML");
    return doc.documentElement;
}

function toHex(values) {
    return "#" + values.map(v => v.toString(16).padStart(2, "0").toUpperCase()).join("");
}

function parseColor(elem) {
    for (const a of childrenOf(elem, "Attribute")) {
        if (attr(a, "Name") !== "Color") continue;
        const match = attr(a, "Value").match(/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*$/);
        const values = match ? match.slice(1).map(Number) : [];
        if (match && values.every(v => v <= 255)) return toHex(values);
    }
    return DEFAULT_COLOR;
}

// Scale HSL lightness by 0.6, the counterpart of the renderer's _lighterColor.
function darkerColor(hexColor) {
    const [r, g, b] = [1, 3, 5].map(i => parseInt(hexColor.substr(i, 2), 16) / 255);
    const max = Math.max(r, g, b), min = Math.min(r, g, b), delta = max - min;
    const light = (max + min) / 2;
    let hue = 0, sat = 0;
    if (delta > 0) {
        sat = delta / (1 - Math.abs(2 * light - 1));
        if (max === r) hue = ((g - b) / delta + 6) % 6;
        else if (max === g) hue = (b - r) / delta + 2;
        else hue = (r - g) / delta + 4;
    }
    const l = light * 0.6;
    const channel = n => {
        const k = (n + hue * 2) % 12;
        return Math.floor((l - sat * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))) * 255 + 0.5);
    };
    return toHex([channel(0), channel(8), channel(4)]);
}

// ===========================================================================
// Parser
// ===========================================================================

// Parses a .sys file and validates its cross references.
class SystemParser {
    parse(xmlText) {
        const root = parseXml(xmlText);
        if (root.tagName !== "System") throw new Error(`Not a system file: root element is ${root.tagName}`);
        const system = {
            name: attr(root, "Name") || "Unknown",
            comment: attr(root, "Comment"),
            applications: childrenOf(root, "Application").map(a => ({
                name: attr(a, "Name"), comment: attr(a, "Comment"), network: childOf(a, "SubAppNetwork")
            })),
            devices: childrenOf(root, "Device").map(d => ({
                name: attr(d, "Name"), typeName: attr(d, "Type"), x: num(d, "x"), y: num(d, "y"), color: parseColor(d),
                parameters: Object.fromEntries(childrenOf(d, "Parameter").map(p => [attr(p, "Name"), attr(p, "Value")])),
                resources: childrenOf(d, "Resource").map(r => ({
                    name: attr(r, "Name"), typeName: attr(r, "Type"), comment: attr(r, "Comment"),
                    network: childOf(r, "FBNetwork")
                }))
            })),
            segments: childrenOf(root, "Segment").map(s => ({
                name: attr(s, "Name"), typeName: attr(s, "Type"), x: num(s, "x"), y: num(s, "y"),
                width: num(s, "dx1"), color: parseColor(s)
            })),
            links: [],
            mappings: new Map()   // "App.FB" -> { color, resource }
        };
        this._parseLinks(root, system);
        this._parseMappings(root, system);
        return system;
    }

    _parseLinks(root, system) {
        for (const link of childrenOf(root, "Link")) {
            const segment = attr(link, "SegmentName"), device = attr(link, "CommResource");
            if (system.segments.some(s => s.name === segment) && system.devices.some(d => d.name === device)) {
                system.links.push([segment, device]);
            } else {
                warn(`ignoring link ${segment} - ${device}: unknown segment or device`);
            }
        }
    }

    _parseMappings(root, system) {
        const elements = new Set();
        for (const app of system.applications) {
            if (!app.network) continue;
            for (const elem of [...childrenOf(app.network, "FB"), ...childrenOf(app.network, "SubApp")]) {
                elements.add(`${app.name}.${attr(elem, "Name")}`);
            }
        }
        const targets = new Map(system.segments.map(s => [s.name, { color: s.color, resource: "" }]));
        for (const device of system.devices) {
            for (const resource of device.resources) {
                const key = `${device.name}.${resource.name}`;
                targets.set(key, { color: device.color, resource: key });
            }
        }
        for (const mapping of childrenOf(root, "Mapping")) {
            const source = attr(mapping, "From"), dest = attr(mapping, "To");
            const parts = dest.split(".");
            const target = targets.get(parts.slice(0, 2).join(".")) || targets.get(parts[0]);
            if (elements.has(source) && target) system.mappings.set(source, target);
            else warn(`ignoring mapping ${source} -> ${dest}: unknown element or target`);
        }
    }
}

// Finds resource and device types among the contents of .res and .dev files.
class SystemTypeIndex {
    constructor(xmlTexts) {
        this._types = [];
        for (const text of xmlTexts) {
            let root;
            try { root = parseXml(text); } catch (e) { continue; }
            const info = childOf(root, "CompilerInfo");
            const versions = childrenOf(root, "VersionInfo").map(v => (attr(v, "Version").match(/\d+/g) || []).map(Number));
            this._types.push({
                tag: root.tagName, name: attr(root, "Name"), root,
                packageName: info ? attr(info, "packageName") : "",
                version: versions.sort(SystemTypeIndex._compare).pop() || []
            });
        }
    }

    static _compare(a, b) {
        for (let i = 0; i < Math.max(a.length, b.length); i++) {
            const diff = (a[i] ?? -1) - (b[i] ?? -1);
            if (diff) return diff;
        }
        return 0;
    }

    find(tag, typeName) {
        const packageName = typeName.split("::").slice(0, -1).join("::");
        const candidates = this._types.filter(t => t.tag === tag && t.name === shortName(typeName));
        candidates.sort((a, b) => (b.packageName === packageName) - (a.packageName === packageName)
            || SystemTypeIndex._compare(b.version, a.version));
        return candidates.length ? candidates[0].root : null;
    }
}

// ===========================================================================
// Network Views
// ===========================================================================

function title(path, comment) {
    return comment ? `${path} - ${comment}` : path;
}

function splitEndpoint(endpoint) {
    const dot = endpoint.indexOf(".");
    return dot < 0 ? [endpoint, ""] : [endpoint.slice(0, dot), endpoint.slice(dot + 1)];
}

// Translates applications and resources into network models.
class NetworkViewBuilder {
    constructor(system, types) {
        this.system = system;
        this.types = types;
    }

    _load(network) {
        const model = new net.NetworkModel();
        if (!network) return model;
        new net.NetworkParser()._parseNetworkContents(network, model);
        const inline = new Map(childrenOf(network, "SubApp")
            .filter(e => !attr(e, "Type") && childOf(e, "SubAppInterfaceList"))
            .map(e => [attr(e, "Name"), e]));
        const extractor = new net.TypeResolver();
        for (const inst of model.instances) {
            if (inst.isSubapp && inline.has(inst.name)) {
                const iface = extractor._extractInterface(inline.get(inst.name));
                for (const key of ["eventInputs", "eventOutputs", "dataInputs", "dataOutputs", "plugs", "sockets"]) {
                    inst[key] = iface[key];
                }
                inst.interfaceFixed = true;
            }
        }
        return model;
    }

    _known(conn, names, where) {
        for (const endpoint of [conn.source, conn.destination]) {
            if (!names.has(splitEndpoint(endpoint)[0])) {
                warn(`${where}: skipping connection ${conn.source} -> ${conn.destination}: unknown endpoint`);
                return false;
            }
        }
        return true;
    }

    buildApp(app, links = []) {
        const model = this._load(app.network);
        model.name = app.name;
        model.rootType = "Application";
        model.comment = title(`${this.system.name}.${app.name}`, app.comment);
        for (const inst of model.instances) {
            const target = this.system.mappings.get(`${app.name}.${inst.name}`);
            if (target) inst.mappingColor = target.color;
        }
        const names = new Set(model.instances.map(i => i.name));
        model.connections = model.connections.filter(c => this._known(c, names, model.comment));
        model.links = this._linksOf(app, links, names);
        return model;
    }

    // Links name their blocks "App.Block"; those of other applications are left out.
    _linksOf(app, links, names) {
        const front = `${app.name}.`;
        const inApp = links.filter(l => l.source.startsWith(front) && l.target.startsWith(front))
            .map(l => ({ ...l, source: l.source.slice(front.length), target: l.target.slice(front.length) }));
        return inApp.filter(l => {
            const isKnown = names.has(l.source) && names.has(l.target);
            if (!isKnown) warn(`${app.name}: skipping link ${l.source} -> ${l.target}: unknown block`);
            return isKnown;
        });
    }

    buildResource(device, resource) {
        const path = `${device.name}.${resource.name}`;
        const model = new net.NetworkModel();
        model.name = resource.name;
        model.rootType = "Resource";
        model.comment = title(`${this.system.name}.${path}`, resource.comment);

        const local = this._load(resource.network);
        for (const inst of this._typeInstances(resource, local, model)) {
            inst.isTypeFb = true;
            model.instances.push(inst);
        }
        model.instances.push(...local.instances);

        const appConnections = [];
        for (const app of this.system.applications) appConnections.push(...this._addMapped(app, path, model));

        const names = new Set(model.instances.map(i => i.name));
        for (const conn of local.connections) {
            conn.source = this._localEndpoint(conn.source, names);
            conn.destination = this._localEndpoint(conn.destination, names);
            model.connections.push(conn);
        }
        model.connections = model.connections.filter(c => this._known(c, names, path));
        model.connections.push(...appConnections);
        return model;
    }

    _typeInstances(resource, local, model) {
        const root = this.types.find("ResourceType", resource.typeName);
        if (root) {
            const typed = this._load(childOf(root, "FBNetwork"));
            model.connections.push(...typed.connections);
            return typed.instances;
        }
        warn(`resource type ${resource.typeName} not found`);
        const usesStart = local.connections.some(c =>
            [c.source, c.destination].some(e => splitEndpoint(e)[0] === "START"));
        if (!usesStart || local.instances.some(i => i.name === "START")) return [];
        const start = new net.FBInstance("START", "E_RESTART", 100, 0);
        start.fbType = "ServiceInterfaceFB";
        start.interfaceFixed = true;
        start.eventOutputs = ["COLD", "WARM", "STOP"].map(n => new net.Port(n, "Event"));
        return [start];
    }

    // Add the FBs mapped to this resource and return the connections among them.
    _addMapped(app, path, model) {
        const network = this._load(app.network);
        const targets = new Map(network.instances.map(i => [i.name, this.system.mappings.get(`${app.name}.${i.name}`)]));
        const mapped = new Map();
        for (const inst of network.instances) {
            const target = targets.get(inst.name);
            if (target && target.resource === path) {
                mapped.set(inst.name, inst);
                inst.displayName = inst.name;
                inst.name = `${app.name}/${inst.name}`;
                inst.mappingColor = target.color;
                model.instances.push(inst);
            }
        }

        const inner = [];
        for (const conn of network.connections) {
            const [src, srcPort] = splitEndpoint(conn.source);
            const [dst, dstPort] = splitEndpoint(conn.destination);
            if (mapped.has(src) && mapped.has(dst)) {
                conn.source = `${app.name}/${conn.source}`;
                conn.destination = `${app.name}/${conn.destination}`;
                inner.push(conn);
                continue;
            }
            for (const [here, port, there, therePort] of [[src, srcPort, dst, dstPort], [dst, dstPort, src, srcPort]]) {
                const target = targets.get(there);
                if (mapped.has(here) && target && target.resource) {
                    const links = mapped.get(here).portLinks;
                    (links[port] = links[port] || []).push(`${target.resource}.${there}.${therePort}`);
                }
            }
        }
        return inner;
    }

    // Rewrite App.FB.Port to App/FB.Port; local FB.Port stays as it is.
    _localEndpoint(endpoint, names) {
        const parts = endpoint.split(".");
        if (parts.length >= 3 && names.has(`${parts[0]}/${parts[1]}`)) {
            return `${parts[0]}/${parts[1]}.${parts.slice(2).join(".")}`;
        }
        return endpoint;
    }
}

// ===========================================================================
// System Configuration View
// ===========================================================================

// Route a link from the segment to the device border like 4diac's LinkConnectionRouter.
// Boxes are [x, y, w, h].
function linkPoints([dx, dy, dw, dh], [sx, sy, sw, sh]) {
    const cx = dx + dw / 2, cy = dy + dh / 2, mx = sx + sw / 2, my = sy + sh / 2;
    const reach = Math.max(Math.abs(mx - cx) / dw, Math.abs(my - cy) / dh);
    const end = reach ? [cx + (mx - cx) * 0.5 / reach, cy + (my - cy) * 0.5 / reach] : [cx, dy];
    if (end[0] < sx) return [[sx, my], [end[0], my], end];
    if (end[0] > sx + sw) return [[sx + sw, my], [end[0], my], end];
    return [[end[0], cy > my ? sy + sh : sy], end];
}

// Renders devices, resources, segments and links.
class SystemConfigRenderer {
    constructor(types, options) {
        this.LINE_HEIGHT = 17;
        this.MIN_WIDTH = 1112;
        this.MIN_HEIGHT = 574;
        this.HEADER_HEIGHT = 25;
        this.PAD_V = 117;
        this.CLEARANCE = 20;
        this.types = types;
        this.settings = options.settings;
        this.layout = new net.NetworkLayoutEngine(options.settings);
        this.renderer = new net.NetworkSVGRenderer(options);
        this.shadow = options.showShadow !== false ? ' filter="url(#dropShadow)"' : "";
    }

    // Fixed text keeps its color in the dark theme because it stands on a color from the file.
    _text(x, y, text, { anchor = "start", italic = false, bold = false, fixed = false, maxLen = 0 } = {}) {
        const r = this.renderer;
        return `<text x="${x.toFixed(1)}" y="${(y + r.FONT_SIZE * 0.35).toFixed(1)}"`
            + ` font-family="${italic ? r.FONT_FAMILY_ITALIC : r.FONT_FAMILY}" font-size="${r.FONT_SIZE}"`
            + `${bold ? ' font-weight="bold"' : ""} fill="#000000" text-anchor="${anchor}"${fixed ? ' data-theme="fixed"' : ""}>${net._shortText(text, maxLen)}</text>`;
    }

    _width(text, italic = false) {
        return this.layout._measureText(text, italic);
    }

    _devicePorts(device) {
        const root = this.types.find("DeviceType", device.typeName);
        if (!root) warn(`device type ${device.typeName} not found`);
        const ports = root ? Array.from(root.getElementsByTagName("VarDeclaration"))
            .map(v => new net.Port(attr(v, "Name"), attr(v, "Type"))) : [];
        const known = new Set(ports.map(p => p.name));
        return ports.concat(Object.keys(device.parameters).filter(n => !known.has(n)).map(n => new net.Port(n, "WSTRING")));
    }

    // Render "name : type" starting at x.
    _nameAndType(x, y, name, typeName, bold) {
        const nameW = this._width(name), colonW = this._width(":");
        return this._text(x, y, name, { bold, fixed: true }) + this._text(x + nameW + 5, y, ":", { fixed: true })
            + this._text(x + nameW + 10 + colonW, y, typeName, { italic: true, fixed: true });
    }

    _nameAndTypeWidth(name, typeName) {
        return this._width(name) + 10 + this._width(":") + this._width(typeName, true);
    }

    _renderSegment(segment, [x, y, w, h]) {
        const typeName = shortName(segment.typeName);
        const textX = x + (w - this._nameAndTypeWidth(segment.name, typeName)) / 2;
        return `    <g id="segment_${net._xmlEscape(segment.name)}"><rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}"`
            + ` height="${h.toFixed(1)}" rx="6" fill="${segment.color}" data-theme="fixed"${this.shadow}/>`
            + `${this._nameAndType(textX, y + h / 2, segment.name, typeName, true)}</g>`;
    }

    _deviceSize(device, ports) {
        const lh = this.LINE_HEIGHT;
        const width = Math.max(
            this._width(device.name), this._width(shortName(device.typeName), true) + 10,
            ...ports.map(p => this._width(p.name) + 12),
            ...device.resources.map(r => this._nameAndTypeWidth(r.name, shortName(r.typeName)) + 10));
        const height = (lh + 11) + (lh * ports.length + 1) + (lh + 4) * device.resources.length;
        return [width, height];
    }

    _paramText(device, port) {
        if (!(port.name in device.parameters)) return "";
        return net._truncateLabel(device.parameters[port.name], this.settings.maxValueLabelSize);
    }

    _renderDevice(device, ports, [x, y, w, h]) {
        const lh = this.LINE_HEIGHT;
        const line = at => `<line x1="${x.toFixed(1)}" y1="${(at + 0.5).toFixed(1)}" x2="${(x + w).toFixed(1)}" y2="${(at + 0.5).toFixed(1)}"`
            + ` stroke="${darkerColor(device.color)}" stroke-width="1" data-theme="fixed"/>`;
        const parts = [
            `    <g id="device_${net._xmlEscape(device.name)}">`,
            this._text(x + w / 2, y - lh / 2, device.name, { anchor: "middle", bold: true }),
            `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="3" fill="${device.color}" data-theme="fixed"${this.shadow}/>`,
            this._text(x + w / 2, y + lh / 2, shortName(device.typeName), { anchor: "middle", italic: true, fixed: true })
        ];
        let cur = y + lh + 10;
        parts.push(line(cur));
        cur += 1;
        for (const port of ports) {
            const mid = cur + lh / 2;
            parts.push(`<polygon points="${x.toFixed(1)},${(mid - 5).toFixed(1)} ${(x + 5).toFixed(1)},${mid.toFixed(1)} ${x.toFixed(1)},${(mid + 5).toFixed(1)}"`
                + ` fill="${this.renderer._getPortColor(port.portType)}" data-theme="fixed"/>`);
            parts.push(this._text(x + 6, mid, port.name, { fixed: true }));
            const value = device.parameters[port.name];
            if (value) parts.push(this._text(x - 3, mid, value, { anchor: "end", maxLen: this.settings.maxValueLabelSize }));
            cur += lh;
        }
        parts.push(line(cur));
        cur += 1;
        for (const resource of device.resources) {
            parts.push(this._nameAndType(x + 5, cur + (lh + 4) / 2, resource.name, shortName(resource.typeName), false));
            cur += lh + 4;
        }
        parts.push("</g>");
        return parts.join("");
    }

    render(system) {
        const scale = this.layout.SCALE, lh = this.LINE_HEIGHT;
        const body = [], links = [], xs = [], ys = [];
        const segmentBoxes = new Map(), deviceBoxes = new Map(), colors = new Map();

        for (const s of system.segments) {
            segmentBoxes.set(s.name, [s.x * scale, s.y * scale, s.width * scale, lh + 12]);
            colors.set(s.name, s.color);
        }
        for (const device of system.devices) {
            const ports = this._devicePorts(device);
            const [width, height] = this._deviceSize(device, ports);
            const x = device.x * scale, y = device.y * scale + lh;
            deviceBoxes.set(device.name, [x, y - lh, width, height + lh]);
            body.push(this._renderDevice(device, ports, [x, y, width, height]));
            for (const p of ports) xs.push(x - 3 - this._width(this._paramText(device, p)));
        }
        for (const [segmentName, deviceName] of system.links) {
            const points = linkPoints(deviceBoxes.get(deviceName), segmentBoxes.get(segmentName));
            for (const [px, py] of points) {
                xs.push(px);
                ys.push(py);
            }
            links.push(`    <polyline class="link" points="${points.map(p => p.map(v => v.toFixed(1)).join(",")).join(" ")}" fill="none"`
                + ` stroke="${colors.get(segmentName)}" stroke-width="3" data-theme="fixed"/>`);
        }
        const segments = system.segments.map(s => this._renderSegment(s, segmentBoxes.get(s.name)));
        for (const [x, y, w, h] of [...segmentBoxes.values(), ...deviceBoxes.values()]) {
            xs.push(x, x + w);
            ys.push(y, y + h);
        }
        if (xs.length === 0) {
            xs.push(0);
            ys.push(0);
        }

        const model = new net.NetworkModel();
        model.name = system.name;
        model.rootType = "SystemConfiguration";
        model.comment = net._commentLines(title(system.name, system.comment)).join(" ");
        model.extraSvg = ['  <g id="system_configuration">', ...links, ...segments, ...body, "  </g>"].join("\n");
        const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
        const w = Math.max(right - left + 2 * this.CLEARANCE, this.MIN_WIDTH);
        const h = Math.max(bottom - top + 2 * this.PAD_V + this.HEADER_HEIGHT, this.MIN_HEIGHT);
        const x = (left + right - w) / 2, y = top - this.PAD_V - this.HEADER_HEIGHT;
        model.headerRect = { x, y, w, h: this.HEADER_HEIGHT };
        model.outerBorderRect = { x, y, w, h };
        this.layout.fitHeaderText(model);
        return this.renderer.render(model, this.layout);
    }
}

// ===========================================================================
// High-Level API
// ===========================================================================

/**
 * Convert the text of a .sys file to one SVG per selected view.
 * @param {string} xmlText - Content of the .sys file
 * @param {Object} options - showShadow, showGrid, settings or settingsIni, typeLibXmls (name -> XML),
 *     systemTypeXmls (contents of .res/.dev files), view ("app"|"resource"|"sysconf"|"all"), name
 * @returns {Array<{view: string, name: string, svg: string}>}
 */
function convertSystemToSvgs(xmlText, options = {}) {
    const settings = options.settings || net.loadBlockSizeSettings(options.settingsIni);
    const view = options.view || "all", name = options.name ?? null;
    const system = new SystemParser().parse(xmlText);
    const types = new SystemTypeIndex(options.systemTypeXmls || []);
    const builder = new NetworkViewBuilder(system, types);
    const jobs = [
        ...system.applications.map(a => ({ view: "app", name: a.name, build: () => builder.buildApp(a, options.links) })),
        ...system.devices.flatMap(d => d.resources.map(r => (
            { view: "resource", name: `${d.name}.${r.name}`, build: () => builder.buildResource(d, r) }))),
        { view: "sysconf", name: "", build: null }
    ];
    const inView = j => view === "all" || view === j.view;
    const selected = jobs.filter(j => inView(j) && (name === null || j.name === name));
    if (name !== null && selected.length === 0) {
        throw new Error(`No view named '${name}'. Available: ${jobs.filter(j => j.name && inView(j)).map(j => j.name).join(", ")}`);
    }
    const renderOptions = { showShadow: options.showShadow, showGrid: options.showGrid, settings };
    return selected.map(job => ({
        view: job.view,
        name: job.name,
        svg: job.build
            ? net.renderNetworkModel(job.build(), new net.TypeResolver(options.typeLibXmls || {}), renderOptions)
            : new SystemConfigRenderer(types, renderOptions).render(system)
    }));
}

function outputName(systemName, view) {
    const kind = { app: "app", resource: "res", sysconf: "sysconf" }[view.view];
    return [systemName, kind, view.name].filter(Boolean).join(".") + ".svg";
}

// ===========================================================================
// Exports and Node.js CLI
// ===========================================================================

function readLinks(path) {
    const links = JSON.parse(require('fs').readFileSync(path, 'utf-8'));
    const isLink = l => typeof l?.source === "string" && typeof l?.target === "string";
    if (!Array.isArray(links) || !links.every(isLink)) {
        throw new Error(`${path}: expected a list of links with source and target`);
    }
    return links;
}

function main(argv) {
    const fs = require('fs');
    const path = require('path');
    const usage = 'Usage: node iec61499_system_to_svg.js input.sys [-o dir|file.svg] [--view app|resource|sysconf|all]'
        + ' [--name NAME] [--type-lib path] [--stdout] [--no-shadow] [--grid] [--settings file.ini] [--font FAMILY] [--font-italic FAMILY] [--font-size PX] [--embed-font] [--theme light|dark|auto] [--style current|classic] [--version]';
    if (argv.includes('--version')) {
        console.log(`iec61499_system_to_svg.js ${net.VERSION}`);
        return;
    }
    const args = { typeLibs: [], view: "all", name: null, output: null, showShadow: true, showGrid: false, theme: "light" };
    const takeValue = { "-o": "output", "--output": "output", "--view": "view", "--name": "name", "--settings": "settings",
        "--font": "font", "--font-italic": "fontItalic", "--font-size": "fontSize", "--theme": "theme", "--style": "style",
        "--links": "linksFile" };
    for (let i = 0; i < argv.length; i++) {
        if ((argv[i] in takeValue || argv[i] === "--type-lib") && i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
        if (argv[i] in takeValue) args[takeValue[argv[i]]] = argv[++i];
        else if (argv[i] === "--type-lib") args.typeLibs.push(argv[++i]);
        else if (argv[i] === "--stdout") args.stdout = true;
        else if (argv[i] === "--no-shadow") args.showShadow = false;
        else if (argv[i] === "--embed-font") args.embedFont = true;
        else if (argv[i] === "--grid") args.showGrid = true;
        else if (!argv[i].startsWith("-") && !args.input) args.input = argv[i];
        else throw new Error(`Unknown argument ${argv[i]}\n${usage}`);
    }
    if (!args.input) throw new Error(usage);
    if (![...VIEWS, "all"].includes(args.view)) throw new Error(`Unknown view ${args.view}`);

    if (typeof DOMParser === 'undefined') {
        const { JSDOM } = require('jsdom');
        global.DOMParser = new JSDOM().window.DOMParser;
    }
    const defaultIni = path.join(__dirname, 'block_size_settings.ini');
    const iniPath = args.settings || (fs.existsSync(defaultIni) ? defaultIni : null);
    const settings = net.loadBlockSizeSettings(iniPath ? fs.readFileSync(iniPath, 'utf-8') : null);
    if (args.font) settings.font = args.font;
    if (args.fontItalic) settings.fontItalic = args.fontItalic;
    if (args.fontSize) settings.fontSize = parseInt(args.fontSize, 10);
    if (args.style) settings.style = args.style;
    const inputDir = path.dirname(args.input);
    const library = net.loadTypeLibraryFromDisk([...new Set([...settings.typeLibPaths, ...args.typeLibs])], inputDir);
    const xmlText = fs.readFileSync(args.input, 'utf-8');
    const links = args.linksFile ? readLinks(args.linksFile) : [];
    const views = convertSystemToSvgs(xmlText, { ...args, ...library, settings, links });
    if (args.embedFont) views.forEach(view => { view.svg = net.embedFonts(view.svg); });
    const { applyTheme } = require('./iec61499_theme.js');
    views.forEach(view => { view.svg = applyTheme(view.svg, args.theme); });

    const singleFile = args.output && args.output.toLowerCase().endsWith(".svg");
    if ((args.stdout || singleFile) && views.length !== 1) {
        throw new Error(`${views.length} views selected; use --view/--name to select exactly one`);
    }
    if (args.stdout) {
        console.log(views[0].svg);
        return;
    }
    const systemName = attr(parseXml(xmlText), "Name") || path.parse(args.input).name;
    for (const view of views) {
        const target = singleFile ? args.output : path.join(args.output || inputDir, outputName(systemName, view));
        fs.mkdirSync(path.dirname(target), { recursive: true });
        fs.writeFileSync(target, view.svg, 'utf-8');
        console.log(`Written to ${target}`);
    }
}

const api = { convertSystemToSvgs, outputName, SystemParser, SystemTypeIndex, NetworkViewBuilder, SystemConfigRenderer, linkPoints, darkerColor };

if (isNode) {
    module.exports = api;
    if (require.main === module) {
        try {
            main(process.argv.slice(2));
        } catch (error) {
            console.error(`Error: ${error.message}`);
            process.exit(1);
        }
    }
} else {
    Object.assign(window, { convertSystemToSvgs, systemSvgFileName: outputName });
}
})();

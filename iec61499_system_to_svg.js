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
    BlockSizeSettings, FBInstance, NetworkModel, NetworkParser, Port, TypeResolver, loadBlockSizeSettings,
    renderNetworkModel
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

    buildApp(app) {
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
        return model;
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
        ...system.applications.map(a => ({ view: "app", name: a.name, build: () => builder.buildApp(a) })),
        ...system.devices.flatMap(d => d.resources.map(r => (
            { view: "resource", name: `${d.name}.${r.name}`, build: () => builder.buildResource(d, r) }))),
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
        svg: net.renderNetworkModel(job.build(), new net.TypeResolver(options.typeLibXmls || {}), renderOptions)
    }));
}

function outputName(systemName, view) {
    const kind = { app: "app", resource: "res", sysconf: "sysconf" }[view.view];
    return [systemName, kind, view.name].filter(Boolean).join(".") + ".svg";
}

// ===========================================================================
// Exports and Node.js CLI
// ===========================================================================

function main(argv) {
    const fs = require('fs');
    const path = require('path');
    const usage = 'Usage: node iec61499_system_to_svg.js input.sys [-o dir|file.svg] [--view app|resource|sysconf|all]'
        + ' [--name NAME] [--type-lib path] [--stdout] [--no-shadow] [--grid] [--settings file.ini]';
    const args = { typeLibs: [], view: "all", name: null, output: null, showShadow: true, showGrid: false };
    const takeValue = { "-o": "output", "--output": "output", "--view": "view", "--name": "name", "--settings": "settings" };
    for (let i = 0; i < argv.length; i++) {
        if ((argv[i] in takeValue || argv[i] === "--type-lib") && i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
        if (argv[i] in takeValue) args[takeValue[argv[i]]] = argv[++i];
        else if (argv[i] === "--type-lib") args.typeLibs.push(argv[++i]);
        else if (argv[i] === "--stdout") args.stdout = true;
        else if (argv[i] === "--no-shadow") args.showShadow = false;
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
    const inputDir = path.dirname(args.input);
    const library = net.loadTypeLibraryFromDisk([...new Set([...settings.typeLibPaths, ...args.typeLibs])], inputDir);
    const xmlText = fs.readFileSync(args.input, 'utf-8');
    const views = convertSystemToSvgs(xmlText, { ...args, ...library, settings });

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

const api = { convertSystemToSvgs, outputName, SystemParser, SystemTypeIndex, NetworkViewBuilder };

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

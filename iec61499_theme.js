/**
 * Dark theme for the SVGs of all converters.
 *
 * Works on the finished SVG: every fill and stroke has a known light color, which is
 * replaced by its dark counterpart. Elements with data-theme="fixed" keep their color.
 */

(function () {
"use strict";

const THEMES = ["light", "dark", "auto"];
const PAGE = "#25262B";
const TEXT = "#CDDCEB";

// Light color -> dark color. "tag:color" applies to this element only.
const DARK = {
    // Page, blocks and text
    white: PAGE, "rect:#FFFFFF": PAGE, "path:#FFFFFF": "#262E38", "text:#FFFFFF": "#F0F5FF",
    "#F7FCFF": "#262E38", "#FCFAF5": "#2B251E",  // blocks and subapps without a type
    "#000000": TEXT, "#333333": TEXT, "#666666": "#9AA5B1",
    "#8CA58C": "#829182", "#9BAA9B": "#647364", "#3C5A78": TEXT,  // WITH boxes and lines, type names
    "rect:#000000": "#829182", "line:#000000": "#647364",  // WITH boxes and lines of the classic style
    "#A0A0A0": "#8C959F", "#808080": "#8C959F", "#EEF5FF": "#2D4155", "#C0C0C0": "#454A52",
    "#4A6FA5": "#88A8E4",  // chain icon
    // Ports and connections: hues of the IDE, all about equally light and muted
    "#63B31F": "#89A362", "#A3B08F": "#929E7C", "#82A3A9": "#7F9FA4", "#18519E": "#5B7AB3",
    "#DBB418": "#AD9750", "#BD8663": "#BE8C65", "#3366FF": "#88A8E4", "#845DAF": "#A589C8",
    // Inner lines of double connections (_lighterColor of the colors above)
    "#AAE777": PAGE, "#E6EAE1": PAGE, "#E1E9EA": PAGE, "#4C8CE4": PAGE,
    "#F5E4A0": PAGE, "#F0E3DB": PAGE, "#CCD9FF": PAGE, "#DFD5EA": PAGE,
    // ECC (dark_ecc_colors.css of the 4diac IDE)
    "#4678BE": "#4B73BE", "#5F91D2": "#78A0E6", "#D7E1EB": "#30363C", "#32323C": "#DCE1EB",
    "#D7EBC3": "#78AA55", "#2D3C23": "#142314", "#AFB9C8": "#96A0AF", "#465064": "#CDD7E6",
};

/**
 * Return the SVG in the given theme.
 * @param {string} svg - Output of one of the converters
 * @param {string} theme - "light" (unchanged), "dark" or "auto" (follows the viewer)
 * @returns {string} SVG
 */
function applyTheme(svg, theme) {
    if (!THEMES.includes(theme)) throw new Error(`Unknown theme ${theme}`);
    if (theme === "light") return svg;
    const rules = [];

    const recolor = (element, tag, attributes) => {
        if (attributes.includes('data-theme="fixed"')) return element;
        return `<${tag}` + attributes.replace(/\b(fill|stroke)="([^"]+)"/g, (attribute, name, color) => {
            const dark = DARK[`${tag}:${color}`] || DARK[color];
            if (!dark) return attribute;
            if (theme === "dark") return `${name}="${dark}"`;
            const rule = `${tag}[${name}="${color}"]:not([data-theme]) { ${name}: ${dark}; }`;
            if (!rules.includes(rule)) rules.push(rule);
            return attribute;
        });
    };

    const root = svg.match(/<svg [^>]*viewBox="(\S+) (\S+) (\S+) (\S+)"[^>]*>/);
    const split = root.index + root[0].length;
    const head = svg.slice(0, split);
    const body = svg.slice(split).replace(/<([a-z]\w*)([^>]*)/g, recolor);
    const [, x, y, w, h] = root;
    const page = `<rect data-theme="page" x="${x}" y="${y}" width="${w}" height="${h}" fill="${theme === "dark" ? PAGE : "none"}"/>`;
    if (theme === "dark") return `${head}\n  ${page}${body}`;
    rules.push(`[data-theme="page"] { fill: ${PAGE}; }`);
    const css = rules.map(rule => `      .auto-theme ${rule}`).join("\n");
    return `${head.replace("<svg ", '<svg class="auto-theme" ')}\n  <style>\n    @media (prefers-color-scheme: dark) {\n${css}\n    }\n  </style>\n  ${page}${body}`;
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = { applyTheme };
} else {
    Object.assign(window, { applyTheme });
}
})();

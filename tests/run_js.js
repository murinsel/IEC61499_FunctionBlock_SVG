// Test bridge: reads {tool, xml, lib, options} as JSON from stdin and prints the result as JSON.
const path = require('path');
const { JSDOM } = require('jsdom');
global.DOMParser = new JSDOM().window.DOMParser;
const root = path.join(__dirname, '..');
const net = require(path.join(root, 'iec61499_network_to_svg.js'));

const job = JSON.parse(require('fs').readFileSync(0, 'utf-8'));
const warnings = [];
console.warn = message => warnings.push(message);
const library = net.loadTypeLibraryFromDisk ? net.loadTypeLibraryFromDisk(job.lib ? [job.lib] : [], job.lib || __dirname)
    : { typeLibXmls: job.library };
const options = { ...library, ...job.options, settings: new net.BlockSizeSettings() };
let result, error = null;
try {
    if (job.tool === 'network') {
        result = net.convertNetworkToSvg(job.xml, options);
    } else if (job.tool === 'single') {
        result = require(path.join(root, 'iec61499_to_svg.js')).convertFbtToSvg(job.xml, job.options);
    } else if (job.tool === 'ecc') {
        result = require(path.join(root, 'iec61499_ecc_to_svg.js')).convertEccToSvg(job.xml, options);
    } else {
        result = require(path.join(root, 'iec61499_system_to_svg.js')).convertSystemToSvgs(job.xml, options);
    }
} catch (e) {
    error = e.message;
}
process.stdout.write(JSON.stringify({ result, error, warnings }));

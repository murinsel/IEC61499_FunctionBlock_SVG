# IEC 61499 Function Block to SVG Converter

[![Release](https://img.shields.io/github/v/release/murinsel/IEC61499_FunctionBlock_SVG?label=version)](https://github.com/murinsel/IEC61499_FunctionBlock_SVG/releases/latest)
[![Python](https://img.shields.io/badge/python-3-blue)](#requirements)
[![Node.js](https://img.shields.io/badge/node.js-jsdom-green)](#requirements)

Converts IEC 61499 function block XML definitions (`.fbt`, `.adp`, `.sub`, and `.fct` files) and systems (`.sys` files) into SVG graphics styled like the [Eclipse 4diac IDE](https://eclipse.dev/4diac/).

Available as both a **Python** script and a **JavaScript** module (browser + Node.js).

## Features

### Single FB Converter
- Parses `FBType`, `AdapterType`, `SubAppType`, and `Function` XML elements
- Renders event and data ports with type-specific colors matching 4diac IDE
- Draws event-data association lines with connector squares
- Shows external labels with comments and type information
- Supports adapter ports (sockets and plugs)
- Configurable: toggle comments, types, and drop shadow

### Network Diagram Converter
- Renders internal networks of composite FBs and SubApps
- Displays FB instances with ports, connections, and routing
- Interface sidebars for input/output boundary ports
- Type library resolution for correct port ordering
- Shows the default values of inputs without a value or connection in gray italics, like the 4diac IDE
- Orthogonal connection routing with 45-degree beveled corners
- U-turn routing with dx1/dx2/dy bend hints from 4diac XML
- Optional background grid with three hierarchy levels (dotted, dashed, thick dashed)
- Configurable block sizes and margins via INI settings file

### System Converter
- Renders `.sys` files as separate SVGs: one per application, one per resource, and the system configuration
- Marks mapped blocks with a bar in the device color
- Shows connections to other resources as link symbols with their targets as tooltip
- Grows the drawing area so that no block, label or line leaves the frame

### ECC Converter
- Renders the execution control chart (ECC) of basic function blocks (`.fbt`)
- Keeps the positions of states and transitions, with the curves and colors of the 4diac IDE
- Shows algorithms, output events, conditions and the evaluation order of transitions
- Moves the order numbers along their lines so that they stay readable

### Common
- Uses TGL fonts for authentic technical drawing style
- Dual Python/JavaScript implementations with identical output

## Port Colors (from 4diac IDE)

| Type Category | Color | Types |
|---------------|-------|-------|
| Event | Green `#63B31F` | Event |
| BOOL | Gray-green `#A3B08F` | BOOL |
| Integer | Dark blue `#18519E` | INT, UINT, SINT, DINT, LINT, ANY_INT, ... |
| Real | Gold `#DBB418` | REAL, LREAL, ANY_REAL |
| String | Brown `#BD8663` | STRING, WSTRING, ANY_STRING, CHAR, ... |
| Bit | Blue-gray `#82A3A9` | BYTE, WORD, DWORD, LWORD, ANY_BIT |
| Adapter | Purple `#845DAF` | Adapter types |
| Other | Blue `#3366FF` | Generic data types |

## Usage

### Single FB Converter

Renders individual function block signatures with ports, labels, and association lines.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/function-block-dark.svg">
  <img alt="Definition of the function block eIW with events, data, an adapter and comments" src="docs/images/function-block.svg">
</picture>

<sub>Rendered from [`eIW.fbt`](https://github.com/eclipse-4diac/4diac-ide/blob/73c174a459eb5248cb312738b024cff6f3b8ea3d/data/typelibrary/io-3.0.0/typelib/eIO/eIW.fbt) of the [Eclipse 4diac type library](https://github.com/eclipse-4diac/4diac-ide), licensed under the [EPL 2.0](https://www.eclipse.org/legal/epl-2.0/). Text in this picture is converted to outlines, so it looks the same without the TGL fonts.</sub>

#### Python

```bash
# Single file
python3 iec61499_to_svg.py input.fbt -o output.svg

# Batch convert directory
python3 iec61499_to_svg.py /path/to/fbt/dir --batch -o /path/to/output

# Print to stdout
python3 iec61499_to_svg.py input.fbt --stdout

# Options
python3 iec61499_to_svg.py input.fbt --no-comments --no-types --no-shadow

# Custom fonts (see "Fonts" below)
python3 iec61499_to_svg.py input.fbt --font "Menlo" --font-size 12
```

#### JavaScript (Browser)

Open `test_iec61499_to_svg.html` in a browser. You can:
- Paste XML directly into the textarea
- Use the **Open File...** button to select `.fbt`/`.adp`/`.sub`/`.fct` files
- Download the generated SVG

```javascript
const svg = convertFbtToSvg(xmlString, {
    showComments: true,
    showTypes: true,
    showShadow: true
});
```

#### JavaScript (Node.js)

```bash
node iec61499_to_svg.js input.fbt -o output.svg
```

Requires `jsdom` (`npm install jsdom`).

### Network Diagram Converter

Renders internal network diagrams of composite FBs and SubApps with FB instances, connections, interface sidebars, and an optional background grid.

#### Python

```bash
# Single file
python3 iec61499_network_to_svg.py input.fbt -o output.network.svg

# With type library (recommended for correct port ordering and the colors of struct fields)
python3 iec61499_network_to_svg.py input.fbt -o output.svg --type-lib /path/to/type/library

# With background grid
python3 iec61499_network_to_svg.py input.fbt -o output.svg --grid

# With block size settings
python3 iec61499_network_to_svg.py input.fbt -o output.svg --settings block_size_settings.ini

# Batch convert directory
python3 iec61499_network_to_svg.py /path/to/dir --batch --type-lib /lib/path -o /output/dir

# All options combined
python3 iec61499_network_to_svg.py input.fbt -o output.svg --type-lib /lib/path --grid --settings block_size_settings.ini
```

#### JavaScript (Browser)

Open `test_iec61499_network_to_svg.html` in a browser. Supports file loading, grid toggle, and settings configuration.

#### JavaScript (Node.js)

```bash
node iec61499_network_to_svg.js input.fbt -o output.svg --type-lib /path/to/type/library --grid
```

Requires `jsdom` (`npm install jsdom`).

### System Converter

Renders the applications, resources and the system configuration of a `.sys` file.

**Application:** the bar at the bottom of a block shows the device it is mapped to.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/system-app-dark.svg">
  <img alt="Application view with blocks mapped to three devices" src="docs/images/system-app.svg">
</picture>

**Resource:** the lock marks blocks of the resource type, chain symbols mark connections to other resources.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/system-resource-dark.svg">
  <img alt="Resource view with start block, communication blocks and link symbols" src="docs/images/system-resource.svg">
</picture>

**System configuration:** devices with their resources, connected by a network segment.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/system-config-dark.svg">
  <img alt="System configuration with five devices and an Ethernet segment" src="docs/images/system-config.svg">
</picture>

<sub>Rendered from [`SystemTests.sys`](https://github.com/eclipse-4diac/4diac-examples/blob/71e8cfcc518c379652a7bf30fcfe40d7dc85a003/SystemTests/SystemTests.sys) of the [Eclipse 4diac examples](https://github.com/eclipse-4diac/4diac-examples), licensed under the [EPL 2.0](https://www.eclipse.org/legal/epl-2.0/). Text in these pictures is converted to outlines, so they look the same without the TGL fonts.</sub>

```bash
# All views into a directory
python3 iec61499_system_to_svg.py Demo.sys -o out/ --type-lib /path/to/type/library

# One view into a file
python3 iec61499_system_to_svg.py Demo.sys --view resource --name PLC.RES1 -o res1.svg

# All systems below a directory (Python only)
python3 iec61499_system_to_svg.py /path/to/dir --batch -o out/

# Node.js
node iec61499_system_to_svg.js Demo.sys -o out/ --type-lib /path/to/type/library
```

`--view` takes `app`, `resource`, `sysconf` or `all` (default). `--name` selects one application (`App`) or resource (`Device.Resource`). Without `-o` the files are written next to the input: `<System>.app.<App>.svg`, `<System>.res.<Device>.<Resource>.svg` and `<System>.sysconf.svg`. The type library should also contain the `.res` and `.dev` types. `--stdout`, `--no-shadow`, `--grid`, `--settings`, `--font`, `--font-italic`, `--font-size` and `--version` work as in the network converter.

**Shortened texts:** names, types and values that are too long end with "…"; viewers show the full text under the pointer (`<title>`). The limits are in `block_size_settings.ini`.

**Inside of one instance:** `convertNetworkToSvg(xml, { instance: { parameters, connected } })`, in Python `instance={"parameters": …, "connected": …}`, draws a type with the values of one instance left of its inputs: those in `parameters`, and in gray the defaults of the inputs that are not in `connected` either.

**Names for scripts:** every connection and link is a `<g data-source="…" data-target="…">` with both ends as its `<title>`, every port a `<g data-port="…">`, and every block has its full type as `data-type`. A page can use them to highlight what belongs together.

**Groups:** the frames of the 4diac IDE around blocks are drawn as in the IDE, with their name and comment.

**Links:** data can also flow between two blocks without a connection, for example by an address between two resources. `--links FILE` draws them in the application views as wide, pale bands behind the blocks. They are not dashed, because the 4diac IDE marks connections that cannot be fulfilled that way. The file is a JSON list; `label` and `color` are optional:

    [{"source": "App.Sender", "target": "App.Receiver", "label": "Results", "color": "#2E9E6B"}]

In code: `links` of `convertSystemToSvgs()` and `convert_system_to_svgs()`.

In a browser, open `test_iec61499_system_to_svg.html`.

### ECC Converter

Renders the states and transitions of a basic function block.

```bash
# Single file; without -o the result is written to input.ecc.svg
python3 iec61499_ecc_to_svg.py input.fbt -o output.svg

# All basic function blocks below a directory (Python only)
python3 iec61499_ecc_to_svg.py /path/to/dir --batch -o /output/dir

# Node.js
node iec61499_ecc_to_svg.js input.fbt -o output.svg
```

`--stdout`, `--no-shadow`, `--settings`, `--font`, `--font-size`, `--embed-font`, `--theme` and `--version` work as in the network converter. `--batch` skips blocks without an ECC.

In a browser, open `test_iec61499_ecc_to_svg.html`, or load both scripts:

```html
<script src="iec61499_network_to_svg.js"></script>
<script src="iec61499_ecc_to_svg.js"></script>
<script>const svg = convertEccToSvg(xmlString, { showShadow: true });</script>
```

### Settings File (`block_size_settings.ini`)

Controls block rendering dimensions and type library paths for network diagrams:

```ini
[BlockSize]
max_value_label_size = 25
max_type_label_size = 15
min_pin_label_size = 0
max_pin_label_size = 12
min_interface_bar_size = 0
max_interface_bar_size = 40
max_hidden_connection_label_size = 15

[BlockMargins]
top_bottom = 0
left_right = 0

[TypeLibrary]
; Type library root directories for resolving FB types in network diagrams.
; Use path, path2, path3, ... for multiple directories.
; CLI --type-lib arguments are appended to these paths.
path = /path/to/your/type/library
path2 = /path/to/another/library

[Font]
; Optional. Omit the section to keep the bundled TGL defaults.
; CLI --font / --font-italic / --font-size override these.
family = Menlo, Consolas, monospace
family_italic = Menlo, Consolas, monospace
size = 12
```

### Version

Each converter reports its own version:

```bash
python3 iec61499_to_svg.py --version
python3 iec61499_network_to_svg.py --version
node iec61499_to_svg.js --version
node iec61499_network_to_svg.js --version
```

The JavaScript modules also export it as `VERSION`; the Python modules as `__version__`.

### Requirements

- **Python**: stdlib only (Python 3). Optional `Pillow` for accurate text measurement (`pip install Pillow`).
- **Node.js**: Requires `jsdom` (`npm install jsdom`).

## Tests

```bash
npm install --no-save jsdom   # without it the JavaScript tests are skipped
python3 -m unittest discover -s tests
```

## Fonts

The `tgl/` directory contains TGL fonts (technical drawing standard) licensed under the [SIL Open Font License](tgl/Open%20Font%20License.txt). Install `TGL 0-17_std.ttf` (regular) and `TGL 0-16_std.ttf` (italic) for best results.

### Dark theme

All four converters draw in light or dark colors:

| Theme | Result |
|---|---|
| `light` | Default |
| `dark` | Always dark |
| `auto` | One SVG that follows the light or dark setting of the viewer. Programs that do not support this show it in light colors |

```bash
python3 iec61499_network_to_svg.py input.fbt --theme dark
node iec61499_ecc_to_svg.js input.fbt --theme auto --embed-font
```

The colors follow the dark theme of the 4diac IDE, except for ports and connections,
which are more muted. Colors stored in `.sys` files stay as they are. In your own web
page, load `iec61499_theme.js` and call `applyTheme(svg, 'dark')`.

### Embedding the font

By default the SVG only names the font. Viewers without an installed TGL font
show Times New Roman instead, and Safari does so even if the font is installed.
`--embed-font` writes the TGL fonts the drawing uses into the SVG, so that it
looks the same everywhere. Each file grows by about 100 KB, or 190 KB with italic
text. The option only covers the bundled TGL fonts, not those chosen with `--font`.

```bash
python3 iec61499_network_to_svg.py input.fbt --embed-font
node iec61499_network_to_svg.js input.fbt --embed-font
```

### Drawing style

The drawings follow the look of the 4diac IDE, which changes from time to time.
`--style classic` keeps the look of version 1.6.0:

| | `current` | `classic` |
|---|---|---|
| Blocks | Pale blue, subapps without a type pale beige | White |
| Type names | Blue-gray | Black |
| Port lines | One per port in its color, all of a side equally long | Black, only where a WITH box is |
| WITH boxes | Filled | Outlined |
| Type and comment | A column each | Joined by a dash |

In networks and systems only the first two rows apply. There the style can also
stand in the settings file, and `--style` overrides it:

```ini
[Style]
name = classic
```

In code, the single FB converter takes the option `style`, the network and system
converters read it from their settings (`BlockSizeSettings(style="classic")`).

### Choosing a different font

All four converters accept a regular and an italic font, plus a size. Italic is
used for type names and the `Event` label; regular for everything else.

| Option | Meaning |
|---|---|
| `--font SPEC` | Font for regular text |
| `--font-italic SPEC` | Font for italic text. Defaults to `--font` when only that is given |
| `--font-size PX` | Font size. Default 14 (single FB) / 12 (network) |
| `--embed-font` | Write the bundled TGL fonts into the SVG, see below |
| `--theme light\|dark\|auto` | Colors, see "Dark theme" below. Default `light` |
| `--style current\|classic` | `current` follows the 4diac IDE and changes with it. `classic` keeps the look of version 1.6.0, see "Drawing style" below. Not for the ECC. Default `current` |
| `--port-lines full\|short` | Lines outside the block (single FB). `full` draws one for every port, all of a side equally long. `short` draws them only for ports with a WITH box, up to their last box. Default `full`, with `--style classic` `short` |
| `--adapter-view plug\|socket` | Adapter types only (single FB). `plug` draws the declaration, `socket` the mirrored interface (IEC 61499-1, 5.5.3). Default `plug` |

A `SPEC` is either a **CSS font-family stack**, passed through to the SVG
untouched so you can supply your own fallbacks:

```bash
python3 iec61499_to_svg.py input.fbt --font "Menlo, Consolas, monospace" --font-size 12
node iec61499_to_svg.js  input.fbt --font "Menlo, Consolas, monospace" --font-size 12
```

or a **path to a font file**, with `#N` selecting a face inside a `.ttc`
collection. The font's internal family name is then written into the SVG, since
a filesystem path means nothing to an SVG renderer:

```bash
python3 iec61499_to_svg.py input.fbt --font "/System/Library/Fonts/Menlo.ttc#0"
```

The Python converters measure text with Pillow, resolving the first family in
the stack against the installed system fonts by inspecting each face's family
*and* slant — so `--font "Menlo"` alone still picks Menlo Italic for italic
runs. Without Pillow, measurement falls back to a character-count estimate and
labels may be spaced imprecisely. The JavaScript converters measure with the
Canvas API and need no extra dependency.

The bundled TGL `@font-face` block is emitted only while a TGL family is still
referenced; overriding both fonts drops it.

**Matching the Eclipse 4diac IDE.** The IDE draws diagrams in its *Diagram Font*
(`Preferences → General → Appearance → Colors and Fonts → 4diac IDE`), which
defaults to a monospace face per platform — Menlo 12 on macOS, Consolas 10 on
Windows, Monospace 10 on Linux. The IDE derives its coordinate unit from that
font's metrics, so matching it also aligns the drawing with the geometry stored
in the `.fbt`/`.sub` files:

```bash
python3 iec61499_to_svg.py input.fbt --font "Menlo, Consolas, monospace" --font-size 12
```

## License

The TGL fonts are licensed under the SIL Open Font License. See `tgl/Open Font License.txt`.

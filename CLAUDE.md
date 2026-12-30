# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Converts IEC 61499 function block XML definitions (`.fbt`, `.adp`, `.sub`, `.fct`) and systems (`.sys`) into SVG graphics styled like Eclipse 4diac IDE. Dual Python/JavaScript implementations with mirror functionality.

Four converter pipelines:
- **Single FB converter** (`iec61499_to_svg.py/.js`) — renders individual FB signatures with ports, labels, association lines
- **Network converter** (`iec61499_network_to_svg.py/.js`) — renders internal network diagrams of composite FBs and SubApps with instances, connections, and interface sidebars
- **System converter** (`iec61499_system_to_svg.py/.js`) — renders applications, resources and the system configuration of `.sys` files; reuses the network converter
- **ECC converter** (`iec61499_ecc_to_svg.py/.js`) — renders the execution control chart of basic FBs; reuses fonts, text measurement and SVG header of the network converter

## Commands

```bash
# Single FB
python3 iec61499_to_svg.py input.fbt -o output.svg
python3 iec61499_to_svg.py /path/to/dir --batch -o /output/dir
python3 iec61499_to_svg.py input.fbt --stdout --no-comments --no-types --no-shadow

# Network diagram
python3 iec61499_network_to_svg.py input.fbt -o output.network.svg
python3 iec61499_network_to_svg.py /path/to/dir --batch --type-lib /lib/path -o /output/dir

# System views (app, resource, sysconf)
python3 iec61499_system_to_svg.py input.sys -o /output/dir --type-lib /lib/path

# ECC of a basic function block
python3 iec61499_ecc_to_svg.py input.fbt -o output.svg

# Tests (JavaScript tests need jsdom)
python3 -m unittest discover -s tests

# JavaScript (Node.js, requires: npm install jsdom)
node iec61499_to_svg.js input.fbt -o output.svg
node iec61499_network_to_svg.js input.fbt -o output.svg --type-lib /lib/path

# Convert SVG to PNG
/usr/bin/sips -s format png -o output.png input.svg

# Browser test pages (open directly in browser)
# test_iec61499_to_svg.html — single FB converter
# test_iec61499_network_to_svg.html — network diagram converter
```

Python deps: stdlib only. Optional `Pillow` for accurate text measurement.

## Architecture

```
Input XML → Parser → Data Model → Type Resolver (network only) → Layout Engine → SVG Renderer → SVG
```

### Single FB pipeline
`IEC61499Parser.parse()` → `FunctionBlock` model → `SVGRenderer.render()` computes dimensions and emits SVG elements (block outline, port triangles, association lines, external labels).

### Network pipeline
`NetworkParser.parse()` → `NetworkModel` → `TypeResolver.resolve()` fills instance interfaces from type library or infers from connections → `NetworkLayoutEngine.layout()` computes positions/sizes → `ConnectionRouter.route()` generates orthogonal paths → `NetworkSVGRenderer.render()` emits SVG.

### System pipeline
`SystemParser.parse()` → `SystemModel` → `NetworkViewBuilder` builds one `NetworkModel` per application or resource → `render_network_model()`. `SystemConfigRenderer` draws devices and segments. Mapped blocks in resource views have the internal name `App/FB`; `display_name` holds the label.

Text that may be shortened goes through `_shortText()` / `_short_text()`, which adds the full text as `<title>`; measuring uses `_truncateLabel()` / `_truncate_label()`.

`_inputValues()` / `_input_values()` returns what stands left of the inputs: set values and, for inputs with neither a value nor a connection, the default (`InitialValue` of the type, else `TYPE_DEFAULTS`). Deliberate difference from the IDE: an `InitialValue` is shown as written, not evaluated, so a constant keeps its name. Arrays, structures and generic types without `InitialValue` show nothing.

A `<Group>` becomes `NetworkModel.groups`. Its blocks have their position from the corner of the area below its head (`headHeight` / `head_height`, one line per line of the comment) and one line from its left side; the parser turns that into the position in the network. Drawn like `GroupFigure` of the IDE, behind links and connections.

`links` (application views only) become `NetworkModel.links`: bands from notch to notch (`link_curve()` / `linkCurve()`; one Bezier curve, or two mirrored ones where the target is below or behind), drawn before the connections, their labels after the blocks. Their colors come from the caller and carry `data-theme="fixed"`.

### ECC pipeline
`parse_ecc()` → `Ecc` (states, transitions) → `TransitionRouter.route()` returns the seven points of two Bezier curves through the stored transition point (rules of `ECCTransitionRouter` and `ECStateConnectionAnchor` in the 4diac IDE) → `EccRenderer.render()`. Deliberate difference from the IDE: order numbers move along the line to a free place. Coordinates go through `_n()` so that both languages round alike.

### Key data model classes
- `Port`: name, port_type, comment, associated_vars
- `FunctionBlock`: complete FB signature with all port lists
- `FBInstance`: network instance with position, type, layout fields, port_positions dict
- `Connection`: source, destination, dx1/dx2/dy bend hints, conn_type
- `InterfacePort`: boundary ports rendered in left/right sidebars
- `NetworkModel`: instances, connections, interface ports, computed bounds

### Type resolution (network converter)
TypeResolver indexes `.fbt/.sub/.adp` files by basename and namespace path (`::` separated). Resolution order: filesystem lookup → connection inference (creates ports from connection endpoints).

Struct fields (`FB.Port.Field` in parameters and connections) become normal ports below the port they
belong to, one per level, as in the 4diac IDE (`_add_struct_fields()` / `_addStructFields()`). Their type
comes from the `.dtp` files of the type library (key `Name.dtp`, so that a structure cannot hide a block of
the same name) and stays empty if it is not found. Always split endpoints with `_split_endpoint()` /
`_splitEndpoint()`, never at every dot. The type cache is shared: copy its port lists before changing them.

## Key Constants

Block background as in the 4diac IDE: `#F7FCFF` (dark `#262E38`), subapps without a type `#FCFAF5` (dark `#2B251E`). Type names `#3C5A78`, WITH lines `#9BAA9B`, WITH boxes `#8CA58C`.

`--style classic` keeps the look of version 1.6.0 (white blocks, black lines, type and comment joined by a dash).
**A change of the look belongs into the `current` style only**; `classic` must keep drawing what v1.6.0 drew.
Networks and systems get the style from `BlockSizeSettings.style` (`[Style] name` in the settings file).

Port colors match 4diac IDE: Event `#63B31F`, BOOL `#A3B08F`, Integer `#18519E`, Real `#DBB418`, String `#BD8663`, Bit `#82A3A9`, Adapter `#845DAF`, Other `#3366FF`.

Font stack (default): `TGL, 'Times New Roman', Times, serif` with `@font-face` declarations for TGL 0-17 (regular) and TGL 0-16 (italic). Fonts in `tgl/` directory. Overridable per run via `--font` / `--font-italic` / `--font-size`, or a `[Font]` section in `block_size_settings.ini` (network converters). Overriding both fonts drops the TGL `@font-face` block, which would otherwise misdirect the renderer.

Network layout uses canvas→pixel scale (default 0.05), 20-unit grid snap, auto-scaling from instance bounds.

## Implementation Notes

- Python and JS versions must be kept in sync — changes to rendering logic need to be applied to both
- The release version is duplicated in all four converters (`__version__` / `VERSION`) and must be
  bumped in all four together, matching the git tag. There is no packaging file to derive it from.
- Port triangles: left-side triangles have base at x=0 (left FB border), tip points right; right-side triangles have tip at x=block_width (right FB border)
- Connection endpoints resolve to triangle apex coordinates via `port_positions` dict (absolute coords)
- JS `interfaceMap` is a plain object (not a Map) — use `in` operator, not `.has()`
- Text measurement: Pillow `ImageFont` if available, fallback to char_count * avg_width.
  **Measure the advance width (`getlength`), never the ink extent (`getbbox`)**, and open
  faces at `MEASURE_SUPERSAMPLE`x the nominal size, dividing the result back down: Pillow's
  basic layout rounds every glyph advance to a whole pixel (Menlo at 12px advances 7.228px
  but reports 7.0), and over a long label the error accumulates until the text overruns the
  canvas the layout computed for it. Raqm would give subpixel advances directly but is
  frequently absent from Pillow builds. The JS converters measure via Canvas `measureText`,
  which is already subpixel — they need no equivalent workaround.
- `--theme` runs on the finished SVG, after `--embed-font` (`apply_theme()` in `iec61499_theme.py`,
  `applyTheme()` in `.js`). The table `DARK` maps every light color to a dark one, so **a new color
  in a renderer needs an entry there**. Elements whose color must not change (colors from the file,
  text on them, icon letters) carry `data-theme="fixed"`. `tests/test_theme.py` finds missing entries.
- `--embed-font` runs on the finished SVG (`embed_fonts()` / `embedFonts()`): it adds the bundled
  TGL files as data URLs after `local(...)`. The single FB converter has its own copy because it
  names the family `TGL`. Safari never finds TGL through `local(...)`, even if it is installed.
- Measuring font vs rendering font must agree. The JS `_measureText` has to expand the bare
  `TGL` family to its `_std` face names, because a measurement canvas does not see the SVG's
  `@font-face` block.
- SVG uses `<polygon>` for port triangles, `<path>` for adapter symbols and connections

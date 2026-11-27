# `eagle6-freerouting` — Technical Specification

- **Package Name:** `eagle6-freerouting`
- **Version:** `0.2.0` (`v0.2.0-phase2`)
- **Platform:** Linux (not tested or validated on Windows or macOS)
- **Python:** `>=3.11` (runtime dependency: `lxml>=5.0`; optional `[mcp]` extra: `mcp>=2.3.0`)
- **Target CAD Software:** CadSoft EAGLE v6.6.0 XML `.brd` / `.dru` / `.scr` (+ optional `.ulp`)
- **Target Autorouter:** FreeRouting v2.5.0+ (Specctra DSN / SES / `.rules`)

---

## 1. Package Contract

`eagle6-freerouting` is packaged as a standard `pyproject.toml` (`setuptools`) Python distribution:

- **Console script entry point:** `eagle6-freerouting` → `eagle6_freerouting.cli:main`
- **Optional MCP entry point:** `eagle6-freerouting-mcp` → `eagle6_freerouting.mcp_server:main` (requires `pip install -e ".[mcp]"`)
- **Module entry point:** `python -m eagle6_freerouting` → `eagle6_freerouting.__main__`
- **Tracked dependencies:** `requirements.txt` (generated via `pip freeze --exclude-editable | sed 's/==/>=/' > requirements.txt`) and `pyproject.toml`.

### Package Structure

```text
src/eagle6_freerouting/
├── __init__.py       # Package version (__version__)
├── __main__.py       # `python -m eagle6_freerouting` entry point
├── cli.py            # Argument parser & subcommands (suggest-dru, export-dsn, ses-to-scr, route)
├── config.py         # RoutingConfig, ResolvedBackend, binary/JAR/Java discovery
├── models.py         # Millimeter-normalized EAGLE v6 PCB domain dataclasses
├── geometry.py       # EAGLE rotation/mirror transforms, arc discretization, outline chaining, restring math
├── brd_parser.py     # XXE-safe lxml .brd / .dru parser & legacy pre-v6 binary detector
├── sexpr.py          # Iterative Specctra S-expression tokenizer, parser & formatter
├── dru_advisor.py    # Finest-pitch SMD/BGA geometry analyzer & EAGLE v6 .dru generator
├── profiles.py       # Built-in FreeRouting .rules cost profiles (default, low-via, dense-smd, 2layer-hv)
├── dsn_exporter.py   # Board -> Specctra .dsn serializer with inner power-plane detection
├── runner.py         # Headless FreeRouting subprocess runner, log parser & failure diagnostics
├── ses_parser.py     # Specctra .ses parser normalized to mm (parse_ses_file, parse_ses_text)
├── scr_emitter.py    # EAGLE v6.6.0 .scr generator with delta deduplication & msWidth clamping
└── mcp_server.py     # Optional decoupled stdio MCP wrapper (4 tools; lazy-imports mcp)
ulp/
└── freerouting_bridge.ulp  # Optional CadSoft EAGLE v6.6.0 Board Editor GUI launcher
```

---

## 2. Safety & Data Integrity Invariants

1. **Read-Only XML Access:** Source `.brd` and `.dru` files are opened strictly read-only. The package never writes to `.brd`, `.sch`, or `.lbr` files.
2. **XXE & Network Isolation:** All XML parsing uses `lxml.etree.XMLParser(resolve_entities=False, no_network=True, recover=False)`.
3. **Legacy Binary Guard:** Files beginning with EAGLE v4/v5 binary magic (`0x10 0x00`, `0x10 0x80`), containing NUL bytes in the first 512 bytes, or not starting with `<` raise `LegacyBinaryFormatError`.
4. **Isolated Scratch Artifacts:** When `--keep-artifacts` is omitted, intermediate `.dsn` and `.ses` files are written inside a `tempfile.TemporaryDirectory` and deleted automatically upon exit.
5. **Decoupled Architecture:** No runtime import or dependency on `eagle6-mcp` or any MCP SDK.

---

## 3. Specctra DSN Export Contract (`dsn_exporter.py`)

- **Units & Resolution:** Emits `(resolution mm 100000)` and `(unit mm)` to match CadSoft EAGLE v6's 10 nm internal grid with zero rounding drift.
- **Layer Stackup & Inner Power Planes:** Extracts active copper layer numbers (`1..16`) from `<designrules><param name="layerSetup">`. Layer `1` maps to `Top`, Layer `16` maps to `Bottom`, and inner layers `2..15` map to sanitized EAGLE layer names (falling back to `Route<n>`). Dedicated single-net inner pours covering `>= 50%` of board outline area (or explicitly set via `--power-layer NUM=NET`) are exported as `(layer <name> (type power) (use_net "<net>"))` with `(plane "<net>" (polygon ...))` inside `(structure ...)` rather than `(wire (poly ...))` obstacles (`--signal-layer NUM` / `--no-auto-planes` opt out).
- **Board Outline & Cutouts:** Chains Layer 20 (`Dimension`) straight and curved (`curve`) wires into closed polygon loops (`max_chord_error_mm=0.05`). The largest-area loop becomes `(boundary (path pcb 0 ...))`; secondary closed loops become `(keepout (polygon signal 0 ...))`. Falls back to a padded bounding box with a warning if no closed outline exists.
- **Keepouts:**
  - Layer 41 (`tRestrict`) → `(wire_keepout ... Top ...)`
  - Layer 42 (`bRestrict`) → `(wire_keepout ... Bottom ...)`
  - Layer 43 (`vRestrict`) → `(via_keepout ... signal ...)`
  - `<hole>` primitives (plain and package-level) → `(keepout (circ signal <drill + 2*mdCopperDimension> <x> <y>))`
- **Placement:** Emits `(place_control (flip_style rotate_first))` and `(place "<refdes>" <x> <y> <Front|Back> <angle_deg>)`, matching EAGLE's `MR<angle>` mirror-then-rotate semantics.
- **Padstacks:**
  - Deduplicated across all referenced packages.
  - THT `<pad>` shapes (`round`, `square`, `octagon`, `long`, `offset`) compute outer copper diameters via EAGLE's DRU restring formula (`drill + 2 * clamp(drill * rv, rlMin, rlMax)`), preserving larger explicit pad diameters.
  - SMD `<smd>` pads emit `(circle <layer> <diam>)` when `roundness == 100` and `dx == dy` (preserving full diagonal BGA ball clearance), `(path <layer> ...)` for obround `roundness == 100` pads, and `(rect <layer> ...)` otherwise, with local `(rotate <angle>)` on pins when rotated.
  - `(structure ...)` always emits `(snap_angle fortyfive_degree)` to favor 45° routing and diagonal BGA exits.
  - Via padstacks encode `Via_<diam_um>u_D<drill_um>u_<start>_<end>` so standalone `.ses` parsing can recover drill size and layer extent even without `.dsn` metadata.
- **Network & Wiring:**
  - Pin references use Specctra `"<elem>"-"<pad>"` syntax (`RawToken`).
  - Net classes map `<classes>` width, clearance, and drill rules.
  - In default `preserve_existing=True` mode, existing copper `<wire>`s (excluding Layer 19 airwires), `<via>`s, and (by default) copper pour `<polygon>`s are emitted with `(type protect)`.

---

## 4. FreeRouting Execution Contract (`config.py`, `runner.py`)

- **Backend Resolution Order:**
  1. `config.freerouting_bin` / `FREEROUTING_BIN`
  2. `config.freerouting_jar` / `FREEROUTING_JAR`
  3. `freerouting-cli` or `freerouting` on `PATH`
  4. `~/.local/share/freerouting/freerouting*.jar`, `/opt/freerouting/freerouting*.jar`, `/usr/local/share/freerouting/freerouting*.jar`
- **Invocation Flags:**
  - Binary: `<bin> -de <in.dsn> -do <out.ses> [-mp <N>] [-mt <T>] [-us <strat>] [-is <sel>] [-dr <rules>]`
  - JAR: `<java> -jar <jar> -de <in.dsn> -do <out.ses> ... --gui.enabled=false`
- **Diagnostics:** Parses final `(X unrouted and Y violations)` counts from stdout, enforces `timeout_s`, verifies non-empty `.ses` output, and emits targeted hints for Java `UnsupportedClassVersionError` and GraalVM `ObstacleArea` failures.

---

## 5. Specctra SES → EAGLE v6.6.0 `.scr` Contract (`ses_parser.py`, `scr_emitter.py`)

- **Coordinate Scaling:** Scales all `.ses` integer coordinates to `mm` via `(routes (resolution <unit> <multiplier>))` supporting `mm`, `um`/`mic`, `mil`, and `inch`/`in`.
- **Delta Deduplication:** When `preserve_existing=True` and a `Board` is supplied, matches each `.ses` polyline sub-segment and via against existing copper geometry within `delta_tol_mm=0.005` (order-independent endpoints), splitting mixed polylines so only new contiguous runs are emitted.
- **Minimum Width Clamping:** When `clamp_min_width=True` (default) and a `Board` is supplied, clamps emitted wire widths to `max(wire.width_mm, board.design_rules.min_width_mm)` to eliminate `msWidth` DRC violations from FreeRouting neck-down segments.
- **EAGLE v6.6.0 Script Format:**
  - `GRID MM;`
  - `SET WIRE_BEND 2;`
  - Optional `RIPUP;` (only when `--ripup-all` is set)
  - Drill-grouped `CHANGE DRILL <mm>;` + `VIA '<sig>' <diam> round <extent> (<x> <y>);`
  - Layer- and width-grouped `LAYER <n>;` + `CHANGE WIDTH <mm>;` + `WIRE '<sig>' (<x1> <y1>) (<x2> <y2>) ...;` (omits redundant per-wire width tokens)
  - `RATSNEST;`

---

## 6. CLI Contract & Exit Codes (`cli.py`)

| Subcommand | Required Args | Key Options |
| :--- | :--- | :--- |
| `suggest-dru` | `board` | `-o/--output` (default `<board_dir>/freerouting/<stem>_suggested.dru`), `--save-to-library NAME`, `--json` |
| `export-dsn` | `board` | `-o/--output` (default `<board_dir>/freerouting/<stem>.dsn`), `--dru`, `--ripup-all`, `--no-keepouts`, `--no-polygons`, `--no-auto-planes`, `--power-layer`, `--signal-layer`, `--json` |
| `ses-to-scr` | `ses` | `-o/--output`, `--brd`, `--dru`, `--ripup-all`, `--json` |
| `route` | `board` | `-o/--output` (default `<board_dir>/freerouting/<stem>_routed.scr`), `--dru`, `--max-passes`, `--fanout-passes`, `--no-fanout`, `--no-optimize`, `--profile`, `--threads`, `--timeout`, `--strategy`, `--selection`, `--rules`, `--freerouting-bin`, `--freerouting-jar`, `--java-bin`, `--ripup-all`, `--no-keepouts`, `--no-polygons`, `--no-auto-planes`, `--power-layer`, `--signal-layer`, `--keep-artifacts`, `--no-keep-artifacts`, `--json` |

- **Exit Codes:** `0` = success, `1` = runtime/parse/routing error (message written to `stderr`), `2` = CLI argument error.
- **JSON Output (`--json`):** Emits a single structured JSON object to `stdout` containing command metadata, output path, timing/routing counts, emitted/skipped wire & via counts, and warnings.

---

## 7. Optional MCP Server Contract (`mcp_server.py`)

- **Transport:** `stdio` (JSON-RPC 2.0 via `mcp.server.mcpserver.MCPServer`, lazy-imported only when `create_server()` / `eagle6-freerouting-mcp` is invoked).
- **Decoupling Invariant:** Core modules (`brd_parser`, `dsn_exporter`, `runner`, `ses_parser`, `scr_emitter`, `dru_advisor`, `profiles`, `cli`) never import `mcp`.
- **Exposed Tools (4):**

| Tool | Key Parameters | Returns |
| :--- | :--- | :--- |
| `suggest_board_dru` | `brd_path`, `output_path?`, `save_to_library?` | Selected fab tier, trace/clearance/via mm, BGA dogbone status, written `.dru` path(s) |
| `export_board_dsn` | `brd_path`, `output_path?`, `dru_path?`, `ripup_all`, `no_keepouts`, `no_polygons`, `auto_detect_planes`, `power_layers?`, `signal_layers?` | Written `.dsn` path, byte count, layers, detected power planes, warnings |
| `route_board` | `brd_path`, `output_path?`, `dru_path?`, `profile?`, `rules_path?`, `max_passes`, `fanout_passes?`, `no_fanout`, `no_optimize`, `timeout_s`, `ripup_all`, `keep_artifacts`, backend overrides | `scr_path`, `report_path`, `dsn_path`, `ses_path`, `rules_path`, `power_planes`, `unrouted_count`, `violation_count`, emitted/skipped counts |
| `convert_ses_to_scr` | `ses_path`, `output_path?`, `brd_path?`, `dru_path?`, `ripup_all` | Written `.scr` path, emitted/skipped wire & via counts, warnings |

- **Interoperability with `eagle6-mcp`:** `route_board` emits `scr_path` in `<board_dir>/freerouting/`, which agents pass directly to `eagle6-mcp`'s `validate_edit_script` and `run_drc` for staged CadSoft EAGLE v6.6.0 verification.
- **Synchronous MCP Execution Budget:** `route_board` executes FreeRouting synchronously. Because MCP hosts commonly enforce a ~180 s per-call timeout, multi-pass runs on dense BGA boards (>3 min) should use the standalone CLI (`eagle6-freerouting route ... --timeout 900`) in a background process or split the pipeline into `export_board_dsn` → background FreeRouting → `convert_ses_to_scr`, reserving `route_board` for small/medium boards or low-pass interactive previews (`max_passes <= 5`, `no_fanout=True`, `no_optimize=True`).
- **External DRU vs. Embedded Board DRU:** Passing `dru_path` overrides FreeRouting's exported clearances/widths/drills without mutating the source `.brd`. Consequently, `eagle6-mcp`'s `validate_edit_script` evaluates DRC against the `.brd`'s currently embedded DRU until the user loads the new `.dru` in EAGLE GUI (`DRC` → `Load...`).


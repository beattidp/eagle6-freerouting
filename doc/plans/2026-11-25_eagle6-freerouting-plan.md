# Phase 1 Architecture & Implementation Plan: `eagle6-freerouting`

- **Date:** 2026-11-25
- **Target Platform:** Linux (Python 3.13+, CadSoft EAGLE v6.6.0, FreeRouting CLI v2.5.0)
- **Repository:** `eagle6-freerouting`
- **Sibling Dependency (Verification):** `eagle6-mcp` v0.2.0 (`validate_edit_script`, `run_drc`, `render_board`)

---

## 1. Goals & Safety Invariants

`eagle6-freerouting` is a standalone Linux CLI and Python library that routes CadSoft EAGLE v6.6.0 PCB boards (`.brd`) using **FreeRouting** via **Specctra DSN (`.dsn`) / Session (`.ses`)** interchange files and emits human-reviewable **EAGLE v6.6.0 `.scr`** scripts.

### Non-Negotiable Invariants
1. **Zero Direct `.brd`/`.sch` Mutation:** Source `.brd` XML files are opened strictly read-only (`lxml.etree.XMLParser(resolve_entities=False, no_network=True)`). Pre-v6 binary `.brd` files are detected and rejected with a clear error pointing to `eagle6-mcp`'s `convert_legacy_project`.
2. **Human-in-the-Loop `.scr` Output:** All routed traces and vias are emitted as `.scr` scripts for staged validation (`eagle6-mcp`'s `validate_edit_script` + `run_drc`) and eventual execution inside EAGLE GUI (`SCRIPT '<path>';`) with full Undo support.
3. **Standalone & Decoupled:** The core package (`eagle6_freerouting`) has **no runtime dependency** on `eagle6-mcp` or any MCP server glue, so it can be invoked and tested cleanly from the CLI or imported as a library.
4. **No Hardcoded User Paths:** All path resolution uses `shutil.which()`, environment variables, or `Path.home()`.

---

## 2. Environment Verified

- **Python:** 3.13.1 (`pyenv` virtualenv `eagle6-freerouting`)
- **FreeRouting:** Native Linux CLI binary `freerouting-cli` **v2.5.0** (build 2026-10-05) installed on `PATH` (`~/.local/bin/freerouting-cli`), plus OpenJDK 21 available as fallback if a `.jar` is explicitly configured.
- **Test Boards (Read-Only Benchmarks):**
  - **Smoke Test:** `~/hdw/Anz-front-panel/Anz-front-panel.brd` (2 unrouted airwires)
  - **Full Benchmark:** `~/hdw/Anz-memonly-adp/Anz-memonly-adp.brd` (137 unrouted airwires)

---

## 3. System Architecture

```mermaid
flowchart LR
    BRD["EAGLE v6 .brd (Read-Only XML)"] --> PARSER["brd_parser.py"]
    DRU["Optional .dru Override"] --> PARSER
    PARSER --> MODEL["models.py (mm-normalized)"]
    MODEL --> DSN_EXP["dsn_exporter.py"]
    DSN_EXP --> DSN["board.dsn (Specctra DSN)"]
    DSN --> RUNNER["runner.py (freerouting-cli v2.5.0)"]
    RUNNER --> SES["board.ses (Specctra Session)"]
    SES --> SES_PARSE["ses_parser.py"]
    SES_PARSE --> SCR_EMIT["scr_emitter.py (delta-aware)"]
    MODEL -. "Existing wires/vias\n(for delta filter)" .-> SCR_EMIT
    SCR_EMIT --> SCR["routed.scr (EAGLE v6.6.0)"]
    SCR -. "Post-route QA" .-> MCP["eagle6-mcp\nvalidate_edit_script + run_drc"]
```

### Package Layout

```text
eagle6-freerouting/
├── pyproject.toml
├── src/
│   └── eagle6_freerouting/
│       ├── __init__.py
│       ├── __main__.py          # `python -m eagle6_freerouting`
│       ├── cli.py               # `eagle6-freerouting` CLI (export-dsn, ses-to-scr, route)
│       ├── config.py            # RoutingConfig & binary/JAR auto-detection
│       ├── models.py            # Board, Layer, Pad, SMD, Element, Signal, DesignRules (mm)
│       ├── brd_parser.py        # Safe lxml EAGLE v6 .brd + .dru parser & binary detector
│       ├── geometry.py          # EAGLE rotation/mirror transforms, arc discretization, polygon chaining
│       ├── sexpr.py             # Iterative Specctra S-expression tokenizer, parser & formatter
│       ├── dsn_exporter.py      # Board model -> Specctra .dsn emitter
│       ├── runner.py            # Headless FreeRouting CLI / JAR runner with timeout & log parsing
│       ├── ses_parser.py        # Specctra .ses parser -> mm-normalized routed wires & vias
│       └── scr_emitter.py       # EAGLE v6.6.0 .scr generator (delta-filtered, quoted signals)
└── tests/
    ├── test_sexpr.py
    ├── test_geometry.py
    ├── test_brd_parser.py
    ├── test_dsn_exporter.py
    ├── test_ses_parser.py
    ├── test_scr_emitter.py
    └── test_runner.py
```

---

## 4. Detailed Component Design

### 4.1 Why Pure-Python `.brd` → `.dsn` and `.ses` → `.scr`?
- **Export (`.brd` → `.dsn`):** Writing a pure-Python XML-to-DSN exporter avoids launching EAGLE 6 under `xvfb-run` just to run `eagle2freerouterV6-6.ulp`. It is deterministic, runs in milliseconds, is unit-testable without X11, and gives exact control over DRU clearances, net classes, and `protect` tags on existing manual routes. (`eagle2freerouterV6-6.ulp` serves as a cross-check reference for EAGLE 6 Specctra conventions.)
- **Import (`.ses` → `.scr`):** Although FreeRouting v2.5.0 supports `-do out.scr` for Autodesk Fusion, Fusion's `.scr` dialect can diverge from CadSoft EAGLE v6.6.0 syntax (e.g., `VIA` extent/drill syntax, wire bend modes, net quoting) and outputs the entire board rather than a delta. Parsing canonical Specctra `.ses` lets us emit strictly EAGLE v6.6.0-compatible `.scr` scripts and filter out pre-existing manual traces/vias.

### 4.2 EAGLE v6 `.brd` Parser (`brd_parser.py` & `geometry.py`)
- Rejects pre-v6 binary `.brd` files (`0x10 0x00` / `0x10 0x80` / NUL bytes).
- Parses:
  - `<layers>` and `<designrules>` (`layerSetup`, `msWidth`, `msDrill`, `mdWireWire`, `mdWirePad`, `mdWireVia`, `mdPadPad`, `mdPadVia`, `mdViaVia`, `mdSmdPad`, `mdSmdVia`, `mdSmdSmd`, `mdCopperDimension`, `mdDrill`, `rvPadTop`, `rlMinPadTop`, `rlMaxPadTop`, `rvViaOuter`, `rlMinViaOuter`, `rlMaxViaOuter`). Supports EAGLE unit suffixes (`mm`, `mil`, `inch`, `mic`).
  - `<classes>` (net class width, drill, clearance).
  - `<libraries>` embedded packages: `<pad>`, `<smd>`, `<hole>`, `<wire>`, `<rectangle>`, `<polygon>` (especially restrict layers `41` `tRestrict`, `42` `bRestrict`, `43` `vRestrict`).
  - `<plain>`: layer `20` (`Dimension`) outline wires/arcs, `<hole>`s, `<circle>`s, `<rectangle>`s, and `<polygon>`s on restrict layers `41`/`42`/`43`.
  - `<elements>`: component placement `(x, y)`, `rot` (`R0..R359`, `MR0..MR359`, `SR...`), library, package.
  - `<signals>`: `<contactref>`, routed `<wire>`s (layers `1..16`, excluding layer `19` airwires), `<via>`s, and `<polygon>` copper pours.
- **Coordinate Transforms (`geometry.py`):**
  - Accurately mirrors (`M` flips X around element origin before rotating CCW by angle `theta` — verified against EAGLE 6 geometry conventions) so bottom-mounted (`back`) footprints and pads align identically in Specctra DSN.
  - Discretizes circular arcs (`curve` attribute in degrees) into Specctra polyline segments (e.g., max chord error `<= 0.05 mm`).
  - Chains layer-20 `Dimension` segments into closed boundary polygon(s).

### 4.3 Specctra `.dsn` Exporter (`dsn_exporter.py`)
- **Resolution:** `(resolution um 10)` (0.1 µm integer units, standard for FreeRouting; cleanly represents both metric and imperial/mil grids without rounding drift).
- **Layer Mapping:** Parses `layerSetup` (e.g., `(1*16)` → 2 signal layers `Top` (1), `Bottom` (16); `(1+2*15+16)` → 4 layers). Stores bi-directional mapping between EAGLE layer numbers (`1..16`) and Specctra layer names (`Top`, `Route2`, ..., `Bottom`).
- **Structure:**
  - `(boundary (path pcb 0 ...))` from chained layer-20 outline.
  - `(keepout ...)` for `tRestrict` (41 → `Top`), `bRestrict` (42 → `Bottom`), `vRestrict` (43 → `via_keepout`), and mechanical `<hole>`s expanded by `mdCopperDimension`.
  - `(via ...)` listing default via padstack (and netclass via padstacks if drills differ).
  - `(rule (width ...) (clearance ...))` from DRU.
- **Placement & Library:**
  - Deduplicated `(image "<lib>:<pkg>" ...)` definitions with `(pin <padstack> "<pad_name>" <x> <y>)` and package keepouts.
  - Deduplicated `(padstack ...)` definitions:
    - THT pads: `circle` (or `polygon` for square/long/octagon) across all copper layers, calculating outer diameter from EAGLE's `diameter` attribute or DRU restring (`drill + 2 * clamp(drill * rvPad, rlMinPad, rlMaxPad)`).
    - SMD pads: `rect` (or rotated `polygon` if the SMD has a non-zero package rotation) on `Top` (Specctra automatically flips `image` layers when placed on `back`).
- **Network:**
  - `(net "<sig>" (pins "<elem>"-"<pad>" ...))` for all signals with contacts.
  - `(class "<name>" <nets...> (circuit (use_via ...)) (rule (width ...) (clearance ...)))`.
- **Wiring (Existing Route Preservation):**
  - Default mode (`preserve_existing=True`): emits existing copper `<wire>`s and `<via>`s with `(type protect)` so FreeRouting routes only unrouted airwires around existing manual traces.
  - Optional `--ripup-all` mode: omits existing wiring so FreeRouting routes the entire board from scratch.
  - **Copper Pours (`<polygon>`):** Left intact on the board; Phase 1 routes remaining airwires and relies on `RATSNEST;` at the end of `.scr` to repour copper planes. (Signals that are already connected via pours will be verified during Stage A/B testing.)

### 4.4 Headless FreeRouting Runner (`runner.py`)
- **Executable Resolution Order:**
  1. Explicit `--freerouting-bin` or `FREEROUTING_BIN` env var
  2. `shutil.which("freerouting-cli")` or `shutil.which("freerouting")`
  3. Explicit `--freerouting-jar` or `FREEROUTING_JAR` env var (invoked via `java -jar <jar> ... --gui.enabled=false`)
- **CLI Invocation (v2.5.0):**
  ```bash
  freerouting-cli -de <in.dsn> -do <out.ses> -mp <max_passes> [-mt <threads>] [-us <strategy>] [-is <selection>] [-dr <rules>]
  ```
- Captures stdout/stderr, enforces `--timeout` (default 300s), verifies `.ses` file creation and non-zero size, and returns a structured `RoutingResult` (exit code, duration, output `.ses` path, pass count, warnings).

### 4.5 Specctra `.ses` Parser & EAGLE v6 `.scr` Emitter (`ses_parser.py`, `scr_emitter.py`)
- **`.ses` Parser:**
  - Uses iterative `sexpr.py` parser to read `(routes (resolution <unit> <mult>) (library_out ...) (network_out ...))`.
  - Converts coordinates to `mm` via exact unit factor (`mm`: `1/mult`, `um`: `1/(1000*mult)`, `mil`: `0.0254/mult`, `inch`: `25.4/mult`).
  - Resolves via padstack names to `(drill_mm, diameter_mm, extent)` from `(library_out ...)` or DSN via table.
- **EAGLE v6.6.0 `.scr` Emitter:**
  - Emits:
    ```eagle
    # Generated by eagle6-freerouting v0.1.0
    # Source: <board.brd> | Mode: preserve-existing | New wires: N | New vias: M
    GRID MM;
    SET WIRE_BEND 2;
    # --- Vias ---
    CHANGE DRILL 0.6000;
    VIA 'GND' 1.1000 round 1-16 (12.3450 23.4560);
    # --- Traces ---
    LAYER 1;
    WIRE 'NET1' 0.2540 (10.0000 20.0000) (12.3450 20.0000) (12.3450 23.4560);
    RATSNEST;
    ```
  - **Delta Deduplication:** In `preserve_existing=True` mode, compares `.ses` segments and vias against original `.brd` wires/vias (within `0.005 mm` tolerance, order-independent for segment endpoints) so only newly routed traces/vias are written to `.scr`.
  - **Ripup Mode:** If `--ripup-all` was specified, prepends `RIPUP;` (or per-net `RIPUP '<sig>';`) before emitting the full routed netlist.
  - **Quoting:** Always single-quotes signal names (`'<sig>'`) so EAGLE special characters (`$`, `+`, `-`, `/`, `!`) parse safely.

### 4.6 CLI Design (`cli.py`)
- `eagle6-freerouting export-dsn <board.brd> -o <out.dsn> [--dru <file.dru>] [--ripup-all]`
- `eagle6-freerouting ses-to-scr <in.ses> -o <out.scr> [--brd <orig.brd>] [--ripup-all]`
- `eagle6-freerouting route <board.brd> -o <out.scr> [--dru <file.dru>] [--max-passes 20] [--threads N] [--timeout 300] [--strategy greedy|global|hybrid] [--ripup-all] [--keep-artifacts <dir>] [--json]`

---

## 5. Phased Implementation Plan

### Milestone 1.1 — Project Scaffold, S-Expression Codec & `.brd` Parser
1. Create `pyproject.toml` (`setuptools`, Python `>=3.11`, runtime dep `lxml`, dev deps `pytest`, `ruff`) and install editable (`pip install -e ".[dev]"`).
2. Implement `sexpr.py` (iterative tokenizer, parser, S-expression pretty-formatter) + `tests/test_sexpr.py`.
3. Implement `models.py`, `geometry.py`, and `brd_parser.py` (including DRU unit parser and pre-v6 binary guard) + `tests/test_geometry.py`, `tests/test_brd_parser.py`.

### Milestone 1.2 — Specctra `.dsn` Exporter
1. Implement `dsn_exporter.py` covering `parser`, `resolution`, `structure` (layers, boundary, keepouts, vias, DRU rules), `placement`, `library` (images & padstacks), `network` (nets & classes), and `wiring` (`protect` existing routes).
2. Write unit tests (`tests/test_dsn_exporter.py`) verifying valid S-expression output, padstack dimensions, rotated/mirrored placements, and keepout geometry.
3. Smoke-test `freerouting-cli` loading the exported `.dsn` from `Anz-front-panel.brd` with `-mp 1` to confirm zero Specctra parse errors.

### Milestone 1.3 — Runner, `.ses` Parser, `.scr` Emitter & CLI
1. Implement `config.py` and `runner.py` (auto-detecting `freerouting-cli` and optional `.jar` fallback) + `tests/test_runner.py`.
2. Implement `ses_parser.py` and `scr_emitter.py` (unit scaling, delta filtering, EAGLE v6.6.0 formatting) + `tests/test_ses_parser.py`, `tests/test_scr_emitter.py`.
3. Implement `cli.py` and `__main__.py` (`export-dsn`, `ses-to-scr`, `route`).

### Milestone 1.4 — End-to-End Verification with `eagle6-mcp`
1. **Stage A (`Anz-front-panel.brd`, 2 airwires):**
   - Run `eagle6-freerouting route` in preserve-existing mode.
   - Validate generated `.scr` via `eagle6-mcp`'s `validate_edit_script` (confirm 2 → 0 airwires, `.sch`↔`.brd` consistency preserved).
   - Run `run_drc(render_overlay=True)` and `render_board` to verify zero new DRC violations and visually inspect routed traces.
2. **Stage B (`Anz-memonly-adp.brd`, 137 airwires):**
   - Run `eagle6-freerouting route` (tuning `-mp` / timeout as needed).
   - Validate via `validate_edit_script`, `run_drc`, and `render_board`; document routing completion %, elapsed time, and any edge cases discovered.
3. Write feature documentation in `doc/features/01_phase1-router-bridge.md` and walkthrough in `doc/walkthroughs/YYYY-MM-DD_phase1-verification.md`.

### Phase 2 (Deferred / Future Scope)
- Optional MCP tool wrapper (either standalone MCP server or integration hook for `eagle6-mcp`).
- Multi-layer (4+ layer) blind/buried via extent support and inner-plane polygon awareness.
- Custom FreeRouting `.rules` cost profiles (e.g., via minimization, preferred layer directions, net-specific trace widths).

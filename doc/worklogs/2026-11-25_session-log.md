# Worklog — 2026-11-25

## 2026-11-25 00:40–01:15 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Resumed session from `STATE.md` and active workspace files.
  - Verified Git repository is already initialized, OpenJDK 21 is installed, and `freerouting-cli` v2.5.0 (build 2026-10-05) is installed on `PATH` at `~/.local/bin/freerouting-cli`.
  - Inspected `freerouting-cli --help` to confirm exact v2.5.0 flags (`-de`, `-do`, `-dr`, `-mp`, `-mt`, `-us`, `-hr`, `-is`).
  - Verified Python 3.13.1 environment (`eagle6-freerouting`) and read-only benchmark boards (`~/hdw/Anz-front-panel/Anz-front-panel.brd`, `~/hdw/Anz-memonly-adp/Anz-memonly-adp.brd`).
  - Drafted the Phase 1 Architecture & Implementation Plan in `doc/plans/2026-11-25_eagle6-freerouting-plan.md`.
  - Updated `STATE.md` to reflect verified toolchain and completed planning milestone.

## 2026-11-25 01:23–01:27 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Completed **Milestone 1.1**:
    - Created `pyproject.toml` (`setuptools`, `lxml>=5.0`, `pytest>=8.0`, `ruff>=0.4`) and installed editable into the `eagle6-freerouting` pyenv virtualenv.
    - Implemented `src/eagle6_freerouting/__init__.py`, `sexpr.py` (iterative Specctra S-expression tokenizer/parser/formatter), `models.py` (mm-normalized EAGLE v6 board dataclasses), `geometry.py` (rotation/mirror transforms, arc discretization, outline chaining, DRU restring math, `layerSetup` parsing), and `brd_parser.py` (XXE-safe `lxml` parser + legacy binary format guard + `.dru` override support).
    - Added 24 unit tests across `tests/test_sexpr.py`, `tests/test_geometry.py`, and `tests/test_brd_parser.py` (including a read-only parse check on `~/hdw/Anz-front-panel/Anz-front-panel.brd`).
    - Verified `pytest -v` (24 passed in 0.30s) and `ruff check src tests` (0 issues).

## 2026-11-25 01:52–01:59 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Committed Milestone 1.1 (`ce38250`) following `/git` commit-cadence rules.
  - Completed **Milestone 1.2**:
    - Extended `sexpr.py` with `RawToken` for Specctra `"<comp>"-"<pin>"` pin references and `(string_quote ")`.
    - Implemented `src/eagle6_freerouting/dsn_exporter.py` (`DsnExporter`, `DsnExportOptions`, `DsnExportResult`) emitting `(resolution mm 100000)` / `(unit mm)`, `layerSetup` stackup, chained Layer 20 boundary + cutouts, `tRestrict`/`bRestrict`/`vRestrict` & hole keepouts, DRU clearances, `place_control (flip_style rotate_first)`, deduplicated THT/SMD/via padstacks, net classes, and `(type protect)` existing wiring.
    - Added `tests/test_dsn_exporter.py` (4 tests, including AST validation on `Anz-front-panel.brd` and a live `freerouting-cli` smoke route).
    - Verified `pytest -v` (28 passed in 1.86s) and `ruff check src tests` (0 issues).
  - **Upstream FreeRouting v2.5.0 Findings Logged:**
    1. `freerouting-cli` v2.5.0 (GraalVM Native Image) crashes with `UnsupportedFeatureError: SerializationConstructorAccessor class not found for app.freerouting.board.model.items.ObstacleArea` whenever a `.dsn` contains keepouts (`keepout`/`wire_keepout`/`via_keepout`), hanging until timeout. Boards without keepouts route to 100% completion in ~0.11s.
    2. `freerouting-2.5.0.jar` requires **Java 25** (class file version 69.0); current workstation has OpenJDK 21 (class file version 65.0).

## 2026-11-25 02:25–02:30 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Completed **Milestone 1.3**:
    - Implemented `src/eagle6_freerouting/config.py` (`RoutingConfig`, `ResolvedBackend`, binary/JAR/Java resolution with explicit `--freerouting-jar` fallback override and `~/.local/share/freerouting/freerouting*.jar` auto-discovery).
    - Implemented `src/eagle6_freerouting/runner.py` (headless subprocess runner with timeout enforcement, routing score log parsing, and actionable diagnostics for Java `UnsupportedClassVersionError` and GraalVM `ObstacleArea` failures).
    - Implemented `src/eagle6_freerouting/ses_parser.py` (Specctra `.ses` parser with exact `mm`/`um`/`mil`/`inch` scaling and `library_out` via padstack resolution).
    - Implemented `src/eagle6_freerouting/scr_emitter.py` (EAGLE v6.6.0 `.scr` emitter with `GRID MM;`, `SET WIRE_BEND 2;`, drill-grouped `VIA`, layer-grouped `WIRE`, single-quoted signals, delta deduplication of pre-existing segments/vias, and `RATSNEST;`).
    - Implemented `src/eagle6_freerouting/cli.py` and `__main__.py` (`export-dsn`, `ses-to-scr`, `route`).
    - Added 13 unit/CLI tests across `tests/test_runner.py`, `tests/test_ses_parser.py`, and `tests/test_scr_emitter.py` (total **41 passed**, 0 ruff issues).

## 2026-11-25 02:31–02:53 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Compiled FreeRouting `v2.5.0` from `~/github/freerouting` for Java 21 (patched `build.gradle` to Java 21, replaced 84 Java 22+ unnamed `_` variables, replaced `IO.println` with `System.out.println` in `CliRunner.java`, and updated `Freerouting.main` to `public static void main`) and installed `~/.local/share/freerouting/freerouting-2.5.0-java21.jar`.
  - Completed **Milestone 1.4 (End-to-End Verification via `eagle6-mcp`)**:
    - **Stage A (`Anz-front-panel.brd`, 2-layer, 2 airwires):** Routed in 48.9s with full keepouts and copper pours (skipped 2,480 existing wire segments and 339 vias); `eagle6-mcp` `validate_edit_script` passed with `drc_delta: errors 0 -> 0, warnings 2 -> 0`.
    - **Stage B (`Anz-memonly-adp.brd`, 4-layer, 137 airwires):** Routed 5 passes in 150.4s across layers 1, 2 (`Gnd`), 3 (`Supply`), and 16 (239 polylines, 54 vias); fixed two real-world bugs discovered during validation (`msWidth` trace neck-down clamping in `scr_emitter.py` and custom inner-layer name mapping in `cli.py` `ses-to-scr`); post-fix `validate_edit_script` passed with `drc_delta: errors 0 -> 0, warnings 137 -> 68`.
    - Set `include_polygons=True` as default (with `--no-polygons` opt-out) so copper-pour boards do not generate spurious pour-pin airwires.
    - Added regression tests in `tests/test_scr_emitter.py` (43 total tests passing, 0 ruff issues).
    - Wrote `doc/features/01_phase1-router-bridge.md` and `doc/walkthroughs/2026-11-25_phase1-verification.md`, and tagged `v0.1.0-phase1`.

## 2026-11-25 10:15–10:36 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Resumed session and verified `pyenv` virtualenv `eagle6-freerouting` is active via `.python-version`.
  - Generated tracked `requirements.txt` with relaxed `>=` version constraints (`pip freeze --exclude-editable | sed 's/==/>=/' > requirements.txt`), omitting the editable self-reference.
  - Created top-level `README.md` (with editable install and `requirements.txt` guidance), `doc/user-guide.md`, and `doc/specification.md` (with no hardcoded user-specific home paths).
  - Committed documentation, `requirements.txt`, and user's `.gitignore` (`.ruff_cache/`) update.

## 2026-11-25 10:44–11:02 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Inspected `~/hdw/Anz-memonly-adp/Anz-memonly-adp.brd` (read-only) to diagnose the 68 remaining airwires from Phase 1 Stage B: confirmed it is a 4-layer `(1+2*3+16)` board with full-board dedicated inner planes (`GND` on Layer 2: 41 airwires; `VDD-3,3` on Layer 3: 27 airwires — 50% of all 137 airwires) that Phase 1 exported as `(type signal)` instead of Specctra `(type power)` + `(plane ...)`.
  - Drafted the Phase 2 Architecture & Implementation Plan in `doc/plans/2026-11-25_phase2-plan.md` prioritizing Milestone 2.1 (inner-plane polygon awareness + per-board `<board_dir>/freerouting/` output folder), followed by `.rules` cost profiles (2.2), optional EAGLE 6.6.0 GUI ULP (`ulp/freerouting_bridge.ulp`, 2.3), and optional decoupled MCP wrapper (2.4).
  - Updated `STATE.md` and committed the Phase 2 plan.

## 2026-11-25 11:32–11:43 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Completed **Milestone 2.1 (Inner-Plane Polygon Awareness & Per-Board Output Subfolder)**:
    - Updated `src/eagle6_freerouting/dsn_exporter.py` to auto-detect dedicated single-net inner copper pours (`2..15`, `>= 50%` board area) and emit Specctra `(layer <name> (type power) (use_net "<net>"))` + `(plane "<net>" (polygon ...))`, with `--power-layer`, `--signal-layer`, and `--no-auto-planes` overrides in `config.py` and `cli.py`.
    - Updated `src/eagle6_freerouting/cli.py` to make `-o/--output` optional, defaulting to `<board_dir>/freerouting/` (`<stem>_routed.scr`, `<stem>.dsn`, `<stem>.ses`, `<stem>_report.json`, with `--no-keep-artifacts` opt-out).
    - Added 3 unit/CLI tests in `tests/test_dsn_exporter.py` and `tests/test_scr_emitter.py` (46 total tests passing, 0 ruff issues).
    - Re-ran `Anz-memonly-adp.brd` into `~/hdw/Anz-memonly-adp/freerouting/` and validated via `eagle6-mcp` `validate_edit_script` (`drc_delta: errors 0 -> 0`, `warnings 137 -> 79`, **zero** signal traces on Layer 2 `Gnd` or Layer 3 `Supply`).
    - Confirmed two physical board-design causes for the 79 remaining airwires on `Anz-memonly-adp.brd`: (1) `U4` and `U5` (`TSOP-II-44`, both Top side) overlap at `(61.00, 44.50)` vs `(60.50, 43.50)` causing 42 pin-to-pin collisions; (2) `U6`/`U7`/`U8` (`TFBGA48-0.75-9X11MM`, 0.75 mm pitch) cannot be fanned out with DRU `0.7644 mm` vias.
    - Updated `doc/user-guide.md`, `doc/specification.md`, and `STATE.md`.

## 2026-11-25 12:20–13:04 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Analyzed `~/hdw/Anz-memonly-adp-6MB/Anz-memonly-adp.brd` (65 signals, 233 airwires, 4-layer `(1+2*3+16)` with three 0.75 mm-pitch `TFBGA48-0.75-9X11MM` BGAs `U6`–`U8`, `SSOP-16(DB)`, `TSOP-II-44`).
  - Computed exact geometric DRU bounds (0.30 mm inter-pad gap → `0.10 mm` trace / `0.09 mm` clearance; 0.611 mm BGA diagonal → `0.20 mm` drill / `0.40 mm` mechanical dogbone via, confirming no blind/buried vias required) and wrote `~/hdw/Anz-memonly-adp-6MB/freerouting/bga-075mm-4mil.dru`.
  - Slated `eagle6-freerouting suggest-dru` into Milestone 2.2 of `doc/plans/2026-11-25_phase2-plan.md`.
  - Routed `Anz-memonly-adp-6MB` with `bga-075mm-4mil.dru` (1 fanout pass + 5 autoroute passes, optimizer disabled, 7m 51s): 0 pre-existing collisions, 235 → 92 unrouted (**0 violations**), 536 wire polylines (`0.1000 mm`), 155 vias (`0.2000 mm` drill / `0.4000 mm` pad) strictly on Layers 1 and 16.
  - Added `--dru` flag to `eagle6-freerouting ses-to-scr` in `src/eagle6_freerouting/cli.py` so external DRU `msWidth` overrides are respected during standalone `.ses` → `.scr` clamping.

## 2026-11-25 13:39–13:41 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Verified user's CadSoft EAGLE v6.6.0-compliant `bga-075mm-4mil.dru` format: EAGLE `.dru` files reject `#` comment lines and instead store metadata in `description[en] = <b>...</b>\n<p>...` (inline HTML + literal `\n`), with validated DRU variants stored in `~/eagle6/dru/`.
  - Recorded this strict `.dru` formatting contract in Milestone 2.2 (`suggest-dru`) of `doc/plans/2026-11-25_phase2-plan.md` and committed the update.

## 2026-11-25 13:41–13:45 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Completed **Milestone 2.2 (`suggest-dru`, `.rules` cost profiles, and fanout/optimizer controls)**:
    - Implemented `src/eagle6_freerouting/dru_advisor.py` (`analyze_board_for_dru`, `format_eagle_dru`, 5 standard fab tiers from `standard-6mil` to `microvia-3mil`, BGA diagonal dogbone check, strict EAGLE v6.6.0 `.dru` format with `description[en]` and zero `#` comment lines).
    - Implemented `src/eagle6_freerouting/profiles.py` (`PROFILES`: `default`, `low-via`, `dense-smd`, `2layer-hv`; `generate_rules_text` emitting valid FreeRouting `.rules` S-expressions with power planes marked `(active off)` and alternating H/V preferred directions).
    - Wired `--fanout-passes`, `--no-fanout`, `--no-optimize`, `--profile`, auto-loading `<board_dir>/freerouting/<stem>.rules`, and `suggest-dru` (with `--save-to-library`) into `config.py`, `runner.py`, and `cli.py`.
    - Added 10 unit/CLI tests across `tests/test_dru_advisor.py` and `tests/test_profiles.py` (**56 passed**, 0 ruff issues).
    - Updated `doc/user-guide.md`, `doc/specification.md`, and `STATE.md`.

## 2026-11-25 14:05–14:07 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Completed **Milestone 2.3 (Optional EAGLE v6.6.0 GUI Integration ULP)**:
    - Created `ulp/freerouting_bridge.ulp` (`#require 6.0000`, `getenv("HOME")` auto-discovery for `eagle6-freerouting` CLI and FreeRouting JAR, `dlgDialog` with cost profile selector, pass/fanout/optimizer/plane controls, inline **Suggest DRU** button, `~/eagle6/dru/` browser, and Undo-safe `exit("SCRIPT '...';")` execution).
    - Added static verification tests in `tests/test_ulp.py` (**58 passed**, 0 ruff issues).
    - Documented ULP installation and usage in `doc/user-guide.md` and updated `STATE.md`.

## 2026-11-25 14:08–14:12 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Completed **Milestone 2.4 (Optional Decoupled MCP Wrapper & Phase 2 Release `v0.2.0-phase2`)**:
    - Bumped version to `0.2.0` in `pyproject.toml` and `src/eagle6_freerouting/__init__.py`, added optional `[mcp]` dependency extra (`mcp>=2.3.0`) and `eagle6-freerouting-mcp` entry point.
    - Implemented `src/eagle6_freerouting/mcp_server.py` (lazy-imports `mcp.server.mcpserver.MCPServer`, keeping core CLI/library 100% free of MCP dependencies; exposes `suggest_board_dru`, `export_board_dsn`, `route_board`, and `convert_ses_to_scr`).
    - Added `tests/test_mcp_server.py` verifying all 4 tool handlers standalone without requiring `mcp` (**60 passed**, 0 ruff issues).
    - Wrote `doc/features/02_phase2-planes-dru-profiles-ulp-mcp.md`, updated `README.md`, `doc/specification.md`, and `STATE.md`, committed Milestone 2.4, and tagged `v0.2.0-phase2`.

## 2026-11-25 14:19–14:22 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Investigated 90° BGA ball exits on `Anz-memonly-adp-6MB`: discovered `TFBGA48-0.75-9X11MM` pads have `roundness=100` (circular balls), which `dsn_exporter.py` previously exported as square `(rect ...)` pads—reducing BGA diagonal clearance from `0.611 mm` to `0.424 mm` and blocking 45° dogbone exits.
  - Fixed `dsn_exporter.py` to export `roundness == 100` square SMDs as `(circle <layer> <diam>)` and obround SMDs as `(path ...)`, and to always emit `(snap_angle fortyfive_degree)` inside `(structure ...)`.
  - Added regression test `test_export_dsn_round_bga_smd_and_snap_angle` in `tests/test_dsn_exporter.py` (**61 passed**, 0 ruff issues), updated `doc/specification.md`, and committed the fix.

## 2026-11-25 14:31–14:39 MST (-07:00)
- **Agent:** Antigravity (Gemini)
- **User:** `beattidp`
- **Summary of Actions:**
  - Documented the decoupled MCP integration between `eagle6-freerouting-mcp` and sibling `eagle6-mcp` across `README.md`, `doc/user-guide.md` (Section 5: responsibilities, 6-step chained agent workflow, `mcp_config.json` setup, `FREEROUTING_*` env vars), and `doc/specification.md` (Section 7: 4-tool MCP server contract), aligned with `../EAGLE-6-MCP/README.md` conventions.
  - Committed the documentation updates.

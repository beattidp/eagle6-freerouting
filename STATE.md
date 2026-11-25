# Project State & Session Handoff
*Last Updated: 2026-11-25 14:12 MST (-07:00)*

## 🎯 Current Goal
- Build **`eagle6-freerouting`**, a standalone Linux tool (and optional MCP/CLI bridge) that routes CadSoft EAGLE v6.6.0 boards using the external **FreeRouting** autorouter via **Specctra DSN (`.dsn`) / Session (`.ses`)** files, emitting reviewable EAGLE `.scr` trace/via scripts.
- Interoperates with the sibling **`eagle6-mcp`** project (`/home/beattidp/Documents/antigravity/EAGLE-6-MCP`, installed globally as the `eagle6-mcp` Antigravity plugin) for pre-route analysis (`get_board_routing_status`, `get_design_rules`) and post-route validation (`validate_edit_script`, `run_drc`, `render_board`).

## ✅ Completed Recently
- Created project directory `/home/beattidp/Documents/antigravity/eagle6-freerouting/` with Git initialized and `pyenv` virtualenv `eagle6-freerouting` (Python 3.13.1).
- Seeded project scaffolding: `AGENTS.md`, `.gitignore`, `.agents/rules/design-docs.md`, and `.agents/skills/` (`resume-session`, `session-handoff`, `freerouting-bridge`).
- Verified toolchain: `freerouting-cli` v2.5.0 native Linux binary installed on `PATH` (`~/.local/bin/freerouting-cli`) and `freerouting-2.5.0.jar` installed at `~/.local/share/freerouting/freerouting-2.5.0.jar` (OpenJDK 21 fallback).
- Drafted Phase 1 Architecture & Implementation Plan in `doc/plans/2026-11-25_eagle6-freerouting-plan.md`.
- Completed **Milestone 1.1** (`ce38250`): created `pyproject.toml`, `src/eagle6_freerouting/` (`sexpr.py`, `models.py`, `geometry.py`, `brd_parser.py`), installed editable into `eagle6-freerouting` virtualenv, and passed 24 unit tests + `ruff check`.
- Completed **Milestone 1.2** (`e984c1a`): implemented `src/eagle6_freerouting/dsn_exporter.py` + `tests/test_dsn_exporter.py` (28 passed, 0 ruff issues); verified live `freerouting-cli` routing to 100% completion on synthetic board.
- Completed **Milestone 1.3** (`a7ef748`): implemented `config.py`, `runner.py`, `ses_parser.py`, `scr_emitter.py`, `cli.py`, and `__main__.py` + 13 unit/CLI tests.
- Compiled FreeRouting `v2.5.0` from `~/github/freerouting` for Corretto OpenJDK 21 and installed `~/.local/share/freerouting/freerouting-2.5.0-java21.jar`.
- Completed **Milestone 1.4 (`v0.1.0-phase1`)**:
  - Verified Stage A (`Anz-front-panel.brd`, 2-layer) via `eagle6-mcp` `validate_edit_script`: `drc_delta` **0 → 0 errors**, **2 → 0 airwires**.
  - Verified Stage B (`Anz-memonly-adp.brd`, 4-layer, 137 airwires) via `eagle6-mcp` `validate_edit_script`: `drc_delta` **0 → 0 errors**, **137 → 68 airwires** in 5 passes (239 polylines, 54 vias across layers 1, 2, 3, 16).
  - Fixed `include_polygons=True` default, `msWidth` neck-down clamping in `scr_emitter.py`, and custom inner-layer name mapping in `ses-to-scr`, with regression tests (43 passed, 0 ruff issues).
  - Documented Phase 1 in `doc/features/01_phase1-router-bridge.md` and `doc/walkthroughs/2026-11-25_phase1-verification.md`.
- Generated tracked `requirements.txt` (`>=` constraints, excluding editable self-reference) and created `README.md`, `doc/user-guide.md`, and `doc/specification.md` (`e4f2596`).
- Diagnosed `Anz-memonly-adp.brd` and drafted Phase 2 Plan in `doc/plans/2026-11-25_phase2-plan.md` (`35cc4f5`).
- Completed **Milestone 2.1**: implemented inner-plane polygon awareness (`(type power)` + `(plane ...)` in `dsn_exporter.py` with `--power-layer`/`--signal-layer`/`--no-auto-planes`) and default per-board `<board_dir>/freerouting/` output folder + `_report.json` in `cli.py` (46 tests passing, 0 ruff issues).
- Re-ran `Anz-memonly-adp.brd` into `~/hdw/Anz-memonly-adp/freerouting/` (0 DRC errors, Layers 2 & 3 planes kept 100% signal-free) and confirmed remaining 79 airwires stem from `U4`/`U5` TSOP-II-44 overlap (42 pin collisions) and `0.7644 mm` vias vs `0.75 mm`-pitch BGAs (`U6`–`U8`).
- Analyzed `Anz-memonly-adp-6MB` (233 airwires, 0.75 mm-pitch TFBGA48 BGAs), authored `~/hdw/Anz-memonly-adp-6MB/freerouting/bga-075mm-4mil.dru`, routed 5 passes (**235 → 92 unrouted, 0 violations**, 536 polylines, 155 `0.20/0.40 mm` vias on Layers 1 & 16), added `--dru` to `ses-to-scr`, and slated `suggest-dru` into Milestone 2.2.
- Completed **Milestone 2.2** (`6221c4f`): implemented `dru_advisor.py` (`suggest-dru`), `profiles.py` (`.rules` cost profiles), and `--fanout-passes`/`--no-fanout`/`--no-optimize` flags (56 tests passing).
- Completed **Milestone 2.3** (`80d9c11`): created optional EAGLE v6.6.0 GUI launcher `ulp/freerouting_bridge.ulp` + `tests/test_ulp.py`.
- Completed **Milestone 2.4 (`v0.2.0-phase2`)**: bumped version to `0.2.0`, added optional `[mcp]` extra and decoupled `src/eagle6_freerouting/mcp_server.py` (`suggest_board_dru`, `export_board_dsn`, `route_board`, `convert_ses_to_scr`) + `tests/test_mcp_server.py` (**60 passed**, 0 ruff issues), wrote `doc/features/02_phase2-planes-dru-profiles-ulp-mcp.md`, updated `README.md` & `doc/specification.md`, and tagged `v0.2.0-phase2`.
- Sibling `eagle6-mcp` v0.2.0 (`v0.2.0-phase2`) is complete, pushed, and registered as an active Antigravity plugin (`customization://eagle6-mcp`).

## 🚧 In Progress / Blockers
- **Phase 2 complete (`v0.2.0-phase2` tagged locally)**; awaiting user review of the commit log before pushing upstream.

## ⏭️ Exact Next Step
1. Review Phase 2 commit log (`git log --oneline --decorate`) and approve pushing `main` + `v0.2.0-phase2` upstream (or optionally install `pip install -e ".[mcp]"` and register `eagle6-freerouting-mcp` alongside `eagle6-mcp`).

## 📂 Active Files (Do Not Scan Outside These First)
- `STATE.md`
- `README.md`
- `doc/specification.md`
- `doc/user-guide.md`
- `doc/features/02_phase2-planes-dru-profiles-ulp-mcp.md`
- `AGENTS.md`

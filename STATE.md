# Project State & Session Handoff
*Last Updated: 2026-11-25 14:43 MST (-07:00)*

## 🎯 Current Goal
- Maintain and evolve **`eagle6-freerouting`** (`v0.2.0`), a standalone Linux Specctra DSN/SES bridge connecting CadSoft EAGLE v6.6.0 boards to **FreeRouting**, emitting human-reviewable EAGLE `.scr` scripts, with optional EAGLE GUI ULP and decoupled MCP server integration alongside **`eagle6-mcp`**.

## ✅ Completed Recently
- **Phase 1 (`v0.1.0-phase1`):** Core standalone CLI/library (`sexpr`, `models`, `geometry`, `brd_parser`, `dsn_exporter`, `config`, `runner`, `ses_parser`, `scr_emitter`, `cli`), FreeRouting v2.5.0 compiled for Corretto OpenJDK 21 (`~/.local/share/freerouting/freerouting-2.5.0-java21.jar`), verified via `eagle6-mcp` (`validate_edit_script`) on `Anz-front-panel.brd` and `Anz-memonly-adp.brd` with 0 DRC errors.
- **Phase 2 (`v0.2.0-phase2`):**
  - **2.1 (`7b8a038`):** Inner-plane polygon awareness (`(type power)` + `(plane ...)` in `dsn_exporter.py` with `--power-layer`/`--signal-layer`/`--no-auto-planes`) and default `<board_dir>/freerouting/` output folder + `_report.json`.
  - **2.2 (`6221c4f`):** Automated DRU advisor (`dru_advisor.py` / `suggest-dru` emitting strictly EAGLE v6-compliant `description[en]` `.dru` files with zero `#` comments + `--save-to-library` to `~/eagle6/dru/`), built-in `.rules` cost profiles (`profiles.py`: `default`, `low-via`, `dense-smd`, `2layer-hv`), and `--fanout-passes` / `--no-fanout` / `--no-optimize` flags.
  - **2.3 (`80d9c11`):** Optional EAGLE v6.6.0 Board Editor ULP (`ulp/freerouting_bridge.ulp` + `tests/test_ulp.py`).
  - **2.4 (`5c61711`):** Optional decoupled `stdio` MCP server (`src/eagle6_freerouting/mcp_server.py`, `[mcp]` extra, `eagle6-freerouting-mcp`, 4 tools) + `tests/test_mcp_server.py`.
- **Post-2.4 Fixes & Docs:**
  - `c5aa176`: Export `roundness == 100` SMD BGA pads as Specctra `(circle ...)` (restoring full `0.611 mm` diagonal BGA clearance on `TFBGA48-0.75-9X11MM`) and obround SMDs as `(path ...)`, plus always emit `(snap_angle fortyfive_degree)` in `.dsn` (**61 passed**, 0 `ruff` issues).
  - `5914a43`: Documented decoupled MCP integration and chained `eagle6-mcp` workflow across `README.md`, `doc/user-guide.md`, and `doc/specification.md`.

## 🚧 In Progress / Blockers
- Clean working tree; commits after `v0.1.0-phase1` (`e4f2596`..`HEAD` including tag `v0.2.0-phase2`) are local and awaiting user approval to push upstream.

## ⏭️ Exact Next Step
1. Re-run `Anz-memonly-adp-6MB` with the new circular BGA pad fix (`c5aa176`) + `--profile dense-smd`, or package/register `eagle6-freerouting-mcp` as a global Antigravity plugin alongside `eagle6-mcp` and push `main` + `v0.2.0-phase2` upstream.

## 📂 Active Files (Do Not Scan Outside These First)
- `STATE.md`
- `README.md`
- `doc/specification.md`
- `doc/user-guide.md`
- `doc/features/02_phase2-planes-dru-profiles-ulp-mcp.md`
- `AGENTS.md`

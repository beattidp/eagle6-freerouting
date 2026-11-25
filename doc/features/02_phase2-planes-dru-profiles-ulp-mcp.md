# Feature 02: Phase 2 — Inner-Plane Awareness, DRU Advisor, `.rules` Profiles, ULP & Optional MCP

- **Version:** `0.2.0` (`v0.2.0-phase2`)
- **Platform:** Linux (Python 3.11+, CadSoft EAGLE v6.6.0, FreeRouting v2.5.0)

---

## 1. Inner-Plane Polygon Awareness (`dsn_exporter.py`)

- Automatically detects dedicated single-net inner copper pours (layers `2..15`, covering `>= 50%` of the board outline area) and exports them as Specctra power planes:
  ```lisp
  (layer Gnd (type power) (use_net "GND") (property (index 1)))
  (plane "GND" (polygon Gnd 0 ...))
  ```
- Prevents FreeRouting from routing signal traces through dedicated power/ground planes and enables short single-via SMD fanouts straight into inner planes.
- Overridable via `--power-layer NUM=NET`, `--signal-layer NUM`, and `--no-auto-planes`.

## 2. Designated Per-Board Output Subfolder (`cli.py`)

- `-o/--output` is optional across `route`, `export-dsn`, `ses-to-scr`, and `suggest-dru`.
- Default output directory: `<board_dir>/freerouting/` holding `<stem>_routed.scr`, `<stem>.dsn`, `<stem>.ses`, and `<stem>_report.json` (`--no-keep-artifacts` to discard `.dsn`/`.ses`).

## 3. Automated DRU Advisor (`dru_advisor.py` / `suggest-dru`)

- Scans placed packages for finest SMD/BGA pad pitch, inter-pad gap, and BGA diagonal dogbone clearance across 5 standard fab capability tiers (`standard-6mil`, `mid-5mil`, `advanced-4mil`, `hdi-3.5mil`, `microvia-3mil`).
- Emits strictly CadSoft EAGLE v6.6.0-compliant `.dru` files (`description[en] = <b>...</b>\n<p>...`, zero `#` comment lines) to `<board_dir>/freerouting/<stem>_suggested.dru` and optionally saves a reusable copy to `~/eagle6/dru/<name>.dru` via `--save-to-library`.

## 4. Custom `.rules` Cost Profiles & Fanout/Optimizer Controls (`profiles.py`, `runner.py`)

- Built-in profiles: `default`, `low-via`, `dense-smd`, `2layer-hv` (emitting FreeRouting `.rules` S-expressions with power planes `(active off)` and alternating H/V preferred directions).
- Auto-loads `<board_dir>/freerouting/<stem>.rules` when present.
- Added `--fanout-passes N`, `--no-fanout`, and `--no-optimize` CLI flags to prevent long fanout/optimizer loops on dense BGA boards.

## 5. Optional EAGLE v6.6.0 GUI Integration ULP (`ulp/freerouting_bridge.ulp`)

- Interactive `dlgDialog` inside EAGLE Board Editor (`RUN freerouting_bridge`) with cost profile selector, inline **Suggest DRU** button, `~/eagle6/dru/` browser, and Undo-safe `exit("SCRIPT '...';")` execution.

## 6. Optional Decoupled MCP Server (`mcp_server.py`)

- Behind optional `[mcp]` extra (`pip install -e ".[mcp]"`), preserving zero MCP runtime dependency in core CLI/library modules.
- Entry point: `eagle6-freerouting-mcp` (`stdio` transport) exposing 4 tools: `suggest_board_dru`, `export_board_dsn`, `route_board`, and `convert_ses_to_scr`.

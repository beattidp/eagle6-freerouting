---
name: freerouting-bridge
description: Domain workflow for translating CadSoft EAGLE v6.6.0 boards (.brd) to Specctra DSN (.dsn), running FreeRouting headlessly to produce Specctra SES (.ses), converting routes to EAGLE .scr scripts, and verifying results with eagle6-mcp.
---

# EAGLE v6 ↔ FreeRouting (Specctra DSN/SES) Workflow

## End-to-End Pipeline
1. **Pre-Route Audit (via `eagle6-mcp`):**
   - Inspect board outline, layer stackup, net classes, DRU clearances, and unrouted airwires (`get_board_summary`, `get_board_routing_status(unrouted_only=True)`, `get_design_rules`).
   - Verify `.sch` ↔ `.brd` consistency (`check_sch_brd_consistency`) before routing.
2. **Export EAGLE `.brd` → Specctra `.dsn`:**
   - Preserve exact millimeter coordinates (EAGLE 6 XML stores all coords in mm), layer stackup (`1` = Top, `16` = Bottom, inner `2..15`), padstacks (SMD + THT drills/diameters), keepouts (`tRestrict`/`bRestrict`/`vRestrict` layers 41/42/43), net classes, DRU clearances, and existing pre-routed traces (marked `fix` when preserving manual routes).
3. **Headless FreeRouting Execution (`.dsn` → `.ses`):**
   - Run FreeRouting CLI headlessly with explicit pass limit (`-mp`), timeout, and deterministic output path.
4. **Translate Specctra `.ses` → EAGLE `.scr`:**
   - Emit `GRID MM;`, `SET WIRE_BEND 2;` (direct point-to-point for exact SES polylines), `CHANGE DRILL`, `VIA '<sig>' <diam> round <extent> (<x> <y>);`, `LAYER <n>; WIRE '<sig>' <width> (<x1> <y1>) (<x2> <y2>) ...;`, and `RATSNEST;`.
   - Always scale Specctra session units cleanly back to mm using the `.ses` `(resolution ...)` header.
5. **Post-Route Verification (via `eagle6-mcp`):**
   - Dry-run the generated `.scr` on a staged copy using `validate_edit_script`.
   - Run `run_drc(render_overlay=True)` and `render_board` to verify zero new DRC errors and inspect airwire reduction visually before saving the `.scr` for EAGLE GUI execution.

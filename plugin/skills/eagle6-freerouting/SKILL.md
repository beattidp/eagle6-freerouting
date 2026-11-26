---
name: eagle6-freerouting
description: End-to-end PCB autorouting workflow for CadSoft EAGLE v6.6.0 boards using the eagle6-freerouting MCP server (suggest_board_dru, export_board_dsn, route_board, convert_ses_to_scr) chained with eagle6-mcp for pre-route audits and post-route staged validation and DRC.
---

# EAGLE v6 ↔ FreeRouting Autorouting Workflow

Use the `eagle6-freerouting` MCP server alongside `eagle6-mcp` to safely autoroute CadSoft EAGLE v6.6.0 boards on Linux without ever mutating user `.brd` or `.sch` files directly.

## Chained Pipeline (`eagle6-mcp` + `eagle6-freerouting`)

1. **Pre-Route Audit (`eagle6-mcp`):**
   - Run `check_sch_brd_consistency`, `get_board_summary`, `get_board_routing_status(unrouted_only=True)`, and `get_design_rules` to verify the board is consistent and inspect stackup, clearances, and remaining airwires.
2. **Optional DRU Recommendation (`eagle6-freerouting`):**
   - For fine-pitch SMD or BGA boards, call `suggest_board_dru` to analyze minimum pad-to-pad and BGA diagonal gaps and emit an EAGLE v6.6.0-compliant `.dru` file (optionally saving a copy to `~/eagle6/dru/` via `save_to_library`).
3. **Autoroute (`eagle6-freerouting`):**
   - Call `route_board` (or `export_board_dsn` + `convert_ses_to_scr` for manual/custom FreeRouting runs).
   - Built-in cost profiles (`profile`): `default`, `low-via`, `dense-smd`, `2layer-hv`.
   - Inner power-plane polygons are auto-detected by default (`auto_detect_planes=True`), or can be overridden via `power_layers` / `signal_layers`.
   - Outputs are written to `<board_dir>/freerouting/` (`<stem>.dsn`, `<stem>.ses`, `<stem>_routed.scr`, `<stem>_report.json`).
   - **Timeout tip (dense/BGA boards):** Synchronous MCP calls time out at ~180 s. For dense BGA boards (>3 min for 20+ passes), either keep interactive `route_board` calls short (`max_passes=1..5`, `no_fanout=True`, `no_optimize=True`) or run `eagle6-freerouting route ... --timeout 900` via CLI in a background task.
4. **Post-Route Staged Verification (`eagle6-mcp`):**
   - Dry-run the generated `<stem>_routed.scr` on a staged copy using `eagle6-mcp`'s `validate_edit_script`.
   - Note: If FreeRouting used an external `dru_path` finer than the DRU currently embedded in the `.brd`, `validate_edit_script` will flag width/drill/clearance errors against the old embedded DRU until the user loads the new `.dru` in EAGLE GUI (`DRC` → `Load...`).
   - Run `run_drc(render_overlay=True)` and `render_board` to verify zero new DRC errors and inspect the routed layers visually.
   - Present the validated `.scr` path to the user to execute in EAGLE v6.6.0 GUI (`SCRIPT '<path>';`) with full Undo support.

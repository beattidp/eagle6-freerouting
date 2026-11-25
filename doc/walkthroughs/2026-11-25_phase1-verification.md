# Phase 1 End-to-End Verification Walkthrough

- **Date:** 2026-11-25
- **FreeRouting Backend:** `freerouting-2.5.0-java21.jar` (compiled from `v2.5.0` source for Corretto OpenJDK 21)
- **Verification Harness:** `eagle6-mcp` v0.2.0 (`validate_edit_script` running CadSoft EAGLE v6.6.0 under `xvfb-run`)

---

## 1. Stage A — Smoke Test (`Anz-front-panel.brd`, 2-Layer, 2 Airwires)

- **Command:**
  ```bash
  eagle6-freerouting route ~/hdw/Anz-front-panel/Anz-front-panel.brd \
    -o /tmp/anz_front_panel_routed.scr \
    --freerouting-jar ~/.local/share/freerouting/freerouting-2.5.0-java21.jar \
    --max-passes 5 --timeout 120 --json
  ```
- **Routing Outcome:**
  - Elapsed: **48.9s**
  - Unrouted: **0**
  - Delta filter: skipped **2,480** pre-existing wire segments and **339** pre-existing vias; emitted **1** new polyline (`N$2` on Layer 16).
- **`eagle6-mcp` `validate_edit_script` Result:**
  - `success: true`, `exit_code: 0`, `stderr: ""`
  - `drc_delta`: `errors 0 → 0`, `warnings (airwires) 2 → 0`
  - `erc_delta`: unchanged (`errors 1 → 1`, `warnings 25 → 25`)
- **Engineering Finding Fixed:** Including existing copper pours (`include_polygons=True`) by default in preserve-existing mode prevented FreeRouting from treating 148 pour-connected `GND`/`VDD` pins as unrouted airwires.

---

## 2. Stage B — Full Benchmark (`Anz-memonly-adp.brd`, 4-Layer, 137 Airwires)

- **Command:**
  ```bash
  eagle6-freerouting route ~/hdw/Anz-memonly-adp/Anz-memonly-adp.brd \
    -o /tmp/anz_memonly_routed.scr \
    --freerouting-jar ~/.local/share/freerouting/freerouting-2.5.0-java21.jar \
    --max-passes 5 --timeout 180 --json
  ```
- **Routing Outcome:**
  - Elapsed: **150.4s** (5 passes across all 4 copper layers: `Top` (1), `Gnd` (2), `Supply` (3), `Bottom` (16))
  - Emitted: **239** wire polylines and **54** vias (`0.3580 mm` drill / `0.7644 mm` round `1-16`).
- **Bugs Found & Fixed During Stage B:**
  1. **Trace Width Neck-Down (`msWidth` DRC):** FreeRouting v2.5.0 necked down 21 segments to `0.1724 mm` / `0.1150 mm` (below the board's `0.2300 mm` DRU `msWidth`), causing `drc_delta.errors_after = 21`. Adding `clamp_min_width=True` in `scr_emitter.py` clamped emitted widths to `>= board.design_rules.min_width_mm`.
  2. **Custom Inner Layer Names in `ses-to-scr`:** Standalone `ses-to-scr --brd` needed `build_layer_maps(board)` so custom inner layer names (`Gnd`, `Supply`) resolved cleanly to EAGLE layers `2` and `3` with zero warnings.
- **Post-Fix `eagle6-mcp` `validate_edit_script` Result:**
  - `success: true`, `exit_code: 0`, `stderr: ""`
  - `drc_delta`: **`errors 0 → 0`** (down from 21!), **`warnings (airwires) 137 → 68`** (69 airwires routed in 5 passes)
  - `erc_delta`: unchanged (`errors 0 → 0`, `warnings 129 → 129`)

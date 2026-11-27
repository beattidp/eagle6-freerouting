# User Guide: `eagle6-freerouting`

This guide walks through installing `eagle6-freerouting`, configuring a FreeRouting backend on Linux, routing CadSoft EAGLE v6.6.0 boards safely, and verifying the resulting `.scr` scripts before applying them in EAGLE GUI.

---

## 1. Environment & Installation

### Python Virtualenv (`pyenv`)
The repository includes `.python-version` (`eagle6-freerouting`).

```bash
cd /home/<username>/path/to/eagle6-freerouting
pyenv virtualenv 3.13.1 eagle6-freerouting   # once
pyenv activate eagle6-freerouting
pip install -r requirements.txt
pip install -e .
```

Verify the CLI is installed:
```bash
eagle6-freerouting --version
```

### FreeRouting Backend Setup
`eagle6-freerouting` supports both the **FreeRouting JVM JAR** and the **native Linux CLI binary**:

| Backend | Standard Path | Notes |
| :--- | :--- | :--- |
| **JVM JAR (Recommended)** | `~/.local/share/freerouting/freerouting-2.5.0-java21.jar` or `freerouting-2.5.0.jar` | Full keepout (`ObstacleArea`) support. Upstream `v2.5.0` JAR requires OpenJDK 25; a Java 21 build runs on Corretto/OpenJDK 21. |
| **Native Linux CLI** | `~/.local/bin/freerouting-cli` | Fast startup, no JVM needed. *Warning:* Upstream `v2.5.0` GraalVM native binary crashes/hangs on boards with keepouts (`ObstacleArea`). |

#### Backend Resolution Order
1. `--freerouting-bin <path>` or `FREEROUTING_BIN`
2. `--freerouting-jar <path>` or `FREEROUTING_JAR` *(forces JVM mode even when `freerouting-cli` is on `PATH`)*
3. `freerouting-cli` or `freerouting` on `PATH`
4. Auto-scan of `~/.local/share/freerouting/freerouting*.jar` and `/opt/freerouting/freerouting*.jar`

If you have multiple JDKs installed (e.g., OpenJDK 21 as `/usr/bin/java` and OpenJDK 25 side-by-side), pass `--java-bin /usr/lib/jvm/java-25-.../bin/java` or set `FREEROUTING_JAVA`.

---

## 2. Recommended End-to-End Workflow

### Step 1: Pre-Route Audit (Optional, via `eagle6-mcp`)
Before autorouting, confirm your board is clean:
- Check `.sch` ↔ `.brd` consistency (`check_sch_brd_consistency`).
- Review unrouted airwires (`get_board_routing_status(unrouted_only=True)`) and DRU rules (`get_design_rules`).
- Save any open edits in EAGLE GUI so the `.brd` file on disk is current.

### Step 2: Run `eagle6-freerouting route`

#### Finishing Unrouted Airwires (Default: Preserve Existing Routes)
```bash
eagle6-freerouting route ~/hdw/MyBoard/MyBoard.brd \
  --freerouting-jar ~/.local/share/freerouting/freerouting-2.5.0-java21.jar \
  --max-passes 20 \
  --timeout 300 \
  --json
```

In default preserve-existing mode:
- Outputs are written automatically to `<board_dir>/freerouting/` (`<stem>_routed.scr`, `<stem>.dsn`, `<stem>.ses`, and `<stem>_report.json`) unless `-o` or `--no-keep-artifacts` is passed.
- Dedicated single-net inner copper pours (layers `2..15` covering `>= 50%` of the board area) are auto-detected and exported as Specctra `(type power)` planes (`--power-layer NUM=NET` and `--signal-layer NUM` override detection).
- Existing copper traces, vias, and non-plane copper pours are exported with `(type protect)` so FreeRouting routes around them.
- The emitted `.scr` is **delta-filtered** against the original `.brd`: existing traces and vias are skipped, and only newly routed polylines and vias are written.
- Any trace segment FreeRouting necks down below your board's DRU `msWidth` is clamped up to `msWidth` to prevent DRC width violations.

#### Routing an Entire Board from Scratch (`--ripup-all`)
```bash
eagle6-freerouting route ~/hdw/MyBoard/MyBoard.brd \
  -o ~/hdw/MyBoard/routed_full.scr \
  --freerouting-jar ~/.local/share/freerouting/freerouting-2.5.0-java21.jar \
  --ripup-all \
  --max-passes 30 \
  --timeout 600
```
`--ripup-all` omits existing wiring from the `.dsn` and prepends `RIPUP;` to the generated `.scr`.

### Step 3: Validate Before Applying (via `eagle6-mcp`)
Never execute an unverified script directly on your live board. First dry-run it on an isolated staged copy:
- Run `validate_edit_script` with your `.brd` path and the contents of `routed.scr`.
- Confirm `exit_code == 0`, `drc_delta.errors_after <= drc_delta.errors_before`, and airwire warnings dropped as expected.
- Optionally inspect with `run_drc(render_overlay=True)` and `render_board`.

### Step 4: Apply in EAGLE v6.6.0 GUI
Open your board in CadSoft EAGLE v6.6.0 and run in the EAGLE command bar:
```eagle
SCRIPT '/home/<username>/hdw/MyBoard/routed.scr';
```
Because the script runs through EAGLE's command interpreter, the entire routing pass is reversible with EAGLE's **Undo** (`UNDO;`) and preserves schematic/board forward-back annotation.

---

## 3. Standalone Subcommands

### `suggest-dru`
Analyze a board's finest-pitch SMD/BGA packages (accounting for rotated `R90`/`R270` SMD pad extents, zero-gap thermal-pad artifacts, and distinguishing 2D BGA escape vs. perimeter SMD fanout) and emit a strictly CadSoft EAGLE v6.6.0-compliant `.dru` (no `#` comment lines; uses `description[en]` inline HTML):
```bash
eagle6-freerouting suggest-dru board.brd [--save-to-library bga-075mm-4mil] [--json]
```
Standard tiers follow OSHPark-class minimums (`standard-6mil`: `6 mil` / `0.1524 mm` trace & space, `10 mil` / `0.254 mm` drill, `20 mil` / `0.508 mm` via, `15 mil` edge clearance; `mid-5mil`: `5 mil` trace/space, `10 mil` drill, `18 mil` via), stepping down to `advanced-4mil`, `hdi-3.5mil`, or `microvia-3mil` only when fine-pitch BGA/SMD geometry requires it. Outputs to `<board_dir>/freerouting/<stem>_suggested.dru` by default (and optionally copies to `~/eagle6/dru/<name>.dru` via `--save-to-library`).

> **Multi-Candidate Batch Tip:** When routing multiple placement candidates (e.g., via `eagle6-workflow`), pass a separate `-o <dir>/candXX/candXX_routed.scr` subdirectory per candidate so intermediate `<stem>.dsn`, `<stem>.ses`, and `<stem>_report.json` files do not overwrite each other.

### `export-dsn`
Export a Specctra `.dsn` file for manual inspection or interactive routing in the FreeRouting GUI:
```bash
eagle6-freerouting export-dsn board.brd -o board.dsn [--dru custom.dru] [--ripup-all] [--no-polygons] [--no-keepouts]
```

### `ses-to-scr`
Convert an existing Specctra `.ses` file (for example, saved from an interactive FreeRouting GUI session) into an EAGLE v6.6.0 `.scr` script:
```bash
eagle6-freerouting ses-to-scr board.ses -o routed.scr --brd board.brd
```
Passing `--brd board.brd` enables:
1. Custom inner-layer name mapping (e.g., `Gnd` → `LAYER 2`, `Supply` → `LAYER 3`).
2. Delta deduplication of pre-existing traces/vias.
3. Minimum trace width (`msWidth`) clamping from the board's DRU.

---

## 4. EAGLE v6.6.0 GUI Integration (Optional ULP)

If you prefer launching `eagle6-freerouting` directly from CadSoft EAGLE v6.6.0's Board Editor, symlink or copy `ulp/freerouting_bridge.ulp` into your EAGLE ULP directory:

```bash
mkdir -p ~/eagle6/ulp
ln -sf /home/<username>/path/to/eagle6-freerouting/ulp/freerouting_bridge.ulp ~/eagle6/ulp/freerouting_bridge.ulp
```

Then in EAGLE's Board Editor command bar, run:
```eagle
RUN freerouting_bridge
```

The dialog lets you:
- Pick a built-in cost profile (`default`, `low-via`, `dense-smd`, `2layer-hv`) or browse for a custom `.rules` file.
- Click **Suggest DRU** to run `eagle6-freerouting suggest-dru` and populate an EAGLE-compliant `.dru` override, or browse `~/eagle6/dru/`.
- Configure pass limits, fanout passes, `--no-optimize`, preserve-existing vs `--ripup-all`, and inner power-plane detection.
- Automatically execute `SCRIPT '<board_dir>/freerouting/<stem>_routed.scr';` on completion with full EAGLE **Undo** support.

---

## 5. MCP Integration with `eagle6-mcp`

`eagle6-freerouting` and sibling **[`eagle6-mcp`](https://github.com/beattidp/eagle6-mcp)** are separate, decoupled MCP servers that interoperate cleanly through shared files (`.brd`, `.dru`, `.scr`) and structured JSON responses.

### Division of Responsibilities

| Server | Role | Key Tools |
| :--- | :--- | :--- |
| **`eagle6-mcp`** | EAGLE v6.6.0 analysis, `xvfb-run` staging & dry-runs, DRC/ERC, PNG rendering, BOM/Pick-and-Place/Gerber CAM | `check_sch_brd_consistency`, `get_board_routing_status`, `get_design_rules`, `validate_edit_script`, `run_drc`, `render_board`, `render_drc_region` |
| **`eagle6-freerouting-mcp`** | DRU sizing, Specctra DSN/SES translation, headless FreeRouting execution | `suggest_board_dru`, `export_board_dsn`, `route_board`, `convert_ses_to_scr` |

### Chained Agent Workflow
When both MCP servers/plugins are active in a new hardware project, an AI assistant can run the full loop without ever mutating `.brd`/`.sch` XML directly:
1. **Pre-route audit (`eagle6-mcp`):** `check_sch_brd_consistency` + `get_board_routing_status(unrouted_only=True)` + `get_design_rules`.
2. **DRU sizing (`eagle6-freerouting-mcp`):** `suggest_board_dru(brd_path)` computes the widest manufacturable trace/clearance/via tier for fine-pitch SMDs/BGAs and writes `<board_dir>/freerouting/<stem>_suggested.dru`.
3. **Autorouting (`eagle6-freerouting-mcp`):** `route_board(brd_path, dru_path=..., profile=...)` writes `<board_dir>/freerouting/<stem>_routed.scr` + `_report.json` and returns `scr_path` and routing stats.
4. **Staged verification (`eagle6-mcp`):** `validate_edit_script(project_path=brd_path, script_content=...)` executes the `.scr` inside real CadSoft EAGLE v6.6.0 under `xvfb-run` on an isolated copy, returning exact `drc_delta` and `erc_delta`.
5. **Visual QA (`eagle6-mcp`):** `run_drc(render_overlay=True)` and `render_board` / `render_drc_region`.
6. **Human-in-the-loop apply:** Execute `SCRIPT '<scr_path>';` inside EAGLE GUI with full Undo support.

> **Operational Notes (MCP Timeouts & External DRU Alignment):**
> - **Synchronous MCP call timeout:** Most MCP clients (including Antigravity) enforce a synchronous tool-call deadline (e.g., `180 s`). On dense fine-pitch or BGA boards (200+ airwires), a 20–25 pass FreeRouting run can take 5–10+ minutes. Use `route_board` with low pass counts (`max_passes=1..5`, `no_fanout=True`, `no_optimize=True`) for fast interactive MCP runs, and use the standalone CLI (`eagle6-freerouting route ... --timeout 900`) in a background task—or `export_board_dsn` → background FreeRouting → `convert_ses_to_scr`—for long multi-pass jobs.
> - **External DRU vs. embedded board DRU:** When routing with an external `dru_path` / `--dru` (such as `suggest_board_dru`'s `4 mil` DRU) that is finer than the DRU currently embedded in the `.brd` file, `eagle6-mcp`'s `validate_edit_script` will evaluate DRC against the `.brd`'s existing embedded DRU and report width/drill/clearance deltas until you load the new `.dru` into the board (`DRC` → `Load...` in EAGLE GUI).

### Installing & Registering `eagle6-freerouting-mcp`
1. Install the optional `[mcp]` extra in the `eagle6-freerouting` virtualenv:
   ```bash
   pip install -e ".[mcp]"
   ```
2. Register `eagle6-freerouting` alongside `eagle6` in `~/.gemini/config/mcp_config.json` (or package it as a global Antigravity plugin):
   ```json
   {
     "mcpServers": {
       "eagle6-freerouting": {
         "command": "/home/<username>/.pyenv/versions/3.13.1/envs/eagle6-freerouting/bin/eagle6-freerouting-mcp",
         "env": {
           "FREEROUTING_JAR": "/home/<username>/.local/share/freerouting/freerouting-2.5.0-java21.jar"
         }
       }
     }
   }
   ```

### Environment Variables

| Variable | Description |
| :--- | :--- |
| `FREEROUTING_BIN` | Explicit path to native `freerouting-cli` executable |
| `FREEROUTING_JAR` | Explicit path to `freerouting*.jar` (forces JVM backend even if `freerouting-cli` is on `PATH`) |
| `FREEROUTING_JAVA` | Explicit path to `java` executable (useful when running a side-by-side JDK 25 without changing `/etc/alternatives/java`) |

---

## 6. Troubleshooting

| Symptom | Cause | Resolution |
| :--- | :--- | :--- |
| `LegacyBinaryFormatError` | Pre-v6 binary `.brd` (EAGLE v4/v5) | Convert a staged copy to EAGLE v6 XML via `eagle6-mcp`'s `convert_legacy_project`. |
| `UnsupportedFeatureError: ... ObstacleArea` / timeout on `freerouting-cli` | Upstream FreeRouting v2.5.0 GraalVM native-image serialization bug on keepouts | Switch to the JVM JAR backend via `--freerouting-jar` (recommended), or pass `--no-keepouts` only for non-keepout tests. |
| `UnsupportedClassVersionError: class file version 69.0` | Upstream `freerouting-2.5.0.jar` requires Java 25, while `/usr/bin/java` is Java 21 | Pass `--java-bin` pointing to OpenJDK 25, or use a Java 21-compiled `freerouting-2.5.0-java21.jar` / `freerouting-2.1.0.jar`. |
| FreeRouting reports many fake unrouted pins on `GND`/`VDD` | Copper pours excluded via `--no-polygons` | Omit `--no-polygons` (polygons are included by default in preserve-existing mode). |
| Routing times out on dense boards | `--max-passes` too high for `--timeout` (or exceeds an MCP client's 180 s tool-call deadline) | Start with `--max-passes 1..5 --no-fanout --no-optimize` to measure per-pass runtime; for multi-pass BGA runs (>3 min), run `eagle6-freerouting route` via CLI in a background task with `--timeout 900` instead of a synchronous MCP `route_board` call. |
| Staged `validate_edit_script` reports many width/drill/clearance DRC errors after routing with `--dru` / `dru_path` | The `.brd` file still embeds an older/coarser DRU than the external `.dru` passed to FreeRouting | Load the suggested `.dru` into the board in EAGLE GUI (`DRC` → `Load...`), save the `.brd`, and re-run DRC. |

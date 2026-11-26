# eagle6-freerouting

Standalone Linux Specctra DSN/SES bridge connecting **CadSoft EAGLE v6.6.0** PCB boards (`.brd`) to the external **FreeRouting** autorouter, emitting human-reviewable **EAGLE v6.6.0 `.scr`** scripts.

> **Platform Scope:** Designed and validated on **Linux** (not tested on Windows or macOS).

---

## Key Safety Guarantees

- **Read-only `.brd` access:** Never mutates `.brd` or `.sch` XML files on disk (prevents breaking EAGLE forward/back-annotation). Pre-v6 binary `.brd` files are detected and rejected safely.
- **Human-in-the-loop `.scr` output:** All routed traces and vias are emitted as `.scr` scripts (`GRID MM;`, `SET WIRE_BEND 2;`, `VIA`, `WIRE`, `RATSNEST;`) for staged validation (e.g., via `eagle6-mcp`'s `validate_edit_script` and `run_drc`) and execution inside EAGLE GUI (`SCRIPT '<path>';`) with full Undo support.
- **Delta-preserving by default:** Existing manual copper traces, vias, and copper pours are protected during routing and deduplicated from the generated `.scr` so only newly routed geometry is added.
- **Standalone & decoupled:** Zero runtime dependency on MCP servers or X11/EAGLE GUI for `.brd` → `.dsn` export or `.ses` → `.scr` translation.

---

## Prerequisites

- **Linux** with **Python 3.11+** (validated on Python 3.13 via `pyenv`).
- **FreeRouting** (v2.5.0 recommended):
  - **JVM JAR (Recommended for boards with keepouts):** Place a Java-compatible JAR in `~/.local/share/freerouting/` (e.g., `freerouting-2.5.0.jar` on OpenJDK 25, or a Java 21 build `freerouting-2.5.0-java21.jar` on OpenJDK 21).
  - **Native Linux CLI (`freerouting-cli`):** Supported automatically when installed on `PATH` (e.g., `~/.local/bin/freerouting-cli`). *Note: Upstream FreeRouting v2.5.0's GraalVM native binary has a serialization bug on board keepouts (`ObstacleArea`); use the JVM JAR backend for boards with keepouts.*

---

## Installation

Using `pyenv` (matching `.python-version`):

```bash
git clone <repo-url> eagle6-freerouting
cd eagle6-freerouting

# Create and activate the virtualenv matching .python-version
pyenv virtualenv 3.13.1 eagle6-freerouting
pyenv activate eagle6-freerouting

# Install tracked dependencies and install the package in editable mode
pip install -r requirements.txt
pip install -e .
```

> **Note on editable installs & `requirements.txt`:** `requirements.txt` intentionally excludes the local editable self-reference (`pip freeze --exclude-editable | sed 's/==/>=/' > requirements.txt`) so it stays portable without hardcoding a commit SHA or SSH remote. Run `pip install -e .` (or `pip install -e ".[dev]"`) after `pip install -r requirements.txt` so the `eagle6-freerouting` CLI entry point and `eagle6_freerouting` imports resolve to `src/`.

---

## Quick Start

```bash
# 1. Route an EAGLE v6 .brd file and emit a delta .scr script
eagle6-freerouting route path/to/board.brd -o routed.scr \
  --freerouting-jar ~/.local/share/freerouting/freerouting-2.5.0-java21.jar \
  --max-passes 20 --timeout 300 --json

# 2. Export Specctra .dsn only
eagle6-freerouting export-dsn path/to/board.brd -o board.dsn

# 3. Translate an existing Specctra .ses back to EAGLE v6.6.0 .scr
eagle6-freerouting ses-to-scr board.ses -o routed.scr --brd path/to/board.brd
```

Then validate `routed.scr` on a staged copy (using `eagle6-mcp` `validate_edit_script` + `run_drc`) before running `SCRIPT '/abs/path/to/routed.scr';` inside EAGLE GUI.

---

## Optional MCP Integration with `eagle6-mcp`

`eagle6-freerouting` and sibling **[`eagle6-mcp`](https://github.com/beattidp/eagle6-mcp)** are designed as two separate, composable MCP servers with zero code coupling. Together, they provide a complete schematic-to-routed-PCB-to-Gerber workflow in **any** new hardware project folder:

- **`eagle6-mcp`** handles inspection, `.sch` ↔ `.brd` consistency, staged `.scr` dry-runs (`validate_edit_script`), DRC/ERC, visual PNG renders, and CAM/BOM exports.
- **`eagle6-freerouting-mcp`** handles DRU sizing (`suggest_board_dru`), Specctra `.dsn` export (`export_board_dsn`), headless FreeRouting (`route_board`), and `.ses` → `.scr` conversion (`convert_ses_to_scr`).

To enable the optional MCP server:

```bash
pip install -e ".[mcp]"
```

### Install as a Global Antigravity Plugin (Recommended)

This repository includes a self-contained Antigravity plugin bundle in [`plugin/`](plugin/) (MCP server config, `eagle6-freerouting` workflow skill, safety rules, and custom `assets/logo.svg` icon).

With your `eagle6-freerouting` virtualenv active, run:

```bash
python scripts/install_antigravity_plugin.py
```

This installs the bundle into `~/.gemini/config/plugins/eagle6-freerouting/`, resolves `mcp_config.json` to your active virtualenv's `eagle6-freerouting-mcp` binary, and auto-detects any FreeRouting JAR in `~/.local/share/freerouting/`. *(Use `--dry-run` to preview.)*

If `eagle6-freerouting-mcp` is already on your global `PATH`, you can alternatively run:

```bash
agy plugin validate ./plugin
agy plugin install ./plugin
```

### Manual MCP Registration

Alternatively, register `eagle6-freerouting` in `~/.gemini/config/mcp_config.json`:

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

See [doc/user-guide.md](doc/user-guide.md#5-mcp-integration-with-eagle6-mcp) for the full chained workflow and environment variables.

---

## Documentation

- **User Guide:** [doc/user-guide.md](doc/user-guide.md)
- **Technical Specification:** [doc/specification.md](doc/specification.md)
- **Phase 1 Feature Reference:** [doc/features/01_phase1-router-bridge.md](doc/features/01_phase1-router-bridge.md)
- **Phase 2 Feature Reference:** [doc/features/02_phase2-planes-dru-profiles-ulp-mcp.md](doc/features/02_phase2-planes-dru-profiles-ulp-mcp.md)
- **Phase 1 Verification Walkthrough:** [doc/walkthroughs/2026-11-25_phase1-verification.md](doc/walkthroughs/2026-11-25_phase1-verification.md)

---

## Development & Testing

```bash
pytest -v
ruff check src tests
```

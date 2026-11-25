# Project State & Session Handoff
*Last Updated: 2026-11-25 02:30 MST (-07:00)*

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
- Completed **Milestone 1.3**: implemented `config.py`, `runner.py`, `ses_parser.py`, `scr_emitter.py`, `cli.py`, and `__main__.py` + 13 unit/CLI tests (41 passed, 0 ruff issues), including full end-to-end `eagle6-freerouting route` CLI verification.
- Sibling `eagle6-mcp` v0.2.0 (`v0.2.0-phase2`) is complete, pushed, and registered as an active Antigravity plugin (`customization://eagle6-mcp`).

## 🚧 In Progress / Blockers
- **Upstream FreeRouting v2.5.0 Runtime Constraint (for boards with keepouts):**
  - `freerouting-cli` v2.5.0 native binary has an upstream GraalVM native-image serialization bug on `ObstacleArea` keepouts (crashes + hangs).
  - `freerouting-2.5.0.jar` avoids the GraalVM bug but requires **Java 25** (class file version 69.0; workstation currently uses `/usr/lib/jvm/java-21-amazon-corretto/bin/java`).
  - Resolution options for Milestone 1.4 real-board routing: install OpenJDK 25 (pass via `--java-bin` / `FREEROUTING_JAVA` or `update-alternatives`) for `freerouting-2.5.0.jar`, OR place `freerouting-2.1.0.jar` in `~/.local/share/freerouting/` for OpenJDK 21.

## ⏭️ Exact Next Step
1. Resolve FreeRouting JVM runtime (OpenJDK 25 for `freerouting-2.5.0.jar` or `freerouting-2.1.0.jar` on OpenJDK 21) — or test Stage A with `--no-keepouts` first if desired.
2. Execute **Milestone 1.4**: end-to-end verification on `Anz-front-panel.brd` (2 airwires) and `Anz-memonly-adp.brd` (137 airwires) via `eagle6-mcp`'s `validate_edit_script`, `run_drc(render_overlay=True)`, and `render_board`, then write `doc/features/01_phase1-router-bridge.md` and `doc/walkthroughs/2026-11-25_phase1-verification.md` and tag `v0.1.0-phase1`.

## 📂 Active Files (Do Not Scan Outside These First)
- `STATE.md`
- `doc/plans/2026-11-25_eagle6-freerouting-plan.md`
- `AGENTS.md`
- `.agents/rules/design-docs.md`
- `.agents/skills/freerouting-bridge/SKILL.md`
- `../EAGLE-6-MCP/doc/specification.md` (reference for `eagle6-mcp` validation & DRC tools)

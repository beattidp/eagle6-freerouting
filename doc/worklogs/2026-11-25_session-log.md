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

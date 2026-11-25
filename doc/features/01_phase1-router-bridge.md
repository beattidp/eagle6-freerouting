# Feature 01: Phase 1 EAGLE v6 ↔ FreeRouting Bridge

- **Version:** `0.1.0` (`v0.1.0-phase1`)
- **Platform:** Linux (Python 3.11+, CadSoft EAGLE v6.6.0, FreeRouting v2.5.0)
- **Package:** `eagle6-freerouting` (`src/eagle6_freerouting/`)

---

## 1. Overview

`eagle6-freerouting` provides a standalone, read-only Specctra DSN/SES bridge between CadSoft EAGLE v6.6.0 `.brd` files and the external FreeRouting autorouter. It never mutates `.brd` or `.sch` XML files; all routed traces and vias are emitted as human-reviewable EAGLE v6.6.0 `.scr` scripts validated against `eagle6-mcp` before EAGLE GUI execution.

---

## 2. Module Architecture

| Module | Responsibility |
| :--- | :--- |
| `sexpr.py` | Iterative (stack-based) Specctra S-expression tokenizer, parser, and formatter supporting quoted strings and raw `"comp"-"pin"` tokens. |
| `models.py` | Millimeter-normalized dataclasses for EAGLE v6 boards, layers, DRU rules, net classes, library packages, elements, and signals. |
| `geometry.py` | EAGLE `[S][M]R<angle>` transforms, circular arc discretization, Layer 20 outline chaining, DRU restring math, and `layerSetup` parsing. |
| `brd_parser.py` | Read-only, XXE-safe (`resolve_entities=False, no_network=True`) `lxml` `.brd`/`.dru` parser with pre-v6 binary detection. |
| `dsn_exporter.py` | Exports `Board` to Specctra `.dsn` with `(resolution mm 100000)` / `(unit mm)`, multi-layer stackup, chained outline + cutouts, restrict/hole keepouts, DRU clearances, `rotate_first` placements, deduplicated THT/SMD/via padstacks, net classes, and `(type protect)` existing wires/vias/polygons. |
| `config.py` | Backend discovery: `--freerouting-bin` → `--freerouting-jar` → `freerouting-cli` on `PATH` → `~/.local/share/freerouting/freerouting*.jar` fallback, plus `--java-bin`. |
| `runner.py` | Headless FreeRouting subprocess runner with timeout enforcement, log score extraction, and diagnostics for Java version and GraalVM `ObstacleArea` failures. |
| `ses_parser.py` | Parses Specctra `.ses` output, scales coordinates to `mm`, maps custom inner layer names back to EAGLE layer numbers (`1..16`), and resolves via padstack drills/diameters. |
| `scr_emitter.py` | Emits CadSoft EAGLE v6.6.0 `.scr` (`GRID MM;`, `SET WIRE_BEND 2;`, drill-grouped `VIA`, layer-grouped `WIRE`, single-quoted signals, delta deduplication, `msWidth` clamping, `RATSNEST;`). |
| `cli.py` / `__main__.py` | `eagle6-freerouting` CLI with `export-dsn`, `ses-to-scr`, and `route` subcommands. |

---

## 3. CLI Usage

### End-to-End Routing (`.brd` → `.scr`)
```bash
eagle6-freerouting route board.brd -o routed.scr \
  --freerouting-jar ~/.local/share/freerouting/freerouting-2.5.0-java21.jar \
  --max-passes 20 --timeout 300 --keep-artifacts ./artifacts --json
```

### Export Specctra DSN Only
```bash
eagle6-freerouting export-dsn board.brd -o board.dsn [--dru custom.dru] [--ripup-all] [--no-polygons]
```

### Convert Existing Specctra SES to EAGLE `.scr`
```bash
eagle6-freerouting ses-to-scr board.ses -o routed.scr --brd board.brd
```

---

## 4. Runtime Notes (FreeRouting v2.5.0 on Linux)

1. **Native CLI (`freerouting-cli` v2.5.0):** Upstream GraalVM Native Image omits `app.freerouting.board.model.items.ObstacleArea` from `serialization-config.json`, causing boards with keepouts (`keepout`/`wire_keepout`/`via_keepout`) to crash and hang. Use the JVM `.jar` backend for boards with keepouts (or `--no-keepouts` only for non-keepout tests).
2. **Java 21 Compatibility:** The upstream `freerouting-2.5.0.jar` targets Java 25 (class file version 69.0). Building `v2.5.0` from source for Java 21 (replacing Java 22+ unnamed `_` variables, `IO.println`, and `void main` → `public static void main`) produces a fully working `freerouting-2.5.0-java21.jar` for Corretto OpenJDK 21.

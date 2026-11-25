# Project Guidelines & Rules

## Routing Safety Invariants
- Never directly mutate user `.brd` or `.sch` XML files on disk.
- All routed output must be emitted as human-reviewable EAGLE `.scr` scripts (or written to isolated staging copies) and validated via `eagle6-mcp`'s `validate_edit_script` and `run_drc` before the user applies them in EAGLE GUI with full Undo support.
- Keep the DSN/SES translation and FreeRouting CLI runner decoupled from any MCP server glue so the router bridge can be tested and invoked standalone from the CLI.

## Platform Scope
- Designed and validated for **Linux** (not tested on Windows or macOS). Avoid hardcoding user-specific home paths in source code or public docs (use `Path.home()` in code and `<username>` in docs).

## Session State Stack (Push / Pop)
- The root `STATE.md` holds the primary project context and must **not** be overwritten when temporarily pivoting to an auxiliary task in a dedicated top-level folder (such as `tools/`).
- **Push State:** When pivoting to a self-contained sub-task in a top-level folder, create `<folder>/STATE.md` to track that sub-task while preserving root `STATE.md`.
- **Pop State:** Once complete, mark `<folder>/STATE.md` resolved (or remove/archive it) and resume from root `STATE.md`.

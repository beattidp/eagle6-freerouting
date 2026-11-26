# EAGLE v6 FreeRouting Safety Rules

- Never directly mutate user `.brd` or `.sch` XML files on disk; doing so can break CadSoft EAGLE v6 forward/back-annotation.
- All FreeRouting output must be emitted as human-reviewable EAGLE `.scr` scripts (by default under `<board_dir>/freerouting/`).
- Always dry-run generated routing `.scr` scripts on a staged copy via `eagle6-mcp`'s `validate_edit_script` and check `run_drc` before instructing the user to execute the script in EAGLE GUI with full Undo support.
- When recommending or generating `.dru` files, emit strictly EAGLE v6.6.0-compliant `description[en]` syntax with zero `#` comment lines.

"""Headless FreeRouting CLI / JAR subprocess runner."""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from eagle6_freerouting.config import ResolvedBackend, RoutingConfig, resolve_backend

_SCORE_RE = re.compile(r"\((\d+)\s+unrouted\s+and\s+(\d+)\s+violations?\)")


class FreeRoutingError(RuntimeError):
    """Raised when FreeRouting fails to route or produce a valid ``.ses`` file."""


@dataclass
class RoutingResult:
    """Structured outcome of a headless FreeRouting execution."""

    success: bool
    returncode: int
    backend_kind: str
    command: list[str]
    ses_path: Path
    elapsed_s: float
    unrouted_count: int | None = None
    violation_count: int | None = None
    stdout: str = ""
    stderr: str = ""
    error_message: str = ""


def build_command(
    backend: ResolvedBackend,
    dsn_path: Path,
    ses_path: Path,
    config: RoutingConfig,
) -> list[str]:
    """Construct the FreeRouting CLI argument vector for binary or JAR mode."""
    if backend.kind == "jar":
        if backend.jar_path is None:
            raise ValueError("JAR backend requires jar_path")
        cmd = [str(backend.executable), "-jar", str(backend.jar_path)]
    else:
        cmd = [str(backend.executable)]

    cmd.extend(["-de", str(dsn_path), "-do", str(ses_path)])

    if config.max_passes > 0:
        cmd.extend(["-mp", str(config.max_passes)])
    if config.no_fanout:
        cmd.append("--router.fanout.enabled=false")
    elif config.fanout_passes is not None and config.fanout_passes >= 0:
        cmd.append(f"--router.fanout.max_passes={config.fanout_passes}")
    if config.no_optimize:
        cmd.append("--router.optimizer.enabled=false")
    if config.threads is not None and config.threads > 0:
        cmd.extend(["-mt", str(config.threads)])
    if config.updating_strategy:
        cmd.extend(["-us", config.updating_strategy])
    if config.selection_strategy:
        cmd.extend(["-is", config.selection_strategy])
    if config.rules_file is not None:
        cmd.extend(["-dr", str(config.rules_file)])
    if backend.kind == "jar":
        cmd.append("--gui.enabled=false")

    return cmd


def _diagnose_failure(stdout: str, stderr: str) -> str:
    """Return an actionable diagnostic hint for known FreeRouting runtime failures."""
    combined = f"{stdout}\n{stderr}"
    if "UnsupportedClassVersionError" in combined:
        return (
            "Java runtime is too old for this FreeRouting JAR (UnsupportedClassVersionError). "
            "Install a newer JDK (e.g., OpenJDK 25 for FreeRouting v2.5.0) or pass --java-bin / "
            "use a Java-21-compatible JAR such as FreeRouting v2.1.0."
        )
    if "UnsupportedFeatureError" in combined and "ObstacleArea" in combined:
        return (
            "FreeRouting v2.5.0 native binary hit an upstream GraalVM serialization bug on "
            "board keepouts (ObstacleArea). Run with a JVM JAR backend (--freerouting-jar) "
            "or explicitly pass --no-keepouts if keepouts are not required."
        )
    return ""


def _parse_routing_stats(log_text: str) -> tuple[int | None, int | None]:
    """Extract the final ``(unrouted, violations)`` counts from FreeRouting logs."""
    matches = _SCORE_RE.findall(log_text)
    if not matches:
        return None, None
    last_unrouted, last_violations = matches[-1]
    return int(last_unrouted), int(last_violations)


def run_freerouting(
    dsn_path: str | Path,
    ses_path: str | Path,
    config: RoutingConfig | None = None,
) -> RoutingResult:
    """Execute FreeRouting headlessly to route *dsn_path* into *ses_path*.

    Raises:
        FileNotFoundError: If *dsn_path* does not exist.
        BackendNotFoundError: If no FreeRouting binary or JAR is available.
        FreeRoutingError: If the process times out, exits non-zero, or fails to
            produce a non-empty ``.ses`` file.
    """
    cfg = config or RoutingConfig()
    dsn = Path(dsn_path)
    ses = Path(ses_path)
    if not dsn.is_file():
        raise FileNotFoundError(f"Input DSN file not found: {dsn}")

    ses.parent.mkdir(parents=True, exist_ok=True)
    backend = resolve_backend(cfg)
    cmd = build_command(backend, dsn, ses, cfg)

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=cfg.timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - t0
        out_str = (
            exc.stdout.decode("utf-8", errors="replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or "")
        )
        err_str = (
            exc.stderr.decode("utf-8", errors="replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        hint = _diagnose_failure(out_str, err_str)
        msg = f"FreeRouting timed out after {elapsed:.1f}s (limit {cfg.timeout_s:.1f}s)."
        if hint:
            msg = f"{msg} {hint}"
        raise FreeRoutingError(msg) from exc

    elapsed = time.monotonic() - t0
    unrouted, violations = _parse_routing_stats(proc.stdout)

    if proc.returncode != 0:
        hint = _diagnose_failure(proc.stdout, proc.stderr)
        msg = f"FreeRouting exited with code {proc.returncode}."
        if hint:
            msg = f"{msg} {hint}"
        elif proc.stderr.strip():
            msg = f"{msg} {proc.stderr.strip().splitlines()[-1]}"
        raise FreeRoutingError(msg)

    if not ses.is_file() or ses.stat().st_size == 0:
        hint = _diagnose_failure(proc.stdout, proc.stderr)
        msg = f"FreeRouting exited 0 but did not write a non-empty SES file at '{ses}'."
        if hint:
            msg = f"{msg} {hint}"
        raise FreeRoutingError(msg)

    return RoutingResult(
        success=True,
        returncode=proc.returncode,
        backend_kind=backend.kind,
        command=cmd,
        ses_path=ses,
        elapsed_s=elapsed,
        unrouted_count=unrouted,
        violation_count=violations,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )

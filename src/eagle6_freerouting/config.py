"""Configuration and FreeRouting executable/JAR discovery."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class RoutingConfig:
    """Runtime options for exporting, executing FreeRouting, and emitting ``.scr``."""

    freerouting_bin: Path | None = None
    freerouting_jar: Path | None = None
    java_bin: Path | None = None
    max_passes: int = 20
    fanout_passes: int | None = None
    no_fanout: bool = False
    no_optimize: bool = False
    threads: int | None = None
    timeout_s: float = 300.0
    updating_strategy: str | None = None  # greedy | global | hybrid
    selection_strategy: str | None = None  # sequential | random | prioritized
    rules_file: Path | None = None
    profile: str | None = None
    preserve_existing: bool = True
    include_keepouts: bool = True
    include_polygons: bool = True
    auto_detect_planes: bool = True
    power_layers: dict[int, str] = field(default_factory=dict)
    signal_layers: frozenset[int] = frozenset()


@dataclass(frozen=True)
class ResolvedBackend:
    """Resolved FreeRouting execution backend (native CLI binary or JVM JAR)."""

    kind: Literal["binary", "jar"]
    executable: Path
    jar_path: Path | None = None


class BackendNotFoundError(FileNotFoundError):
    """Raised when neither a FreeRouting CLI binary nor a runnable JAR can be found."""


def _find_installed_jars() -> list[Path]:
    """Scan standard Linux user/system locations for ``freerouting*.jar``."""
    search_dirs = [
        Path.home() / ".local" / "share" / "freerouting",
        Path("/opt/freerouting"),
        Path("/usr/local/share/freerouting"),
    ]
    found: list[Path] = []
    for directory in search_dirs:
        if directory.is_dir():
            found.extend(sorted(directory.glob("freerouting*.jar"), reverse=True))
    return found


def resolve_java(config: RoutingConfig) -> Path:
    """Resolve the ``java`` executable for JAR-mode execution."""
    if config.java_bin is not None:
        if not config.java_bin.is_file():
            raise BackendNotFoundError(f"Configured Java binary not found: {config.java_bin}")
        return config.java_bin

    env_java = os.environ.get("FREEROUTING_JAVA")
    if env_java:
        p = Path(env_java).expanduser()
        if not p.is_file():
            raise BackendNotFoundError(f"FREEROUTING_JAVA path not found: {p}")
        return p

    which_java = shutil.which("java")
    if which_java:
        return Path(which_java)

    raise BackendNotFoundError(
        "Java runtime not found on PATH (required to run FreeRouting .jar). "
        "Install OpenJDK or specify --java-bin / FREEROUTING_JAVA."
    )


def resolve_backend(config: RoutingConfig) -> ResolvedBackend:
    """Resolve which FreeRouting backend to invoke.

    Resolution order:
    1. Explicit ``config.freerouting_bin`` or ``FREEROUTING_BIN`` env var.
    2. Explicit ``config.freerouting_jar`` or ``FREEROUTING_JAR`` env var
       (allows testing the JAR fallback even when ``freerouting-cli`` is on PATH).
    3. ``freerouting-cli`` or ``freerouting`` on ``PATH``.
    4. Auto-discovered ``freerouting*.jar`` in ``~/.local/share/freerouting/``
       or ``/opt/freerouting/``.
    """
    # 1. Explicit native binary
    if config.freerouting_bin is not None:
        if not config.freerouting_bin.is_file():
            raise BackendNotFoundError(
                f"Configured FreeRouting binary not found: {config.freerouting_bin}"
            )
        return ResolvedBackend(kind="binary", executable=config.freerouting_bin)

    env_bin = os.environ.get("FREEROUTING_BIN")
    if env_bin:
        p = Path(env_bin).expanduser()
        if not p.is_file():
            raise BackendNotFoundError(f"FREEROUTING_BIN path not found: {p}")
        return ResolvedBackend(kind="binary", executable=p)

    # 2. Explicit JAR (forces JVM backend even if freerouting-cli is installed)
    if config.freerouting_jar is not None:
        if not config.freerouting_jar.is_file():
            raise BackendNotFoundError(
                f"Configured FreeRouting JAR not found: {config.freerouting_jar}"
            )
        java_exe = resolve_java(config)
        return ResolvedBackend(kind="jar", executable=java_exe, jar_path=config.freerouting_jar)

    env_jar = os.environ.get("FREEROUTING_JAR")
    if env_jar:
        p = Path(env_jar).expanduser()
        if not p.is_file():
            raise BackendNotFoundError(f"FREEROUTING_JAR path not found: {p}")
        java_exe = resolve_java(config)
        return ResolvedBackend(kind="jar", executable=java_exe, jar_path=p)

    # 3. Native CLI on PATH
    for candidate in ("freerouting-cli", "freerouting"):
        found = shutil.which(candidate)
        if found:
            return ResolvedBackend(kind="binary", executable=Path(found))

    # 4. Auto-discovered JAR fallback
    jars = _find_installed_jars()
    if jars:
        java_exe = resolve_java(config)
        return ResolvedBackend(kind="jar", executable=java_exe, jar_path=jars[0])

    raise BackendNotFoundError(
        "No FreeRouting binary ('freerouting-cli') or JAR ('~/.local/share/freerouting/"
        "freerouting*.jar') found. Install FreeRouting or pass --freerouting-bin / "
        "--freerouting-jar."
    )

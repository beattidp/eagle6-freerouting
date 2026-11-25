"""Unit tests for backend resolution and headless FreeRouting runner."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from eagle6_freerouting.config import (
    BackendNotFoundError,
    ResolvedBackend,
    RoutingConfig,
    resolve_backend,
)
from eagle6_freerouting.runner import FreeRoutingError, build_command, run_freerouting


def test_resolve_backend_explicit_binary_and_jar(tmp_path: Path) -> None:
    fake_bin = tmp_path / "freerouting-cli"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_jar = tmp_path / "freerouting-2.5.0.jar"
    fake_jar.write_bytes(b"PK")
    fake_java = tmp_path / "java"
    fake_java.write_text("#!/bin/sh\n", encoding="utf-8")

    b1 = resolve_backend(RoutingConfig(freerouting_bin=fake_bin))
    assert b1.kind == "binary"
    assert b1.executable == fake_bin

    b2 = resolve_backend(RoutingConfig(freerouting_jar=fake_jar, java_bin=fake_java))
    assert b2.kind == "jar"
    assert b2.executable == fake_java
    assert b2.jar_path == fake_jar


def test_resolve_backend_missing_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEROUTING_BIN", raising=False)
    monkeypatch.delenv("FREEROUTING_JAR", raising=False)
    with (
        patch("eagle6_freerouting.config.shutil.which", return_value=None),
        patch("eagle6_freerouting.config._find_installed_jars", return_value=[]),
        pytest.raises(BackendNotFoundError),
    ):
        resolve_backend(RoutingConfig())


def test_build_command_binary_vs_jar(tmp_path: Path) -> None:
    dsn = tmp_path / "in.dsn"
    ses = tmp_path / "out.ses"
    cfg = RoutingConfig(max_passes=12, threads=4, updating_strategy="hybrid")

    cmd_bin = build_command(
        ResolvedBackend(kind="binary", executable=Path("/usr/bin/freerouting-cli")),
        dsn,
        ses,
        cfg,
    )
    assert cmd_bin[:5] == ["/usr/bin/freerouting-cli", "-de", str(dsn), "-do", str(ses)]
    assert "-mp" in cmd_bin and "12" in cmd_bin
    assert "-mt" in cmd_bin and "4" in cmd_bin
    assert "-us" in cmd_bin and "hybrid" in cmd_bin
    assert "--gui.enabled=false" not in cmd_bin

    cmd_jar = build_command(
        ResolvedBackend(
            kind="jar",
            executable=Path("/usr/bin/java"),
            jar_path=Path("/opt/freerouting.jar"),
        ),
        dsn,
        ses,
        cfg,
    )
    assert cmd_jar[:3] == ["/usr/bin/java", "-jar", "/opt/freerouting.jar"]
    assert "--gui.enabled=false" in cmd_jar


def test_run_freerouting_diagnoses_java_version_error(tmp_path: Path) -> None:
    dsn = tmp_path / "b.dsn"
    dsn.write_text("(PCB b)", encoding="utf-8")
    ses = tmp_path / "b.ses"

    fake_proc = subprocess.CompletedProcess(
        args=["java"],
        returncode=1,
        stdout="",
        stderr="java.lang.UnsupportedClassVersionError: class file version 69.0",
    )
    with (
        patch(
            "eagle6_freerouting.runner.resolve_backend",
            return_value=ResolvedBackend(
                kind="jar", executable=Path("/usr/bin/java"), jar_path=Path("/tmp/f.jar")
            ),
        ),
        patch("eagle6_freerouting.runner.subprocess.run", return_value=fake_proc),
        pytest.raises(FreeRoutingError, match="UnsupportedClassVersionError"),
    ):
        run_freerouting(dsn, ses)


def test_run_freerouting_diagnoses_graalvm_timeout(tmp_path: Path) -> None:
    dsn = tmp_path / "b.dsn"
    dsn.write_text("(PCB b)", encoding="utf-8")
    ses = tmp_path / "b.ses"

    exc = subprocess.TimeoutExpired(
        cmd=["freerouting-cli"],
        timeout=5,
        output=b"",
        stderr=b"UnsupportedFeatureError: app.freerouting.board.model.items.ObstacleArea",
    )
    with (
        patch(
            "eagle6_freerouting.runner.resolve_backend",
            return_value=ResolvedBackend(
                kind="binary", executable=Path("/usr/bin/freerouting-cli")
            ),
        ),
        patch("eagle6_freerouting.runner.subprocess.run", side_effect=exc),
        pytest.raises(FreeRoutingError, match="ObstacleArea"),
    ):
        run_freerouting(dsn, ses, RoutingConfig(timeout_s=5.0))


def test_run_freerouting_success_parses_stats(tmp_path: Path) -> None:
    dsn = tmp_path / "b.dsn"
    dsn.write_text("(PCB b)", encoding="utf-8")
    ses = tmp_path / "b.ses"

    def _fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        ses.write_text('(session "b" (routes (resolution mm 100000)))', encoding="utf-8")
        return subprocess.CompletedProcess(
            args=["freerouting-cli"],
            returncode=0,
            stdout="INFO final score: 1000.00 (0 unrouted and 0 violations)\n",
            stderr="",
        )

    with (
        patch(
            "eagle6_freerouting.runner.resolve_backend",
            return_value=ResolvedBackend(
                kind="binary", executable=Path("/usr/bin/freerouting-cli")
            ),
        ),
        patch("eagle6_freerouting.runner.subprocess.run", side_effect=_fake_run),
    ):
        res = run_freerouting(dsn, ses)

    assert res.success is True
    assert res.unrouted_count == 0
    assert res.violation_count == 0
    assert res.ses_path == ses

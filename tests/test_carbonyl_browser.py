"""Tests for Carbonyl browser session preparation."""

import json
import subprocess
from pathlib import Path

import pytest

from foldfoundry.browser.carbonyl import (
    ALPHAFOLD_SERVER_URL,
    build_carbonyl_command,
    build_submit_carbonyl_command,
    default_carbonyl_profile_dir,
    find_carbonyl_executable,
    launch_carbonyl_session,
    launch_submit_carbonyl_session,
    prepare_carbonyl_session,
)
from foldfoundry.errors import BrowserLaunchError, ExportError
from foldfoundry.io.yaml_io import load_fold_spec

FIXTURES = Path(__file__).parent / "fixtures"


def test_prepare_carbonyl_session_writes_upload_and_debug_bundle(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")

    session = prepare_carbonyl_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "browser",
    )

    upload = json.loads(session.upload_json.read_text(encoding="utf-8"))
    metadata = json.loads(session.session_json.read_text(encoding="utf-8"))
    events = session.events_jsonl.read_text(encoding="utf-8")

    assert upload[0]["dialect"] == "alphafoldserver"
    assert session.downloads_dir.is_dir()
    assert metadata["browser"] == "carbonyl"
    assert metadata["server_url"] == ALPHAFOLD_SERVER_URL
    assert metadata["upload_json"] == str(session.upload_json)
    assert "session_prepared" in events


def test_prepare_carbonyl_session_rejects_existing_metadata_without_force(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    out_dir = tmp_path / "browser"
    prepare_carbonyl_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=out_dir,
    )

    with pytest.raises(ExportError, match="pass --force"):
        prepare_carbonyl_session(
            spec,
            source_job=FIXTURES / "simple_protein.yaml",
            output_dir=out_dir,
        )


def test_prepare_carbonyl_session_force_resets_event_log(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    out_dir = tmp_path / "browser"
    session = prepare_carbonyl_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=out_dir,
    )
    session.events_jsonl.write_text("stale event\n", encoding="utf-8")

    prepare_carbonyl_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=out_dir,
        force=True,
    )

    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "stale event" not in events
    assert "session_prepared" in events


def test_find_carbonyl_executable_reports_missing_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")

    with pytest.raises(BrowserLaunchError, match="not found on PATH"):
        find_carbonyl_executable()


def test_find_carbonyl_executable_rejects_non_runnable_path(tmp_path: Path) -> None:
    fake_carbonyl = tmp_path / "carbonyl"
    fake_carbonyl.write_text("#!/bin/sh\n", encoding="utf-8")

    with pytest.raises(BrowserLaunchError, match="not runnable"):
        find_carbonyl_executable(str(fake_carbonyl))


def test_launch_carbonyl_session_runs_user_operated_browser(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_carbonyl_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "browser",
    )
    calls: list[list[str]] = []

    def fake_runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    exit_code = launch_carbonyl_session(
        session,
        executable="/usr/local/bin/carbonyl",
        runner=fake_runner,
    )

    assert exit_code == 0
    assert calls == [["/usr/local/bin/carbonyl", ALPHAFOLD_SERVER_URL]]
    assert "browser_launch_finished" in session.events_jsonl.read_text(encoding="utf-8")


def test_launch_carbonyl_session_reports_nonzero_exit(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_carbonyl_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "browser",
    )

    def fake_runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 9)

    with pytest.raises(BrowserLaunchError, match="exited with code 9"):
        launch_carbonyl_session(session, executable="carbonyl", runner=fake_runner)


def test_build_carbonyl_command_targets_alphafold_server(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_carbonyl_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "browser",
    )

    assert build_carbonyl_command("carbonyl", session) == ["carbonyl", ALPHAFOLD_SERVER_URL]


def test_build_submit_carbonyl_command_includes_cdp_and_profile_flags(tmp_path: Path) -> None:
    profile_dir = tmp_path / "profile"

    command = build_submit_carbonyl_command(
        "carbonyl",
        cdp_port=9333,
        profile_dir=profile_dir,
    )

    assert command == [
        "carbonyl",
        "--disable-blink-features=AutomationControlled",
        "--disable-http2",
        "--no-first-run",
        "--disable-sync",
        "--use-mock-keychain",
        "--disable-features=IdentityConsistency",
        "--remote-debugging-port=9333",
        f"--user-data-dir={profile_dir}",
        "https://alphafoldserver.com",
    ]


def test_launch_submit_carbonyl_session_uses_non_blocking_popen() -> None:
    calls: list[list[str]] = []
    process = _FakeProcess()

    def fake_popen(command: list[str]) -> _FakeProcess:
        calls.append(command)
        return process

    returned = launch_submit_carbonyl_session(["carbonyl", "--flag"], popen=fake_popen)

    assert returned is process
    assert calls == [["carbonyl", "--flag"]]


def test_default_carbonyl_profile_dir_uses_user_data_home(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    assert default_carbonyl_profile_dir() == (
        tmp_path / ".local" / "share" / "foldfoundry" / "carbonyl-profile"
    )


class _FakeProcess:
    def poll(self) -> int | None:
        return None

"""Tests for Chrome submit helpers."""

from pathlib import Path

import foldfoundry.browser.chrome as chrome_module
from foldfoundry.browser.chrome import (
    build_chrome_login_command,
    build_submit_chrome_command,
    default_chrome_profile_dir,
    launch_chrome_login_session,
    open_url_in_chrome,
)


def test_build_submit_chrome_command_includes_cdp_and_profile_flags(tmp_path: Path) -> None:
    """build_submit_chrome_command is used for the connect-only hint shown to the user."""
    profile_dir = tmp_path / "chrome-profile"

    command = build_submit_chrome_command(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        cdp_port=9444,
        profile_dir=profile_dir,
        profile_directory="Profile 1",
    )

    assert command == [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        f"--user-data-dir={profile_dir}",
        "--profile-directory=Profile 1",
        "--remote-debugging-port=9444",
        "--no-first-run",
        "--disable-extensions",
        "--disable-session-crashed-bubble",
        "https://alphafoldserver.com",
    ]


def test_build_chrome_login_command_omits_cdp_and_automation_flags(tmp_path: Path) -> None:
    profile_dir = tmp_path / "chrome-profile"

    command = build_chrome_login_command(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        profile_dir=profile_dir,
        profile_directory="Profile 1",
    )

    assert command == [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        f"--user-data-dir={profile_dir}",
        "--profile-directory=Profile 1",
        "--no-first-run",
        "--disable-extensions",
        "--disable-session-crashed-bubble",
        "https://alphafoldserver.com",
    ]
    joined = " ".join(command)
    assert "--remote-debugging-port" not in joined
    assert "--enable-automation" not in joined
    assert "--remote-debugging-pipe" not in joined
    assert "--disable-extensions" in joined


def test_default_chrome_profile_dir_uses_user_data_home(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))  # type: ignore[attr-defined]

    assert default_chrome_profile_dir() == (
        tmp_path / ".local" / "share" / "foldfoundry" / "chrome-profile"
    )


def test_open_url_in_chrome_uses_macos_open(monkeypatch: object) -> None:
    calls: list[list[str]] = []

    def fake_popen(command: list[str]) -> None:
        calls.append(command)

    monkeypatch.setattr(chrome_module.sys, "platform", "darwin")  # type: ignore[attr-defined]
    monkeypatch.setattr(chrome_module.subprocess, "Popen", fake_popen)  # type: ignore[attr-defined]

    open_url_in_chrome("https://www.rcsb.org/sequence/9MTE#entity-1")

    assert calls == [["open", "-a", "Google Chrome", "https://www.rcsb.org/sequence/9MTE#entity-1"]]


def test_launch_chrome_login_session_uses_macos_new_instance(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    calls: list[list[str]] = []
    command = build_chrome_login_command(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        profile_dir=tmp_path / "profile",
    )

    def fake_popen(command: list[str]) -> None:
        calls.append(command)

    monkeypatch.setattr(chrome_module.sys, "platform", "darwin")  # type: ignore[attr-defined]
    monkeypatch.setattr(chrome_module.subprocess, "Popen", fake_popen)  # type: ignore[attr-defined]

    process = launch_chrome_login_session(command)

    assert process.poll() == 0
    assert calls == [["open", "-na", "Google Chrome", "--args", *command[1:]]]

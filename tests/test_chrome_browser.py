"""Tests for Chrome submit helpers."""

import json
from pathlib import Path

import foldfoundry.browser.chrome as chrome_module
from foldfoundry.browser.chrome import (
    build_chrome_login_command,
    build_submit_chrome_command,
    default_chrome_profile_dir,
    default_chrome_profile_directory,
    default_chrome_submit_profile_dir,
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
        "--remote-debugging-address=127.0.0.1",
        "--remote-allow-origins=*",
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


def test_build_chrome_login_command_uses_system_profile_without_user_data_dir() -> None:
    command = build_chrome_login_command(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        profile_dir=None,
    )

    assert command == [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "https://alphafoldserver.com",
    ]
    joined = " ".join(command)
    assert "--user-data-dir" not in joined
    assert "--remote-debugging-port" not in joined
    assert "--enable-automation" not in joined


def test_default_chrome_profile_dir_uses_macos_chrome_user_data_dir(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))  # type: ignore[attr-defined]
    monkeypatch.setattr(chrome_module.sys, "platform", "darwin")  # type: ignore[attr-defined]

    assert default_chrome_profile_dir() == (
        tmp_path / "Library" / "Application Support" / "Google" / "Chrome"
    )


def test_default_chrome_submit_profile_dir_is_isolated(monkeypatch: object, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))  # type: ignore[attr-defined]

    assert default_chrome_submit_profile_dir() == (
        tmp_path / ".local" / "share" / "foldfoundry" / "chrome-submit-profile"
    )


def test_default_chrome_profile_directory_uses_last_active_profile(tmp_path: Path) -> None:
    local_state = tmp_path / "Local State"
    local_state.write_text(
        json.dumps({"profile": {"last_active_profiles": ["Profile 2"], "last_used": "Default"}}),
        encoding="utf-8",
    )

    assert default_chrome_profile_directory(tmp_path) == "Profile 2"


def test_default_chrome_profile_directory_falls_back_to_default(tmp_path: Path) -> None:
    assert default_chrome_profile_directory(tmp_path) == "Default"


def test_open_url_in_chrome_uses_macos_open(monkeypatch: object) -> None:
    calls: list[list[str]] = []

    def fake_popen(command: list[str]) -> None:
        calls.append(command)

    monkeypatch.setattr(chrome_module.sys, "platform", "darwin")  # type: ignore[attr-defined]
    monkeypatch.setattr(chrome_module.subprocess, "Popen", fake_popen)  # type: ignore[attr-defined]

    open_url_in_chrome("https://www.rcsb.org/sequence/9MTE#entity-1")

    assert calls == [["open", "-a", "Google Chrome", "https://www.rcsb.org/sequence/9MTE#entity-1"]]


def test_launch_chrome_login_session_uses_macos_existing_system_chrome(
    monkeypatch: object,
) -> None:
    calls: list[list[str]] = []
    command = build_chrome_login_command(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        profile_dir=None,
    )

    def fake_popen(command: list[str]) -> None:
        calls.append(command)

    monkeypatch.setattr(chrome_module.sys, "platform", "darwin")  # type: ignore[attr-defined]
    monkeypatch.setattr(chrome_module.subprocess, "Popen", fake_popen)  # type: ignore[attr-defined]

    process = launch_chrome_login_session(command)

    assert process.poll() == 0
    assert calls == [["open", "-a", "Google Chrome", "https://alphafoldserver.com"]]


def test_launch_chrome_login_session_uses_macos_new_instance_for_explicit_profile(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    calls: list[list[str]] = []
    command = build_chrome_login_command(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        profile_dir=tmp_path / "profile",
    )
    process = chrome_module.subprocess.Popen(["true"])

    def fake_popen(command: list[str]) -> chrome_module.subprocess.Popen[bytes]:
        calls.append(command)
        return process

    monkeypatch.setattr(chrome_module.sys, "platform", "darwin")  # type: ignore[attr-defined]
    monkeypatch.setattr(chrome_module.subprocess, "Popen", fake_popen)  # type: ignore[attr-defined]

    returned = launch_chrome_login_session(command)

    assert returned is process
    assert calls == [command]

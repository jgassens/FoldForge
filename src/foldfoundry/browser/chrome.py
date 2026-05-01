"""Chrome helpers for AlphaFold Server submit automation."""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from foldfoundry.backends.alphafold_server import ALPHAFOLD_SERVER_URL
from foldfoundry.errors import BrowserLaunchError

CHROME_BROWSER_NAME = "chrome"
DEFAULT_CHROME_PROFILE_DIRECTORY = "Default"
SUBMIT_ALPHAFOLD_SERVER_URL = ALPHAFOLD_SERVER_URL.rstrip("/")
MACOS_GOOGLE_CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
FOLDFOUNDRY_CHROME_PROFILE_RELATIVE = Path(
    ".local",
    "share",
    "foldfoundry",
    "chrome-submit-profile",
)


class ChromeProcess(Protocol):
    """Small process interface for normal Chrome login launches."""

    def poll(self) -> int | None:
        """Return the process exit code when it has exited, otherwise None."""
        ...


@dataclass(frozen=True, slots=True)
class DetachedChromeProcess:
    """Normal Chrome launch delegated to macOS Launch Services."""

    description: str

    def poll(self) -> int | None:
        """Launch Services exits immediately after handing Chrome the request."""
        return 0


def default_chrome_profile_dir() -> Path:
    """Return Chrome's normal user-data directory for the current platform."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Google" / "Chrome"
    if sys.platform.startswith("linux"):
        return Path.home() / ".config" / "google-chrome"
    if sys.platform == "win32":
        return Path.home() / "AppData" / "Local" / "Google" / "Chrome" / "User Data"
    return Path.home() / ".config" / "google-chrome"


def default_chrome_submit_profile_dir() -> Path:
    """Return FoldForge's persistent Chrome submit profile directory.

    Modern Chrome disables remote debugging against the normal user-data
    directory. Submit automation therefore uses an isolated persistent profile
    that the user can log in to once and then reuse.
    """
    return Path.home() / FOLDFOUNDRY_CHROME_PROFILE_RELATIVE


def default_chrome_profile_directory(
    user_data_dir: Path | None = None,
) -> str:
    """Return Chrome's last active profile directory, falling back to Default."""
    local_state = (user_data_dir or default_chrome_profile_dir()) / "Local State"
    try:
        payload = json.loads(local_state.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return DEFAULT_CHROME_PROFILE_DIRECTORY

    profile = payload.get("profile")
    if not isinstance(profile, dict):
        return DEFAULT_CHROME_PROFILE_DIRECTORY

    last_active = profile.get("last_active_profiles")
    if isinstance(last_active, list):
        for value in last_active:
            if isinstance(value, str) and value:
                return value

    last_used = profile.get("last_used")
    if isinstance(last_used, str) and last_used:
        return last_used

    return DEFAULT_CHROME_PROFILE_DIRECTORY


def default_chrome_executable() -> str:
    """Return the preferred Chrome executable for the current platform."""
    if sys.platform == "darwin" and MACOS_GOOGLE_CHROME.is_file():
        return str(MACOS_GOOGLE_CHROME)

    for executable in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "chrome",
    ):
        resolved = shutil.which(executable)
        if resolved is not None:
            return resolved

    if sys.platform == "darwin":
        return str(MACOS_GOOGLE_CHROME)
    return "google-chrome"


def find_chrome_executable(executable: str | None = None) -> str:
    """Resolve and validate a Chrome executable name or path."""
    candidate = executable or default_chrome_executable()
    if Path(candidate).is_absolute() or "/" in candidate:
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
        if path.exists():
            raise BrowserLaunchError(f"{candidate}: Chrome executable is not runnable")
        raise BrowserLaunchError(f"{candidate}: Chrome executable was not found")

    resolved = shutil.which(candidate)
    if resolved is None:
        raise BrowserLaunchError(
            "Chrome was not found; pass --chrome /path/to/chrome or install Google Chrome"
        )
    return resolved


def build_submit_chrome_command(
    executable: str,
    *,
    cdp_port: int,
    profile_dir: Path,
    profile_directory: str = DEFAULT_CHROME_PROFILE_DIRECTORY,
    url: str = SUBMIT_ALPHAFOLD_SERVER_URL,
) -> list[str]:
    """Build a Chrome command for a connect-only AlphaFold Server submit session.

    Normal submit mode launches this command after the manual login handoff.
    Connect-only mode prints the same command as a diagnostic hint for a
    user-owned Chrome launch.
    """
    return [
        executable,
        f"--user-data-dir={profile_dir}",
        f"--profile-directory={profile_directory}",
        f"--remote-debugging-port={cdp_port}",
        "--remote-debugging-address=127.0.0.1",
        "--remote-allow-origins=*",
        "--no-first-run",
        "--disable-extensions",
        "--disable-session-crashed-bubble",
        url,
    ]


def build_chrome_login_command(
    executable: str,
    *,
    profile_dir: Path | None,
    profile_directory: str = DEFAULT_CHROME_PROFILE_DIRECTORY,
    url: str = SUBMIT_ALPHAFOLD_SERVER_URL,
) -> list[str]:
    """Build a normal Chrome command for user-operated Google sign-in.

    This command intentionally avoids CDP and Playwright-only automation flags.
    It exists only to let the user authenticate the selected persistent Chrome
    profile before FoldForge later opens that profile for submit automation.
    """
    command = [executable]
    if profile_dir is not None:
        command.extend(
            [
                f"--user-data-dir={profile_dir}",
                f"--profile-directory={profile_directory}",
                "--no-first-run",
                "--disable-extensions",
                "--disable-session-crashed-bubble",
            ]
        )
    elif profile_directory != DEFAULT_CHROME_PROFILE_DIRECTORY:
        command.append(f"--profile-directory={profile_directory}")
    command.append(url)
    return command


def launch_chrome_login_session(
    command: list[str],
    *,
    popen: Callable[[Sequence[str]], ChromeProcess] | None = None,
) -> ChromeProcess:
    """Launch normal Chrome for manual Google sign-in without automation flags."""
    if popen is None and sys.platform == "darwin" and _is_default_macos_chrome(command[0]):
        return _launch_macos_chrome_login(command)
    launcher = popen or _default_popen
    return launcher(command)


def open_url_in_chrome(url: str, *, executable: str | None = None) -> None:
    """Open a URL in Chrome for an explicit user inspection action."""
    if not url.startswith(("https://", "http://")):
        raise BrowserLaunchError(f"{url}: browser inspection URL must be HTTP(S)")

    if sys.platform == "darwin" and executable is None:
        subprocess.Popen(["open", "-a", "Google Chrome", url])
        return

    subprocess.Popen([find_chrome_executable(executable), url])


def _default_popen(command: Sequence[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(command)


def _is_default_macos_chrome(executable: str) -> bool:
    return Path(executable) == MACOS_GOOGLE_CHROME


def _launch_macos_chrome_login(command: Sequence[str]) -> ChromeProcess:
    if not _uses_custom_user_data_dir(command):
        url = command[-1]
        chrome_args = list(command[1:-1])
        launch_command = ["open", "-a", "Google Chrome", url]
        if chrome_args:
            launch_command.extend(["--args", *chrome_args])
        subprocess.Popen(launch_command)
        return DetachedChromeProcess("Google Chrome opened through macOS Launch Services")

    return _default_popen(command)


def _uses_custom_user_data_dir(command: Sequence[str]) -> bool:
    return any(arg.startswith("--user-data-dir=") for arg in command[1:])

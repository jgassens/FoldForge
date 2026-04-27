"""Chrome helpers for AlphaFold Server submit automation."""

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


class ChromeProcess(Protocol):
    """Small process interface for normal Chrome login launches."""

    def poll(self) -> int | None:
        """Return the process exit code when it has exited, otherwise None."""
        ...


@dataclass(frozen=True)
class DetachedChromeProcess:
    """Normal Chrome launch delegated to macOS Launch Services."""

    description: str

    def poll(self) -> int | None:
        """Launch Services exits immediately after handing Chrome the request."""
        return 0


def default_chrome_profile_dir() -> Path:
    """Return the persistent Chrome profile directory for FoldForge submit sessions."""
    return Path.home() / ".local" / "share" / "foldfoundry" / "chrome-profile"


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

    This command is provided to the user when ``--connect-only`` is active so
    they know how to start Chrome with the correct profile and CDP port.
    FoldForge does not launch this command itself in connect-only mode.
    """
    return [
        executable,
        f"--user-data-dir={profile_dir}",
        f"--profile-directory={profile_directory}",
        f"--remote-debugging-port={cdp_port}",
        "--no-first-run",
        "--disable-extensions",
        "--disable-session-crashed-bubble",
        url,
    ]


def build_chrome_login_command(
    executable: str,
    *,
    profile_dir: Path,
    profile_directory: str = DEFAULT_CHROME_PROFILE_DIRECTORY,
    url: str = SUBMIT_ALPHAFOLD_SERVER_URL,
) -> list[str]:
    """Build a normal Chrome command for user-operated Google sign-in.

    This command intentionally avoids CDP and Playwright-only automation flags.
    It exists only to let the user authenticate the selected persistent Chrome
    profile before FoldForge later opens that profile for submit automation.
    """
    return [
        executable,
        f"--user-data-dir={profile_dir}",
        f"--profile-directory={profile_directory}",
        "--no-first-run",
        "--disable-extensions",
        "--disable-session-crashed-bubble",
        url,
    ]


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


def _launch_macos_chrome_login(command: Sequence[str]) -> DetachedChromeProcess:
    subprocess.Popen(["open", "-na", "Google Chrome", "--args", *command[1:]])
    return DetachedChromeProcess("Google Chrome launched through macOS Launch Services")

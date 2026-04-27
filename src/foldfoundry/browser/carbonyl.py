"""Carbonyl session preparation for manual AlphaFold Server work."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from foldfoundry.backends.alphafold_server import (
    ALPHAFOLD_SERVER_URL,
    write_alphafold_server_json,
)
from foldfoundry.errors import BrowserLaunchError, ExportError
from foldfoundry.models import FoldSpec

CARBONYL_BROWSER_NAME = "carbonyl"
UPLOAD_JSON_NAME = "alphafold_server.json"
SESSION_JSON_NAME = "session.json"
EVENTS_JSONL_NAME = "events.jsonl"
SUBMIT_ALPHAFOLD_SERVER_URL = ALPHAFOLD_SERVER_URL.rstrip("/")


class CarbonylProcess(Protocol):
    """Small process interface used by non-blocking Carbonyl submit sessions."""

    def poll(self) -> int | None:
        """Return the process exit code when it has exited, otherwise None."""
        ...


@dataclass(frozen=True)
class DetachedCarbonylProcess:
    """Carbonyl process launched in another terminal window."""

    description: str

    def poll(self) -> int | None:
        """Detached terminal launches cannot report Carbonyl's child status."""
        return None


@dataclass(frozen=True)
class CarbonylSession:
    """Prepared artifacts for a user-operated Carbonyl browser session."""

    session_dir: Path
    upload_json: Path
    debug_dir: Path
    downloads_dir: Path
    session_json: Path
    events_jsonl: Path
    url: str


def prepare_carbonyl_session(
    spec: FoldSpec,
    *,
    source_job: Path,
    output_dir: Path | None = None,
    force: bool = False,
) -> CarbonylSession:
    """Create AlphaFold Server upload and debug artifacts for Carbonyl."""
    session_dir = output_dir or Path("runs") / spec.name / "alphafold_server_browser"
    upload_json = session_dir / UPLOAD_JSON_NAME
    debug_dir = session_dir / "debug"
    downloads_dir = session_dir / "downloads"
    session_json = debug_dir / SESSION_JSON_NAME
    events_jsonl = debug_dir / EVENTS_JSONL_NAME

    if session_dir.exists() and not session_dir.is_dir():
        raise ExportError(f"{session_dir}: browser output must be a directory")
    if session_json.exists() and not force:
        raise ExportError(f"{session_json}: file exists; pass --force to overwrite")
    if events_jsonl.exists() and not force:
        raise ExportError(f"{events_jsonl}: file exists; pass --force to overwrite")

    try:
        debug_dir.mkdir(parents=True, exist_ok=True)
        downloads_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ExportError(f"{session_dir}: could not create browser session: {exc}") from exc

    write_alphafold_server_json(spec, upload_json, force=force)
    session = CarbonylSession(
        session_dir=session_dir,
        upload_json=upload_json,
        debug_dir=debug_dir,
        downloads_dir=downloads_dir,
        session_json=session_json,
        events_jsonl=events_jsonl,
        url=ALPHAFOLD_SERVER_URL,
    )
    _write_json(
        session_json,
        _session_metadata(spec=spec, source_job=source_job, session=session),
        force=force,
    )
    if force and events_jsonl.exists():
        _reset_event_log(events_jsonl)
    append_event(session, "session_prepared", {"job_name": spec.name})
    return session


def find_carbonyl_executable(executable: str = CARBONYL_BROWSER_NAME) -> str:
    """Resolve a Carbonyl executable name or path."""
    if Path(executable).is_absolute() or "/" in executable:
        path = Path(executable)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
        if path.exists():
            raise BrowserLaunchError(f"{executable}: Carbonyl executable is not runnable")
        raise BrowserLaunchError(f"{executable}: Carbonyl executable was not found")

    resolved = shutil.which(executable)
    if resolved is None:
        raise BrowserLaunchError(
            "Carbonyl was not found on PATH; install Carbonyl or pass --carbonyl /path/to/carbonyl"
        )
    return resolved


def build_carbonyl_command(executable: str, session: CarbonylSession) -> list[str]:
    """Build the Carbonyl command for a manual AlphaFold Server session."""
    return [executable, session.url]


def default_carbonyl_profile_dir() -> Path:
    """Return the persistent Carbonyl profile directory for FoldForge."""
    return Path.home() / ".local" / "share" / "foldfoundry" / "carbonyl-profile"


def build_submit_carbonyl_command(
    executable: str,
    *,
    cdp_port: int,
    profile_dir: Path,
    url: str = SUBMIT_ALPHAFOLD_SERVER_URL,
) -> list[str]:
    """Build the Carbonyl command for an automated AlphaFold Server submit session."""
    return [
        executable,
        "--disable-blink-features=AutomationControlled",
        "--disable-http2",
        "--no-first-run",
        "--disable-sync",
        "--use-mock-keychain",
        "--disable-features=IdentityConsistency",
        f"--remote-debugging-port={cdp_port}",
        f"--user-data-dir={profile_dir}",
        url,
    ]


def launch_submit_carbonyl_session(
    command: Sequence[str],
    *,
    popen: Callable[[Sequence[str]], CarbonylProcess] | None = None,
    terminal_window: bool = False,
) -> CarbonylProcess:
    """Launch Carbonyl for submit automation without blocking the caller."""
    if terminal_window and popen is None and sys.platform == "darwin":
        return _launch_in_macos_terminal(command)
    launcher = popen or _default_popen
    return launcher(command)


def launch_carbonyl_session(
    session: CarbonylSession,
    *,
    executable: str,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess[Any]] = subprocess.run,
) -> int:
    """Launch Carbonyl and return its exit code after the user closes it."""
    command = build_carbonyl_command(executable, session)
    append_event(session, "browser_launch_started", {"command": command})
    completed = runner(command)
    append_event(
        session,
        "browser_launch_finished",
        {"command": command, "returncode": completed.returncode},
    )
    if completed.returncode != 0:
        raise BrowserLaunchError(
            f"Carbonyl exited with code {completed.returncode}; see {session.debug_dir}"
        )
    return completed.returncode


def append_event(session: CarbonylSession, event: str, payload: dict[str, Any]) -> None:
    """Append one local debug event to a browser session."""
    line = json.dumps(
        {
            "timestamp": _utc_now(),
            "event": event,
            **payload,
        },
        sort_keys=True,
    )
    try:
        with session.events_jsonl.open("a", encoding="utf-8") as handle:
            handle.write(f"{line}\n")
    except OSError as exc:
        raise ExportError(f"{session.events_jsonl}: could not write debug event: {exc}") from exc


def _session_metadata(
    *,
    spec: FoldSpec,
    source_job: Path,
    session: CarbonylSession,
) -> dict[str, Any]:
    return {
        "created_at": _utc_now(),
        "browser": CARBONYL_BROWSER_NAME,
        "server_url": session.url,
        "job_name": spec.name,
        "source_job": str(source_job),
        "upload_json": str(session.upload_json),
        "upload_json_absolute": str(session.upload_json.resolve()),
        "downloads_dir": str(session.downloads_dir),
        "events_jsonl": str(session.events_jsonl),
        "boundaries": [
            "user-operated browser session",
            "no automated login",
            "no automated upload or submission",
            "no scraping, polling, or hidden AlphaFold Server API calls",
            "Carbonyl file upload controls may require explicit absolute-path entry",
        ],
    }


def _write_json(path: Path, payload: dict[str, Any], *, force: bool) -> None:
    if path.exists() and not force:
        raise ExportError(f"{path}: file exists; pass --force to overwrite")
    try:
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except OSError as exc:
        raise ExportError(f"{path}: could not write browser session metadata: {exc}") from exc


def _reset_event_log(path: Path) -> None:
    try:
        path.write_text("", encoding="utf-8")
    except OSError as exc:
        raise ExportError(f"{path}: could not reset browser session event log: {exc}") from exc


def _default_popen(command: Sequence[str]) -> CarbonylProcess:
    return subprocess.Popen(command)


def _launch_in_macos_terminal(command: Sequence[str]) -> DetachedCarbonylProcess:
    shell_command = shlex.join(command)
    script = "\n".join(
        [
            'tell application "Terminal"',
            "activate",
            f"do script {json.dumps(shell_command)}",
            "end tell",
        ]
    )
    completed = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "unknown osascript error"
        raise BrowserLaunchError(f"could not open Carbonyl in Terminal.app: {detail}")
    return DetachedCarbonylProcess("Terminal.app")


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")

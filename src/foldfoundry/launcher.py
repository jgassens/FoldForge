"""Novice-facing FoldForge executable launcher."""

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from foldfoundry import cli


def main(argv: Sequence[str] | None = None) -> None:
    """Open the human GUI by default or forward arguments to the CLI."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        if _launch_gui():
            return
        cli.interactive_command()
        return
    cli.app(args=args, prog_name="foldforge")


def _launch_gui() -> bool:
    if os.environ.get("FOLDFORGE_FORCE_CLI") == "1":
        return False
    launcher = _repo_root() / "script" / "build_and_run.sh"
    if not launcher.exists():
        return False
    try:
        subprocess.run([str(launcher)], check=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


if __name__ == "__main__":
    main()

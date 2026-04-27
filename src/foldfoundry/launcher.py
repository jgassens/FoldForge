"""Novice-facing FoldForge executable launcher."""

import sys
from collections.abc import Sequence

from foldfoundry import cli


def main(argv: Sequence[str] | None = None) -> None:
    """Run the guided workflow by default or forward arguments to the CLI."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        cli.interactive_command()
        return
    cli.app(args=args, prog_name="foldforge")

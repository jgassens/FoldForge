"""Architectural boundary tests."""

import ast
from pathlib import Path

SRC = Path(__file__).parents[1] / "src" / "foldfoundry"

FORBIDDEN_IMPORTS = {
    "boto3",
    "docker",
    "httpx",
    "openai",
    "requests",
    "socket",
    "subprocess",
    "urllib.request",
}

ALLOWED_FORBIDDEN_IMPORTS = {
    "browser/carbonyl.py": {"subprocess"},
    "browser/chrome.py": {"subprocess"},
    "cli.py": {"subprocess"},
    "hpc/transport.py": {"subprocess"},
    "launcher.py": {"subprocess"},
    "resolvers/ncbi.py": {"urllib.request"},
    "parsing/adapters.py": {"urllib.request"},
    "resolvers/rcsb.py": {"urllib.request"},
    "resolvers/uniprot.py": {"urllib.request"},
}


def test_product_code_does_not_import_execution_or_network_clients() -> None:
    violations: list[str] = []

    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            module_name = _imported_module_name(node)
            if module_name is None:
                continue
            forbidden = _matching_forbidden_import(module_name)
            if forbidden is not None:
                relative_path = str(path.relative_to(SRC))
                if forbidden in ALLOWED_FORBIDDEN_IMPORTS.get(relative_path, set()):
                    continue
                violations.append(f"{path.relative_to(SRC)} imports {forbidden}")

    assert violations == []


def _imported_module_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Import):
        return node.names[0].name
    if isinstance(node, ast.ImportFrom):
        return node.module
    return None


def _matching_forbidden_import(module_name: str) -> str | None:
    for forbidden in FORBIDDEN_IMPORTS:
        if module_name == forbidden or module_name.startswith(f"{forbidden}."):
            return forbidden
    return None

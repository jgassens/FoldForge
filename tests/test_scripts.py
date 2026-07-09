"""Tests for repo-root helper scripts."""

import os
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def test_run_app_is_the_only_repo_root_run_script() -> None:
    scripts = sorted(path.name for path in ROOT.glob("run-*"))

    assert scripts == ["run-app"]


def test_run_app_launches_foldforge() -> None:
    script = ROOT / "run-app"

    assert script.exists()
    assert os.access(script, os.X_OK)
    text = script.read_text(encoding="utf-8")
    assert "./script/build_and_run.sh" in text
    assert "./dist/foldforge" in text
    assert "FOLDFORGE_USE_DIST" in text
    assert "uv run --no-sync python -m foldfoundry.launcher" in text
    assert "PYTHONPATH=src" in text
    assert "foldfoundry.cli interactive" not in text


def test_swift_gui_build_script_and_codex_run_action_are_declared() -> None:
    script = ROOT / "script" / "build_and_run.sh"
    environment = ROOT / ".codex" / "environments" / "environment.toml"

    assert script.exists()
    assert os.access(script, os.X_OK)
    text = script.read_text(encoding="utf-8")
    assert 'APP_NAME="FoldForge"' in text
    assert "swift build --package-path" in text
    assert "DEV_RUNTIME_DIR=" in text
    assert "Library/Caches/FoldForge/dev-runtime" in text
    assert 'uv sync --project "$DEV_RUNTIME_DIR"' in text
    assert 'key == "NCBI_EMAIL" || key == "NCBI_TOOL"' in text
    assert "repo-root.txt" in text
    assert 'printf \'%s\\n\' "$DEV_RUNTIME_DIR" >"$APP_RESOURCES/repo-root.txt"' in text
    assert "/usr/bin/open -n" in text
    assert environment.exists()
    assert 'command = "./script/build_and_run.sh"' in environment.read_text(encoding="utf-8")


def test_foldforge_console_script_and_packaging_target_are_declared() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert pyproject["project"]["scripts"]["foldforge"] == "foldfoundry.launcher:main"
    assert any(
        requirement.startswith("pyinstaller")
        for requirement in pyproject["dependency-groups"]["packaging"]
    )

    entry = ROOT / "packaging" / "foldforge_entry.py"
    spec = ROOT / "packaging" / "foldforge.spec"

    assert entry.exists()
    assert spec.exists()
    assert "foldfoundry.launcher" in entry.read_text(encoding="utf-8")
    assert 'if __name__ == "__main__"' in (ROOT / "src" / "foldfoundry" / "launcher.py").read_text(
        encoding="utf-8"
    )
    assert (ROOT / "gui" / "macos" / "Package.swift").exists()
    spec_text = spec.read_text(encoding="utf-8")
    assert "foldforge_entry.py" in spec_text
    assert 'name="foldforge"' in spec_text


def test_foldfoundry_console_script_help_without_pythonpath() -> None:
    script_name = "foldfoundry.exe" if sys.platform == "win32" else "foldfoundry"
    script = Path(sys.executable).with_name(script_name)
    if not script.exists():
        pytest.skip("foldfoundry console script is not installed in this environment")
    if _hidden_foldfoundry_editable_pth():
        pytest.skip("FoldFoundry editable .pth is hidden in this local environment")
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)

    result = subprocess.run(
        [str(script), "--help"],
        capture_output=True,
        env=env,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "FoldForge prepares" in result.stdout


def _hidden_foldfoundry_editable_pth() -> bool:
    hidden_flag = getattr(stat, "UF_HIDDEN", 0)
    if not hidden_flag:
        return False
    for path in Path(sys.prefix).glob("lib/python*/site-packages/*.pth"):
        if "foldfoundry" not in path.name.lower():
            continue
        try:
            if getattr(path.stat(), "st_flags", 0) & hidden_flag:
                return True
        except OSError:
            continue
    return False

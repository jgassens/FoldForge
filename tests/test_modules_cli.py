"""CLI tests for `foldforge modules` and built-in module command groups."""

from typer.testing import CliRunner

from foldfoundry.cli import app


def test_example_module_ping_command_works() -> None:
    result = CliRunner().invoke(app, ["hello-module", "ping"])

    assert result.exit_code == 0
    assert "example_hello pong" in result.output


def test_modules_list_includes_example_module_metadata() -> None:
    result = CliRunner().invoke(app, ["modules", "list"])

    assert result.exit_code == 0
    assert "example_hello" in result.output
    assert "0.1.0" in result.output
    assert "builtin" in result.output
    assert "loaded" in result.output
    assert "hello-module" in result.output


def test_modules_list_includes_symmetry_graft_module_metadata() -> None:
    result = CliRunner().invoke(app, ["modules", "list"])

    assert result.exit_code == 0
    assert "symmetry_graft" in result.output
    assert "loaded" in result.output
    assert "graft, symmetry" in result.output


def test_modules_info_includes_registrations() -> None:
    result = CliRunner().invoke(app, ["modules", "info", "example_hello"])

    assert result.exit_code == 0
    assert "Display name: Example Hello" in result.output
    assert "Capabilities: cli, workflow, artifact, report" in result.output
    assert "CLI groups: hello-module" in result.output
    assert "Workflows: example_hello.ping" in result.output
    assert "Artifacts: example_hello.ping_artifact" in result.output
    assert "Reports: example_hello.ping_report" in result.output


def test_modules_info_includes_symmetry_graft_registrations() -> None:
    result = CliRunner().invoke(app, ["modules", "info", "symmetry_graft"])

    assert result.exit_code == 0
    assert "Display name: Symmetry-Preserving Graft" in result.output
    assert "Dependencies: gemmi, numpy" in result.output
    assert "Optional dependencies: biotite" in result.output
    assert "CLI groups: graft, symmetry" in result.output
    assert "Workflows: symmetry_preserving_graft" in result.output
    assert "engineered_asu_cif" in result.output
    assert "Reports: symmetry_report_json" in result.output


def test_modules_info_unknown_module_fails_cleanly() -> None:
    result = CliRunner().invoke(app, ["modules", "info", "missing_module"])

    assert result.exit_code == 1
    assert "unknown module: missing_module" in result.output

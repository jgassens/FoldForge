"""Built-in FoldForge module for symmetry-preserving graft workflows."""

from foldfoundry.modules.base import ModuleContext, ModuleMetadata
from foldfoundry.modules.registry import (
    ArtifactDefinition,
    ReportDefinition,
    WorkflowDefinition,
)

MODULE_NAME = "symmetry_graft"


class SymmetryGraftModule:
    """Register symmetry-graft commands and metadata through the module host."""

    metadata = ModuleMetadata(
        name=MODULE_NAME,
        display_name="Symmetry-Preserving Graft",
        version="0.1.0",
        description=(
            "Model local edits and preserve biological, NCS, crystal, or deposited packing."
        ),
        capabilities=["cli", "workflow", "artifact", "report"],
        dependencies=["gemmi", "numpy"],
        optional_dependencies=["biotite"],
    )

    def register_cli(self, ctx: ModuleContext) -> None:
        """Register module-owned CLI command groups."""
        from foldfoundry.modules.symmetry_graft.cli import graft_app, symmetry_app

        ctx.cli.add_command_group(
            "symmetry",
            symmetry_app,
            help="Inspect and expand structure symmetry metadata.",
        )
        ctx.cli.add_command_group(
            "graft",
            graft_app,
            help="Prepare and apply symmetry-preserving graft workflows.",
        )

    def register_workflows(self, ctx: ModuleContext) -> None:
        """Register the high-level graft workflow."""
        ctx.workflows.register(
            WorkflowDefinition(
                name="symmetry_preserving_graft",
                module_name=MODULE_NAME,
                display_name="Symmetry-Preserving Graft",
                description=(
                    "Model a local edit, graft it back into source coordinates, "
                    "and propagate original symmetry or packing operators."
                ),
            )
        )

    def register_artifacts(self, ctx: ModuleContext) -> None:
        """Register output artifact types for symmetry-graft workflows."""
        for name, display_name, description in [
            (
                "engineered_asu_cif",
                "Engineered ASU mmCIF",
                "Source-frame engineered coordinates with preserved scaffold atoms.",
            ),
            (
                "engineered_assembly_cif",
                "Engineered Assembly mmCIF",
                "Biological or NCS assembly generated from original operators.",
            ),
            (
                "engineered_packing_shell_cif",
                "Engineered Packing Shell mmCIF",
                "Bounded crystallographic packing shell around edited atoms.",
            ),
            (
                "symmetry_report_json",
                "Symmetry Report JSON",
                "Machine-readable symmetry, grafting, clash, and warning report.",
            ),
        ]:
            ctx.artifacts.register(
                ArtifactDefinition(
                    name=name,
                    module_name=MODULE_NAME,
                    display_name=display_name,
                    description=description,
                )
            )

    def register_reports(self, ctx: ModuleContext) -> None:
        """Register report definitions for symmetry-graft workflows."""
        ctx.reports.register(
            ReportDefinition(
                name="symmetry_report_json",
                module_name=MODULE_NAME,
                display_name="Symmetry Report JSON",
                description=(
                    "Structured report covering detected operators, mappings, clashes, "
                    "cutpoints, graft RMSD, and warnings."
                ),
            )
        )


module = SymmetryGraftModule()

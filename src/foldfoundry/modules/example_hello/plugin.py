"""A deliberately boring built-in module used to prove the host contract."""

import typer

from foldfoundry.modules.base import ModuleContext, ModuleMetadata
from foldfoundry.modules.registry import (
    ArtifactDefinition,
    ReportDefinition,
    WorkflowDefinition,
)


class ExampleHelloModule:
    """Small first-party module used by module-host tests."""

    metadata = ModuleMetadata(
        name="example_hello",
        display_name="Example Hello",
        version="0.1.0",
        description="A minimal built-in module that proves module registration works.",
        capabilities=["cli", "workflow", "artifact", "report"],
    )

    def register_cli(self, ctx: ModuleContext) -> None:
        """Register the example command group."""
        hello_app = typer.Typer(help="Example module command group.")

        @hello_app.command("ping")
        def ping_command() -> None:
            """Print a deterministic module-host smoke response."""
            typer.echo("example_hello pong")

        ctx.cli.add_command_group(
            "hello-module",
            hello_app,
            help="Example module command group.",
        )

    def register_workflows(self, ctx: ModuleContext) -> None:
        """Register a fake workflow definition."""
        ctx.workflows.register(
            WorkflowDefinition(
                name="example_hello.ping",
                module_name=self.metadata.name,
                display_name="Example Ping",
                description="A fake workflow proving modules can register workflow metadata.",
            )
        )

    def register_artifacts(self, ctx: ModuleContext) -> None:
        """Register a fake artifact definition."""
        ctx.artifacts.register(
            ArtifactDefinition(
                name="example_hello.ping_artifact",
                module_name=self.metadata.name,
                display_name="Example Ping Artifact",
                description="A fake artifact proving modules can register artifact metadata.",
            )
        )

    def register_reports(self, ctx: ModuleContext) -> None:
        """Register a fake report definition."""
        ctx.reports.register(
            ReportDefinition(
                name="example_hello.ping_report",
                module_name=self.metadata.name,
                display_name="Example Ping Report",
                description="A fake report proving modules can register report metadata.",
            )
        )


module = ExampleHelloModule()

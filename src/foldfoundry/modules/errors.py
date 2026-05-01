"""Errors raised by the FoldForge module host."""


class ModuleLoadError(RuntimeError):
    """Raised when a module cannot be loaded or registered."""


class DuplicateModuleNameError(ModuleLoadError):
    """Raised when two modules or definitions claim the same name."""

    def __init__(self, message: str, *, name: str | None = None) -> None:
        super().__init__(message)
        self.name = name


class InvalidModuleMetadataError(ModuleLoadError):
    """Raised when a module does not expose valid metadata."""

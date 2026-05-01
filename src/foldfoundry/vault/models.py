"""Typed models for local login helper detection."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LoginField:
    """A fillable field detected in a login form."""

    selector: str
    input_type: str
    name: str | None = None
    field_id: str | None = None
    autocomplete: str | None = None


@dataclass(frozen=True, slots=True)
class LoginFormCandidate:
    """A username/password pair that can be offered to the vault helper."""

    origin: str
    form_index: int
    username: LoginField | None
    password: LoginField

"""Website-agnostic login form detection for local vault helper tests."""

from html.parser import HTMLParser
from urllib.parse import urlparse

from foldfoundry.vault.models import LoginField, LoginFormCandidate

_USERNAME_AUTOCOMPLETE_VALUES = {"username", "email"}
_USERNAME_HINTS = ("user", "email", "login", "account")
_TEXT_FIELD_TYPES = {"", "email", "search", "tel", "text", "url"}
_IGNORED_FIELD_TYPES = {"button", "checkbox", "file", "hidden", "image", "radio", "reset", "submit"}


class _HtmlInputCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[list[dict[str, str]]] = []
        self._current_form: list[dict[str, str]] | None = None
        self._loose_inputs: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized_tag = tag.lower()
        if normalized_tag == "form":
            self._current_form = []
            return
        if normalized_tag != "input":
            return

        input_attrs = {key.lower(): value or "" for key, value in attrs}
        if self._current_form is not None:
            self._current_form.append(input_attrs)
        else:
            self._loose_inputs.append(input_attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "form" or self._current_form is None:
            return
        self.forms.append(self._current_form)
        self._current_form = None

    def close(self) -> None:
        super().close()
        if self._current_form is not None:
            self.forms.append(self._current_form)
            self._current_form = None
        if self._loose_inputs:
            self.forms.append(self._loose_inputs)
            self._loose_inputs = []


def detect_login_forms(html: str, *, url: str) -> list[LoginFormCandidate]:
    """Return generic login form candidates from an HTML document."""
    collector = _HtmlInputCollector()
    collector.feed(html)
    collector.close()

    origin = _origin_from_url(url)
    candidates: list[LoginFormCandidate] = []
    for form_index, inputs in enumerate(collector.forms):
        password_indexes = [
            index
            for index, attrs in enumerate(inputs)
            if attrs.get("type", "").lower() == "password"
        ]
        for password_index in password_indexes:
            password = _field_from_attrs(inputs[password_index], fallback_index=password_index)
            username_attrs = _best_username_attrs(inputs, password_index=password_index)
            username = (
                _field_from_attrs(username_attrs[1], fallback_index=username_attrs[0])
                if username_attrs is not None
                else None
            )
            candidates.append(
                LoginFormCandidate(
                    origin=origin,
                    form_index=form_index,
                    username=username,
                    password=password,
                )
            )
    return candidates


def format_login_candidates(candidates: list[LoginFormCandidate]) -> str:
    """Format login form candidates for deterministic CLI output."""
    if not candidates:
        return "No login forms detected."

    lines: list[str] = []
    for index, candidate in enumerate(candidates, start=1):
        lines.append(f"{index}. {candidate.origin} form[{candidate.form_index}]")
        if candidate.username is not None:
            lines.append(f"   username: {candidate.username.selector}")
        else:
            lines.append("   username: not detected")
        lines.append(f"   password: {candidate.password.selector}")
    return "\n".join(lines)


def _best_username_attrs(
    inputs: list[dict[str, str]],
    *,
    password_index: int,
) -> tuple[int, dict[str, str]] | None:
    candidates = [
        (index, attrs)
        for index, attrs in enumerate(inputs)
        if index != password_index and _is_username_candidate(attrs)
    ]
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda item: (
            _username_score(item[1]),
            0 if item[0] < password_index else -1,
            -abs(password_index - item[0]),
        ),
        reverse=True,
    )[0]


def _is_username_candidate(attrs: dict[str, str]) -> bool:
    input_type = attrs.get("type", "").lower()
    if input_type in _IGNORED_FIELD_TYPES or input_type not in _TEXT_FIELD_TYPES:
        return False
    autocomplete = attrs.get("autocomplete", "").lower()
    haystack = _searchable_attrs(attrs)
    return (
        autocomplete in _USERNAME_AUTOCOMPLETE_VALUES
        or input_type == "email"
        or any(hint in haystack for hint in _USERNAME_HINTS)
    )


def _username_score(attrs: dict[str, str]) -> int:
    score = 0
    autocomplete = attrs.get("autocomplete", "").lower()
    input_type = attrs.get("type", "").lower()
    haystack = _searchable_attrs(attrs)
    if autocomplete == "username":
        score += 50
    if autocomplete == "email":
        score += 40
    if input_type == "email":
        score += 30
    for hint in _USERNAME_HINTS:
        if hint in haystack:
            score += 10
    return score


def _field_from_attrs(attrs: dict[str, str], *, fallback_index: int) -> LoginField:
    field_id = attrs.get("id") or None
    name = attrs.get("name") or None
    autocomplete = attrs.get("autocomplete") or None
    return LoginField(
        selector=_selector_for_attrs(attrs, fallback_index=fallback_index),
        input_type=attrs.get("type", "text") or "text",
        name=name,
        field_id=field_id,
        autocomplete=autocomplete,
    )


def _selector_for_attrs(attrs: dict[str, str], *, fallback_index: int) -> str:
    field_id = attrs.get("id")
    if field_id:
        return f"#{_css_escape(field_id)}"
    name = attrs.get("name")
    if name:
        return f"input[name='{_quote_attr(name)}']"
    input_type = attrs.get("type")
    if input_type:
        return f"input[type='{_quote_attr(input_type)}']:nth-of-type({fallback_index + 1})"
    return f"input:nth-of-type({fallback_index + 1})"


def _origin_from_url(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return url
    return f"{parsed.scheme}://{parsed.netloc}"


def _searchable_attrs(attrs: dict[str, str]) -> str:
    values = [
        attrs.get("autocomplete", ""),
        attrs.get("id", ""),
        attrs.get("name", ""),
        attrs.get("placeholder", ""),
        attrs.get("aria-label", ""),
    ]
    return " ".join(values).lower()


def _quote_attr(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _css_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(" ", "\\ ")

"""Tests for the local login vault helper detector."""

from pathlib import Path

from foldfoundry.vault.detect import detect_login_forms, format_login_candidates

FIXTURES = Path(__file__).parent / "fixtures"


def test_detect_login_form_on_dummy_site_fixture() -> None:
    html = (FIXTURES / "dummy_login_site.html").read_text(encoding="utf-8")

    candidates = detect_login_forms(html, url="https://dummy.test/login")

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.origin == "https://dummy.test"
    assert candidate.form_index == 0
    assert candidate.username is not None
    assert candidate.username.selector == "#login-email"
    assert candidate.password.selector == "#login-password"


def test_detect_login_form_without_site_specific_names() -> None:
    html = """
    <form>
      <input autocomplete="username">
      <input autocomplete="current-password" type="password">
    </form>
    """

    candidates = detect_login_forms(html, url="https://example.test/sign-in")

    assert len(candidates) == 1
    assert candidates[0].username is not None
    assert candidates[0].username.selector == "input:nth-of-type(1)"
    assert candidates[0].password.selector == "input[type='password']:nth-of-type(2)"


def test_format_login_candidates_is_deterministic() -> None:
    html = (FIXTURES / "dummy_login_site.html").read_text(encoding="utf-8")

    output = format_login_candidates(detect_login_forms(html, url="https://dummy.test/login"))

    assert output == "\n".join(
        [
            "1. https://dummy.test form[0]",
            "   username: #login-email",
            "   password: #login-password",
        ]
    )


def test_detect_login_form_reports_missing_username() -> None:
    candidates = detect_login_forms(
        "<form><input type='password' id='password'></form>",
        url="https://dummy.test/login",
    )

    assert len(candidates) == 1
    assert candidates[0].username is None
    assert candidates[0].password.selector == "#password"

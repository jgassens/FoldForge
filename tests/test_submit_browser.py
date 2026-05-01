"""Tests for AlphaFold Server submit session preparation and orchestration."""

import json
from pathlib import Path

import pytest

from foldfoundry.browser.submit import (
    AUTH_READY_POLL_SECONDS,
    AUTH_READY_TIMEOUT_SECONDS,
    PlaywrightSubmitAutomation,
    SubmitPageState,
    SubmitSession,
    _filename_from_content_disposition,
    _reports_job_failure,
    append_submit_event,
    prepare_submit_json_session,
    prepare_submit_session,
    run_submit_session,
)
from foldfoundry.errors import BrowserLaunchError, ExportError
from foldfoundry.io.yaml_io import load_fold_spec

FIXTURES = Path(__file__).parent / "fixtures"


class FakeProcess:
    def __init__(self, polls: list[int | None] | None = None) -> None:
        self._polls = polls or [None]

    def poll(self) -> int | None:
        if len(self._polls) > 1:
            return self._polls.pop(0)
        return self._polls[0]


class FakeAutomation:
    def __init__(
        self,
        *,
        failed_connects: int = 0,
        login_required: bool | list[bool] = True,
    ) -> None:
        self.failed_connects = failed_connects
        self.login_required = (
            list(login_required) if isinstance(login_required, list) else [login_required]
        )
        self.calls: list[str] = []
        self.uploaded_paths: list[Path] = []
        self.closed = False

    def connect(self, endpoint: str) -> None:
        self.calls.append(f"connect:{endpoint}")
        if self.failed_connects > 0:
            self.failed_connects -= 1
            raise BrowserLaunchError("CDP not ready")

    def manual_login_required(self) -> bool:
        self.calls.append("manual_login_required")
        if len(self.login_required) > 1:
            return self.login_required.pop(0)
        return self.login_required[0]

    def wait_until_upload_ready(
        self,
        *,
        timeout_seconds: float = 30.0 * 60.0,
        poll_seconds: float = AUTH_READY_POLL_SECONDS,
    ) -> None:
        self.calls.append(f"wait_until_upload_ready:{timeout_seconds}:{poll_seconds}")

    def upload_json(self, json_path: Path) -> None:
        self.uploaded_paths.append(json_path)
        self.calls.append(f"upload:{json_path.name}")

    def submit(self) -> None:
        self.calls.append("submit")

    def poll_until_done(self, interval_seconds: float, timeout_seconds: float) -> str:
        self.calls.append(f"poll:{interval_seconds}:{timeout_seconds}")
        return "download_ready"

    def download_zip(self, out_dir: Path) -> Path:
        self.calls.append(f"download:{out_dir.name}")
        zip_path = out_dir / "results.zip"
        zip_path.write_bytes(b"zip")
        return zip_path

    def close(self) -> None:
        self.closed = True


def test_prepare_submit_session_writes_upload_command_and_events(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    profile_dir = tmp_path / "profile"

    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        carbonyl="/usr/local/bin/carbonyl",
        cdp_port=9333,
        timeout_hours=0.5,
        profile_dir=profile_dir,
    )

    upload = json.loads(session.upload_json.read_text(encoding="utf-8"))
    events = session.events_jsonl.read_text(encoding="utf-8")

    assert upload[0]["dialect"] == "alphafoldserver"
    assert session.cdp_endpoint == "http://127.0.0.1:9333"
    assert session.timeout_seconds == 1800
    assert session.downloads_dir.is_dir()
    assert profile_dir.is_dir()
    assert session.events_jsonl == tmp_path / "submit" / "events.jsonl"
    assert "--remote-debugging-port=9333" in session.carbonyl_command
    assert f"--user-data-dir={profile_dir}" in session.carbonyl_command
    assert session.carbonyl_command[-1] == "https://alphafoldserver.com"
    assert "submit_session_prepared" in events


def test_prepare_submit_session_can_target_chrome_connect_only(tmp_path: Path) -> None:
    """connect-only Chrome sessions still emit a browser command for the user to run."""
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    profile_dir = tmp_path / "chrome-profile"

    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        cdp_port=9444,
        profile_dir=profile_dir,
        profile_directory="Profile 1",
        connect_only=True,
    )

    assert session.browser == "chrome"
    assert session.cdp_endpoint == "http://127.0.0.1:9444"
    assert session.profile_dir == profile_dir
    assert session.profile_directory == "Profile 1"
    assert not session.launch_browser
    assert "--remote-debugging-port=9444" in session.browser_command
    assert f"--user-data-dir={profile_dir}" in session.browser_command
    assert "--profile-directory=Profile 1" in session.browser_command
    assert session.login_browser_command == []
    assert (
        session.login_prompt == "Use the normal Chrome window to reach the AlphaFold Server page. "
        "Log in to Google there if needed. When the Server page is open, quit Chrome fully "
        "and press Enter here..."
    )
    assert session.chrome_executable == (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    )


def test_prepare_submit_session_chrome_normal_mode_keeps_dry_run_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Normal Chrome mode keeps an equivalent command for dry-run diagnostics."""
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    submit_profile = tmp_path / "foldforge-chrome-profile"
    monkeypatch.setattr(
        "foldfoundry.browser.submit.default_chrome_submit_profile_dir",
        lambda: submit_profile,
    )
    monkeypatch.setattr(
        "foldfoundry.browser.submit.default_chrome_profile_directory",
        lambda profile_dir: "Profile 2",
    )

    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
    )

    assert session.browser == "chrome"
    assert session.launch_browser
    assert not session.login_uses_system_profile
    assert session.profile_dir == submit_profile
    assert session.profile_directory == "Profile 2"
    assert "--remote-debugging-port=9222" in session.browser_command
    assert f"--user-data-dir={session.profile_dir}" in session.browser_command
    assert "--profile-directory=Profile 2" in session.browser_command
    assert "--remote-debugging-port" not in " ".join(session.login_browser_command)
    assert f"--user-data-dir={submit_profile}" in session.login_browser_command
    assert "--profile-directory=Profile 2" in session.login_browser_command
    assert session.chrome_executable is None  # Chrome helper resolves the default binary.


def test_prepare_submit_session_rejects_normal_chrome_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    system_profile = tmp_path / "system-chrome"
    monkeypatch.setattr(
        "foldfoundry.browser.submit.default_chrome_profile_dir",
        lambda: system_profile,
    )

    with pytest.raises(ExportError, match="normal system profile"):
        prepare_submit_session(
            spec,
            source_job=FIXTURES / "simple_protein.yaml",
            output_dir=tmp_path / "submit",
            browser="chrome",
            profile_dir=system_profile,
        )


def test_prepare_submit_session_chrome_explicit_profile_uses_it_for_login(
    tmp_path: Path,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    profile_dir = tmp_path / "chrome-profile"

    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=profile_dir,
    )

    assert not session.login_uses_system_profile
    assert session.profile_dir == profile_dir
    assert f"--user-data-dir={profile_dir}" in session.login_browser_command


def test_run_submit_session_chrome_uses_normal_login_before_automation(
    tmp_path: Path,
) -> None:
    """Chrome login happens before any Playwright-controlled Chrome launch."""
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=tmp_path / "chrome-profile",
    )
    call_order: list[str] = []

    class OrderTrackingAutomation(FakeAutomation):
        def connect(self, endpoint: str) -> None:
            call_order.append("connect")
            super().connect(endpoint)

        def manual_login_required(self) -> bool:
            call_order.append("login_check")
            return super().manual_login_required()

        def wait_until_upload_ready(
            self,
            *,
            timeout_seconds: float = 30.0 * 60.0,
            poll_seconds: float = AUTH_READY_POLL_SECONDS,
        ) -> None:
            call_order.append("wait_until_upload_ready")
            super().wait_until_upload_ready(
                timeout_seconds=timeout_seconds,
                poll_seconds=poll_seconds,
            )

    automation = OrderTrackingAutomation(login_required=False)

    result = run_submit_session(
        session,
        automation=automation,
        login_launcher=lambda command: call_order.append("normal_login_launch") or FakeProcess([0]),
        chrome_launcher=lambda command: (
            call_order.append("chrome_cdp_launch") or FakeProcess([None])
        ),
        input_func=lambda prompt: call_order.append("login_prompt") or "",
        notify_func=lambda prompt: call_order.append("login_notice"),
    )

    assert call_order[:4] == [
        "normal_login_launch",
        "login_prompt",
        "chrome_cdp_launch",
        "connect",
    ]
    assert "login_check" in call_order
    assert "wait_until_upload_ready" not in call_order
    assert automation.uploaded_paths == [session.upload_json.resolve()]
    assert result.downloaded_zip is not None
    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "normal_chrome_login_started" in events
    assert "authenticated_chrome_ready" in events
    assert "upload_json_ready" in events


def test_run_submit_session_chrome_waits_after_normal_login_if_upload_is_not_ready(
    tmp_path: Path,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=tmp_path / "chrome-profile",
    )
    automation = FakeAutomation(login_required=True)

    run_submit_session(
        session,
        automation=automation,
        login_launcher=lambda command: FakeProcess([0]),
        chrome_launcher=lambda command: FakeProcess([None]),
        input_func=lambda prompt: "",
        notify_func=lambda prompt: None,
    )

    assert "wait_until_upload_ready:60.0" in " ".join(automation.calls)
    assert automation.uploaded_paths == [session.upload_json.resolve()]


def test_run_submit_session_chrome_uses_absolute_upload_path_after_login(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=Path("submit"),
        browser="chrome",
        profile_dir=Path("chrome-profile"),
    )
    automation = FakeAutomation(login_required=False)

    result = run_submit_session(
        session,
        automation=automation,
        login_launcher=lambda command: FakeProcess([0]),
        chrome_launcher=lambda command: FakeProcess([None]),
        input_func=lambda prompt: "",
        notify_func=lambda prompt: None,
    )

    assert session.upload_json == tmp_path / "submit" / "alphafold_server.json"
    assert automation.uploaded_paths == [tmp_path / "submit" / "alphafold_server.json"]
    assert result.upload_json == tmp_path / "submit" / "alphafold_server.json"


def test_run_submit_session_chrome_always_uses_normal_window_before_automation(
    tmp_path: Path,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=tmp_path / "chrome-profile",
    )
    prompts: list[str] = []

    result = run_submit_session(
        session,
        automation=FakeAutomation(login_required=False),
        login_launcher=lambda command: FakeProcess([0]),
        chrome_launcher=lambda command: FakeProcess([None]),
        input_func=lambda prompt: prompts.append(prompt) or "",
        notify_func=lambda prompt: prompts.append(prompt),
    )

    assert prompts == [session.login_prompt]
    assert result.downloaded_zip is not None
    assert "manual_login_wait_skipped" in session.events_jsonl.read_text(encoding="utf-8")


def test_manual_login_required_when_upload_control_never_appears(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=tmp_path / "chrome-profile",
    )
    automation = PlaywrightSubmitAutomation(session)
    automation._page = _FakePage()
    monotonic_values = iter(
        [
            0.0,
            1.0,
            AUTH_READY_TIMEOUT_SECONDS + AUTH_READY_POLL_SECONDS,
        ]
    )
    monkeypatch.setattr("foldfoundry.browser.submit.time.monotonic", lambda: next(monotonic_values))
    monkeypatch.setattr("foldfoundry.browser.submit.time.sleep", lambda seconds: None)
    monkeypatch.setattr(automation, "_has_enabled_control_passive", lambda names: False)
    monkeypatch.setattr(automation, "_page_text", lambda page: "AlphaFold Server")

    assert automation.manual_login_required()
    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "manual_login_required" in events
    assert "upload_control_not_ready" in events


def test_manual_login_required_prefers_sign_in_text_over_upload_control(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=tmp_path / "chrome-profile",
    )
    automation = PlaywrightSubmitAutomation(session)
    automation._page = _FakePage()
    monkeypatch.setattr(automation, "_has_enabled_control_passive", lambda names: True)
    monkeypatch.setattr(automation, "_page_text", lambda page: "Sign in with Google")

    assert automation.manual_login_required()
    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "manual_login_required" in events
    assert "sign_in_text" in events


def test_manual_login_required_ignores_upload_json_faq_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=tmp_path / "chrome-profile",
    )
    automation = PlaywrightSubmitAutomation(session)
    automation._page = _FakePage()
    monotonic_values = iter(
        [
            0.0,
            1.0,
            AUTH_READY_TIMEOUT_SECONDS + AUTH_READY_POLL_SECONDS,
        ]
    )
    monkeypatch.setattr("foldfoundry.browser.submit.time.monotonic", lambda: next(monotonic_values))
    monkeypatch.setattr("foldfoundry.browser.submit.time.sleep", lambda seconds: None)
    monkeypatch.setattr(automation, "_has_enabled_control_passive", lambda names: False)
    monkeypatch.setattr(
        automation,
        "_page_text",
        lambda page: "FAQ: importing draft jobs by uploading JSON files",
    )

    assert automation.manual_login_required()
    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "manual_login_required" in events
    assert "upload_control_not_ready" in events


def test_wait_until_upload_ready_polls_passive_page_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        browser="chrome",
        profile_dir=tmp_path / "chrome-profile",
    )
    automation = PlaywrightSubmitAutomation(session)
    automation._page = _FakePage()
    states = iter(
        [
            SubmitPageState("login_required", "login_url", "https://accounts.google.com"),
            SubmitPageState("loading", "upload_control_not_ready", "https://alphafoldserver.com"),
            SubmitPageState("upload_ready", "upload_control_ready", "https://alphafoldserver.com"),
        ]
    )
    monkeypatch.setattr(automation, "_submit_page_state", lambda page: next(states))
    monkeypatch.setattr("foldfoundry.browser.submit.time.sleep", lambda seconds: None)
    monotonic_values = iter([0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    monkeypatch.setattr("foldfoundry.browser.submit.time.monotonic", lambda: next(monotonic_values))

    automation.wait_until_upload_ready(timeout_seconds=10.0, poll_seconds=0.1)

    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "submit_page_waiting" in events
    assert "submit_page_ready" in events


def test_prepare_submit_json_session_copies_upload_json(tmp_path: Path) -> None:
    source = tmp_path / "input.json"
    source.write_text(
        json.dumps(
            [
                {
                    "name": "json_job",
                    "modelSeeds": ["1"],
                    "sequences": [{"proteinChain": {"sequence": "MKT", "count": 1}}],
                    "dialect": "alphafoldserver",
                    "version": 1,
                }
            ]
        ),
        encoding="utf-8",
    )

    session = prepare_submit_json_session(
        source,
        output_dir=tmp_path / "submit",
        browser="chrome",
        chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        profile_dir=tmp_path / "profile",
        force=True,
    )

    assert session.job_name == "json_job"
    assert session.browser == "chrome"
    assert json.loads(session.upload_json.read_text(encoding="utf-8"))[0]["name"] == "json_job"
    assert "submit_json_session_prepared" in session.events_jsonl.read_text(encoding="utf-8")


def test_prepare_submit_json_session_rejects_wrong_dialect(tmp_path: Path) -> None:
    source = tmp_path / "input.json"
    source.write_text(
        json.dumps([{"name": "bad", "sequences": [], "dialect": "alphafold3"}]),
        encoding="utf-8",
    )

    with pytest.raises(ExportError, match="alphafoldserver"):
        prepare_submit_json_session(source, output_dir=tmp_path / "submit")


def test_prepare_submit_session_rejects_existing_events_without_force(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    out_dir = tmp_path / "submit"
    prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=out_dir,
        profile_dir=tmp_path / "profile",
    )

    with pytest.raises(ExportError, match="pass --force"):
        prepare_submit_session(
            spec,
            source_job=FIXTURES / "simple_protein.yaml",
            output_dir=out_dir,
            profile_dir=tmp_path / "profile",
        )


def test_prepare_submit_session_force_resets_event_log(tmp_path: Path) -> None:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    out_dir = tmp_path / "submit"
    session = prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=out_dir,
        profile_dir=tmp_path / "profile",
    )
    append_submit_event(session, "stale_event", {})

    prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=out_dir,
        profile_dir=tmp_path / "profile",
        force=True,
    )

    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "stale_event" not in events
    assert "submit_session_prepared" in events


def test_run_submit_session_retries_cdp_and_runs_automation(tmp_path: Path) -> None:
    session = _prepared_session(tmp_path)
    automation = FakeAutomation(failed_connects=2)
    prompts: list[str] = []
    sleeps: list[float] = []

    result = run_submit_session(
        session,
        automation=automation,
        launcher=lambda command: FakeProcess(),
        input_func=lambda prompt: prompts.append(prompt) or "",
        sleep_func=sleeps.append,
        cdp_attempts=4,
        cdp_delay_seconds=0.25,
    )

    assert result.downloaded_zip == session.output_dir / "results.zip"
    assert prompts == ["Log in to Google in the Carbonyl window, then press Enter to continue..."]
    assert sleeps == [0.25, 0.25]
    assert automation.calls == [
        "connect:http://127.0.0.1:9222",
        "connect:http://127.0.0.1:9222",
        "connect:http://127.0.0.1:9222",
        "upload:alphafold_server.json",
        "submit",
        "poll:30.0:28800.0",
        "download:submit",
    ]
    assert automation.closed
    events = session.events_jsonl.read_text(encoding="utf-8")
    assert "cdp_connect_retry" in events
    assert "submit_finished" in events


def test_run_submit_session_connect_only_skips_browser_launch(tmp_path: Path) -> None:
    session = prepare_submit_session(
        load_fold_spec(FIXTURES / "simple_protein.yaml"),
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        profile_dir=tmp_path / "profile",
        connect_only=True,
    )
    automation = FakeAutomation()
    prompts: list[str] = []

    result = run_submit_session(
        session,
        automation=automation,
        launcher=lambda command: pytest.fail("connect-only should not launch a browser"),
        input_func=lambda prompt: prompts.append(prompt) or "",
    )

    assert result.downloaded_zip == session.output_dir / "results.zip"
    assert prompts == []
    assert automation.calls[0] == "connect:http://127.0.0.1:9222"
    assert "browser_launch_skipped" in session.events_jsonl.read_text(encoding="utf-8")


def test_run_submit_session_fails_if_carbonyl_exits_before_login(tmp_path: Path) -> None:
    session = _prepared_session(tmp_path)
    automation = FakeAutomation()

    with pytest.raises(BrowserLaunchError, match="before login"):
        run_submit_session(
            session,
            automation=automation,
            launcher=lambda command: FakeProcess([9]),
        )

    assert automation.calls == []
    assert "browser_exited" in session.events_jsonl.read_text(encoding="utf-8")


def test_run_submit_session_fails_if_carbonyl_exits_after_login(tmp_path: Path) -> None:
    session = _prepared_session(tmp_path)
    automation = FakeAutomation()

    with pytest.raises(BrowserLaunchError, match="before CDP automation"):
        run_submit_session(
            session,
            automation=automation,
            launcher=lambda command: FakeProcess([None, 7]),
            input_func=lambda prompt: "",
        )

    assert automation.calls == []
    assert "browser_exited" in session.events_jsonl.read_text(encoding="utf-8")


def test_status_filter_labels_do_not_count_as_job_failure() -> None:
    assert not _reports_job_failure("Completed\nSaved draft\nIn progress\nerror\nFailed")
    assert _reports_job_failure("The submitted job failed during prediction")


def test_open_saved_draft_accepts_preview_or_confirm_controls(tmp_path: Path) -> None:
    session = _prepared_session(tmp_path)
    automation = PlaywrightSubmitAutomation(session)
    automation._page = _FakePage()
    waited_for: list[tuple[str, ...]] = []

    def fake_wait_for_enabled_control(
        names: tuple[str, ...],
        *,
        timeout_seconds: float,
    ) -> None:
        waited_for.append(names)

    automation._wait_for_enabled_control = fake_wait_for_enabled_control  # type: ignore[method-assign]

    automation._open_saved_draft()

    assert waited_for == [
        ("Continue and preview job", "Confirm and submit job", "Submit job", "Submit")
    ]
    assert "saved_draft_opened" in session.events_jsonl.read_text(encoding="utf-8")


def test_filename_from_content_disposition_handles_zip_name() -> None:
    assert (
        _filename_from_content_disposition('attachment; filename="toy_protein_results.zip"')
        == "toy_protein_results.zip"
    )


def _prepared_session(tmp_path: Path) -> SubmitSession:
    spec = load_fold_spec(FIXTURES / "simple_protein.yaml")
    return prepare_submit_session(
        spec,
        source_job=FIXTURES / "simple_protein.yaml",
        output_dir=tmp_path / "submit",
        profile_dir=tmp_path / "profile",
    )


class _FakePage:
    def __init__(self) -> None:
        self.url = "about:blank"

    def get_by_text(self, text: str) -> "_FakeLocator":
        return _FakeLocator(text)

    def goto(self, url: str, *, wait_until: str, timeout: int) -> None:
        self.url = url


class _FakeLocator:
    def __init__(self, text: str) -> None:
        self.text = text

    @property
    def first(self) -> "_FakeLocator":
        return self

    def click(self, *, timeout: int) -> None:
        return None

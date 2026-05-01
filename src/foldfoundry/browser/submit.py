"""AlphaFold Server submission automation through a CDP browser session."""

import json
import re
import shutil
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from playwright.sync_api import (
    Browser,
    Page,
    Playwright,
    sync_playwright,
)
from playwright.sync_api import (
    Error as PlaywrightError,
)
from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
)

from foldfoundry.backends.alphafold_server import (
    ALPHAFOLD_SERVER_URL,
    write_alphafold_server_json,
)
from foldfoundry.browser.carbonyl import (
    EVENTS_JSONL_NAME,
    UPLOAD_JSON_NAME,
    CarbonylProcess,
    build_submit_carbonyl_command,
    default_carbonyl_profile_dir,
    launch_submit_carbonyl_session,
)
from foldfoundry.browser.chrome import (
    CHROME_BROWSER_NAME,
    DEFAULT_CHROME_PROFILE_DIRECTORY,
    ChromeProcess,
    build_chrome_login_command,
    build_submit_chrome_command,
    default_chrome_executable,
    default_chrome_profile_dir,
    default_chrome_profile_directory,
    default_chrome_submit_profile_dir,
    launch_chrome_login_session,
)
from foldfoundry.errors import BrowserAutomationError, BrowserLaunchError, ExportError
from foldfoundry.models import FoldSpec

CARBONYL_BROWSER_NAME = "carbonyl"
MANUAL_SUBMIT_BROWSER_NAME = "manual"
SUBMIT_BROWSER_CHOICES = (CARBONYL_BROWSER_NAME, CHROME_BROWSER_NAME)
DEFAULT_CDP_PORT = 9222
DEFAULT_POLL_INTERVAL_SECONDS = 30.0
DEFAULT_SUBMIT_TIMEOUT_HOURS = 8.0
CDP_READY_ATTEMPTS = 10
CDP_READY_DELAY_SECONDS = 0.5
CDP_CONNECT_TIMEOUT_MS = 5_000.0
AUTH_READY_TIMEOUT_SECONDS = 10.0
AUTH_READY_POLL_SECONDS = 0.5
MANUAL_LOGIN_WAIT_TIMEOUT_SECONDS = 30.0 * 60.0
READY_STATE_EVENT_INTERVAL_SECONDS = 15.0

_UPLOAD_BUTTON_PATTERNS = ("Send JSON", "Upload JSON")
_CONTINUE_BUTTON_PATTERNS = ("Continue and preview job",)
_CONFIRM_BUTTON_PATTERNS = ("Confirm and submit job", "Submit job", "Submit")
_POST_DRAFT_BUTTON_PATTERNS = (*_CONTINUE_BUTTON_PATTERNS, *_CONFIRM_BUTTON_PATTERNS)
_DOWNLOAD_BUTTON_PATTERNS = (
    "Download results",
    "Download result",
    "Download ZIP",
    "Download zip",
    "Download",
)
_LOGIN_TEXT_PATTERNS = (
    "sign in",
    "sign-in",
    "log in",
    "login",
    "continue with google",
)
_PASSIVE_CONTROL_CHECK_SCRIPT = """
names => {
  const expected = names.map(name => String(name).toLowerCase());
  const selector = [
    "button",
    "a",
    "[role='button']",
    "input[type='button']",
    "input[type='submit']",
  ].join(", ");
  const candidates = Array.from(document.querySelectorAll(selector));
  const isVisible = element => {
    const style = window.getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return (
      style.display !== "none" &&
      style.visibility !== "hidden" &&
      rect.width > 0 &&
      rect.height > 0
    );
  };
  const isEnabled = element => {
    return !element.disabled && element.getAttribute("aria-disabled") !== "true";
  };
  const labelFor = element => {
    return [
      element.innerText,
      element.textContent,
      element.getAttribute("aria-label"),
      element.getAttribute("title"),
      element.getAttribute("value"),
    ].filter(Boolean).join(" ").toLowerCase();
  };
  return candidates.some(element => {
    if (!isVisible(element) || !isEnabled(element)) {
      return false;
    }
    const label = labelFor(element);
    return expected.some(name => label.includes(name));
  });
}
"""
SubmitPageStatus = Literal["login_required", "upload_ready", "loading"]


@dataclass(frozen=True, slots=True)
class SubmitPageState:
    """Passive observation of the visible AlphaFold Server page."""

    status: SubmitPageStatus
    reason: str
    url: str


@dataclass(frozen=True, slots=True)
class SubmitSession:
    """Prepared local state for an explicit AlphaFold Server submit command."""

    output_dir: Path
    job_name: str
    upload_json: Path
    events_jsonl: Path
    downloads_dir: Path
    profile_dir: Path
    profile_directory: str
    browser: str
    url: str
    cdp_port: int
    cdp_endpoint: str
    timeout_seconds: float
    poll_interval_seconds: float
    browser_command: list[str]
    login_browser_command: list[str]
    login_prompt: str
    login_uses_system_profile: bool = False
    launch_browser: bool = True
    chrome_executable: str | None = None
    """Custom Chrome binary; ``None`` lets the Chrome helper locate the installed Chrome."""

    @property
    def carbonyl_command(self) -> list[str]:
        """Backward-compatible access to the submit browser command."""
        return self.browser_command


@dataclass(frozen=True, slots=True)
class SubmitResult:
    """Result metadata from a completed submit automation run."""

    output_dir: Path
    upload_json: Path
    events_jsonl: Path
    downloaded_zip: Path | None
    final_status: str


@dataclass(frozen=True, slots=True)
class ExistingBrowserProcess:
    """Process sentinel for connect-only submit sessions."""

    def poll(self) -> int | None:
        """Existing browser sessions are not owned by FoldForge."""
        return None


class SubmitAutomation(Protocol):
    """Browser automation operations used after the user manually authenticates."""

    def connect(self, endpoint: str) -> None:
        """Connect to the existing browser CDP endpoint."""
        ...

    def manual_login_required(self) -> bool:
        """Return True when the visible page is still waiting on manual login."""
        ...

    def wait_until_upload_ready(
        self,
        *,
        timeout_seconds: float = MANUAL_LOGIN_WAIT_TIMEOUT_SECONDS,
        poll_seconds: float = AUTH_READY_POLL_SECONDS,
    ) -> None:
        """Wait until the visible page is ready for Upload JSON automation."""
        ...

    def upload_json(self, json_path: Path) -> None:
        """Upload a generated AlphaFold Server JSON file."""
        ...

    def submit(self) -> None:
        """Submit the visible AlphaFold Server job draft."""
        ...

    def poll_until_done(self, interval_seconds: float, timeout_seconds: float) -> str:
        """Poll the visible page until results are downloadable."""
        ...

    def download_zip(self, out_dir: Path) -> Path:
        """Download or collect the results ZIP into the output directory."""
        ...


class PlaywrightSubmitAutomation:
    """Playwright CDP implementation of AlphaFold Server submit automation."""

    def __init__(self, session: SubmitSession, *, force: bool = False) -> None:
        self._session = session
        self._force = force
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None
        self._known_zips = _snapshot_zips([session.output_dir, session.downloads_dir])

    def connect(self, endpoint: str) -> None:
        """Connect to a browser and select the AlphaFold Server page.

        FoldForge launches Chrome/Carbonyl outside Playwright so browser
        authentication stays in the normal browser process. Playwright only
        attaches to an already-running CDP endpoint for the visible upload flow.
        """
        self._playwright = sync_playwright().start()
        self._connect_over_cdp(endpoint)

    def _connect_over_cdp(self, endpoint: str) -> None:
        """Connect to an already-running browser over CDP."""
        assert self._playwright is not None
        try:
            self._browser = self._playwright.chromium.connect_over_cdp(
                endpoint,
                timeout=CDP_CONNECT_TIMEOUT_MS,
            )
            page = self._select_or_open_server_page()
        except PlaywrightError as exc:
            self.close()
            raise BrowserAutomationError(
                f"could not connect to browser CDP at {endpoint}: {exc}"
            ) from exc
        self._page = page
        append_submit_event(self._session, "cdp_connected", {"endpoint": endpoint, "url": page.url})

    def manual_login_required(self) -> bool:
        """Return True unless the AlphaFold upload controls are ready."""
        page = self._require_page()
        deadline = time.monotonic() + AUTH_READY_TIMEOUT_SECONDS
        state = SubmitPageState("loading", "initial_check", page.url)
        while time.monotonic() <= deadline:
            state = self._submit_page_state(page)
            if state.status == "login_required":
                append_submit_event(
                    self._session,
                    "manual_login_required",
                    {"reason": state.reason, "url": state.url},
                )
                return True
            if state.status == "upload_ready":
                append_submit_event(
                    self._session,
                    "manual_login_not_required",
                    {"reason": state.reason, "url": state.url},
                )
                return False

            time.sleep(AUTH_READY_POLL_SECONDS)

        append_submit_event(
            self._session,
            "manual_login_required",
            {"reason": state.reason, "url": state.url},
        )
        return True

    def wait_until_upload_ready(
        self,
        *,
        timeout_seconds: float = MANUAL_LOGIN_WAIT_TIMEOUT_SECONDS,
        poll_seconds: float = AUTH_READY_POLL_SECONDS,
    ) -> None:
        """Wait passively until the visible page is safe for upload automation."""
        page = self._require_page()
        deadline = time.monotonic() + timeout_seconds
        last_event_status: SubmitPageStatus | None = None
        last_event_time = 0.0
        last_state = SubmitPageState("loading", "initial_wait", page.url)
        while time.monotonic() <= deadline:
            state = self._submit_page_state(page)
            if state.status == "upload_ready":
                append_submit_event(
                    self._session,
                    "submit_page_ready",
                    {"reason": state.reason, "url": state.url},
                )
                return

            now = time.monotonic()
            if (
                state.status != last_event_status
                or now - last_event_time >= READY_STATE_EVENT_INTERVAL_SECONDS
            ):
                append_submit_event(
                    self._session,
                    "submit_page_waiting",
                    {"status": state.status, "reason": state.reason, "url": state.url},
                )
                last_event_status = state.status
                last_event_time = now
            last_state = state
            time.sleep(poll_seconds)

        raise BrowserAutomationError(
            "timed out waiting for Chrome to reach the AlphaFold Server Upload JSON page "
            f"after {timeout_seconds:.0f}s; last state was {last_state.status} "
            f"({last_state.reason}) at {last_state.url}"
        )

    def upload_json(self, json_path: Path) -> None:
        """Upload the generated JSON through the visible AlphaFold Server page."""
        page = self._require_page()
        self._raise_if_login_page(page)
        try:
            with page.expect_file_chooser(timeout=10_000) as chooser_info:
                self._click_named_control(_UPLOAD_BUTTON_PATTERNS)
            chooser_info.value.set_files(str(json_path))
            append_submit_event(self._session, "upload_json_selected", {"path": str(json_path)})
            self._wait_for_enabled_control(
                ("Submit job as draft", "Continue and preview job"),
                timeout_seconds=30.0,
            )
            return
        except (PlaywrightTimeoutError, PlaywrightError) as exc:
            append_submit_event(
                self._session,
                "upload_file_chooser_unavailable",
                {"error": str(exc)},
            )

        try:
            page.locator("input[type=file]").set_input_files(str(json_path), timeout=10_000)
        except PlaywrightError as exc:
            raise BrowserAutomationError(f"could not upload AlphaFold Server JSON: {exc}") from exc
        append_submit_event(self._session, "upload_json_selected", {"path": str(json_path)})
        self._wait_for_enabled_control(
            ("Submit job as draft", "Continue and preview job"),
            timeout_seconds=30.0,
        )

    def submit(self) -> None:
        """Click the visible AlphaFold Server submit control."""
        page = self._require_page()
        self._raise_if_login_page(page)
        if self._try_click_named_control(("Submit job as draft",), timeout_ms=30_000):
            append_submit_event(self._session, "draft_submit_clicked", {"url": page.url})
            self._open_saved_draft()

        if self._try_click_named_control(_CONTINUE_BUTTON_PATTERNS, timeout_ms=30_000):
            append_submit_event(self._session, "preview_clicked", {"url": page.url})
            self._wait_for_enabled_control(_CONFIRM_BUTTON_PATTERNS, timeout_seconds=30.0)

        self._click_named_control(_CONFIRM_BUTTON_PATTERNS)
        append_submit_event(self._session, "submit_clicked", {"url": page.url})

    def poll_until_done(self, interval_seconds: float, timeout_seconds: float) -> str:
        """Poll visible page text until a results download appears."""
        page = self._require_page()
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() <= deadline:
            self._raise_if_login_page(page)
            if self._find_new_zip() is not None or self._has_download_control():
                status = page.url or "download_ready"
                append_submit_event(self._session, "results_ready", {"status": status})
                return status
            if self._open_completed_result_if_available():
                continue

            body_text = self._page_text(page)
            if _reports_job_failure(body_text):
                raise BrowserAutomationError("AlphaFold Server page reports a failed job")

            append_submit_event(self._session, "poll_waiting", {"url": page.url})
            time.sleep(interval_seconds)

        raise BrowserAutomationError(
            f"timed out after {timeout_seconds:.0f}s waiting for AlphaFold Server results"
        )

    def download_zip(self, out_dir: Path) -> Path:
        """Download results or collect a ZIP produced outside Playwright's download hook."""
        existing_zip = self._find_new_zip()
        if existing_zip is not None:
            return self._move_zip(existing_zip, out_dir)

        page = self._require_page()
        try:
            with page.expect_download(timeout=30_000) as download_info:
                self._click_named_control(_DOWNLOAD_BUTTON_PATTERNS)
            download = download_info.value
            suggested = download.suggested_filename or "alphafold_server_results.zip"
            destination = self._destination_for_zip(out_dir / suggested)
            download.save_as(str(destination))
            append_submit_event(self._session, "results_zip_downloaded", {"path": str(destination)})
            return destination
        except (PlaywrightTimeoutError, PlaywrightError) as exc:
            append_submit_event(
                self._session,
                "download_event_unavailable",
                {"error": str(exc)},
            )

        fetched_zip = self._download_zip_from_visible_link(out_dir)
        if fetched_zip is not None:
            return fetched_zip

        deadline = time.monotonic() + 60.0
        while time.monotonic() <= deadline:
            fallback_zip = self._find_new_zip()
            if fallback_zip is not None:
                return self._move_zip(fallback_zip, out_dir)
            time.sleep(1.0)

        raise BrowserAutomationError("could not find a downloaded AlphaFold Server results ZIP")

    def close(self) -> None:
        """Stop the Playwright driver and close the attached browser if possible."""
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None

    def _select_or_open_server_page(self) -> Page:
        if self._browser is None:
            raise BrowserAutomationError("Playwright browser is not connected")

        for context in self._browser.contexts:
            for page in context.pages:
                if "alphafoldserver.com" in page.url:
                    append_submit_event(self._session, "server_page_selected", {"url": page.url})
                    return page

        context = (
            self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(self._session.url, wait_until="domcontentloaded", timeout=30_000)
        append_submit_event(self._session, "server_page_opened", {"url": page.url})
        return page

    def _require_page(self) -> Page:
        if self._page is None:
            raise BrowserAutomationError("CDP session is not connected to an AlphaFold Server page")
        return self._page

    def _click_named_control(self, names: Sequence[str]) -> None:
        if self._try_click_named_control(names, timeout_ms=10_000):
            return
        raise BrowserAutomationError(
            f"could not find a visible AlphaFold Server control matching {', '.join(names)}"
        )

    def _try_click_named_control(self, names: Sequence[str], *, timeout_ms: float) -> bool:
        page = self._require_page()
        for name in names:
            pattern = re.compile(re.escape(name), re.IGNORECASE)
            candidates = (
                page.get_by_role("button", name=pattern).first,
                page.get_by_role("link", name=pattern).first,
                page.get_by_text(pattern).first,
            )
            for candidate in candidates:
                try:
                    if not candidate.is_visible(timeout=1_000):
                        continue
                    if not candidate.is_enabled(timeout=1_000):
                        continue
                    candidate.click(timeout=timeout_ms)
                    append_submit_event(self._session, "control_clicked", {"name": name})
                    return True
                except PlaywrightError:
                    continue
        return False

    def _wait_for_enabled_control(
        self,
        names: Sequence[str],
        *,
        timeout_seconds: float,
    ) -> None:
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() <= deadline:
            if self._has_enabled_control(names):
                return
            time.sleep(0.5)
        raise BrowserAutomationError(
            f"timed out waiting for AlphaFold Server control matching {', '.join(names)}"
        )

    def _has_enabled_control(self, names: Sequence[str]) -> bool:
        page = self._require_page()
        for name in names:
            pattern = re.compile(re.escape(name), re.IGNORECASE)
            candidates = (
                page.get_by_role("button", name=pattern).first,
                page.get_by_role("link", name=pattern).first,
                page.get_by_text(pattern).first,
            )
            for candidate in candidates:
                try:
                    if candidate.is_visible(timeout=500) and candidate.is_enabled(timeout=500):
                        return True
                except PlaywrightError:
                    continue
        return False

    def _open_saved_draft(self) -> None:
        page = self._require_page()
        deadline = time.monotonic() + 30.0
        last_error: Exception | None = None
        while time.monotonic() <= deadline:
            try:
                page.get_by_text(self._session.job_name).first.click(timeout=5_000)
                append_submit_event(
                    self._session,
                    "saved_draft_opened",
                    {"job_name": self._session.job_name},
                )
                self._wait_for_enabled_control(
                    _POST_DRAFT_BUTTON_PATTERNS,
                    timeout_seconds=30.0,
                )
                return
            except PlaywrightError as exc:
                last_error = exc
                time.sleep(1.0)
        raise BrowserAutomationError(
            f"could not open saved AlphaFold Server draft for {self._session.job_name!r}"
        ) from last_error

    def _has_download_control(self) -> bool:
        page = self._require_page()
        for name in _DOWNLOAD_BUTTON_PATTERNS:
            pattern = re.compile(re.escape(name), re.IGNORECASE)
            for candidate in (
                page.get_by_role("button", name=pattern).first,
                page.get_by_role("link", name=pattern).first,
            ):
                try:
                    if candidate.is_visible(timeout=1_000):
                        return True
                except PlaywrightError:
                    continue
        return False

    def _open_completed_result_if_available(self) -> bool:
        page = self._require_page()
        rows = page.locator("tr.mat-mdc-row, tr[mat-row], [role=row]")
        for index in range(rows.count()):
            row = rows.nth(index)
            try:
                text = row.inner_text(timeout=500)
                if self._session.job_name not in text or "check_circle" not in text:
                    continue
                row.click(timeout=5_000)
                append_submit_event(
                    self._session,
                    "completed_result_opened",
                    {"job_name": self._session.job_name},
                )
                return True
            except PlaywrightError:
                continue
        return False

    def _download_zip_from_visible_link(self, out_dir: Path) -> Path | None:
        page = self._require_page()
        href = self._find_download_href()
        if href is None:
            return None

        url = str(page.evaluate("href => new URL(href, window.location.href).toString()", href))
        response = page.context.request.get(url, timeout=120_000)
        if not response.ok:
            raise BrowserAutomationError(
                f"AlphaFold Server download link returned HTTP {response.status}"
            )

        filename = _filename_from_content_disposition(response.headers.get("content-disposition"))
        if filename is None:
            filename = Path(url.split("?", 1)[0]).name or "alphafold_server_results.zip"
        if not filename.endswith(".zip"):
            filename = f"{filename}.zip"

        destination = self._destination_for_zip(out_dir / filename)
        try:
            destination.write_bytes(response.body())
        except OSError as exc:
            raise ExportError(f"{destination}: could not write results ZIP: {exc}") from exc
        append_submit_event(
            self._session,
            "results_zip_fetched",
            {"path": str(destination), "url": url},
        )
        return destination

    def _find_download_href(self) -> str | None:
        page = self._require_page()
        links = page.locator("a")
        for index in range(links.count()):
            link = links.nth(index)
            try:
                href = link.get_attribute("href", timeout=500)
                text = link.inner_text(timeout=500)
                if href is None:
                    continue
                if "download" in text.lower() or href.lower().endswith(".zip"):
                    return href
            except PlaywrightError:
                continue
        return None

    def _find_new_zip(self) -> Path | None:
        current = _snapshot_zips([self._session.output_dir, self._session.downloads_dir])
        new_zips = sorted(current - self._known_zips)
        return new_zips[0] if new_zips else None

    def _move_zip(self, zip_path: Path, out_dir: Path) -> Path:
        destination = self._destination_for_zip(out_dir / zip_path.name)
        if zip_path.resolve() == destination.resolve():
            append_submit_event(self._session, "results_zip_downloaded", {"path": str(destination)})
            return destination
        try:
            shutil.move(str(zip_path), str(destination))
        except OSError as exc:
            raise ExportError(f"{destination}: could not move results ZIP: {exc}") from exc
        append_submit_event(self._session, "results_zip_downloaded", {"path": str(destination)})
        return destination

    def _destination_for_zip(self, destination: Path) -> Path:
        if destination.exists() and not self._force:
            raise ExportError(f"{destination}: file exists; pass --force to overwrite")
        if destination.exists():
            destination.unlink()
        return destination

    def _raise_if_login_page(self, page: Page) -> None:
        state = self._submit_page_state(page)
        if state.status == "login_required":
            raise BrowserAutomationError(
                "AlphaFold Server is still showing a Google login page; "
                "log in manually before continuing"
            )

    def _submit_page_state(self, page: Page) -> SubmitPageState:
        """Classify page readiness without clicking, focusing, or scrolling."""
        if self._is_login_page(page):
            return SubmitPageState("login_required", "login_url", page.url)

        body_text = self._page_text(page).lower()
        if _looks_like_login_required_text(body_text):
            return SubmitPageState("login_required", "sign_in_text", page.url)

        if self._has_enabled_control_passive(_UPLOAD_BUTTON_PATTERNS):
            return SubmitPageState("upload_ready", "upload_control_ready", page.url)

        return SubmitPageState("loading", "upload_control_not_ready", page.url)

    def _is_login_page(self, page: Page) -> bool:
        url = page.url.lower()
        return "accounts.google.com" in url or "signin" in url

    def _has_enabled_control_passive(self, names: Sequence[str]) -> bool:
        page = self._require_page()
        try:
            return bool(page.evaluate(_PASSIVE_CONTROL_CHECK_SCRIPT, list(names)))
        except PlaywrightError:
            return False

    def _page_text(self, page: Page) -> str:
        try:
            return page.locator("body").inner_text(timeout=5_000)
        except PlaywrightError:
            return ""


def prepare_submit_session(
    spec: FoldSpec,
    *,
    source_job: Path,
    output_dir: Path | None = None,
    force: bool = False,
    browser: str = CARBONYL_BROWSER_NAME,
    carbonyl: str = "carbonyl",
    chrome: str | None = None,
    cdp_port: int = DEFAULT_CDP_PORT,
    timeout_hours: float = DEFAULT_SUBMIT_TIMEOUT_HOURS,
    poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
    profile_dir: Path | None = None,
    profile_directory: str = DEFAULT_CHROME_PROFILE_DIRECTORY,
    connect_only: bool = False,
) -> SubmitSession:
    """Create local artifacts and command metadata for `foldfoundry submit`."""
    normalized_browser = _validate_submit_options(
        browser=browser,
        cdp_port=cdp_port,
        timeout_hours=timeout_hours,
        poll_interval_seconds=poll_interval_seconds,
        profile_directory=profile_directory,
    )

    submit_dir = _resolved_path(output_dir or Path("runs") / spec.name / "submit")
    upload_json = submit_dir / UPLOAD_JSON_NAME
    events_jsonl = submit_dir / EVENTS_JSONL_NAME
    downloads_dir = submit_dir / "downloads"
    explicit_profile_dir = profile_dir is not None
    resolved_profile_dir = (
        _resolved_path(profile_dir)
        if profile_dir is not None
        else _default_profile_dir(normalized_browser)
    )
    resolved_profile_directory = _resolve_profile_directory(
        browser=normalized_browser,
        profile_dir=resolved_profile_dir,
        profile_directory=profile_directory,
        explicit_profile_dir=explicit_profile_dir,
    )
    _reject_normal_chrome_profile_for_cdp(
        browser=normalized_browser,
        profile_dir=resolved_profile_dir,
    )

    _prepare_submit_directories(
        submit_dir=submit_dir,
        downloads_dir=downloads_dir,
        profile_dir=resolved_profile_dir,
        events_jsonl=events_jsonl,
        force=force,
    )

    write_alphafold_server_json(spec, upload_json, force=force)
    endpoint = f"http://127.0.0.1:{cdp_port}"
    command = _build_submit_browser_command(
        browser=normalized_browser,
        carbonyl=carbonyl,
        chrome=chrome,
        cdp_port=cdp_port,
        profile_dir=resolved_profile_dir,
        profile_directory=resolved_profile_directory,
        connect_only=connect_only,
    )
    login_command = _build_login_browser_command(
        browser=normalized_browser,
        chrome=chrome,
        profile_dir=resolved_profile_dir if normalized_browser == CHROME_BROWSER_NAME else None,
        profile_directory=resolved_profile_directory,
        connect_only=connect_only,
    )
    session = SubmitSession(
        output_dir=submit_dir,
        job_name=spec.name,
        upload_json=upload_json,
        events_jsonl=events_jsonl,
        downloads_dir=downloads_dir,
        profile_dir=resolved_profile_dir,
        profile_directory=resolved_profile_directory,
        browser=normalized_browser,
        url=ALPHAFOLD_SERVER_URL.rstrip("/"),
        cdp_port=cdp_port,
        cdp_endpoint=endpoint,
        timeout_seconds=timeout_hours * 60 * 60,
        poll_interval_seconds=poll_interval_seconds,
        browser_command=command,
        login_browser_command=login_command,
        login_prompt=_login_prompt(normalized_browser),
        login_uses_system_profile=False,
        launch_browser=not connect_only,
        chrome_executable=chrome if normalized_browser == CHROME_BROWSER_NAME else None,
    )
    append_submit_event(
        session,
        "submit_session_prepared",
        {
            "browser": normalized_browser,
            "job_name": spec.name,
            "source_job": str(source_job),
            "upload_json": str(upload_json),
            "cdp_endpoint": endpoint,
            "profile_dir": str(resolved_profile_dir),
            "profile_directory": resolved_profile_directory,
            "launch_browser": session.launch_browser,
        },
    )
    return session


def prepare_manual_submit_session(
    spec: FoldSpec,
    *,
    source_job: Path,
    output_dir: Path | None = None,
    force: bool = False,
) -> SubmitSession:
    """Create local artifacts for manual AlphaFold Server upload."""
    default_output = output_dir is None
    submit_dir = _resolved_path(output_dir or default_manual_upload_dir())
    upload_json = submit_dir / (
        _manual_upload_json_name(spec.name) if default_output else UPLOAD_JSON_NAME
    )
    events_jsonl = submit_dir / EVENTS_JSONL_NAME

    _prepare_manual_submit_directory(
        submit_dir=submit_dir,
        events_jsonl=events_jsonl,
        force=force,
    )
    write_alphafold_server_json(spec, upload_json, force=force)

    session = _manual_submit_session(
        submit_dir=submit_dir,
        job_name=spec.name,
        upload_json=upload_json,
        events_jsonl=events_jsonl,
    )
    append_submit_event(
        session,
        "manual_submit_session_prepared",
        {
            "job_name": spec.name,
            "source_job": str(source_job),
            "upload_json": str(upload_json),
        },
    )
    return session


def prepare_submit_json_session(
    upload_json_source: Path,
    *,
    output_dir: Path | None = None,
    force: bool = False,
    browser: str = CARBONYL_BROWSER_NAME,
    carbonyl: str = "carbonyl",
    chrome: str | None = None,
    cdp_port: int = DEFAULT_CDP_PORT,
    timeout_hours: float = DEFAULT_SUBMIT_TIMEOUT_HOURS,
    poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
    profile_dir: Path | None = None,
    profile_directory: str = DEFAULT_CHROME_PROFILE_DIRECTORY,
    connect_only: bool = False,
) -> SubmitSession:
    """Create local artifacts for submitting an existing AlphaFold Server JSON file."""
    payload = _load_alphafold_server_upload_json(upload_json_source)
    job_name = _job_name_from_upload_json(payload, upload_json_source)
    normalized_browser = _validate_submit_options(
        browser=browser,
        cdp_port=cdp_port,
        timeout_hours=timeout_hours,
        poll_interval_seconds=poll_interval_seconds,
        profile_directory=profile_directory,
    )

    submit_dir = _resolved_path(output_dir or Path("runs") / job_name / "submit")
    upload_json = submit_dir / UPLOAD_JSON_NAME
    events_jsonl = submit_dir / EVENTS_JSONL_NAME
    downloads_dir = submit_dir / "downloads"
    explicit_profile_dir = profile_dir is not None
    resolved_profile_dir = (
        _resolved_path(profile_dir)
        if profile_dir is not None
        else _default_profile_dir(normalized_browser)
    )
    resolved_profile_directory = _resolve_profile_directory(
        browser=normalized_browser,
        profile_dir=resolved_profile_dir,
        profile_directory=profile_directory,
        explicit_profile_dir=explicit_profile_dir,
    )
    _reject_normal_chrome_profile_for_cdp(
        browser=normalized_browser,
        profile_dir=resolved_profile_dir,
    )

    _prepare_submit_directories(
        submit_dir=submit_dir,
        downloads_dir=downloads_dir,
        profile_dir=resolved_profile_dir,
        events_jsonl=events_jsonl,
        force=force,
    )

    _copy_upload_json(upload_json_source, upload_json, force=force)
    endpoint = f"http://127.0.0.1:{cdp_port}"
    command = _build_submit_browser_command(
        browser=normalized_browser,
        carbonyl=carbonyl,
        chrome=chrome,
        cdp_port=cdp_port,
        profile_dir=resolved_profile_dir,
        profile_directory=resolved_profile_directory,
        connect_only=connect_only,
    )
    login_command = _build_login_browser_command(
        browser=normalized_browser,
        chrome=chrome,
        profile_dir=resolved_profile_dir if normalized_browser == CHROME_BROWSER_NAME else None,
        profile_directory=resolved_profile_directory,
        connect_only=connect_only,
    )
    session = SubmitSession(
        output_dir=submit_dir,
        job_name=job_name,
        upload_json=upload_json,
        events_jsonl=events_jsonl,
        downloads_dir=downloads_dir,
        profile_dir=resolved_profile_dir,
        profile_directory=resolved_profile_directory,
        browser=normalized_browser,
        url=ALPHAFOLD_SERVER_URL.rstrip("/"),
        cdp_port=cdp_port,
        cdp_endpoint=endpoint,
        timeout_seconds=timeout_hours * 60 * 60,
        poll_interval_seconds=poll_interval_seconds,
        browser_command=command,
        login_browser_command=login_command,
        login_prompt=_login_prompt(normalized_browser),
        login_uses_system_profile=False,
        launch_browser=not connect_only,
        chrome_executable=chrome if normalized_browser == CHROME_BROWSER_NAME else None,
    )
    append_submit_event(
        session,
        "submit_json_session_prepared",
        {
            "browser": normalized_browser,
            "job_name": job_name,
            "source_json": str(upload_json_source),
            "upload_json": str(upload_json),
            "cdp_endpoint": endpoint,
            "profile_dir": str(resolved_profile_dir),
            "profile_directory": resolved_profile_directory,
            "launch_browser": session.launch_browser,
        },
    )
    return session


def prepare_manual_submit_json_session(
    upload_json_source: Path,
    *,
    output_dir: Path | None = None,
    force: bool = False,
) -> SubmitSession:
    """Create local artifacts for manually submitting an existing upload JSON."""
    payload = _load_alphafold_server_upload_json(upload_json_source)
    job_name = _job_name_from_upload_json(payload, upload_json_source)
    default_output = output_dir is None
    submit_dir = _resolved_path(output_dir or default_manual_upload_dir())
    upload_json = submit_dir / (
        _manual_upload_json_name(job_name) if default_output else UPLOAD_JSON_NAME
    )
    events_jsonl = submit_dir / EVENTS_JSONL_NAME

    _prepare_manual_submit_directory(
        submit_dir=submit_dir,
        events_jsonl=events_jsonl,
        force=force,
    )
    _copy_upload_json(upload_json_source, upload_json, force=force)

    session = _manual_submit_session(
        submit_dir=submit_dir,
        job_name=job_name,
        upload_json=upload_json,
        events_jsonl=events_jsonl,
    )
    append_submit_event(
        session,
        "manual_submit_json_session_prepared",
        {
            "job_name": job_name,
            "source_json": str(upload_json_source),
            "upload_json": str(upload_json),
        },
    )
    return session


def run_submit_session(
    session: SubmitSession,
    *,
    automation: SubmitAutomation,
    launcher: Callable[[Sequence[str]], CarbonylProcess] | None = None,
    login_launcher: Callable[[Sequence[str]], ChromeProcess] | None = None,
    chrome_launcher: Callable[[Sequence[str]], ChromeProcess] | None = None,
    input_func: Callable[[str], str] = input,
    notify_func: Callable[[str], None] | None = print,
    sleep_func: Callable[[float], None] = time.sleep,
    cdp_attempts: int = CDP_READY_ATTEMPTS,
    cdp_delay_seconds: float = CDP_READY_DELAY_SECONDS,
) -> SubmitResult:
    """Run the explicit post-login AlphaFold Server submission workflow.

    Chrome backend (non-connect-only)
    ----------------------------------
    FoldForge first opens a normal Chrome window without CDP/automation flags for
    user-operated Google sign-in. Only after the user closes that normal window
    does FoldForge launch native Chrome with CDP enabled against the same
    already-authenticated profile for visible AlphaFold Server upload automation.

    Carbonyl backend
    ----------------
    Carbonyl is launched as a subprocess (optionally in a new Terminal
    window on macOS), the user logs in manually, and Playwright then
    connects over CDP with automatic retries.

    Connect-only (any backend)
    --------------------------
    No browser is launched.  Playwright connects to a CDP endpoint that
    the user started independently.
    """
    if session.browser == CHROME_BROWSER_NAME and session.launch_browser:
        # Chrome: never let Playwright touch Google sign-in or own Chrome's
        # profile process. Use native Chrome for both stages, and attach over
        # CDP only after the user handoff is complete.
        _run_normal_chrome_login(
            session,
            login_launcher=login_launcher,
            input_func=input_func,
        )
        _launch_chrome_submit_browser(session, chrome_launcher=chrome_launcher)
        append_submit_event(
            session,
            "browser_launch_started",
            {"browser": session.browser, "command": session.browser_command},
        )
        _connect_with_retries(
            session,
            ExistingBrowserProcess(),
            automation,
            sleep_func=sleep_func,
            attempts=cdp_attempts,
            delay_seconds=cdp_delay_seconds,
        )
        _wait_for_authenticated_chrome_page(session, automation, notify_func=notify_func)
    elif session.launch_browser:
        # Carbonyl: subprocess launch then manual CDP connect.
        browser_launcher = launcher or _default_submit_browser_launcher(session)
        append_submit_event(
            session,
            "browser_launch_started",
            {"browser": session.browser, "command": session.browser_command},
        )
        process = browser_launcher(session.browser_command)
        _raise_if_process_exited(process, session, "before login")
        input_func(session.login_prompt)
        _raise_if_process_exited(process, session, "before CDP automation")
        _connect_with_retries(
            session,
            process,
            automation,
            sleep_func=sleep_func,
            attempts=cdp_attempts,
            delay_seconds=cdp_delay_seconds,
        )
    else:
        # connect-only: attach to an already-running browser over CDP.
        process = ExistingBrowserProcess()
        append_submit_event(
            session,
            "browser_launch_skipped",
            {"browser": session.browser, "cdp_endpoint": session.cdp_endpoint},
        )
        _connect_with_retries(
            session,
            process,
            automation,
            sleep_func=sleep_func,
            attempts=cdp_attempts,
            delay_seconds=cdp_delay_seconds,
        )
        if session.browser == CHROME_BROWSER_NAME:
            _wait_for_chrome_upload_ready(session, automation, notify_func=notify_func)

    upload_json = session.upload_json.resolve()
    if not upload_json.is_file():
        raise ExportError(f"{upload_json}: prepared AlphaFold Server JSON is missing")
    append_submit_event(session, "upload_json_ready", {"path": str(upload_json)})

    try:
        automation.upload_json(upload_json)
        automation.submit()
        status = automation.poll_until_done(
            session.poll_interval_seconds,
            session.timeout_seconds,
        )
        zip_path = automation.download_zip(session.output_dir)
    except Exception as exc:
        append_submit_event(session, "submit_failed", {"error": str(exc)})
        raise
    finally:
        _close_automation(automation)

    append_submit_event(
        session,
        "submit_finished",
        {"status": status, "downloaded_zip": str(zip_path)},
    )
    return SubmitResult(
        output_dir=session.output_dir,
        upload_json=session.upload_json,
        events_jsonl=session.events_jsonl,
        downloaded_zip=zip_path,
        final_status=status,
    )


def append_submit_event(session: SubmitSession, event: str, payload: dict[str, Any]) -> None:
    """Append one local submit automation event."""
    line = json.dumps(
        {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "event": event,
            **payload,
        },
        default=str,
        sort_keys=True,
    )
    try:
        with session.events_jsonl.open("a", encoding="utf-8") as handle:
            handle.write(f"{line}\n")
    except OSError as exc:
        raise ExportError(f"{session.events_jsonl}: could not write submit event: {exc}") from exc


def _connect_with_retries(
    session: SubmitSession,
    process: CarbonylProcess,
    automation: SubmitAutomation,
    *,
    sleep_func: Callable[[float], None],
    attempts: int,
    delay_seconds: float,
) -> None:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        _raise_if_process_exited(process, session, "before CDP connection")
        try:
            automation.connect(session.cdp_endpoint)
            append_submit_event(session, "cdp_ready", {"attempt": attempt})
            return
        except Exception as exc:
            last_error = exc
            append_submit_event(
                session,
                "cdp_connect_retry",
                {"attempt": attempt, "error": str(exc)},
            )
            if attempt < attempts:
                sleep_func(delay_seconds)
    raise BrowserLaunchError(
        f"could not connect to {_browser_display_name(session.browser)} CDP "
        f"at {session.cdp_endpoint} "
        f"after {attempts} attempts: {last_error}"
    )


def _raise_if_process_exited(
    process: CarbonylProcess,
    session: SubmitSession,
    phase: str,
) -> None:
    returncode = process.poll()
    if returncode is None:
        return
    append_submit_event(
        session,
        "browser_exited",
        {"browser": session.browser, "phase": phase, "returncode": returncode},
    )
    raise BrowserLaunchError(
        f"{_browser_display_name(session.browser)} exited {phase} with code {returncode}"
    )


def _snapshot_zips(directories: Sequence[Path]) -> set[Path]:
    zips: set[Path] = set()
    for directory in directories:
        if directory.is_dir():
            zips.update(path for path in directory.glob("*.zip") if path.is_file())
    return zips


def _reports_job_failure(body_text: str) -> bool:
    lower = body_text.lower()
    failure_patterns = (
        "job failed",
        "prediction failed",
        "submission failed",
        "upload failed",
        "failed to generate",
        "failed during",
        "there was an error",
        "encountered an error",
    )
    return any(pattern in lower for pattern in failure_patterns)


def _looks_like_login_required_text(body_text: str) -> bool:
    lower = body_text.lower()
    return any(pattern in lower for pattern in _LOGIN_TEXT_PATTERNS)


def _filename_from_content_disposition(header: str | None) -> str | None:
    if header is None:
        return None
    match = re.search(r'filename\\*?=(?:UTF-8\'\')?"?([^";]+)"?', header, re.IGNORECASE)
    if match is None:
        return None
    return Path(match.group(1)).name


def _write_text(path: Path, content: str) -> None:
    try:
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise ExportError(f"{path}: could not write submit artifact: {exc}") from exc


def _close_automation(automation: SubmitAutomation) -> None:
    close = getattr(automation, "close", None)
    if callable(close):
        close()


def _wait_for_authenticated_chrome_page(
    session: SubmitSession,
    automation: SubmitAutomation,
    *,
    notify_func: Callable[[str], None] | None,
) -> None:
    if not automation.manual_login_required():
        append_submit_event(
            session,
            "manual_login_wait_skipped",
            {"browser": session.browser},
        )
        append_submit_event(
            session,
            "authenticated_chrome_ready",
            {"browser": session.browser},
        )
        return

    if notify_func is not None:
        notify_func("FoldForge is checking the authenticated AlphaFold Server page...")
    automation.wait_until_upload_ready(timeout_seconds=60.0)
    append_submit_event(
        session,
        "authenticated_chrome_ready",
        {"browser": session.browser},
    )


def _run_normal_chrome_login(
    session: SubmitSession,
    *,
    login_launcher: Callable[[Sequence[str]], ChromeProcess] | None,
    input_func: Callable[[str], str],
) -> None:
    if not session.login_browser_command:
        raise BrowserLaunchError("Chrome login bootstrap command was not prepared")
    launcher = login_launcher or launch_chrome_login_session
    append_submit_event(
        session,
        "normal_chrome_login_started",
        {"command": session.login_browser_command},
    )
    process = launcher(session.login_browser_command)
    input_func(session.login_prompt)
    if process.poll() is None:
        append_submit_event(
            session,
            "normal_chrome_login_still_running",
            {"browser": session.browser},
        )
        raise BrowserLaunchError(
            "the normal Chrome login window is still running; "
            "close it, then rerun submit so FoldForge can reopen the same profile"
        )
    append_submit_event(
        session,
        "normal_chrome_login_completed",
        {"browser": session.browser},
    )


def _launch_chrome_submit_browser(
    session: SubmitSession,
    *,
    chrome_launcher: Callable[[Sequence[str]], ChromeProcess] | None,
) -> None:
    if not session.browser_command:
        raise BrowserLaunchError("Chrome submit browser command was not prepared")
    launcher = chrome_launcher or launch_chrome_login_session
    append_submit_event(
        session,
        "chrome_cdp_browser_started",
        {"command": session.browser_command},
    )
    launcher(session.browser_command)


def _wait_for_chrome_upload_ready(
    session: SubmitSession,
    automation: SubmitAutomation,
    *,
    notify_func: Callable[[str], None] | None,
) -> None:
    if not automation.manual_login_required():
        append_submit_event(
            session,
            "manual_login_wait_skipped",
            {"browser": session.browser},
        )
        return

    if notify_func is not None:
        notify_func(session.login_prompt)
    append_submit_event(
        session,
        "manual_login_wait_started",
        {"browser": session.browser},
    )
    automation.wait_until_upload_ready()
    append_submit_event(
        session,
        "manual_login_wait_completed",
        {"browser": session.browser},
    )


def _validate_submit_options(
    *,
    browser: str,
    cdp_port: int,
    timeout_hours: float,
    poll_interval_seconds: float,
    profile_directory: str,
) -> str:
    normalized_browser = browser.lower()
    if normalized_browser not in SUBMIT_BROWSER_CHOICES:
        allowed = ", ".join(SUBMIT_BROWSER_CHOICES)
        raise ExportError(f"submit --browser must be one of: {allowed}")
    if not 1 <= cdp_port <= 65535:
        raise ExportError("submit --port must be between 1 and 65535")
    if timeout_hours <= 0:
        raise ExportError("submit --timeout-hours must be greater than 0")
    if poll_interval_seconds <= 0:
        raise ExportError("submit poll interval must be greater than 0")
    if not profile_directory:
        raise ExportError("submit --profile-directory must not be empty")
    return normalized_browser


def _prepare_submit_directories(
    *,
    submit_dir: Path,
    downloads_dir: Path,
    profile_dir: Path,
    events_jsonl: Path,
    force: bool,
) -> None:
    if submit_dir.exists() and not submit_dir.is_dir():
        raise ExportError(f"{submit_dir}: submit output must be a directory")
    if downloads_dir.exists() and not downloads_dir.is_dir():
        raise ExportError(f"{downloads_dir}: downloads path must be a directory")
    if events_jsonl.exists() and not force:
        raise ExportError(f"{events_jsonl}: file exists; pass --force to overwrite")

    try:
        submit_dir.mkdir(parents=True, exist_ok=True)
        downloads_dir.mkdir(parents=True, exist_ok=True)
        profile_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ExportError(f"{submit_dir}: could not create submit session: {exc}") from exc

    if force and events_jsonl.exists():
        _write_text(events_jsonl, "")


def _prepare_manual_submit_directory(
    *,
    submit_dir: Path,
    events_jsonl: Path,
    force: bool,
) -> None:
    if submit_dir.exists() and not submit_dir.is_dir():
        raise ExportError(f"{submit_dir}: submit output must be a directory")
    if events_jsonl.exists() and not force:
        raise ExportError(f"{events_jsonl}: file exists; pass --force to overwrite")

    try:
        submit_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ExportError(f"{submit_dir}: could not create submit session: {exc}") from exc

    if force and events_jsonl.exists():
        _write_text(events_jsonl, "")


def default_manual_upload_dir() -> Path:
    """Return the default user-visible folder for manual server uploads."""
    return Path.home() / "Downloads"


def _manual_upload_json_name(job_name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", job_name).strip("._-")
    if not stem:
        stem = "alphafold_server"
    return f"{stem}.afserver.json"


def _manual_submit_session(
    *,
    submit_dir: Path,
    job_name: str,
    upload_json: Path,
    events_jsonl: Path,
) -> SubmitSession:
    return SubmitSession(
        output_dir=submit_dir,
        job_name=job_name,
        upload_json=upload_json,
        events_jsonl=events_jsonl,
        downloads_dir=submit_dir,
        profile_dir=submit_dir,
        profile_directory=DEFAULT_CHROME_PROFILE_DIRECTORY,
        browser=MANUAL_SUBMIT_BROWSER_NAME,
        url=ALPHAFOLD_SERVER_URL.rstrip("/"),
        cdp_port=0,
        cdp_endpoint="",
        timeout_seconds=0.0,
        poll_interval_seconds=0.0,
        browser_command=[],
        login_browser_command=[],
        login_prompt="",
        launch_browser=False,
    )


def _load_alphafold_server_upload_json(path: Path) -> Any:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ExportError(f"{path}: AlphaFold Server JSON file was not found") from exc
    except json.JSONDecodeError as exc:
        raise ExportError(f"{path}: invalid JSON: {exc}") from exc
    except OSError as exc:
        raise ExportError(f"{path}: could not read AlphaFold Server JSON: {exc}") from exc

    entries = _upload_json_entries(payload)
    if not entries:
        raise ExportError(f"{path}: AlphaFold Server JSON must contain at least one job")

    for entry in entries:
        dialect = entry.get("dialect")
        if dialect is not None and dialect != "alphafoldserver":
            raise ExportError(f"{path}: expected AlphaFold Server JSON dialect 'alphafoldserver'")
        if "sequences" not in entry:
            raise ExportError(f"{path}: AlphaFold Server JSON job is missing sequences")
    return payload


def _upload_json_entries(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        return [payload]
    if isinstance(payload, list):
        return [entry for entry in payload if isinstance(entry, dict)]
    return []


def _job_name_from_upload_json(payload: Any, source: Path) -> str:
    entries = _upload_json_entries(payload)
    if entries:
        name = entries[0].get("name")
        if isinstance(name, str) and name:
            return name
    return source.stem


def _copy_upload_json(source: Path, destination: Path, *, force: bool) -> None:
    try:
        same_file = source.resolve() == destination.resolve()
    except OSError:
        same_file = False

    if same_file:
        return
    if destination.exists() and not force:
        raise ExportError(f"{destination}: file exists; pass --force to overwrite")
    try:
        shutil.copyfile(source, destination)
    except OSError as exc:
        raise ExportError(f"{destination}: could not copy AlphaFold Server JSON: {exc}") from exc


def _resolved_path(path: Path) -> Path:
    return path.expanduser().resolve()


def _resolve_profile_directory(
    *,
    browser: str,
    profile_dir: Path,
    profile_directory: str,
    explicit_profile_dir: bool,
) -> str:
    if (
        browser == CHROME_BROWSER_NAME
        and not explicit_profile_dir
        and profile_directory == DEFAULT_CHROME_PROFILE_DIRECTORY
    ):
        return default_chrome_profile_directory(profile_dir)
    return profile_directory


def _default_profile_dir(browser: str) -> Path:
    if browser == CHROME_BROWSER_NAME:
        return default_chrome_submit_profile_dir()
    return default_carbonyl_profile_dir()


def _reject_normal_chrome_profile_for_cdp(*, browser: str, profile_dir: Path) -> None:
    if browser != CHROME_BROWSER_NAME:
        return
    try:
        normal_profile = default_chrome_profile_dir().expanduser().resolve()
    except OSError:
        normal_profile = default_chrome_profile_dir().expanduser()
    if profile_dir != normal_profile:
        return
    raise ExportError(
        "Chrome blocks remote debugging on the normal system profile, so FoldForge "
        "cannot upload or submit through that profile. Use the default FoldForge "
        "Chrome submit profile, or pass --profile with a separate Chrome user-data-dir "
        "and log in to AlphaFold Server there once."
    )


def _build_submit_browser_command(
    *,
    browser: str,
    carbonyl: str,
    chrome: str | None,
    cdp_port: int,
    profile_dir: Path,
    profile_directory: str,
    connect_only: bool = False,
) -> list[str]:
    if browser == CHROME_BROWSER_NAME:
        # Show the user an equivalent Chrome command for dry-run/connect-only
        # diagnostics. Normal Chrome mode launches this command directly.
        return build_submit_chrome_command(
            chrome or default_chrome_executable(),
            cdp_port=cdp_port,
            profile_dir=profile_dir,
            profile_directory=profile_directory,
        )
    return build_submit_carbonyl_command(
        carbonyl,
        cdp_port=cdp_port,
        profile_dir=profile_dir,
    )


def _build_login_browser_command(
    *,
    browser: str,
    chrome: str | None,
    profile_dir: Path | None,
    profile_directory: str,
    connect_only: bool,
) -> list[str]:
    if browser != CHROME_BROWSER_NAME or connect_only:
        return []
    return build_chrome_login_command(
        chrome or default_chrome_executable(),
        profile_dir=profile_dir,
        profile_directory=profile_directory,
        url=ALPHAFOLD_SERVER_URL.rstrip("/"),
    )


def _login_prompt(browser: str) -> str:
    if browser == CHROME_BROWSER_NAME:
        return (
            "Use the normal Chrome window to reach the AlphaFold Server page. "
            "Log in to Google there if needed. When the Server page is open, "
            "quit Chrome fully and press Enter here..."
        )
    return "Log in to Google in the Carbonyl window, then press Enter to continue..."


def _default_submit_browser_launcher(
    session: SubmitSession,
) -> Callable[[Sequence[str]], CarbonylProcess]:
    return _launch_submit_carbonyl_in_browser_terminal


def _launch_submit_carbonyl_in_browser_terminal(command: Sequence[str]) -> CarbonylProcess:
    return launch_submit_carbonyl_session(command, terminal_window=True)


def _browser_display_name(browser: str) -> str:
    if browser == CHROME_BROWSER_NAME:
        return "Chrome"
    return "Carbonyl"

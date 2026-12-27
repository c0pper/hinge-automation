"""Authenticated ntfy notification delivery with sanitized logging.

Configuration comes only from `HINGE_NTFY_URL` (environment variable or the
VM-local `~/.config/hinge-autoamation/ntfy.env` file). The URL, password, and
Basic auth header are never printed, logged, or passed as command-line
arguments.
"""

from __future__ import annotations

import argparse
import base64
import os
import re
import socket
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from hinge_auto import compatibility as compatibility_mod
from hinge_auto.login_detect import STAGES

DEFAULT_ENV_RELATIVE_PATH = Path(".config/hinge-autoamation/ntfy.env")
TITLE = "Hinge login required"
PRIORITY = "high"
TAGS = "warning,hinge"
USER_AGENT = "hinge-autoamation/0.1"
DEFAULT_TIMEOUT_SEC = 10.0
LOGIN_HELPER_COMMAND = "scripts/login_hinge_emulator.sh"
DEFAULT_DASHBOARD_URL = "https://hinge.lainchan.cc/"
SUMMARY_CLEAN_PRIORITY = "default"
SUMMARY_CLEAN_TAGS = "white_check_mark,hinge"
SUMMARY_FAILURE_PRIORITY = "high"
SUMMARY_FAILURE_TAGS = "warning,hinge"
_RUN_ID_RE = re.compile(r"^run-\d{8}-\d{6}-\d{6}$")


class NtfyConfigError(ValueError):
    """The ntfy URL or notification configuration is missing or invalid."""


class NtfyDeliveryError(RuntimeError):
    """The ntfy request failed; messages are sanitized and secret-free."""


@dataclass(frozen=True, repr=False)
class NtfyTarget:
    """Parsed ntfy endpoint; credentials live only inside the auth header."""

    endpoint: str
    topic: str
    auth_header: str

    def __repr__(self) -> str:
        return f"NtfyTarget(endpoint={self.endpoint!r}, topic={self.topic!r})"


@dataclass(frozen=True)
class NotificationMessage:
    """One sanitized notification payload."""

    title: str
    body: str
    priority: str
    tags: str
    click: str | None = None


@dataclass(frozen=True)
class RunSummary:
    """Sanitized facts about a finished live run for notification delivery."""

    stop_reason: str
    profiles_seen: int
    qualified: int
    skipped: int
    likes_sent: int
    clean: bool
    log_path: str | None = None
    run_id: str | None = None
    host: str | None = None
    compatibility_failures: tuple[str, ...] = ()


def _clean_hostname(host: str | None) -> str:
    value = socket.gethostname() if host is None else str(host)
    value = " ".join(value.split())
    return value[:120] or "unknown-host"


def _warning(message: str, warn: Callable[[str], None] | None) -> None:
    text = f"ntfy: {message}"
    if warn is not None:
        warn(text)
    else:
        print(text, file=sys.stderr)


def parse_ntfy_url(url: str) -> NtfyTarget:
    """Parse `ntfy://user:password@host[:port]/topic` into an HTTPS target."""
    if not isinstance(url, str) or not url.strip():
        raise NtfyConfigError("invalid HINGE_NTFY_URL")
    try:
        parts = urllib.parse.urlsplit(url.strip())
    except ValueError:
        raise NtfyConfigError("invalid HINGE_NTFY_URL") from None
    if parts.scheme.lower() != "ntfy":
        raise NtfyConfigError("invalid HINGE_NTFY_URL scheme")
    if parts.query or parts.fragment:
        raise NtfyConfigError("invalid HINGE_NTFY_URL")
    username = urllib.parse.unquote(parts.username or "")
    password = urllib.parse.unquote(parts.password or "")
    hostname = parts.hostname or ""
    if not username or not password or not hostname:
        raise NtfyConfigError("invalid HINGE_NTFY_URL")
    try:
        port = parts.port
    except ValueError:
        raise NtfyConfigError("invalid HINGE_NTFY_URL") from None
    if port is not None and not (1 <= port <= 65535):
        raise NtfyConfigError("invalid HINGE_NTFY_URL")
    path = parts.path
    if not path.startswith("/"):
        raise NtfyConfigError("invalid HINGE_NTFY_URL")
    topic = urllib.parse.unquote(path[1:])
    if (
        not topic
        or "/" in topic
        or any(character.isspace() for character in topic)
    ):
        raise NtfyConfigError("invalid HINGE_NTFY_URL")
    host_part = f"[{hostname}]" if ":" in hostname and not hostname.startswith("[") else hostname
    port_part = f":{port}" if port is not None else ""
    endpoint = f"https://{host_part}{port_part}/{topic}"
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return NtfyTarget(
        endpoint=endpoint,
        topic=topic,
        auth_header=f"Basic {token}",
    )


def validate_stage(stage: str) -> str:
    if not isinstance(stage, str) or stage not in STAGES:
        raise NtfyConfigError("unsupported login stage")
    return stage


def build_message(stage: str, *, host: str | None = None) -> str:
    """Build the sanitized notification body (stage/host only, no PII)."""
    validated = validate_stage(stage)
    hostname = _clean_hostname(host)
    return (
        f"Hinge login required (stage: {validated})\n"
        f"Host: {hostname}\n"
        "No likes were sent. Run "
        f"{LOGIN_HELPER_COMMAND} on the VM to sign in again."
    )


def normalize_dashboard_url(url: str) -> str:
    """Validate an HTTP(S) dashboard base URL and normalize its path."""
    if not isinstance(url, str) or not url.strip():
        raise NtfyConfigError("invalid dashboard URL")
    candidate = url.strip()
    if any(character.isspace() for character in candidate):
        raise NtfyConfigError("invalid dashboard URL")
    try:
        parts = urllib.parse.urlsplit(candidate)
    except ValueError:
        raise NtfyConfigError("invalid dashboard URL") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.hostname:
        raise NtfyConfigError("invalid dashboard URL")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise NtfyConfigError("invalid dashboard URL")
    try:
        port = parts.port
    except ValueError:
        raise NtfyConfigError("invalid dashboard URL") from None
    if port is not None and not (1 <= port <= 65535):
        raise NtfyConfigError("invalid dashboard URL")
    path = parts.path or "/"
    if not path.startswith("/"):
        path = f"/{path}"
    return urllib.parse.urlunsplit((scheme, parts.netloc, path, "", ""))


def load_dashboard_url(
    environ: Mapping[str, str] | None = None,
    path: str | os.PathLike[str] | None = None,
    *,
    warn: Callable[[str], None] | None = None,
) -> str:
    """Resolve the dashboard base URL from env/file with a safe default."""
    env = os.environ if environ is None else environ
    env_value = env.get("HINGE_DASHBOARD_URL")
    candidate: str | None = None
    if isinstance(env_value, str) and env_value.strip():
        candidate = env_value.strip()
    if candidate is None:
        file_value = _load_env_file(path).get("HINGE_DASHBOARD_URL")
        if file_value and file_value.strip():
            candidate = file_value.strip()
    if candidate is None:
        return DEFAULT_DASHBOARD_URL
    try:
        return normalize_dashboard_url(candidate)
    except NtfyConfigError:
        _warning(
            "invalid HINGE_DASHBOARD_URL; using the default dashboard URL",
            warn,
        )
        return DEFAULT_DASHBOARD_URL


def run_id_from_log_path(
    log_path: str | os.PathLike[str] | None,
) -> str | None:
    """Extract a run ID from an audit log path, or return None."""
    if not log_path or not isinstance(log_path, (str, os.PathLike)):
        return None
    path = Path(log_path)
    if path.suffix != ".jsonl":
        return None
    stem = path.stem
    if not _RUN_ID_RE.match(stem):
        return None
    return stem


def build_dashboard_link(
    dashboard_url: str = DEFAULT_DASHBOARD_URL,
    run_id: str | None = None,
) -> str:
    """Build the dashboard URL, optionally deep-linked to one run."""
    normalized = normalize_dashboard_url(dashboard_url)
    parts = urllib.parse.urlsplit(normalized)
    query = urllib.parse.urlencode({"run": run_id}) if run_id else ""
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, query, "")
    )


def _clean_stop_reason(stop_reason: Any) -> str:
    text = stop_reason if isinstance(stop_reason, str) else str(stop_reason or "")
    token = re.sub(r"[^A-Za-z0-9_-]+", "_", text.strip()).strip("_")
    return token[:64] or "unknown"


def _clean_count(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, number)


def _validate_dashboard_link(link: Any) -> str:
    if not isinstance(link, str) or not link.strip():
        raise NtfyConfigError("invalid dashboard link")
    candidate = link.strip()
    if any(character.isspace() for character in candidate):
        raise NtfyConfigError("invalid dashboard link")
    try:
        parts = urllib.parse.urlsplit(candidate)
    except ValueError:
        raise NtfyConfigError("invalid dashboard link") from None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise NtfyConfigError("invalid dashboard link")
    if parts.username or parts.password:
        raise NtfyConfigError("invalid dashboard link")
    return candidate


def build_summary_message(
    summary: RunSummary, *, dashboard_link: str
) -> NotificationMessage:
    """Build a sanitized end-of-run notification payload."""
    stop_reason = _clean_stop_reason(summary.stop_reason)
    profiles_seen = _clean_count(summary.profiles_seen)
    qualified = _clean_count(summary.qualified)
    skipped = _clean_count(summary.skipped)
    likes_sent = _clean_count(summary.likes_sent)
    hostname = _clean_hostname(summary.host)
    link = _validate_dashboard_link(dashboard_link)
    failures = compatibility_mod.normalize_failure_kinds(
        summary.compatibility_failures
    )

    if summary.clean:
        like_word = "like" if likes_sent == 1 else "likes"
        title = f"Hinge run complete: {likes_sent} {like_word} sent"
        priority = SUMMARY_CLEAN_PRIORITY
        tags = SUMMARY_CLEAN_TAGS
    else:
        title = f"Hinge run failed: {stop_reason}"
        priority = SUMMARY_FAILURE_PRIORITY
        tags = SUMMARY_FAILURE_TAGS

    lines = [
        "Hinge run finished",
        f"Stop reason: {stop_reason}",
        f"Profiles seen: {profiles_seen}",
        f"Qualified: {qualified}",
        f"Skipped: {skipped}",
        f"Likes sent: {likes_sent}",
    ]
    if failures:
        label = (
            "Compatibility failure"
            if len(failures) == 1
            else "Compatibility failures"
        )
        detail = compatibility_mod.format_failure_kinds(failures)
        lines.append(f"{label}: {detail}")
    lines.extend(
        (
            f"Host: {hostname}",
            f"Dashboard: {link}",
        )
    )
    body = "\n".join(lines)
    return NotificationMessage(
        title=title,
        body=body,
        priority=priority,
        tags=tags,
        click=link,
    )


def _load_env_file(
    path: str | os.PathLike[str] | None = None,
) -> dict[str, str]:
    target = (
        Path(path)
        if path is not None
        else Path.home() / DEFAULT_ENV_RELATIVE_PATH
    )
    try:
        info = os.lstat(target)
    except OSError:
        return {}
    if not stat.S_ISREG(info.st_mode):
        return {}
    if info.st_uid != os.getuid():
        return {}
    try:
        text = target.read_text(encoding="utf-8")
    except OSError:
        return {}

    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, separator, value = line.partition("=")
        if not separator:
            continue
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in ("'", '"')
        ):
            value = value[1:-1]
        if value.strip():
            values[key] = value.strip()
    return values


def load_ntfy_url(
    environ: Mapping[str, str] | None = None,
    path: str | os.PathLike[str] | None = None,
) -> str | None:
    """Read HINGE_NTFY_URL from the environment or a safe VM-local env file."""
    env = os.environ if environ is None else environ
    env_value = env.get("HINGE_NTFY_URL")
    if env_value and env_value.strip():
        return env_value.strip()
    return _load_env_file(path).get("HINGE_NTFY_URL")


def _build_request(
    target: NtfyTarget, message: NotificationMessage
) -> urllib.request.Request:
    headers = {
        "Authorization": target.auth_header,
        "Title": message.title,
        "Priority": message.priority,
        "Tags": message.tags,
        "User-Agent": USER_AGENT,
        "Content-Type": "text/plain; charset=utf-8",
    }
    if message.click:
        headers["Click"] = message.click
    return urllib.request.Request(
        target.endpoint,
        data=message.body.encode("utf-8"),
        method="POST",
        headers=headers,
    )


def build_request(
    target: NtfyTarget, stage: str, *, host: str | None = None
) -> urllib.request.Request:
    body = build_message(stage, host=host)
    return _build_request(
        target,
        NotificationMessage(
            title=TITLE,
            body=body,
            priority=PRIORITY,
            tags=TAGS,
        ),
    )


def build_summary_request(
    target: NtfyTarget,
    summary: RunSummary,
    *,
    dashboard_link: str,
) -> urllib.request.Request:
    message = build_summary_message(summary, dashboard_link=dashboard_link)
    return _build_request(target, message)


def _post_request(
    request: urllib.request.Request,
    *,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    opener: Callable[..., object] | None = None,
) -> None:
    open_url = opener or urllib.request.urlopen
    try:
        response = open_url(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        raise NtfyDeliveryError(f"ntfy HTTP error {exc.code}") from None
    except urllib.error.URLError as exc:
        if isinstance(getattr(exc, "reason", None), (TimeoutError, socket.timeout)):
            raise NtfyDeliveryError("ntfy request timed out") from None
        raise NtfyDeliveryError("ntfy network error") from None
    except (TimeoutError, socket.timeout):
        raise NtfyDeliveryError("ntfy request timed out") from None
    except OSError:
        raise NtfyDeliveryError("ntfy network error") from None
    except Exception:
        raise NtfyDeliveryError("ntfy delivery failed") from None
    status = getattr(response, "status", None)
    if status is None and hasattr(response, "getcode"):
        try:
            status = response.getcode()
        except Exception:
            status = None
    close = getattr(response, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass
    if isinstance(status, int) and not (200 <= status < 300):
        raise NtfyDeliveryError(f"ntfy HTTP error {status}")


def send_message(
    url: str,
    message: NotificationMessage,
    *,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    opener: Callable[..., object] | None = None,
) -> None:
    """Send one sanitized notification message via authenticated HTTPS POST."""
    target = parse_ntfy_url(url)
    request = _build_request(target, message)
    _post_request(request, timeout=timeout, opener=opener)


def send_notification(
    url: str,
    stage: str,
    *,
    host: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    opener: Callable[..., object] | None = None,
) -> None:
    """Send one login-required notification; raise sanitized errors."""
    validate_stage(stage)
    target = parse_ntfy_url(url)
    request = build_request(target, stage, host=host)
    _post_request(request, timeout=timeout, opener=opener)


def send_run_summary(
    summary: RunSummary,
    *,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    opener: Callable[..., object] | None = None,
    environ: Mapping[str, str] | None = None,
    env_path: str | os.PathLike[str] | None = None,
    warn: Callable[[str], None] | None = None,
) -> bool:
    """Best-effort end-of-run notification; never raises for delivery issues."""
    env = os.environ if environ is None else environ
    url = load_ntfy_url(env, env_path)
    if not url:
        _warning(
            "HINGE_NTFY_URL is not configured; run summary notification skipped",
            warn,
        )
        return False
    try:
        dashboard_url = load_dashboard_url(env, env_path, warn=warn)
        if isinstance(summary.run_id, str) and _RUN_ID_RE.match(summary.run_id):
            run_id = summary.run_id
        else:
            run_id = run_id_from_log_path(summary.log_path)
        dashboard_link = build_dashboard_link(dashboard_url, run_id)
        message = build_summary_message(
            summary, dashboard_link=dashboard_link
        )
        send_message(url, message, timeout=timeout, opener=opener)
    except (NtfyConfigError, NtfyDeliveryError) as exc:
        _warning(f"run summary notification failed ({exc})", warn)
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m hinge_auto.ntfy",
        description="Send a sanitized Hinge login-required notification via ntfy.",
    )
    parser.add_argument(
        "--stage",
        required=True,
        choices=STAGES,
        help="detected Hinge login stage",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2

    try:
        url = load_ntfy_url()
        if not url:
            print("ntfy: HINGE_NTFY_URL is not configured", file=sys.stderr)
            return 1
        send_notification(url, args.stage)
    except (NtfyConfigError, NtfyDeliveryError) as exc:
        print(f"ntfy: {exc}", file=sys.stderr)
        return 1
    print("ntfy: login-required notification sent")
    return 0

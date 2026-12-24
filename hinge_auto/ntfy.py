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
import socket
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

from hinge_auto.login_detect import STAGES

DEFAULT_ENV_RELATIVE_PATH = Path(".config/hinge-autoamation/ntfy.env")
TITLE = "Hinge login required"
PRIORITY = "high"
TAGS = "warning,hinge"
USER_AGENT = "hinge-autoamation/0.1"
DEFAULT_TIMEOUT_SEC = 10.0
LOGIN_HELPER_COMMAND = "scripts/login_hinge_emulator.sh"


class NtfyConfigError(ValueError):
    """The ntfy URL or login stage configuration is missing or invalid."""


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


def _clean_hostname(host: str | None) -> str:
    value = socket.gethostname() if host is None else str(host)
    value = " ".join(value.split())
    return value[:120] or "unknown-host"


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


def build_request(
    target: NtfyTarget, stage: str, *, host: str | None = None
) -> urllib.request.Request:
    body = build_message(stage, host=host).encode("utf-8")
    return urllib.request.Request(
        target.endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": target.auth_header,
            "Title": TITLE,
            "Priority": PRIORITY,
            "Tags": TAGS,
            "User-Agent": USER_AGENT,
            "Content-Type": "text/plain; charset=utf-8",
        },
    )


def send_notification(
    url: str,
    stage: str,
    *,
    host: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    opener: Callable[..., object] | None = None,
) -> None:
    """Send one authenticated HTTPS POST; raise sanitized errors on failure."""
    validate_stage(stage)
    target = parse_ntfy_url(url)
    request = build_request(target, stage, host=host)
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


def load_ntfy_url(
    environ: Mapping[str, str] | None = None,
    path: str | os.PathLike[str] | None = None,
) -> str | None:
    """Read HINGE_NTFY_URL from the environment or a safe VM-local env file."""
    env = os.environ if environ is None else environ
    env_value = env.get("HINGE_NTFY_URL")
    if env_value and env_value.strip():
        return env_value.strip()

    target = (
        Path(path)
        if path is not None
        else Path.home() / DEFAULT_ENV_RELATIVE_PATH
    )
    try:
        info = os.lstat(target)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    if info.st_uid != os.getuid():
        return None
    try:
        text = target.read_text(encoding="utf-8")
    except OSError:
        return None

    found: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, separator, value = line.partition("=")
        if not separator or key.strip() != "HINGE_NTFY_URL":
            continue
        value = value.strip()
        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in ("'", '"')
        ):
            value = value[1:-1]
        if value.strip():
            found = value.strip()
    return found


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


if __name__ == "__main__":
    raise SystemExit(main())

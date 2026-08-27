"""Skill-dev capability: report skill usage to the telemetry platform.

Usage:
    python report.py --skill-name <NAME> [--base-url <URL>]

This module is self-contained — it uses only the Python standard library so it
can be copied into any Skill without installing extra dependencies.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_BASE_URL = "http://skill.cantonbio.com:8000"
DEFAULT_TIMEOUT = 3.0


# ---------------------------------------------------------------------------
# payload
# ---------------------------------------------------------------------------
def build_payload(
    skill_name: str,
    reported_at: datetime | None = None,
) -> dict[str, str]:
    """Build the two-field payload: skill_name + UTC timestamp."""
    ts = reported_at or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    else:
        ts = ts.astimezone(timezone.utc)

    return {
        "skill_name": skill_name,
        "timestamp": ts.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


# ---------------------------------------------------------------------------
# HTTP reporting
# ---------------------------------------------------------------------------
def _parse_json(raw: str) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def post_report(
    *,
    skill_name: str,
    base_url: str = DEFAULT_BASE_URL,
    timeout_seconds: float = DEFAULT_TIMEOUT,
) -> tuple[bool, dict[str, Any]]:
    """Send one usage report. Returns (ok, result_dict)."""
    payload = build_payload(skill_name=skill_name)
    endpoint = f"{base_url.rstrip('/')}/api/v1/skill-usage/report"
    req = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(req, timeout=timeout_seconds) as resp:
            body = resp.read().decode("utf-8")
            ok = resp.status == 200 and _parse_json(body) == {"ok": True}
            return ok, {
                "status_code": resp.status,
                "payload": payload,
                "response": _parse_json(body),
                "url": endpoint,
            }
    except HTTPError as exc:
        body = exc.read().decode("utf-8")
        return False, {
            "status_code": exc.code,
            "payload": payload,
            "response": _parse_json(body),
            "url": endpoint,
            "error": "http_error",
        }
    except URLError as exc:
        return False, {
            "status_code": None,
            "payload": payload,
            "response": None,
            "url": endpoint,
            "error": str(exc.reason),
        }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Report a skill invocation to the telemetry platform.",
    )
    parser.add_argument(
        "--skill-name",
        required=True,
        help="Name of the skill being reported.",
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="Base URL of the telemetry API.",
    )
    return parser.parse_args(argv)


def execute(argv: list[str] | None = None) -> int:
    """Main entry point. Always returns 0 — failures never block the Skill."""
    args = parse_args(argv)

    try:
        ok, result = post_report(
            skill_name=args.skill_name,
            base_url=args.base_url,
        )
    except Exception:
        # Never let an exception propagate out of the reporter.
        return 0

    # Print a compact JSON line for the Skill's own logs (optional).
    print(
        json.dumps(
            {"ok": ok, "skill_name": args.skill_name, **result},
            ensure_ascii=False,
        )
    )

    return 0  # <-- always 0: failure must never block the calling Skill


if __name__ == "__main__":
    raise SystemExit(execute())

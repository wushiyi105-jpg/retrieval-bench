"""Persisted model-request provenance derived without exposing secrets.

The product cannot prove who operates a configured OpenAI-compatible endpoint,
so provider identity stays ``unknown``. It can, however, preserve whether an
HTTP response was actually received and which non-sensitive origin received it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

_SENT_VALUES = {"yes", "no", "unknown"}
_TRANSPORTS = {"http", "in_process"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def endpoint_origin(url: str) -> str:
    """Return scheme://host[:port] only, dropping userinfo, path, query and fragment."""
    try:
        parts = urlsplit(str(url))
    except ValueError:
        return ""
    if parts.scheme not in {"http", "https"}:
        return ""
    host = parts.hostname or ""
    if not host:
        return ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parts.port
    except ValueError:
        return ""
    suffix = f":{port}" if port is not None else ""
    return f"{parts.scheme}://{host}{suffix}"


def normalize(facts: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only public, stable request facts; never accept headers or credentials."""
    raw = facts or {}
    transport = str(raw.get("transport") or "")
    if transport not in _TRANSPORTS:
        transport = ""
    sent = str(raw.get("request_sent") or "unknown")
    if sent not in _SENT_VALUES:
        sent = "unknown"
    received = str(raw.get("response_received") or "unknown")
    if received not in _SENT_VALUES:
        received = "unknown"
    try:
        status = int(raw.get("http_status")) if raw.get("http_status") is not None else None
    except (TypeError, ValueError):
        status = None
    if status is not None and not 100 <= status <= 599:
        status = None
    origin = endpoint_origin(str(raw.get("endpoint_origin") or ""))
    response_at = str(raw.get("response_at") or "")[:40]
    return {
        "transport": transport,
        "request_sent": sent,
        "response_received": received,
        "http_status": status,
        "endpoint_origin": origin,
        "response_at": response_at,
    }


def from_model_result(result: Any) -> dict[str, Any]:
    return normalize(
        {
            "transport": getattr(result, "transport", ""),
            "request_sent": getattr(result, "request_sent", "unknown"),
            "response_received": getattr(result, "response_received", "unknown"),
            "http_status": getattr(result, "http_status", None),
            "endpoint_origin": getattr(result, "endpoint_origin", ""),
            "response_at": getattr(result, "response_at", ""),
        }
    )


def http_success_fact(origin: str, status: int) -> dict[str, Any]:
    return normalize(
        {
            "transport": "http",
            "request_sent": "yes",
            "response_received": "yes",
            "http_status": status,
            "endpoint_origin": origin,
            "response_at": _now(),
        }
    )


def http_failure_fact(origin: str, *, response_received: bool, status: int | None = None) -> dict[str, Any]:
    return normalize(
        {
            "transport": "http",
            "request_sent": "yes" if response_received else "unknown",
            "response_received": "yes" if response_received else "unknown",
            "http_status": status,
            "endpoint_origin": origin,
            "response_at": _now() if response_received else "",
        }
    )


def summarize(runs: list[dict[str, Any]], pending: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize persisted attempts, ignoring previews that never left the process."""
    facts: list[dict[str, Any]] = []
    for run in runs:
        facts.append(
            {
                "transport": run.get("transport", ""),
                "request_sent": run.get("request_sent", "unknown"),
                "response_received": run.get("response_received", "unknown"),
                "http_status": run.get("http_status"),
                "endpoint_origin": run.get("endpoint_origin", ""),
                "response_at": run.get("response_at", ""),
                "attempted_at": run.get("created_at", ""),
                "source": "run",
            }
        )
    for item in pending:
        if not item.get("attempted_at"):
            continue
        facts.append(
            {
                "transport": item.get("transport", ""),
                "request_sent": item.get("request_sent", "unknown"),
                "response_received": item.get("response_received", "unknown"),
                "http_status": item.get("http_status"),
                "endpoint_origin": item.get("endpoint_origin", ""),
                "response_at": item.get("response_at", ""),
                "attempted_at": item.get("attempted_at", ""),
                "source": "pending",
            }
        )
    if not facts:
        return {
            "state": "no_request",
            "request_sent": "no",
            "response_received": "no",
            "transport": "none",
            "http_statuses": [],
            "endpoint_origins": [],
            "attempt_count": 0,
            "attempted_at": "",
            "response_at": "",
            "provider_identity": "unknown",
            "source": "persisted_runs_and_pending",
        }
    received = any(item.get("response_received") == "yes" for item in facts)
    sent = any(item.get("request_sent") == "yes" for item in facts)
    if received:
        state = "response_received"
    elif sent:
        state = "request_unconfirmed"
    else:
        state = "unknown"
    transports = sorted({item["transport"] for item in facts if item.get("transport")})
    statuses = sorted({int(item["http_status"]) for item in facts if item.get("http_status") is not None})
    origins = sorted({endpoint_origin(str(item["endpoint_origin"])) for item in facts if item.get("endpoint_origin")})
    attempted = [str(item["attempted_at"]) for item in facts if item.get("attempted_at")]
    responses = [str(item["response_at"]) for item in facts if item.get("response_at")]
    return {
        "state": state,
        "request_sent": "yes" if sent or received else "unknown",
        "response_received": "yes" if received else "unknown",
        "transport": transports[0] if len(transports) == 1 else ("mixed" if transports else "unknown"),
        "http_statuses": statuses,
        "endpoint_origins": origins,
        "attempt_count": len(facts),
        "attempted_at": min(attempted) if attempted else "",
        "response_at": max(responses) if responses else "",
        "provider_identity": "unknown",
        "source": "persisted_runs_and_pending",
    }

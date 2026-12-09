"""Minimal OpenAI-compatible client, used only after explicit confirmation."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from . import provenance

MAX_RESPONSE_BYTES = 1_048_576


class ModelError(RuntimeError):
    def __init__(self, message: str, *, facts: dict | None = None):
        super().__init__(message)
        self.facts = provenance.normalize(facts)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ModelError(
            f"模型端点返回 HTTP {code} 重定向，已拒绝跟随以保护 API Key",
            facts={
                "transport": "http",
                "request_sent": "yes",
                "response_received": "yes",
                "http_status": code,
            },
        )


@dataclass(frozen=True)
class ModelResult:
    content: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    transport: str = "in_process"
    request_sent: str = "unknown"
    response_received: str = "unknown"
    http_status: int | None = None
    endpoint_origin: str = ""
    response_at: str = ""


def endpoint(base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def probe(base_url: str, api_key: str, timeout: float) -> None:
    base = base_url.strip().rstrip("/").removesuffix("/chat/completions")
    request = urllib.request.Request(
        base + "/models",
        method="GET",
        headers={"Authorization": f"Bearer {api_key}", "User-Agent": "retrieval-bench/0.3"},
    )
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode("utf-8", "replace")
        raise ModelError(f"连接检查返回 HTTP {exc.code}：{detail}") from exc
    except TimeoutError as exc:
        raise ModelError(f"连接检查超时（{timeout:g}s）") from exc
    except urllib.error.URLError as exc:
        raise ModelError(f"连接检查失败：{getattr(exc, 'reason', exc)}") from exc
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ModelError("连接检查响应超过 1 MiB 上限")
    if not raw.strip():
        raise ModelError("连接检查返回空响应")


def complete(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    timeout: float,
) -> ModelResult:
    body = json.dumps(
        {
            "model": model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "stream": False,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    target = endpoint(base_url)
    origin = provenance.endpoint_origin(target)
    request = urllib.request.Request(
        target,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "retrieval-bench/0.3",
        },
    )
    started = time.monotonic()
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            status = int(getattr(response, "status", None) or getattr(response, "code", 0) or 0)
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        response_fact = provenance.http_success_fact(origin, status)
    except urllib.error.HTTPError as exc:
        response_fact = provenance.http_failure_fact(origin, response_received=True, status=exc.code)
        detail = exc.read(600).decode("utf-8", "replace")
        raise ModelError(f"模型端点返回 HTTP {exc.code}：{detail}", facts=response_fact) from exc
    except ModelError as exc:
        if origin and not exc.facts.get("endpoint_origin"):
            exc.facts = provenance.normalize({**exc.facts, "endpoint_origin": origin})
        raise
    except TimeoutError as exc:
        raise ModelError(
            f"模型调用超时（{timeout:g}s）",
            facts=provenance.http_failure_fact(origin, response_received=False),
        ) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        message = f"模型调用超时（{timeout:g}s）" if "timed out" in str(reason).lower() else f"模型连接失败：{reason}"
        raise ModelError(
            message,
            facts=provenance.http_failure_fact(origin, response_received=False),
        ) from exc
    latency_ms = int((time.monotonic() - started) * 1000)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ModelError("模型响应超过 1 MiB 上限", facts=response_fact)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ModelError("模型响应不是有效 JSON", facts=response_fact) from exc
    choices = payload.get("choices") or []
    if not choices:
        raise ModelError("模型响应缺少 choices", facts=response_fact)
    content = choices[0].get("message", {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise ModelError("模型响应缺少文本内容", facts=response_fact)
    usage = payload.get("usage") or {}
    return ModelResult(
        content=content.strip(),
        input_tokens=max(0, int(usage.get("prompt_tokens") or 0)),
        output_tokens=max(0, int(usage.get("completion_tokens") or 0)),
        latency_ms=latency_ms,
        transport="http",
        request_sent="yes",
        response_received="yes",
        http_status=status,
        endpoint_origin=origin,
        response_at=response_fact["response_at"],
    )

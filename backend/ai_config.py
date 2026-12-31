"""Server-side runtime AI configuration with strict validation and SSRF protection."""

from __future__ import annotations

import ipaddress
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

APPROVED_PROVIDERS = ("ollama",)
DEFAULT_PROVIDER = "ollama"
DEFAULT_MODEL = "qwen3:8b"
DEFAULT_ENDPOINT = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_OUTPUT_TOKENS = 320
DEFAULT_MAX_RETRIES = 1
DEFAULT_MAX_CONCURRENT = 2
DEFAULT_KEEP_ALIVE = "5m"

MODEL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
KEEP_ALIVE_PATTERN = re.compile(r"^(?:0|[1-9][0-9]{0,2}[smh])$")
TRUTHY = {"1", "true", "yes", "on"}
FALSY = {"", "0", "false", "no", "off"}


@dataclass(frozen=True)
class AIConfig:
    enabled: bool = False
    provider: str = DEFAULT_PROVIDER
    model: str = DEFAULT_MODEL
    endpoint: str = DEFAULT_ENDPOINT
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    max_retries: int = DEFAULT_MAX_RETRIES
    max_concurrent: int = DEFAULT_MAX_CONCURRENT
    keep_alive: str = DEFAULT_KEEP_ALIVE


def _validate_loopback_endpoint(raw: str) -> tuple[str | None, str | None]:
    value = raw.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None, "invalid_endpoint"
    if parsed.scheme != "http":
        return None, "invalid_endpoint"
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None, "invalid_endpoint"
    if parsed.path not in ("", "/"):
        return None, "invalid_endpoint"
    host = (parsed.hostname or "").lower()
    if host != "localhost":
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            return None, "non_loopback_endpoint"
        if not addr.is_loopback:
            return None, "non_loopback_endpoint"
    if port is not None and not (1 <= port <= 65535):
        return None, "invalid_endpoint"
    netloc_host = f"[{host}]" if ":" in host else host
    normalized = f"http://{netloc_host}:{port}" if port else f"http://{netloc_host}"
    return normalized, None


def _parse_float(
    raw: str, low: float, high: float, code: str
) -> tuple[float | None, str | None]:
    try:
        val = float(raw)
    except ValueError:
        return None, code
    if not (math.isfinite(val) and low <= val <= high):
        return None, code
    return val, None


def _parse_int(
    raw: str, low: int, high: int, code: str
) -> tuple[int | None, str | None]:
    if not re.fullmatch(r"[0-9]+", raw):
        return None, code
    val = int(raw)
    if not (low <= val <= high):
        return None, code
    return val, None


def load_config(env: Mapping[str, str] | None = None) -> tuple[AIConfig, str | None]:
    """Load and validate server-side AI settings. Returns (config, error_code).

    Never logs or returns credential values, API keys, or raw exception strings.
    Defaults safely to disabled when MECHDEX_AI_ENABLED is unset.
    """
    source = os.environ if env is None else env
    raw_enabled = source.get("MECHDEX_AI_ENABLED", "").strip().lower()
    if raw_enabled in FALSY:
        return AIConfig(enabled=False), None
    if raw_enabled not in TRUTHY:
        return AIConfig(enabled=False), "invalid_enabled_flag"

    provider = (source.get("MECHDEX_AI_PROVIDER") or DEFAULT_PROVIDER).strip().lower()
    if provider not in APPROVED_PROVIDERS:
        return AIConfig(enabled=False, provider=provider[:32]), "unsupported_provider"

    model = (source.get("MECHDEX_AI_MODEL") or DEFAULT_MODEL).strip()
    if not MODEL_PATTERN.fullmatch(model):
        return AIConfig(enabled=False, provider=provider), "invalid_model_id"

    endpoint, err = _validate_loopback_endpoint(
        source.get("MECHDEX_AI_ENDPOINT") or DEFAULT_ENDPOINT
    )
    if err or endpoint is None:
        return AIConfig(
            enabled=False, provider=provider, model=model
        ), err or "invalid_endpoint"

    timeout, err = _parse_float(
        (
            source.get("MECHDEX_AI_TIMEOUT_SECONDS") or str(DEFAULT_TIMEOUT_SECONDS)
        ).strip(),
        1.0,
        120.0,
        "invalid_timeout",
    )
    if err or timeout is None:
        return AIConfig(
            enabled=False, provider=provider, model=model
        ), err or "invalid_timeout"

    max_tokens, err = _parse_int(
        (
            source.get("MECHDEX_AI_MAX_OUTPUT_TOKENS") or str(DEFAULT_MAX_OUTPUT_TOKENS)
        ).strip(),
        64,
        1024,
        "invalid_max_tokens",
    )
    if err or max_tokens is None:
        return AIConfig(
            enabled=False, provider=provider, model=model
        ), err or "invalid_max_tokens"

    max_retries, err = _parse_int(
        (source.get("MECHDEX_AI_MAX_RETRIES") or str(DEFAULT_MAX_RETRIES)).strip(),
        0,
        2,
        "invalid_max_retries",
    )
    if err or max_retries is None:
        return AIConfig(
            enabled=False, provider=provider, model=model
        ), err or "invalid_max_retries"

    max_concurrent, err = _parse_int(
        (
            source.get("MECHDEX_AI_MAX_CONCURRENT") or str(DEFAULT_MAX_CONCURRENT)
        ).strip(),
        1,
        8,
        "invalid_max_concurrent",
    )
    if err or max_concurrent is None:
        return AIConfig(
            enabled=False, provider=provider, model=model
        ), err or "invalid_max_concurrent"

    keep_alive = (source.get("MECHDEX_AI_KEEP_ALIVE") or DEFAULT_KEEP_ALIVE).strip()
    if not KEEP_ALIVE_PATTERN.fullmatch(keep_alive):
        return AIConfig(
            enabled=False, provider=provider, model=model
        ), "invalid_keep_alive"

    return (
        AIConfig(
            enabled=True,
            provider=provider,
            model=model,
            endpoint=endpoint,
            timeout_seconds=timeout,
            max_output_tokens=max_tokens,
            max_retries=max_retries,
            max_concurrent=max_concurrent,
            keep_alive=keep_alive,
        ),
        None,
    )

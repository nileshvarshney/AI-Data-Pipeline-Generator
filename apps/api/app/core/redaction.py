from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "client_secret",
    "authorization",
}

REDACTED = "***REDACTED***"


_bearer_pattern = re.compile(r"(?i)bearer\s+[a-z0-9._\-]+")


def redact_string(value: str) -> str:
    value = _bearer_pattern.sub("Bearer ***REDACTED***", value)
    return value


def redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return redact_mapping(value)
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_string(value)
    return value


def redact_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        if key.lower() in SENSITIVE_KEYS:
            redacted[key] = REDACTED
        else:
            redacted[key] = redact_value(value)
    return redacted

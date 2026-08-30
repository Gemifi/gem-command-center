"""Authentication and browser request guards for the Command Center."""

from __future__ import annotations

import json
import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse


IAP_CERTS_URL = "https://www.gstatic.com/iap/verify/public_key"
_IAP_REQUEST = None
_IAP_VERIFY_LOCK = threading.Lock()


class AuthError(Exception):
    """Authentication failure with a safe machine-readable reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str


def is_managed_runtime(environ=None) -> bool:
    values = os.environ if environ is None else environ
    return bool(values.get("K_SERVICE")) or values.get(
        "COMMAND_CENTER_ENV", "development"
    ).lower() in {"staging", "production"}


def authentication_mode(environ=None) -> str:
    values = os.environ if environ is None else environ
    configured = values.get("COMMAND_CENTER_AUTH_MODE")
    if configured:
        return configured.strip().lower()
    return "iap" if is_managed_runtime(values) else "disabled"


def validate_security_config(environ=None) -> None:
    values = os.environ if environ is None else environ
    mode = authentication_mode(values)
    if mode not in {"disabled", "iap"}:
        raise RuntimeError("COMMAND_CENTER_AUTH_MODE must be 'disabled' or 'iap'")
    if is_managed_runtime(values) and mode != "iap":
        raise RuntimeError("Managed environments must use IAP authentication")
    if mode == "iap":
        if not values.get("IAP_AUDIENCE"):
            raise RuntimeError("IAP_AUDIENCE is required when IAP authentication is enabled")
        if not values.get("COMMAND_CENTER_ALLOWED_DOMAIN"):
            raise RuntimeError(
                "COMMAND_CENTER_ALLOWED_DOMAIN is required when IAP authentication is enabled"
            )


def verify_iap_jwt(token: str, audience: str) -> dict:
    """Validate an IAP-signed JWT using Google's rotating public keys."""
    global _IAP_REQUEST

    import cachecontrol
    import requests
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    with _IAP_VERIFY_LOCK:
        if _IAP_REQUEST is None:
            session = cachecontrol.CacheControl(requests.Session())
            _IAP_REQUEST = google_requests.Request(session=session)
        request = _IAP_REQUEST

    return id_token.verify_token(
        token,
        request,
        audience=audience,
        certs_url=IAP_CERTS_URL,
    )


def authenticate(headers, environ=None) -> Identity:
    values = os.environ if environ is None else environ
    mode = authentication_mode(values)
    if mode == "disabled" and not is_managed_runtime(values):
        return Identity(subject="local-development", email="local@localhost")
    if mode != "iap":
        raise AuthError("invalid_auth_mode")

    token = (headers.get("X-Goog-IAP-JWT-Assertion") or "").strip()
    if not token:
        raise AuthError("missing_iap_token")
    audience = values.get("IAP_AUDIENCE") or ""
    if not audience:
        raise AuthError("missing_iap_audience")

    try:
        claims = verify_iap_jwt(token, audience)
    except Exception as exc:
        raise AuthError("invalid_iap_token") from exc

    if claims.get("iss") != "https://cloud.google.com/iap":
        raise AuthError("invalid_iap_issuer")
    subject = str(claims.get("sub") or "").strip()
    email = str(claims.get("email") or "").strip().lower()
    email = email.removeprefix("accounts.google.com:")
    if not subject or not email:
        raise AuthError("missing_iap_identity")

    allowed_domain = (values.get("COMMAND_CENTER_ALLOWED_DOMAIN") or "").lower()
    _, separator, domain = email.rpartition("@")
    if not separator or domain != allowed_domain:
        raise AuthError("email_domain_not_allowed")
    return Identity(subject=subject, email=email)


def _normalized_origin(value: str) -> str | None:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def allowed_origins(headers, environ=None) -> set[str]:
    values = os.environ if environ is None else environ
    configured = values.get("COMMAND_CENTER_ALLOWED_ORIGINS", "")
    origins = {
        normalized
        for item in configured.split(",")
        if (normalized := _normalized_origin(item.strip()))
    }
    host = (
        (headers.get("X-Forwarded-Host") or headers.get("Host") or "")
        .split(",", 1)[0]
        .strip()
    )
    if host:
        forwarded_proto = (headers.get("X-Forwarded-Proto") or "").split(",", 1)[0]
        scheme = forwarded_proto.strip().lower() or (
            "https" if is_managed_runtime(values) else "http"
        )
        if scheme in {"http", "https"}:
            origins.add(f"{scheme}://{host.lower()}")
    return origins


def validate_mutation_request(headers, environ=None) -> tuple[bool, str]:
    content_type = (headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        return False, "json_content_type_required"
    if headers.get("X-Command-Center-CSRF") != "1":
        return False, "csrf_header_required"
    if (headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
        return False, "cross_site_request"

    origin = headers.get("Origin")
    if origin:
        normalized = _normalized_origin(origin)
        if not normalized or normalized not in allowed_origins(headers, environ):
            return False, "origin_not_allowed"
    return True, ""


def log_event(event: str, **fields) -> None:
    safe_fields = {
        key: value
        for key, value in fields.items()
        if not any(secret in key.lower() for secret in ("token", "secret", "password"))
    }
    payload = {
        "severity": safe_fields.pop("severity", "WARNING"),
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **safe_fields,
    }
    print(json.dumps(payload, ensure_ascii=True, default=str), flush=True)


class RateLimiter:
    """Small per-instance limiter for expensive authenticated endpoints."""

    def __init__(self):
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(window_seconds - (now - events[0])) + 1)
                return False, retry_after
            events.append(now)
            return True, 0

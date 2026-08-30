#!/usr/bin/env python3
"""Gemifi Command Center server.

Serves the existing dashboard and a shadow-mode CRM backed by SQLite or
PostgreSQL. External imports are read-only. Follow-up sequences create local
drafts only.
"""

from __future__ import annotations

import functools
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import connectors  # noqa: E402
import crm_db  # noqa: E402
import crm_integrations  # noqa: E402
import security  # noqa: E402


HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
MODEL = os.environ.get("GEMIFI_TERMINAL_MODEL", "claude-sonnet-4-6")
PY = sys.executable
REQUEST_LIMITER = security.RateLimiter()


class RequestBodyTimeout(Exception):
    """Raised when a client does not deliver its declared body on time."""


def _lookup_prospect(conn, who: str):
    rows = crm_db.list_prospects(conn, search=who, limit=20)
    exact = [
        row
        for row in rows
        if who.lower() in {
            (row.get("full_name") or "").lower(),
            (row.get("email") or "").lower(),
        }
    ]
    matches = exact or rows
    if not matches:
        raise ValueError(f"No prospect matches '{who}'")
    if len(matches) > 1:
        names = ", ".join(row["full_name"] for row in matches[:6])
        raise ValueError(f"'{who}' matches more than one prospect: {names}")
    return matches[0]


def list_pipeline() -> str:
    with crm_db.connect() as conn:
        rows = crm_db.list_prospects(conn)
    if not rows:
        return "The local CRM is empty. Import from Attio or add a prospect."
    grouped = {}
    for row in rows:
        grouped.setdefault(row["stage"], []).append(row)
    lines = [f"DEMO PIPELINE — {len(rows)} people"]
    for stage in crm_db.STAGES:
        people = grouped.get(stage) or []
        if not people:
            continue
        lines.append(f"\n[{stage}] ({len(people)})")
        for person in people:
            suffix = (
                f"  follow-up {person['next_follow_up_due']}"
                if person.get("next_follow_up_due")
                else ""
            )
            lines.append(f"  {person['full_name']}{suffix}")
    return "\n".join(lines)


def update_demo(payload: dict) -> str:
    who = str(payload.get("who") or "").strip()
    if not who:
        raise ValueError("who is required")
    changes = {}
    for key in (
        "stage",
        "next_follow_up_due",
        "priority",
        "firm_type",
        "unique_hook",
        "client_scenario",
        "agreed_next_step",
    ):
        if payload.get(key) not in (None, ""):
            changes[key] = payload[key]
    if not changes:
        raise ValueError("No changes were provided")
    with crm_db.connect() as conn:
        prospect = _lookup_prospect(conn, who)
        updated = crm_db.update_prospect(conn, prospect["id"], changes)
        conn.commit()
    labels = ", ".join(f"{key}={value}" for key, value in changes.items())
    return f"{updated['full_name']}: {labels}"


HELP = """Commands:
  list
  stage <name>: <stage>
  followup <name>: <YYYY-MM-DD>
  priority <name>: <P1 - Follow up now | P2 - Follow up later | P3 - Nurture only | DQ - Do not pursue>
  help

The terminal updates only the local shadow CRM. It never sends email or writes to Attio."""


def handle_command(text: str) -> str:
    value = text.strip()
    if not value or value.lower() in {"help", "?"}:
        return HELP
    if value.lower() in {"list", "pipeline", "show pipeline"}:
        return list_pipeline()
    verb, _, remainder = value.partition(" ")
    who, separator, setting = remainder.partition(":")
    if not separator:
        return f"Use a colon between the name and value.\n\n{HELP}"
    mapping = {
        "stage": "stage",
        "followup": "next_follow_up_due",
        "priority": "priority",
    }
    field = mapping.get(verb.lower())
    if not field:
        return f"Didn't recognize '{verb}'.\n\n{HELP}"
    try:
        return update_demo({"who": who.strip(), field: setting.strip()})
    except ValueError as exc:
        return str(exc)


SYSTEM = (
    "You are the assistant inside Shane Mason's Gemifi Command Center. "
    "You manage the local shadow CRM, which runs in parallel with Attio. "
    "You can list prospects and update local qualification or pipeline fields. "
    "Never claim that an email was sent or that Attio was updated. "
    "Sequences create drafts for manual review only."
)

TOOLS = [
    {
        "name": "list_pipeline",
        "description": "List prospects in the local Gemifi demo pipeline.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "update_demo",
        "description": "Update one prospect in the local shadow CRM.",
        "input_schema": {
            "type": "object",
            "properties": {
                "who": {"type": "string"},
                "stage": {"type": "string"},
                "next_follow_up_due": {"type": "string"},
                "priority": {"type": "string"},
                "firm_type": {"type": "string"},
                "unique_hook": {"type": "string"},
                "client_scenario": {"type": "string"},
                "agreed_next_step": {"type": "string"},
            },
            "required": ["who"],
        },
    },
]

TOOL_RUN = {
    "list_pipeline": lambda _: list_pipeline(),
    "update_demo": update_demo,
}


def anthropic(messages: list[dict]) -> dict:
    body = {
        "model": MODEL,
        "max_tokens": 1024,
        "system": SYSTEM,
        "messages": messages,
        "tools": TOOLS,
    }
    request = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(body).encode(),
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read().decode())


def handle_chat(history: list[dict]) -> dict:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        last = next(
            (message["content"] for message in reversed(history) if message["role"] == "user"),
            "",
        )
        return {
            "reply": handle_command(last if isinstance(last, str) else ""),
            "actions": [],
        }
    messages = [
        {"role": message["role"], "content": message["content"]} for message in history
    ]
    actions = []
    try:
        for _ in range(6):
            response = anthropic(messages)
            content = response.get("content") or []
            if response.get("stop_reason") == "tool_use":
                messages.append({"role": "assistant", "content": content})
                results = []
                for block in content:
                    if block.get("type") != "tool_use":
                        continue
                    runner = TOOL_RUN.get(block["name"])
                    try:
                        output = runner(block.get("input") or {}) if runner else "Unknown tool"
                    except Exception as exc:
                        security.log_event(
                            "assistant_tool_failed",
                            severity="ERROR",
                            error_type=type(exc).__name__,
                            tool=block.get("name") or "unknown",
                        )
                        output = "Error: tool operation failed."
                    actions.append({"tool": block["name"], "input": block.get("input") or {}})
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block["id"],
                            "content": output[:4000],
                        }
                    )
                messages.append({"role": "user", "content": results})
                continue
            reply = "".join(
                block.get("text", "") for block in content if block.get("type") == "text"
            )
            return {"reply": reply or "(done)", "actions": actions}
        return {"reply": "Stopped after several steps.", "actions": actions}
    except urllib.error.HTTPError as exc:
        return {"reply": f"Assistant API error {exc.code}.", "actions": actions}
    except Exception as exc:
        security.log_event(
            "assistant_request_failed",
            severity="ERROR",
            error_type=type(exc).__name__,
        )
        return {"reply": "The assistant request failed.", "actions": actions}


class Handler(SimpleHTTPRequestHandler):
    server_version = "GemifiCommandCenter"
    sys_version = ""

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; font-src 'self'; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        )
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        if security.is_managed_runtime():
            self.send_header(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        super().end_headers()

    def log_message(self, *args):
        if os.environ.get("COMMAND_CENTER_HTTP_LOG") == "1":
            super().log_message(*args)

    def _identity(self) -> security.Identity | None:
        try:
            return security.authenticate(self.headers)
        except security.AuthError as exc:
            security.log_event(
                "security_auth_rejected",
                reason=exc.reason,
                method=self.command,
                path=urllib.parse.urlparse(self.path).path,
            )
            return None

    def _json(self, payload, code: int = 200, headers: dict | None = None):
        data = json.dumps(payload, ensure_ascii=True).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, str(value))
        self.end_headers()
        self.wfile.write(data)

    def _mutation_allowed(self, identity: security.Identity) -> bool:
        valid, reason = security.validate_mutation_request(self.headers)
        if not valid:
            security.log_event(
                "security_csrf_rejected",
                reason=reason,
                actor_email=identity.email,
                method=self.command,
                path=urllib.parse.urlparse(self.path).path,
            )
            self._json({"error": "request rejected"}, 403)
            return False

        path = urllib.parse.urlparse(self.path).path
        if path == "/api/chat":
            bucket, limit, window = "chat", 20, 60
        elif path.startswith("/api/crm/import/"):
            bucket, limit, window = "import", 10, 300
        else:
            bucket, limit, window = "mutation", 120, 60
        allowed, retry_after = REQUEST_LIMITER.allow(
            f"{identity.subject}:{bucket}", limit, window
        )
        if allowed:
            return True
        security.log_event(
            "security_rate_limit_exceeded",
            actor_email=identity.email,
            bucket=bucket,
            method=self.command,
            path=path,
        )
        self._json(
            {"error": "rate limit exceeded"},
            429,
            headers={"Retry-After": retry_after},
        )
        return False

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError as exc:
            raise ValueError("Invalid Content-Length") from exc
        if length < 0:
            raise ValueError("Invalid Content-Length")
        if length > 2_000_000:
            raise ValueError("Request body is too large")
        try:
            timeout_seconds = float(
                os.environ.get("REQUEST_BODY_TIMEOUT_SECONDS", "10")
            )
        except ValueError:
            timeout_seconds = 10
        timeout_seconds = min(max(timeout_seconds, 0.1), 60)
        deadline = time.monotonic() + timeout_seconds
        previous_timeout = self.connection.gettimeout()
        remaining = length
        chunks = []
        read = getattr(self.rfile, "read1", self.rfile.read)
        try:
            while remaining:
                seconds_left = deadline - time.monotonic()
                if seconds_left <= 0:
                    raise RequestBodyTimeout
                self.connection.settimeout(seconds_left)
                try:
                    chunk = read(min(remaining, 64 * 1024))
                except (TimeoutError, socket.timeout) as exc:
                    raise RequestBodyTimeout from exc
                if not chunk:
                    raise ValueError("Incomplete request body")
                chunks.append(chunk)
                remaining -= len(chunk)
        finally:
            try:
                self.connection.settimeout(previous_timeout)
            except OSError:
                pass

        try:
            decoded = b"".join(chunks).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Request body must be UTF-8") from exc
        return json.loads(decoded or "{}")

    def _error(self, exc: Exception):
        if isinstance(exc, RequestBodyTimeout):
            security.log_event(
                "security_request_body_timeout",
                method=self.command,
                path=urllib.parse.urlparse(self.path).path,
            )
            return self._json({"error": "request body timed out"}, 408)
        if isinstance(exc, KeyError):
            return self._json({"error": str(exc).strip("'")}, 404)
        if isinstance(exc, ValueError):
            return self._json({"error": str(exc)}, 400)
        security.log_event(
            "application_request_failed",
            severity="ERROR",
            error_type=type(exc).__name__,
            method=self.command,
            path=urllib.parse.urlparse(self.path).path,
        )
        return self._json({"error": "operation failed"}, 500)

    def do_GET(self):
        if self.path == "/healthz":
            return self._json({"status": "ok"})
        identity = self._identity()
        if identity is None:
            return self._json({"error": "unauthorized"}, 401)
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        try:
            if parsed.path == "/api/status":
                return self._json(
                    {
                        "assistant": bool(os.environ.get("ANTHROPIC_API_KEY")),
                        "model": MODEL,
                        "crm": "shadow_mode",
                    }
                )
            if parsed.path == "/api/integrations/status":
                return self._json(crm_integrations.integration_status())
            if parsed.path == "/api/crm/summary":
                with crm_db.connect() as conn:
                    return self._json(crm_db.summary(conn))
            if parsed.path == "/api/crm/prospects":
                with crm_db.connect() as conn:
                    rows = crm_db.list_prospects(
                        conn,
                        stage=(query.get("stage") or [None])[0],
                        search=(query.get("search") or [None])[0],
                    )
                return self._json({"prospects": rows})
            if parsed.path.startswith("/api/crm/prospects/"):
                prospect_id = parsed.path.rsplit("/", 1)[-1]
                with crm_db.connect() as conn:
                    return self._json(crm_db.get_prospect(conn, prospect_id))
            if parsed.path == "/api/crm/sequences":
                with crm_db.connect() as conn:
                    return self._json({"sequences": crm_db.list_sequences(conn)})
            if parsed.path == "/api/crm/drafts":
                with crm_db.connect() as conn:
                    drafts = crm_db.list_drafts(
                        conn, status=(query.get("status") or [None])[0]
                    )
                return self._json({"drafts": drafts})
            return super().do_GET()
        except Exception as exc:
            return self._error(exc)

    def do_POST(self):
        identity = self._identity()
        if identity is None:
            return self._json({"error": "unauthorized"}, 401)
        if not self._mutation_allowed(identity):
            return None
        path = urllib.parse.urlparse(self.path).path
        try:
            with crm_db.actor_context(identity.email):
                payload = self._body()
                if path == "/api/exec":
                    return self._json(
                        {"output": handle_command(str(payload.get("command", "")))}
                    )
                if path == "/api/chat":
                    return self._json(handle_chat(payload.get("messages") or []))
                if path == "/api/crm/prospects":
                    with crm_db.connect() as conn:
                        prospect, created = crm_db.upsert_prospect(
                            conn, payload, source="manual", preserve_local=False
                        )
                        conn.commit()
                    return self._json(prospect, 201 if created else 200)
                if path == "/api/crm/enroll":
                    with crm_db.connect() as conn:
                        enrollment = crm_db.enroll_prospect(
                            conn,
                            payload.get("prospect_id"),
                            payload.get("sequence_id"),
                            start_at=payload.get("start_at"),
                        )
                        conn.commit()
                    return self._json(enrollment, 201)
                if path == "/api/crm/import/attio":
                    with crm_db.connect() as conn:
                        return self._json(crm_integrations.import_attio(conn))
                if path == "/api/crm/import/granola":
                    with crm_db.connect() as conn:
                        return self._json(
                            crm_integrations.import_granola(
                                conn, created_after=payload.get("created_after")
                            )
                        )
                if path == "/api/crm/import/calendar-cache":
                    cache_path = os.environ.get(
                        "COMMAND_CENTER_CALENDAR_CACHE",
                        os.path.join(HERE, "calendar_cache.json"),
                    )
                    with crm_db.connect() as conn:
                        return self._json(
                            crm_integrations.import_calendar_cache(conn, cache_path)
                        )
                return self._json({"error": "not found"}, 404)
        except json.JSONDecodeError:
            return self._json({"error": "invalid JSON"}, 400)
        except Exception as exc:
            return self._error(exc)

    def do_PATCH(self):
        identity = self._identity()
        if identity is None:
            return self._json({"error": "unauthorized"}, 401)
        if not self._mutation_allowed(identity):
            return None
        path = urllib.parse.urlparse(self.path).path
        try:
            with crm_db.actor_context(identity.email):
                payload = self._body()
                if path.startswith("/api/crm/prospects/"):
                    prospect_id = path.rsplit("/", 1)[-1]
                    with crm_db.connect() as conn:
                        prospect = crm_db.update_prospect(conn, prospect_id, payload)
                        conn.commit()
                    return self._json(prospect)
                if path.startswith("/api/crm/drafts/"):
                    draft_id = path.rsplit("/", 1)[-1]
                    with crm_db.connect() as conn:
                        draft = crm_db.update_draft(conn, draft_id, payload)
                        conn.commit()
                    return self._json(draft)
                return self._json({"error": "not found"}, 404)
        except json.JSONDecodeError:
            return self._json({"error": "invalid JSON"}, 400)
        except Exception as exc:
            return self._error(exc)


def main():
    connectors.load_env()
    security.validate_security_config()
    crm_db.init_db()
    handler = functools.partial(Handler, directory=HERE)
    server = ThreadingHTTPServer((HOST, PORT), handler)
    display_host = "127.0.0.1" if HOST == "0.0.0.0" else HOST
    url = f"http://{display_host}:{PORT}/"
    print(f"Gemifi Command Center -> {url}")
    print("  CRM: shadow mode, local drafts only")
    print(f"  Database: {crm_db.database_label()}")
    print("  Ctrl-C to stop.")
    if "--no-open" not in sys.argv and HOST in {"127.0.0.1", "localhost"}:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()

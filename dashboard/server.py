#!/usr/bin/env python3
"""Gemifi Command Center server.

Serves the existing dashboard and a shadow-mode CRM backed by SQLite. External
imports are read-only. Follow-up sequences create local drafts only.
"""

from __future__ import annotations

import functools
import json
import os
import sys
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


HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
MODEL = os.environ.get("GEMIFI_TERMINAL_MODEL", "claude-sonnet-4-6")
PY = sys.executable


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
                        output = f"Error: {exc}"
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
        return {"reply": f"{type(exc).__name__}: {exc}", "actions": actions}


class Handler(SimpleHTTPRequestHandler):
    server_version = "GemifiCommandCenter/0.1"

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def log_message(self, *args):
        if os.environ.get("COMMAND_CENTER_HTTP_LOG") == "1":
            super().log_message(*args)

    def _authorized(self) -> bool:
        allowed_domain = os.environ.get("COMMAND_CENTER_ALLOWED_DOMAIN")
        auth_header = os.environ.get("COMMAND_CENTER_AUTH_HEADER")
        if not allowed_domain or not auth_header:
            return True
        email = self.headers.get(auth_header, "")
        email = email.removeprefix("accounts.google.com:").strip().lower()
        return email.endswith("@" + allowed_domain.lower())

    def _json(self, payload, code: int = 200):
        data = json.dumps(payload, ensure_ascii=True).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length > 2_000_000:
            raise ValueError("Request body is too large")
        return json.loads(self.rfile.read(length).decode() or "{}")

    def _error(self, exc: Exception):
        if isinstance(exc, KeyError):
            return self._json({"error": str(exc).strip("'")}, 404)
        if isinstance(exc, (ValueError, RuntimeError)):
            return self._json({"error": str(exc)}, 400)
        return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_GET(self):
        if self.path == "/healthz":
            return self._json({"status": "ok"})
        if not self._authorized():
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
        if not self._authorized():
            return self._json({"error": "unauthorized"}, 401)
        try:
            payload = self._body()
            if self.path == "/api/exec":
                return self._json({"output": handle_command(str(payload.get("command", "")))})
            if self.path == "/api/chat":
                return self._json(handle_chat(payload.get("messages") or []))
            if self.path == "/api/crm/prospects":
                with crm_db.connect() as conn:
                    prospect, created = crm_db.upsert_prospect(
                        conn, payload, source="manual", preserve_local=False
                    )
                    conn.commit()
                return self._json(prospect, 201 if created else 200)
            if self.path == "/api/crm/enroll":
                with crm_db.connect() as conn:
                    enrollment = crm_db.enroll_prospect(
                        conn,
                        payload.get("prospect_id"),
                        payload.get("sequence_id"),
                        start_at=payload.get("start_at"),
                    )
                    conn.commit()
                return self._json(enrollment, 201)
            if self.path == "/api/crm/import/attio":
                with crm_db.connect() as conn:
                    return self._json(crm_integrations.import_attio(conn))
            if self.path == "/api/crm/import/granola":
                with crm_db.connect() as conn:
                    return self._json(
                        crm_integrations.import_granola(
                            conn, created_after=payload.get("created_after")
                        )
                    )
            if self.path == "/api/crm/import/calendar-cache":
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
        if not self._authorized():
            return self._json({"error": "unauthorized"}, 401)
        try:
            payload = self._body()
            if self.path.startswith("/api/crm/prospects/"):
                prospect_id = self.path.rsplit("/", 1)[-1]
                with crm_db.connect() as conn:
                    prospect = crm_db.update_prospect(conn, prospect_id, payload)
                    conn.commit()
                return self._json(prospect)
            if self.path.startswith("/api/crm/drafts/"):
                draft_id = self.path.rsplit("/", 1)[-1]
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
    crm_db.init_db()
    handler = functools.partial(Handler, directory=HERE)
    server = ThreadingHTTPServer((HOST, PORT), handler)
    display_host = "127.0.0.1" if HOST == "0.0.0.0" else HOST
    url = f"http://{display_host}:{PORT}/"
    print(f"Gemifi Command Center -> {url}")
    print(f"  CRM: shadow mode, local drafts only")
    print(f"  Database: {crm_db.db_path()}")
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

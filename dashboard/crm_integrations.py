"""Read-only imports for the Command Center CRM."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

import crm_db


ATTIO_BASE = "https://api.attio.com"
GRANOLA_BASE = "https://public-api.granola.ai"
TIMEOUT = 45
INTERNAL_DOMAINS = {"gemifi.co", "brooklynfi.com"}


def _request_json(url: str, *, headers: dict | None = None, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    merged_headers = {"Accept": "application/json", **(headers or {})}
    if body is not None:
        merged_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=merged_headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode() or "{}")


def integration_status() -> dict:
    return {
        "attio": {
            "configured": bool(os.environ.get("ATTIO_API_KEY") or os.environ.get("ATTIO_KEY")),
            "mode": "read_only_import",
        },
        "granola": {
            "configured": bool(os.environ.get("GRANOLA_API_KEY")),
            "mode": "read_only_import",
            "folder_configured": bool(os.environ.get("GRANOLA_FOLDER_ID")),
        },
        "gmail": {
            "configured": False,
            "mode": "local_drafts_only",
        },
        "calendar": {
            "configured": False,
            "mode": "cache_import_only",
        },
    }


def _first(values: dict, key: str) -> dict:
    items = values.get(key) or []
    return items[0] if items and isinstance(items[0], dict) else {}


def _text_value(values: dict, key: str) -> str | None:
    item = _first(values, key)
    for field in ("value", "text", "title"):
        value = item.get(field)
        if value not in (None, "") and not isinstance(value, (dict, list)):
            return str(value)
    return None


def _option_value(values: dict, key: str) -> str | None:
    item = _first(values, key)
    for container in ("option", "status"):
        nested = item.get(container) or {}
        if isinstance(nested, dict):
            return nested.get("title") or nested.get("label")
    return item.get("value") if isinstance(item.get("value"), str) else None


def _checkbox_value(values: dict, key: str) -> bool:
    item = _first(values, key)
    return bool(item.get("value") or item.get("checkbox_value"))


def _attio_stage(value: str | None) -> str:
    aliases = {
        "Demo Booked": "Demo Scheduled",
        "Demo Scheduled": "Demo Scheduled",
        "Demo Completed": "Demo'd",
        "Demo'd": "Demo'd",
        "Following Up": "Following Up",
        "File requested": "File requested",
        "Trial Started": "Working session / Trial",
        "Working session / Trial": "Working session / Trial",
        "Firm review": "Firm review",
        "Won — Card Collected (Paying)": "Won",
        "Won": "Won",
        "Lost": "Lost",
        "Nurture": "Nurture",
        "No-Show": "No-Show",
    }
    return aliases.get(value or "", value or "No Stage")


def _attio_person(record: dict) -> dict | None:
    values = record.get("values") or {}
    name_item = _first(values, "name")
    name = name_item.get("full_name") or name_item.get("value")
    email_item = _first(values, "email_addresses")
    email = email_item.get("email_address") or email_item.get("value")
    stage = _attio_stage(_option_value(values, "demo_stage"))
    relevant = stage != "No Stage" or any(
        values.get(key)
        for key in (
            "demo_scheduled_for",
            "unique_hook",
            "client_scenario",
            "next_follow_up_due",
        )
    )
    if not name or not relevant:
        return None
    rid = (record.get("id") or {}).get("record_id") or record.get("record_id")
    return {
        "external_attio_id": rid,
        "full_name": name,
        "email": email,
        "title": _text_value(values, "job_title") or _text_value(values, "title"),
        "firm_type": _option_value(values, "firm_type") or "Unknown",
        "priority": _option_value(values, "post_demo_priority") or "Unqualified",
        "qualification_reason": _text_value(values, "qualification_reason"),
        "disqualification_reason": _option_value(values, "disqualification_reason"),
        "stage": stage,
        "demo_scheduled_for": _text_value(values, "demo_scheduled_for"),
        "next_follow_up_due": _text_value(values, "next_follow_up_due"),
        "agreed_next_step": _option_value(values, "agreed_next_step"),
        "unique_hook": _text_value(values, "unique_hook"),
        "client_scenario": _text_value(values, "client_scenario"),
        "objections": _text_value(values, "objections"),
        "file_requested": _checkbox_value(values, "file_requested"),
        "source_updated_at": record.get("updated_at"),
    }


def import_attio(conn: sqlite3.Connection) -> dict:
    key = os.environ.get("ATTIO_API_KEY") or os.environ.get("ATTIO_KEY")
    if not key:
        raise RuntimeError("ATTIO_API_KEY or ATTIO_KEY is not configured")
    sync_id = crm_db.start_sync(conn, "attio")
    imported, skipped, offset = 0, 0, 0
    try:
        headers = {"Authorization": f"Bearer {key}"}
        while offset < 10000:
            page = _request_json(
                f"{ATTIO_BASE}/v2/objects/people/records/query",
                headers=headers,
                body={"limit": 500, "offset": offset},
            )
            rows = page.get("data") or []
            for row in rows:
                person = _attio_person(row)
                if not person:
                    skipped += 1
                    continue
                crm_db.upsert_prospect(conn, person, source="attio", preserve_local=True)
                imported += 1
            conn.commit()
            if len(rows) < 500:
                break
            offset += 500
        crm_db.finish_sync(conn, sync_id, imported=imported, skipped=skipped)
        return {
            "source": "attio",
            "imported": imported,
            "skipped": skipped,
            "mode": "read_only",
        }
    except Exception as exc:
        crm_db.finish_sync(conn, sync_id, imported=imported, skipped=skipped, error=str(exc))
        raise


def _summary_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(filter(None, (_summary_text(item) for item in value)))
    if isinstance(value, dict):
        for key in ("markdown", "text", "content", "summary"):
            if key in value:
                return _summary_text(value[key])
        return "\n".join(
            f"{key}: {_summary_text(item)}" for key, item in value.items() if item is not None
        )
    return str(value)


def _external_attendees(note: dict) -> list[dict]:
    event = note.get("calendar_event") or {}
    candidates = (
        event.get("invitees")
        or note.get("attendees")
        or note.get("participants")
        or []
    )
    people = []
    for person in candidates:
        if isinstance(person, str):
            email, name = person, person.split("@")[0]
        else:
            email = person.get("email") or person.get("email_address")
            name = person.get("name") or person.get("display_name")
        if not email or "@" not in email:
            continue
        domain = email.lower().split("@", 1)[1]
        if domain in INTERNAL_DOMAINS:
            continue
        people.append({"email": email.lower(), "full_name": name or email.split("@")[0]})
    return people


def parse_template_sections(markdown: str) -> dict:
    """Extract fields from the Gemifi Granola demo template when headings exist."""
    heading_map = {
        "the one thing that landed": "unique_hook",
        "unique hook": "unique_hook",
        "client scenario": "client_scenario",
        "advisor / firm type": "firm_type",
        "firm type": "firm_type",
        "agreed next step": "agreed_next_step",
        "objections / blockers": "objections",
        "objections": "objections",
    }
    sections: dict[str, list[str]] = {}
    current = None
    for raw_line in (markdown or "").splitlines():
        line = raw_line.strip()
        heading = re.sub(r"^#{1,6}\s*", "", line).strip().lower()
        heading = heading.rstrip(":")
        if heading in heading_map:
            current = heading_map[heading]
            sections.setdefault(current, [])
            continue
        if current and line:
            if re.match(r"^#{1,6}\s+", raw_line):
                current = None
            else:
                sections[current].append(re.sub(r"^[-*]\s+", "", line))
    return {
        key: "\n".join(lines).strip()
        for key, lines in sections.items()
        if "\n".join(lines).strip()
    }


def _granola_note_id(note: dict) -> str | None:
    return note.get("id") or note.get("note_id")


def _granola_start(note: dict) -> str | None:
    event = note.get("calendar_event") or {}
    return (
        event.get("scheduled_start_time")
        or event.get("start_time")
        or note.get("created_at")
    )


def _granola_detail(headers: dict, note: dict) -> dict:
    note_id = _granola_note_id(note)
    if not note_id:
        return note
    query = urllib.parse.urlencode({"include": "transcript"})
    return _request_json(
        f"{GRANOLA_BASE}/v1/notes/{urllib.parse.quote(note_id)}?{query}",
        headers=headers,
    )


def import_granola(conn: sqlite3.Connection, *, created_after: str | None = None) -> dict:
    key = os.environ.get("GRANOLA_API_KEY")
    if not key:
        raise RuntimeError("GRANOLA_API_KEY is not configured")
    sync_id = crm_db.start_sync(conn, "granola")
    imported, skipped = 0, 0
    headers = {"Authorization": f"Bearer {key}"}
    folder_id = os.environ.get("GRANOLA_FOLDER_ID")
    cursor = None
    try:
        for _ in range(100):
            params = {}
            if folder_id:
                params["folder_id"] = folder_id
            if created_after:
                params["created_after"] = created_after
            if cursor:
                params["cursor"] = cursor
            url = f"{GRANOLA_BASE}/v1/notes"
            if params:
                url += "?" + urllib.parse.urlencode(params)
            page = _request_json(url, headers=headers)
            notes = page.get("notes") or page.get("data") or []
            for listed_note in notes:
                note = _granola_detail(headers, listed_note)
                people = _external_attendees(note)
                if not people:
                    skipped += 1
                    continue
                summary = _summary_text(
                    note.get("summary")
                    or note.get("enhanced_notes")
                    or note.get("notes")
                )
                fields = parse_template_sections(summary)
                started_at = _granola_start(note)
                past_meeting = True
                if started_at:
                    try:
                        parsed = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
                        past_meeting = parsed <= datetime.now(parsed.tzinfo)
                    except ValueError:
                        pass
                for person in people:
                    payload = {
                        **person,
                        **fields,
                        "stage": "Demo'd" if past_meeting else "Demo Scheduled",
                        "demo_completed_at": started_at if past_meeting else None,
                        "demo_scheduled_for": None if past_meeting else started_at,
                        "source_updated_at": note.get("updated_at"),
                    }
                    prospect, _ = crm_db.upsert_prospect(
                        conn, payload, source="granola", preserve_local=True
                    )
                    crm_db.save_note(
                        conn,
                        prospect["id"],
                        {
                            "external_granola_id": _granola_note_id(note),
                            "title": note.get("title") or "Granola meeting",
                            "summary": summary,
                            "meeting_started_at": started_at,
                            "web_url": note.get("web_url"),
                            "raw_json": note,
                        },
                    )
                    imported += 1
            conn.commit()
            cursor = page.get("cursor") or page.get("next_cursor")
            if not page.get("hasMore") and not page.get("has_more"):
                break
            if not cursor:
                break
        crm_db.finish_sync(conn, sync_id, imported=imported, skipped=skipped)
        return {
            "source": "granola",
            "imported": imported,
            "skipped": skipped,
            "mode": "read_only",
        }
    except Exception as exc:
        crm_db.finish_sync(conn, sync_id, imported=imported, skipped=skipped, error=str(exc))
        raise


def _calendar_person(title: str) -> str | None:
    patterns = [
        r"^(.+?)\s+and\s+Shane\s+Mason$",
        r"^Shane\s+Mason\s+and\s+(.+?)$",
        r"^(.+?)\s+\+\s+Shane$",
    ]
    for pattern in patterns:
        match = re.match(pattern, (title or "").strip(), flags=re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return None


def import_calendar_cache(
    conn: sqlite3.Connection,
    path: str | Path,
    *,
    today: date | None = None,
) -> dict:
    sync_id = crm_db.start_sync(conn, "calendar_cache")
    imported, skipped = 0, 0
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        current = today or date.today()
        for event in payload.get("events") or []:
            full_name = _calendar_person(event.get("title") or "")
            event_date = event.get("date")
            if not full_name or not event_date:
                skipped += 1
                continue
            event_time = event.get("time") or "12:00"
            scheduled = f"{event_date}T{event_time}:00"
            past = event_date < current.isoformat()
            crm_db.upsert_prospect(
                conn,
                {
                    "full_name": full_name,
                    "stage": "Demo'd" if past else "Demo Scheduled",
                    "demo_completed_at": scheduled if past else None,
                    "demo_scheduled_for": None if past else scheduled,
                },
                source="calendar_cache",
                preserve_local=True,
            )
            imported += 1
        conn.commit()
        crm_db.finish_sync(conn, sync_id, imported=imported, skipped=skipped)
        return {
            "source": "calendar_cache",
            "imported": imported,
            "skipped": skipped,
            "mode": "local_file",
        }
    except Exception as exc:
        crm_db.finish_sync(conn, sync_id, imported=imported, skipped=skipped, error=str(exc))
        raise

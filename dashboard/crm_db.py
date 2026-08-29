"""Database-backed CRM for the Gemifi Command Center.

Attio remains the production CRM while this database runs in shadow mode.
External integrations may import data, but this module never writes to Attio
or sends email. SQLite remains available for local development and unit tests;
production uses PostgreSQL through ``DATABASE_URL``.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "command-center.db"

STAGES = [
    "No Stage",
    "Demo Scheduled",
    "Demo'd",
    "Following Up",
    "File requested",
    "Working session / Trial",
    "Firm review",
    "Won",
    "Lost",
    "Nurture",
    "No-Show",
]

PRIORITIES = [
    "Unqualified",
    "P1 - Follow up now",
    "P2 - Follow up later",
    "P3 - Nurture only",
    "DQ - Do not pursue",
]

FIRM_TYPES = ["Unknown", "Independent RIA", "Captive / BD", "CPA firm", "Other"]

_CURRENT_ACTOR: ContextVar[str | None] = ContextVar(
    "command_center_actor", default=None
)


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def db_path() -> Path:
    configured = os.environ.get("COMMAND_CENTER_DB")
    return Path(configured).expanduser() if configured else DEFAULT_DB_PATH


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


def database_label() -> str:
    return "PostgreSQL (DATABASE_URL)" if database_url() else str(db_path())


@contextmanager
def actor_context(email: str | None):
    """Attribute CRM changes made during one authenticated request."""
    token = _CURRENT_ACTOR.set(email)
    try:
        yield
    finally:
        _CURRENT_ACTOR.reset(token)


def _postgres_dsn(value: str) -> str:
    if value.startswith("postgresql+psycopg://"):
        return value.replace("postgresql+psycopg://", "postgresql://", 1)
    if value.startswith("postgres://"):
        return value.replace("postgres://", "postgresql://", 1)
    return value


def _database_connect_timeout(environ=None) -> int:
    values = os.environ if environ is None else environ
    try:
        timeout = int(values.get("DATABASE_CONNECT_TIMEOUT", "10"))
    except (TypeError, ValueError) as exc:
        raise RuntimeError("DATABASE_CONNECT_TIMEOUT must be a positive integer") from exc
    if timeout < 1:
        raise RuntimeError("DATABASE_CONNECT_TIMEOUT must be a positive integer")
    return timeout


def _postgres_sql(statement: str) -> str:
    """Translate this module's DB-API qmark parameters for Psycopg."""
    return statement.replace("?", "%s")


def _expected_alembic_heads() -> set[str]:
    """Load the migration heads that the running application expects."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return set(ScriptDirectory.from_config(config).get_heads())


class DatabaseConnection:
    """Small compatibility wrapper for sqlite3 and Psycopg connections."""

    def __init__(self, raw: Any, dialect: str):
        self.raw = raw
        self.dialect = dialect

    def execute(self, statement: str, parameters=None):
        sql = _postgres_sql(statement) if self.dialect == "postgresql" else statement
        return self.raw.execute(sql, parameters or ())

    def executescript(self, script: str):
        if self.dialect != "sqlite":
            raise RuntimeError("Schema changes must run through Alembic on PostgreSQL")
        return self.raw.executescript(script)

    def commit(self) -> None:
        self.raw.commit()

    def rollback(self) -> None:
        self.raw.rollback()

    def close(self) -> None:
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        try:
            self.rollback() if exc_type else self.commit()
        finally:
            self.close()
        return False


def connect(path: str | Path | None = None) -> DatabaseConnection:
    if path is None and database_url():
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL requires the psycopg dependency; install requirements.txt"
            ) from exc
        raw = psycopg.connect(
            _postgres_dsn(database_url() or ""),
            connect_timeout=_database_connect_timeout(),
            row_factory=dict_row,
        )
        return DatabaseConnection(raw, "postgresql")

    target = Path(path) if path is not None else db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = sqlite3.connect(target, timeout=30)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    raw.execute("PRAGMA journal_mode = WAL")
    return DatabaseConnection(raw, "sqlite")


def init_db(path: str | Path | None = None) -> Path | str:
    if path is None and database_url():
        try:
            with connect() as conn:
                current_heads = {
                    str(row["version_num"])
                    for row in conn.execute(
                        "SELECT version_num FROM alembic_version"
                    ).fetchall()
                }
                if current_heads != _expected_alembic_heads():
                    raise RuntimeError("PostgreSQL migrations are not at the current head")
                conn.execute("SELECT 1 FROM settings LIMIT 1").fetchone()
                _seed_settings(conn)
                _seed_sequences(conn)
        except Exception as exc:
            raise RuntimeError(
                "PostgreSQL schema is not ready; run `python3 -m alembic upgrade head`"
            ) from exc
        return "PostgreSQL"

    target = Path(path) if path is not None else db_path()
    with connect(target) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS prospects (
                id TEXT PRIMARY KEY,
                external_attio_id TEXT UNIQUE,
                full_name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                email TEXT,
                company TEXT,
                title TEXT,
                firm_type TEXT NOT NULL DEFAULT 'Unknown',
                priority TEXT NOT NULL DEFAULT 'Unqualified',
                qualification_reason TEXT,
                disqualification_reason TEXT,
                stage TEXT NOT NULL DEFAULT 'No Stage',
                demo_scheduled_for TEXT,
                demo_completed_at TEXT,
                next_follow_up_due TEXT,
                agreed_next_step TEXT,
                unique_hook TEXT,
                client_scenario TEXT,
                objections TEXT,
                file_requested INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'manual',
                source_updated_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE UNIQUE INDEX IF NOT EXISTS prospects_email_unique
                ON prospects(lower(email)) WHERE email IS NOT NULL AND email != '';
            CREATE INDEX IF NOT EXISTS prospects_stage_idx ON prospects(stage);
            CREATE INDEX IF NOT EXISTS prospects_followup_idx ON prospects(next_follow_up_due);

            CREATE TABLE IF NOT EXISTS meeting_notes (
                id TEXT PRIMARY KEY,
                prospect_id TEXT NOT NULL REFERENCES prospects(id) ON DELETE CASCADE,
                external_granola_id TEXT UNIQUE,
                title TEXT NOT NULL,
                summary TEXT,
                meeting_started_at TEXT,
                web_url TEXT,
                raw_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sequence_templates (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                audience TEXT NOT NULL,
                description TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sequence_steps (
                id TEXT PRIMARY KEY,
                sequence_id TEXT NOT NULL REFERENCES sequence_templates(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                delay_days INTEGER NOT NULL,
                subject_template TEXT NOT NULL,
                body_template TEXT NOT NULL,
                requires_manual_review INTEGER NOT NULL DEFAULT 1,
                UNIQUE(sequence_id, position)
            );

            CREATE TABLE IF NOT EXISTS enrollments (
                id TEXT PRIMARY KEY,
                prospect_id TEXT NOT NULL REFERENCES prospects(id) ON DELETE CASCADE,
                sequence_id TEXT NOT NULL REFERENCES sequence_templates(id),
                status TEXT NOT NULL DEFAULT 'draft',
                enrolled_at TEXT NOT NULL,
                exited_at TEXT,
                exit_reason TEXT
            );

            CREATE INDEX IF NOT EXISTS enrollments_prospect_idx ON enrollments(prospect_id);

            CREATE TABLE IF NOT EXISTS followup_drafts (
                id TEXT PRIMARY KEY,
                prospect_id TEXT NOT NULL REFERENCES prospects(id) ON DELETE CASCADE,
                enrollment_id TEXT NOT NULL REFERENCES enrollments(id) ON DELETE CASCADE,
                step_position INTEGER NOT NULL,
                scheduled_for TEXT NOT NULL,
                to_email TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending_approval',
                gmail_draft_id TEXT,
                reviewed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(enrollment_id, step_position)
            );

            CREATE INDEX IF NOT EXISTS followup_drafts_status_idx
                ON followup_drafts(status, scheduled_for);

            CREATE TABLE IF NOT EXISTS activities (
                id TEXT PRIMARY KEY,
                prospect_id TEXT REFERENCES prospects(id) ON DELETE CASCADE,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                detail TEXT,
                actor_email TEXT,
                occurred_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sync_runs (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                imported_count INTEGER NOT NULL DEFAULT 0,
                skipped_count INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                actor_email TEXT,
                started_at TEXT NOT NULL,
                finished_at TEXT
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        _upgrade_sqlite_columns(conn)
        _seed_settings(conn)
        _seed_sequences(conn)
    return target


def _upgrade_sqlite_columns(conn: DatabaseConnection) -> None:
    """Apply additive local-only compatibility changes to existing SQLite files."""
    activities = {row["name"] for row in conn.execute("PRAGMA table_info(activities)")}
    if "actor_email" not in activities:
        conn.execute("ALTER TABLE activities ADD COLUMN actor_email TEXT")
    sync_runs = {row["name"] for row in conn.execute("PRAGMA table_info(sync_runs)")}
    if "actor_email" not in sync_runs:
        conn.execute("ALTER TABLE sync_runs ADD COLUMN actor_email TEXT")


def _seed_settings(conn: DatabaseConnection) -> None:
    now = utcnow()
    defaults = {
        "shadow_mode": "1",
        "attio_write_enabled": "0",
        "email_delivery_enabled": "0",
        "gmail_mode": "drafts_only",
    }
    for key, value in defaults.items():
        conn.execute(
            """
            INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (key, value, now),
        )


def _seed_sequences(conn: DatabaseConnection) -> None:
    now = utcnow()
    sequences = [
        {
            "id": "seq-independent-ria",
            "name": "Post-Demo · Independent RIA",
            "audience": "independent",
            "description": "Real-client-file follow-up for independent RIAs and CPA firms.",
            "steps": [
                (
                    1,
                    0,
                    "Your Gemifi demo — and putting your client's data in it",
                    """Hi {{first_name}},

Thanks for the time today. The piece that stuck with me: {{unique_hook}}. That's exactly what Gemifi is built for.

Quick recap of what we walked through:

- [workflow they reacted to]
- [second workflow or planning question]

The fastest way to know if it fits your practice is to try it on your own data, not my sample. Send me a de-identified custodian export for one real client and I'll import it so you can review the structured records and planning view.

[Choose one next step: reply with the file, or book a working session.]

Talk soon,
Shane""",
                ),
                (
                    2,
                    3,
                    "Re: Your Gemifi demo",
                    """Hi {{first_name}},

Circling back on loading one of your real client files into Gemifi. I'm still happy to do it whenever you have a de-identified export handy. No rush; I just didn't want it to slip.

Shane""",
                ),
                (
                    3,
                    7,
                    "A resource for your equity-comp clients",
                    """Hi {{first_name}},

No ask here, just something useful. Most advisors underestimate how often an AMT or cost-basis issue is hiding in a client's equity history: [add the most relevant resource link].

Given {{client_scenario}}, it may be relevant. Whenever you want to see how it plays out on your own client data, send a de-identified file and I'll turn it around.

Shane""",
                ),
                (
                    4,
                    14,
                    "Should I close the loop?",
                    """Hi {{first_name}},

I don't want to keep nudging if the timing isn't right. It is completely fine to say "not now" and I'll check back down the road.

If it is worth a look, the quickest next step is still one real de-identified client file. Either way, a one-line reply is helpful.

Thanks again,
Shane""",
                ),
            ],
        },
        {
            "id": "seq-captive-bd",
            "name": "Post-Demo · Captive / BD",
            "audience": "captive",
            "description": "Firm-approval follow-up for captive and broker-dealer advisors.",
            "steps": [
                (
                    1,
                    0,
                    "Your Gemifi demo — and the fastest path to using it at {{company}}",
                    """Hi {{first_name}},

Thanks for the time today. {{unique_hook}}. You clearly have the clients this is built for.

At a firm like {{company}}, the home office generally needs to clear an outside vendor before it can be used with client data. We keep the security and compliance material ready and return firm questionnaires within 48 hours.

If you open an outside-vendor review with your compliance or risk team, I can handle the questionnaire. Want me to send a short blurb you can forward internally?

Thanks again,
Shane""",
                ),
                (
                    2,
                    3,
                    "Re: Your Gemifi demo",
                    """Hi {{first_name}},

Circling back. If it is easier to start on the compliance side, say the word and I'll send the short forwardable blurb to begin your firm's outside-vendor review.

Shane""",
                ),
                (
                    3,
                    7,
                    "Making the vendor review easy for your firm",
                    """Hi {{first_name}},

No ask, just a useful reference for your compliance team: [add Gemifi trust-page link].

Given {{client_scenario}}, the clients are clearly there. I'm happy to make the approval part painless whenever you're ready.

Shane""",
                ),
                (
                    4,
                    14,
                    "Should I close the loop?",
                    """Hi {{first_name}},

I don't want to keep nudging if the timing or firm-approval path isn't right just now. It is completely fine to say "not yet" and I'll check back later.

If it is worth moving on, one reply and I'll send the forwardable blurb to start the vendor review.

Thanks again,
Shane""",
                ),
            ],
        },
    ]
    for sequence in sequences:
        conn.execute(
            """
            INSERT INTO sequence_templates
                (id, name, audience, description, active, created_at, updated_at)
            VALUES (?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (
                sequence["id"],
                sequence["name"],
                sequence["audience"],
                sequence["description"],
                now,
                now,
            ),
        )
        for position, delay_days, subject, body in sequence["steps"]:
            conn.execute(
                """
                INSERT INTO sequence_steps
                    (id, sequence_id, position, delay_days, subject_template,
                     body_template, requires_manual_review)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT DO NOTHING
                """,
                (
                    f"{sequence['id']}-step-{position}",
                    sequence["id"],
                    position,
                    delay_days,
                    subject,
                    body,
                ),
            )


def normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def _clean(value):
    if isinstance(value, str):
        return value.strip()
    return value


def _dict(row: object | None):
    return dict(row) if row else None


def log_activity(
    conn: DatabaseConnection,
    prospect_id: str | None,
    kind: str,
    title: str,
    detail: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO activities(
            id, prospect_id, kind, title, detail, actor_email, occurred_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            prospect_id,
            kind,
            title,
            detail,
            _CURRENT_ACTOR.get(),
            utcnow(),
        ),
    )


def upsert_prospect(
    conn: DatabaseConnection,
    payload: dict,
    *,
    source: str = "manual",
    preserve_local: bool = True,
) -> tuple[dict, bool]:
    data = {key: _clean(value) for key, value in payload.items()}
    full_name = data.get("full_name") or data.get("name") or ""
    if not full_name:
        raise ValueError("full_name is required")
    email = (data.get("email") or "").lower() or None
    external_attio_id = data.get("external_attio_id") or None
    normalized = normalize_name(full_name)

    row = None
    if external_attio_id:
        row = conn.execute(
            "SELECT * FROM prospects WHERE external_attio_id = ?", (external_attio_id,)
        ).fetchone()
    if not row and email:
        row = conn.execute(
            "SELECT * FROM prospects WHERE lower(email) = lower(?)", (email,)
        ).fetchone()
    if not row and normalized:
        row = conn.execute(
            "SELECT * FROM prospects WHERE normalized_name = ? ORDER BY created_at LIMIT 1",
            (normalized,),
        ).fetchone()

    now = utcnow()
    allowed = {
        "external_attio_id",
        "full_name",
        "email",
        "company",
        "title",
        "firm_type",
        "priority",
        "qualification_reason",
        "disqualification_reason",
        "stage",
        "demo_scheduled_for",
        "demo_completed_at",
        "next_follow_up_due",
        "agreed_next_step",
        "unique_hook",
        "client_scenario",
        "objections",
        "file_requested",
    }
    values = {key: data.get(key) for key in allowed if key in data}
    values["full_name"] = full_name
    values["normalized_name"] = normalized
    values["email"] = email
    values["source"] = source
    values["source_updated_at"] = data.get("source_updated_at") or now
    values["updated_at"] = now

    if row:
        current = dict(row)
        updates = {}
        for key, value in values.items():
            if key in {"full_name", "normalized_name", "source", "source_updated_at", "updated_at"}:
                updates[key] = value
            elif value not in (None, ""):
                if preserve_local and source != "manual" and current.get(key) not in (None, "", "No Stage", "Unknown", "Unqualified"):
                    continue
                updates[key] = int(bool(value)) if key == "file_requested" else value
        assignments = ", ".join(f"{key} = ?" for key in updates)
        conn.execute(
            f"UPDATE prospects SET {assignments} WHERE id = ?",
            [*updates.values(), row["id"]],
        )
        prospect_id = row["id"]
        created = False
    else:
        prospect_id = str(uuid.uuid4())
        defaults = {
            "firm_type": "Unknown",
            "priority": "Unqualified",
            "stage": "No Stage",
            "file_requested": 0,
        }
        defaults.update(values)
        columns = ["id", "created_at", *defaults.keys()]
        placeholders = ", ".join("?" for _ in columns)
        conn.execute(
            f"INSERT INTO prospects ({', '.join(columns)}) VALUES ({placeholders})",
            [prospect_id, now, *defaults.values()],
        )
        created = True
        log_activity(conn, prospect_id, "prospect_created", f"Added {full_name}", f"Source: {source}")

    return get_prospect(conn, prospect_id), created


def update_prospect(conn: DatabaseConnection, prospect_id: str, payload: dict) -> dict:
    row = conn.execute("SELECT * FROM prospects WHERE id = ?", (prospect_id,)).fetchone()
    if not row:
        raise KeyError("prospect not found")
    allowed = {
        "full_name",
        "email",
        "company",
        "title",
        "firm_type",
        "priority",
        "qualification_reason",
        "disqualification_reason",
        "stage",
        "demo_scheduled_for",
        "demo_completed_at",
        "next_follow_up_due",
        "agreed_next_step",
        "unique_hook",
        "client_scenario",
        "objections",
        "file_requested",
    }
    updates = {key: _clean(value) for key, value in payload.items() if key in allowed}
    if "full_name" in updates:
        if not updates["full_name"]:
            raise ValueError("full_name cannot be empty")
        updates["normalized_name"] = normalize_name(updates["full_name"])
    if "email" in updates:
        updates["email"] = (updates["email"] or "").lower() or None
    if "file_requested" in updates:
        updates["file_requested"] = int(bool(updates["file_requested"]))
    if not updates:
        return get_prospect(conn, prospect_id)
    updates["source"] = "manual"
    updates["updated_at"] = utcnow()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    conn.execute(
        f"UPDATE prospects SET {assignments} WHERE id = ?",
        [*updates.values(), prospect_id],
    )
    changed = ", ".join(sorted(set(updates) - {"updated_at", "source"}))
    log_activity(conn, prospect_id, "prospect_updated", "Updated prospect", changed)
    return get_prospect(conn, prospect_id)


def get_prospect(conn: DatabaseConnection, prospect_id: str) -> dict:
    row = conn.execute("SELECT * FROM prospects WHERE id = ?", (prospect_id,)).fetchone()
    if not row:
        raise KeyError("prospect not found")
    out = dict(row)
    out["file_requested"] = bool(out["file_requested"])
    out["notes"] = [
        dict(note)
        for note in conn.execute(
            """
            SELECT id, external_granola_id, title, summary, meeting_started_at, web_url
            FROM meeting_notes WHERE prospect_id = ?
            ORDER BY coalesce(meeting_started_at, created_at) DESC
            """,
            (prospect_id,),
        ).fetchall()
    ]
    out["activities"] = [
        dict(activity)
        for activity in conn.execute(
            """
            SELECT kind, title, detail, actor_email, occurred_at
            FROM activities WHERE prospect_id = ?
            ORDER BY occurred_at DESC LIMIT 30
            """,
            (prospect_id,),
        ).fetchall()
    ]
    return out


def list_prospects(
    conn: DatabaseConnection,
    *,
    stage: str | None = None,
    search: str | None = None,
    limit: int = 500,
) -> list[dict]:
    where, args = [], []
    if stage:
        where.append("stage = ?")
        args.append(stage)
    if search:
        where.append(
            "(lower(full_name) LIKE ? OR lower(coalesce(email,'')) LIKE ? "
            "OR lower(coalesce(company,'')) LIKE ?)"
        )
        token = f"%{search.lower()}%"
        args.extend([token, token, token])
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    rows = conn.execute(
        f"""
        SELECT p.*,
               (SELECT count(*) FROM meeting_notes n WHERE n.prospect_id = p.id) AS note_count,
               (SELECT count(*) FROM followup_drafts d
                WHERE d.prospect_id = p.id AND d.status = 'pending_approval') AS pending_drafts
        FROM prospects p
        {clause}
        ORDER BY
            CASE p.priority
                WHEN 'P1 - Follow up now' THEN 1
                WHEN 'P2 - Follow up later' THEN 2
                WHEN 'Unqualified' THEN 3
                WHEN 'P3 - Nurture only' THEN 4
                ELSE 5
            END,
            coalesce(p.next_follow_up_due, p.demo_scheduled_for, '9999-12-31'),
            p.full_name
        LIMIT ?
        """,
        [*args, min(max(limit, 1), 1000)],
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["file_requested"] = bool(item["file_requested"])
        out.append(item)
    return out


def summary(conn: DatabaseConnection) -> dict:
    today = date.today().isoformat()
    counts = {
        row["stage"]: row["count"]
        for row in conn.execute(
            "SELECT stage, count(*) AS count FROM prospects GROUP BY stage"
        ).fetchall()
    }
    priority_counts = {
        row["priority"]: row["count"]
        for row in conn.execute(
            "SELECT priority, count(*) AS count FROM prospects GROUP BY priority"
        ).fetchall()
    }
    due = conn.execute(
        """
        SELECT count(*) AS count FROM prospects
        WHERE next_follow_up_due IS NOT NULL
          AND substr(next_follow_up_due, 1, 10) <= ?
          AND stage NOT IN ('Won', 'Lost')
          AND priority NOT IN ('P3 - Nurture only', 'DQ - Do not pursue')
        """,
        (today,),
    ).fetchone()["count"]
    upcoming = conn.execute(
        """
        SELECT count(*) AS count FROM prospects
        WHERE stage = 'Demo Scheduled'
          AND demo_scheduled_for IS NOT NULL
          AND substr(demo_scheduled_for, 1, 10) >= ?
        """,
        (today,),
    ).fetchone()["count"]
    pending = conn.execute(
        "SELECT count(*) AS count FROM followup_drafts WHERE status = 'pending_approval'"
    ).fetchone()["count"]
    settings = {
        row["key"]: row["value"]
        for row in conn.execute("SELECT key, value FROM settings").fetchall()
    }
    last_syncs = [
        dict(row)
        for row in conn.execute(
            """
            SELECT source, status, imported_count, skipped_count, error, finished_at
            FROM sync_runs
            WHERE id IN (SELECT max(id) FROM sync_runs GROUP BY source)
            ORDER BY finished_at DESC
            """
        ).fetchall()
    ]
    return {
        "total": sum(counts.values()),
        "by_stage": counts,
        "by_priority": priority_counts,
        "followups_due": due,
        "upcoming_demos": upcoming,
        "pending_drafts": pending,
        "settings": settings,
        "last_syncs": last_syncs,
        "stages": STAGES,
        "priorities": PRIORITIES,
        "firm_types": FIRM_TYPES,
    }


def save_note(conn: DatabaseConnection, prospect_id: str, payload: dict) -> tuple[dict, bool]:
    external_id = payload.get("external_granola_id")
    row = None
    if external_id:
        row = conn.execute(
            "SELECT * FROM meeting_notes WHERE external_granola_id = ?", (external_id,)
        ).fetchone()
    now = utcnow()
    values = {
        "title": payload.get("title") or "Granola meeting",
        "summary": payload.get("summary"),
        "meeting_started_at": payload.get("meeting_started_at"),
        "web_url": payload.get("web_url"),
        "raw_json": json.dumps(payload.get("raw_json"), ensure_ascii=True)
        if payload.get("raw_json") is not None
        else None,
        "updated_at": now,
    }
    if row:
        conn.execute(
            """
            UPDATE meeting_notes
            SET prospect_id = ?, title = ?, summary = ?, meeting_started_at = ?,
                web_url = ?, raw_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                prospect_id,
                values["title"],
                values["summary"],
                values["meeting_started_at"],
                values["web_url"],
                values["raw_json"],
                values["updated_at"],
                row["id"],
            ),
        )
        note_id, created = row["id"], False
    else:
        note_id, created = str(uuid.uuid4()), True
        conn.execute(
            """
            INSERT INTO meeting_notes
                (id, prospect_id, external_granola_id, title, summary,
                 meeting_started_at, web_url, raw_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                note_id,
                prospect_id,
                external_id,
                values["title"],
                values["summary"],
                values["meeting_started_at"],
                values["web_url"],
                values["raw_json"],
                now,
                now,
            ),
        )
        log_activity(
            conn,
            prospect_id,
            "granola_note_imported",
            f"Imported Granola note: {values['title']}",
            values["meeting_started_at"],
        )
    return _dict(
        conn.execute("SELECT * FROM meeting_notes WHERE id = ?", (note_id,)).fetchone()
    ), created


def list_sequences(conn: DatabaseConnection) -> list[dict]:
    sequences = []
    rows = conn.execute(
        "SELECT * FROM sequence_templates WHERE active = 1 ORDER BY name"
    ).fetchall()
    for row in rows:
        item = dict(row)
        item["steps"] = [
            dict(step)
            for step in conn.execute(
                """
                SELECT position, delay_days, subject_template, body_template,
                       requires_manual_review
                FROM sequence_steps WHERE sequence_id = ? ORDER BY position
                """,
                (row["id"],),
            ).fetchall()
        ]
        sequences.append(item)
    return sequences


def _render_template(template: str, prospect: dict) -> str:
    first_name = (prospect.get("full_name") or "").split()[0] or "there"
    values = {
        "first_name": first_name,
        "unique_hook": prospect.get("unique_hook") or "[add the moment that landed]",
        "client_scenario": prospect.get("client_scenario") or "[add their client scenario]",
        "company": prospect.get("company") or "[firm name]",
        "firm_type": prospect.get("firm_type") or "Unknown",
        "agreed_next_step": prospect.get("agreed_next_step") or "[choose the next step]",
    }
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace("{{" + key + "}}", str(value))
    return rendered


def enroll_prospect(
    conn: DatabaseConnection,
    prospect_id: str,
    sequence_id: str | None = None,
    *,
    start_at: str | None = None,
) -> dict:
    prospect = get_prospect(conn, prospect_id)
    if not prospect.get("email"):
        raise ValueError("An email address is required before drafts can be created")
    if prospect.get("priority") in {"P3 - Nurture only", "DQ - Do not pursue"}:
        raise ValueError("This prospect is excluded from post-demo sequences")

    if sequence_id:
        sequence = conn.execute(
            "SELECT * FROM sequence_templates WHERE id = ? AND active = 1",
            (sequence_id,),
        ).fetchone()
    else:
        audience = "captive" if prospect.get("firm_type") == "Captive / BD" else "independent"
        sequence = conn.execute(
            "SELECT * FROM sequence_templates WHERE audience = ? AND active = 1",
            (audience,),
        ).fetchone()
    if not sequence:
        raise ValueError("No active sequence matches this prospect")

    existing = conn.execute(
        """
        SELECT id FROM enrollments
        WHERE prospect_id = ? AND sequence_id = ? AND status IN ('draft', 'active')
        ORDER BY enrolled_at DESC LIMIT 1
        """,
        (prospect_id, sequence["id"]),
    ).fetchone()
    if existing:
        return get_enrollment(conn, existing["id"])

    base = datetime.now().astimezone()
    if start_at:
        parsed = datetime.fromisoformat(start_at.replace("Z", "+00:00"))
        base = parsed if parsed.tzinfo else parsed.astimezone()
    enrollment_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO enrollments(id, prospect_id, sequence_id, status, enrolled_at)
        VALUES (?, ?, ?, 'draft', ?)
        """,
        (enrollment_id, prospect_id, sequence["id"], utcnow()),
    )
    steps = conn.execute(
        "SELECT * FROM sequence_steps WHERE sequence_id = ? ORDER BY position",
        (sequence["id"],),
    ).fetchall()
    now = utcnow()
    for step in steps:
        scheduled = _business_day(base + timedelta(days=step["delay_days"]))
        conn.execute(
            """
            INSERT INTO followup_drafts
                (id, prospect_id, enrollment_id, step_position, scheduled_for,
                 to_email, subject, body, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending_approval', ?, ?)
            """,
            (
                str(uuid.uuid4()),
                prospect_id,
                enrollment_id,
                step["position"],
                scheduled.isoformat(),
                prospect["email"],
                _render_template(step["subject_template"], prospect),
                _render_template(step["body_template"], prospect),
                now,
                now,
            ),
        )
    log_activity(
        conn,
        prospect_id,
        "sequence_drafted",
        f"Created drafts for {sequence['name']}",
        "No email was sent.",
    )
    return get_enrollment(conn, enrollment_id)


def _business_day(value: datetime) -> datetime:
    while value.weekday() >= 5:
        value += timedelta(days=1)
    return value


def get_enrollment(conn: DatabaseConnection, enrollment_id: str) -> dict:
    row = conn.execute(
        """
        SELECT e.*, s.name AS sequence_name
        FROM enrollments e JOIN sequence_templates s ON s.id = e.sequence_id
        WHERE e.id = ?
        """,
        (enrollment_id,),
    ).fetchone()
    if not row:
        raise KeyError("enrollment not found")
    out = dict(row)
    out["drafts"] = [
        dict(draft)
        for draft in conn.execute(
            """
            SELECT * FROM followup_drafts
            WHERE enrollment_id = ? ORDER BY step_position
            """,
            (enrollment_id,),
        ).fetchall()
    ]
    return out


def list_drafts(conn: DatabaseConnection, status: str | None = None) -> list[dict]:
    where, args = "", []
    if status:
        where, args = "WHERE d.status = ?", [status]
    return [
        dict(row)
        for row in conn.execute(
            f"""
            SELECT d.*, p.full_name, p.company, p.priority, s.name AS sequence_name
            FROM followup_drafts d
            JOIN prospects p ON p.id = d.prospect_id
            JOIN enrollments e ON e.id = d.enrollment_id
            JOIN sequence_templates s ON s.id = e.sequence_id
            {where}
            ORDER BY d.scheduled_for, p.full_name, d.step_position
            """,
            args,
        ).fetchall()
    ]


def update_draft(conn: DatabaseConnection, draft_id: str, payload: dict) -> dict:
    row = conn.execute("SELECT * FROM followup_drafts WHERE id = ?", (draft_id,)).fetchone()
    if not row:
        raise KeyError("draft not found")
    allowed_status = {"pending_approval", "ready_for_gmail", "skipped"}
    updates = {}
    for key in ("subject", "body", "scheduled_for"):
        if key in payload:
            updates[key] = payload[key]
    if "status" in payload:
        if payload["status"] not in allowed_status:
            raise ValueError("Invalid draft status")
        updates["status"] = payload["status"]
        if payload["status"] == "ready_for_gmail":
            updates["reviewed_at"] = utcnow()
    if not updates:
        return dict(row)
    updates["updated_at"] = utcnow()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    conn.execute(
        f"UPDATE followup_drafts SET {assignments} WHERE id = ?",
        [*updates.values(), draft_id],
    )
    return dict(
        conn.execute("SELECT * FROM followup_drafts WHERE id = ?", (draft_id,)).fetchone()
    )


def start_sync(conn: DatabaseConnection, source: str) -> str:
    sync_id = f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{uuid.uuid4().hex[:8]}"
    conn.execute(
        """
        INSERT INTO sync_runs(id, source, status, actor_email, started_at)
        VALUES (?, ?, 'running', ?, ?)
        """,
        (sync_id, source, _CURRENT_ACTOR.get(), utcnow()),
    )
    conn.commit()
    return sync_id


def finish_sync(
    conn: DatabaseConnection,
    sync_id: str,
    *,
    imported: int = 0,
    skipped: int = 0,
    error: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE sync_runs
        SET status = ?, imported_count = ?, skipped_count = ?, error = ?, finished_at = ?
        WHERE id = ?
        """,
        ("failed" if error else "completed", imported, skipped, error, utcnow(), sync_id),
    )
    conn.commit()

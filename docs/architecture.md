# Architecture

## Purpose

The Command Center is a narrow CRM for Gemifi's demo-to-follow-up workflow. It
does not attempt to replace every Attio feature.

## Shadow-mode data flow

```text
Attio (read only) --------\
                           \
Granola (read only) --------> CRM database ----------> Command Center UI
                           /    | SQLite (local)           |
Calendar cache ----------/     | PostgreSQL (managed)     |
                                                            v
                                                 Follow-up drafts
                                                 (manual review only)
```

## Safety boundaries

- `crm_integrations.py` exposes import functions only.
- The Attio connector issues `GET` and record-query requests; it has no update
  function.
- The Granola connector retrieves notes; it has no mutation function.
- The sequence engine writes to `followup_drafts`; it does not call Gmail.
- `email_delivery_enabled` and `attio_write_enabled` are seeded to `0`.
- The UI labels every draft and import surface as local/read-only.
- Managed requests require direct Cloud Run IAP and a second signed-JWT check in
  the application; unsigned identity headers are ignored.
- Browser mutations require JSON plus a custom CSRF header and pass origin/fetch
  metadata checks.
- PostgreSQL schema changes run only through Alembic.
- Activity and sync audit records attribute authenticated operator email.

## Core records

- `prospects`: contact identity, qualification, demo stage, and next action.
- `meeting_notes`: Granola summaries associated with prospects.
- `sequence_templates` and `sequence_steps`: the RIA and Captive/BD playbooks.
- `enrollments`: a local record of sequence assignment.
- `followup_drafts`: scheduled working drafts and review status.
- `activities`: prospect-level audit trail.
- `sync_runs`: import results and failures.

## Matching rules

Imports match prospects in this order:

1. Attio record ID.
2. Exact lowercase email.
3. Normalized full name.

Imported blank values never replace populated local values. Manual edits take
precedence over later imports.

## Next integration milestones

1. Google Calendar OAuth and incremental event sync.
2. Gmail OAuth with draft creation only.
3. Reply and meeting detection to exit a sequence.
4. Granola metadata enrichment when the template headings are absent.
5. Approved central Pulumi resources and a protected staging deployment.

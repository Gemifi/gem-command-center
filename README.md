# Gemifi Command Center

An internal operating system for Gemifi demos, prospect qualification, and
post-demo follow-up.

The CRM currently runs in **shadow mode** alongside Attio:

- Attio imports are read-only.
- Granola imports are read-only.
- Calendar cache imports write only to the local database.
- Sequences create local drafts that require review.
- There is no email-sending code and no Attio write-back code.

The dashboard ships with synthetic sample metrics. Replace
`dashboard/inputs.json` and regenerate `dashboard/data.js` before using the
operating dashboard with real company data. Never commit generated live data.

## Run locally

The local application uses Python's standard library and SQLite. No package
install is required for the local-only path.

```bash
python3 dashboard/server.py
```

Then open `http://127.0.0.1:8765`.

The first run creates `data/command-center.db`. That file contains CRM data and
is intentionally ignored by Git.

Local authentication is disabled by default. Managed environments detect Cloud
Run and fail closed unless signed Google IAP authentication is configured.

## PostgreSQL and migrations

Install the pinned production dependencies before using PostgreSQL or Alembic:

```bash
python3 -m pip install --requirement requirements.txt
DATABASE_URL=postgresql://... python3 -m alembic upgrade head
```

When `DATABASE_URL` is set, the application requires a migrated PostgreSQL
schema and will not auto-create production tables.

## Configure imports

Keep real keys outside this repository. Set `GEMIFI_DASHBOARD_ENV` to an env
file stored outside Google Drive:

```bash
export GEMIFI_DASHBOARD_ENV="$HOME/.config/gemifi/command-center.env"
python3 dashboard/server.py
```

Relevant variables are documented in `.env.example`.

To regenerate the public sample dashboard without calling external services:

```bash
GEMIFI_NO_LIVE=1 python3 dashboard/build_data.py
```

## Current workflow

1. Import demo records from Attio.
2. Import Granola notes or the existing calendar cache.
3. Qualify each completed demo as P1, P2, P3, or DQ.
4. Choose the RIA or Captive/BD branch using `Firm type`.
5. Create the four local follow-up drafts.
6. Review and edit every draft before any future Gmail integration.

## Repository layout

- `dashboard/server.py`: local web server and JSON API.
- `dashboard/crm_db.py`: SQLite/PostgreSQL queries and sequence engine.
- `dashboard/security.py`: signed IAP identity and browser request guards.
- `dashboard/crm_integrations.py`: read-only Attio and Granola imports.
- `dashboard/index.html`, `crm.css`, `crm.js`: Command Center interface.
- `migrations/`: versioned PostgreSQL schema.
- `infra/README.md`: GCP/Pulumi resource contract.
- `docs/architecture.md`: system boundaries and data flow.
- `docs/deployment.md`: deployment decision, gates, and runbook.
- `tests/`: unit tests for the local CRM.

## Validation

```bash
python3 -m unittest discover -s tests -v
```

CI also starts PostgreSQL 16, runs Alembic, and exercises a CRM workflow against
the production database path.

## Deployment status

The application layer is ready for a protected staging deployment on Cloud Run.
Cloud resources, database/user creation, Secret Manager references, Workload
Identity Federation, and IAP access still require an approved central Pulumi
change. See `docs/deployment.md`.

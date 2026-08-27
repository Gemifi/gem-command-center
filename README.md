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

The application uses Python's standard library and SQLite. No package install is
required.

```bash
python3 dashboard/server.py
```

Then open `http://127.0.0.1:8765`.

The first run creates `data/command-center.db`. That file contains CRM data and
is intentionally ignored by Git.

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
- `dashboard/crm_db.py`: CRM schema, queries, and sequence engine.
- `dashboard/crm_integrations.py`: read-only Attio and Granola imports.
- `dashboard/index.html`, `crm.css`, `crm.js`: Command Center interface.
- `docs/architecture.md`: system boundaries and data flow.
- `docs/deployment.md`: production path and pre-deploy requirements.
- `tests/`: unit tests for the local CRM.

## Validation

```bash
python3 -m unittest discover -s tests -v
```

## Deployment status

The repository includes a container definition, but it is not production-ready
until SQLite is replaced with managed Postgres and authentication is enforced
by a trusted identity proxy. See `docs/deployment.md`.

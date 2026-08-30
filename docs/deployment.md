# Deployment plan

## Decision

Deploy the Command Center to **Google Cloud Run** in Gemifi's existing
`bkfi-413016` project and `us-central1` region. Store CRM records in a dedicated
`command_center` database and least-privilege user on the existing environment's
Cloud SQL PostgreSQL instance.

This is a better fit than the alternatives:

- **Vercel** is strongest for a framework-native frontend, but this repository
  is a stateful Python API/container and would still require an external
  PostgreSQL provider and a separate identity layer.
- **Railway** is a quick prototype path, but it would add a second platform,
  identity model, secret store, database backup surface, and vendor bill beside
  Gemifi's established GCP operations.
- **Cloud Run + Cloud SQL** reuses Gemifi's Artifact Registry platform, IAM/WIF,
  central Pulumi, Cloud Logging, backups, and release conventions while keeping
  Command Center images in a dedicated repository.

Use direct Cloud Run IAP. It protects both the `run.app` endpoint and any future
load-balancer path without requiring a load balancer for this low-traffic
internal tool. A custom domain is optional after the first production release.

## Application readiness

Implemented in this repository:

- PostgreSQL runtime support through `DATABASE_URL`, with SQLite retained for
  local development and isolated unit tests.
- An Alembic initial migration and fail-fast production startup when migrations
  have not run.
- PostgreSQL 16 integration coverage in CI.
- Signed `X-Goog-IAP-JWT-Assertion` verification with exact audience, issuer,
  identity, and `@gemifi.co` domain checks.
- Fail-closed Cloud Run startup when IAP configuration is absent or disabled.
- JSON/custom-header CSRF protection, origin checks, security headers, request
  size limits, targeted rate limits, and structured security logs.
- Operator email attribution on CRM activities and integration sync runs.
- A non-root container build and a `.dockerignore` that excludes credentials,
  local databases, and generated GitHub auth files.
- A manual, environment-protected release workflow that builds an immutable
  image, runs a pre-created migration job, then updates the service image.

## Infrastructure work requiring approval

The resources in [the infrastructure contract](../infra/README.md) must be
added to the central `gem-mono/apps/infra` Pulumi stack. This is intentionally
not performed by the application release workflow.

Before provisioning or changing remote state, confirm:

1. `bkfi-413016` is the approved Gemifi production project for this internal
   CRM data.
2. The approved IAP principal: preferably a Gemifi Google Group, otherwise a
   short explicit list of Gemifi users.
3. Reusing `gem-staging` and `gem-production` with dedicated databases/users is
   acceptable. A separate Cloud SQL instance is the higher-isolation,
   higher-cost alternative.
4. The Secret Manager and runtime service-account names.
5. Production GitHub environment reviewers.

Remote database creation, secret creation/rotation, IAM changes, and Cloud Run
deployment require explicit approval.

## Database lifecycle

Alembic owns PostgreSQL schema changes:

```bash
DATABASE_URL=postgresql://... python3 -m alembic upgrade head
```

Production uses a Cloud Run job with the same image and secret reference; the
release workflow executes that job before updating the service image. Future
migrations must use expand/contract changes so the previous Cloud Run revision
remains compatible during rollout and rollback.

There is no production SQLite data to migrate from this public repository. Start
with an empty PostgreSQL database, seed only the built-in settings/templates,
then repopulate CRM data through the existing read-only Attio and Granola import
paths. Do not upload a local `.db` file or synthetic dashboard metrics.

Cloud SQL must have automatic backups and point-in-time recovery enabled. Before
the first production import, verify a backup exists and document a restore test
against a separate recovery database.

## Authentication and secrets

IAP authorizes the approved user/group before traffic reaches the container.
The app then validates the signed JWT as defense in depth. Unsigned
`X-Goog-Authenticated-User-*` headers are never trusted.

Store these as Secret Manager references, scoped to the runtime service account:

- `DATABASE_URL`
- `ANTHROPIC_API_KEY`, if embedded natural-language chat is enabled
- Read-only Attio, Granola, Stripe, PostHog, or Supabase connector credentials

Keep optional connectors disabled until their least-privilege credentials and
operational owner are confirmed. Attio/Granola remain read-only, and email
delivery remains disabled.

## Security fast-follows

The current dashboard contains legacy inline scripts, styles, and style
attributes. Its CSP therefore allows inline script/style execution while still
blocking external script origins, framing, objects, and unexpected network
destinations. Extract those inline blocks and remove `unsafe-inline` before the
audience expands beyond the small IAP-approved internal group.

Rate limits are per Cloud Run instance. They protect expensive authenticated
chat/import endpoints from accidental bursts, while IAP remains the primary
abuse boundary. If instance count or audience grows, move counters to a shared
store or edge control.

## Release and verification

The release path is `work branch -> next -> main`:

1. CI compiles the code, runs SQLite/security tests, migrates PostgreSQL 16, and
   exercises a real CRM workflow.
2. Deploy the exact `next` SHA to the protected `staging` GitHub environment.
3. Verify the IAP login, create/update a synthetic prospect, draft enrollment,
   audit actor, read-only imports, Cloud Logging events, and `/healthz`.
4. Promote with a `release: <description>` PR from `next` to `main`.
5. Deploy the exact `main` SHA to the protected `production` environment.

After deployment, verify response headers and access from both an allowed
Gemifi account and a denied account. Confirm IAP is enabled using a metadata-only
Cloud Run query; do not dump service configuration or literal environment
values.

## Rollback

If a revision fails after migration, route traffic to the prior known-good Cloud
Run revision only when the migration is backward compatible. Do not downgrade
or destructively alter the database during an incident. Restore into a separate
database from Cloud SQL backup/PITR first, validate it, and then coordinate any
production recovery explicitly.

## Email rollout

Email remains separated into three gates:

1. Create a local draft.
2. Create a Gmail draft after explicit review.
3. Send only after explicit per-message approval.

Automated sending stays disabled until reply detection, meeting exit criteria,
unsubscribe handling, bounce handling, and an audited approval flow are
implemented and verified.

# Deployment Path

The current build is a local, single-user shadow system. The container is useful
for repeatable testing, but SQLite must not be treated as durable storage on an
ephemeral hosting platform.

## Recommended production shape

- Container runtime: Google Cloud Run.
- Database: Cloud SQL for PostgreSQL in a dedicated Command Center schema.
- Authentication: Google Identity-Aware Proxy restricted to `@gemifi.co`.
- Secrets: Google Secret Manager.
- Scheduled work: Cloud Scheduler calling authenticated sync endpoints.
- Static assets and API: served by the same container initially.

## Required before production

1. Replace the SQLite connection layer with PostgreSQL while preserving the
   current service functions.
2. Add schema migrations and a database backup policy.
3. Put the service behind IAP and enforce the authenticated email server-side.
4. Store OAuth refresh tokens encrypted in Secret Manager or the database with
   envelope encryption.
5. Add idempotent Calendar and Gmail sync cursors.
6. Add retry, audit, and dead-letter handling for scheduled work.
7. Run a shadow comparison against Attio before enabling any write-back or
   delivery capability.

## Email rollout

Email should be released in three separate gates:

1. Create a local draft.
2. Create a Gmail draft after explicit review.
3. Send only after explicit per-message approval.

Automated sending should remain disabled until real reply detection, meeting
exit criteria, unsubscribe handling, and bounce handling are verified.

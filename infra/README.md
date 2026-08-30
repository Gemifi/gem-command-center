# Infrastructure contract

The Command Center follows Gemifi's existing GCP platform instead of creating a
second hosting stack.

## Chosen topology

| Concern | Staging | Production |
| --- | --- | --- |
| GCP project | `bkfi-413016` | `bkfi-413016` |
| Region | `us-central1` | `us-central1` |
| Cloud Run service | `gem-command-center-staging` | `gem-command-center-production` |
| Migration job | `gem-command-center-migrate-staging` | `gem-command-center-migrate-production` |
| Artifact Registry repository | `gem-command-center-staging` | `gem-command-center-production` |
| Cloud SQL instance | `gem-staging` | `gem-production` |
| PostgreSQL database | `command_center` | `command_center` |
| Database user | dedicated per environment | dedicated per environment |
| Authentication | direct Cloud Run IAP | direct Cloud Run IAP |

The Pulumi resource names are:

- Runtime service account: `gem-command-center-staging` / `gem-command-center-production`.
- GitHub deploy service account: `gem-cc-deploy-staging` / `gem-cc-deploy-production`.
- Database URL secret: `gem-command-center-database-url-staging` /
  `gem-command-center-database-url-production`.
- Workload Identity pool: `gem-command-center-staging` /
  `gem-command-center-production`.

Use the dedicated Artifact Registry repository in `us-central1`; the deployment
workflow publishes immutable `gem-command-center:<commit-sha>` images without
write access to Gemifi's API or Agent Ops repositories.

The database is isolated at the PostgreSQL database/user boundary. Do not place
these tables in the product database or share the product application's DB
credentials. If compliance or load later requires an instance boundary, the
same Alembic migrations can move the dedicated database to its own Cloud SQL
instance.

## Infrastructure ownership

Create the resources through Gemifi's central Pulumi stack in `gem-mono/apps/infra`.
That stack already owns the VPC, Cloud SQL instances, Artifact Registry, service
accounts, secrets, backups, and monitoring. This repository intentionally does
not introduce a second Terraform/Pulumi state.

The infrastructure change must create:

- A dedicated PostgreSQL database and least-privilege user in each existing
  Cloud SQL instance.
- Secret Manager secrets containing the environment-specific `DATABASE_URL`.
- A runtime service account with Cloud SQL Client and secret accessor access
  limited to the Command Center database secret.
- A Cloud Run service with direct IAP enabled, no public invoker, a maximum of
  two instances, concurrency 10, 1 CPU, 512 MiB memory, and `/healthz` probes.
- A Cloud Run migration job using the same image, database secret, Cloud SQL
  attachment, and command `python3 -m alembic upgrade head`.
- A dedicated Artifact Registry Docker repository whose writer role is limited
  to the Command Center deployment identity.
- IAP access for the approved Gemifi user/group only. The application also
  verifies the signed IAP JWT and exact `@gemifi.co` email domain.
- Cloud Logging-based alerts for startup failures, 5xx responses, migration job
  failures, and repeated `security_*` events.

Set these non-secret runtime values on each service and migration job:

```text
COMMAND_CENTER_ENV=staging|production
COMMAND_CENTER_AUTH_MODE=iap
COMMAND_CENTER_ALLOWED_DOMAIN=gemifi.co
IAP_AUDIENCE=/projects/PROJECT_NUMBER/locations/us-central1/services/SERVICE_NAME
HOST=0.0.0.0
```

Cloud Run injects `PORT=8080`; Pulumi configures the ingress container port but
does not override that reserved environment variable.

Attach `DATABASE_URL` by Secret Manager reference. Never store the URL or DB
password in GitHub variables, workflow arguments, Pulumi plaintext config, or
repository files.

## GitHub environments

Create protected `staging` and `production` GitHub environments with these
variables:

```text
GCP_PROJECT_ID
GCP_REGION
ARTIFACT_REGISTRY_REPOSITORY
CLOUD_RUN_SERVICE
CLOUD_RUN_MIGRATION_JOB
GCP_WORKLOAD_IDENTITY_PROVIDER
GCP_SERVICE_ACCOUNT_EMAIL
```

Use Workload Identity Federation, not a service-account JSON key. The deploy
identity only needs permission to push the Command Center image and update/run
the two pre-created Cloud Run resources. Production should require an
environment approval.

## Release order

1. Merge a work branch into `next` and run CI.
2. Manually deploy the exact `next` commit to `staging`.
3. Verify IAP login, CRUD, imports in read-only mode, logs, and a database backup.
4. Promote `next` to `main` with a `release: ...` PR.
5. Manually deploy the exact `main` commit to `production` after approval.

The workflow updates only image references. Resource shape, IAM, environment
variables, secrets, Cloud SQL attachments, and scaling remain owned by Pulumi.

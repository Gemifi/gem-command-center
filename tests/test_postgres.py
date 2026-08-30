"""PostgreSQL integration coverage for the production database path."""

from __future__ import annotations

import os
import sys
import unittest
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import crm_db


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "TEST_DATABASE_URL is not set")
class PostgresCrmTestCase(unittest.TestCase):
    def setUp(self):
        self.previous_database_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        crm_db.init_db()

    def tearDown(self):
        if self.previous_database_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.previous_database_url

    def test_crm_workflow_uses_postgres(self):
        suffix = uuid.uuid4().hex
        with crm_db.connect() as conn:
            prospect, created = crm_db.upsert_prospect(
                conn,
                {
                    "full_name": f"Postgres Test {suffix}",
                    "email": f"postgres-{suffix}@example.com",
                    "stage": "Demo'd",
                    "firm_type": "Independent RIA",
                    "priority": "P1 - Follow up now",
                },
                source="manual",
                preserve_local=False,
            )
            enrollment = crm_db.enroll_prospect(conn, prospect["id"])

        self.assertTrue(created)
        self.assertEqual(4, len(enrollment["drafts"]))
        self.assertEqual("pending_approval", enrollment["drafts"][0]["status"])

    def test_startup_rejects_an_outdated_migration_head(self):
        with crm_db.connect() as conn:
            current_head = conn.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchone()["version_num"]
            conn.execute(
                "UPDATE alembic_version SET version_num = ?", ("outdated-test",)
            )

        try:
            with self.assertRaisesRegex(RuntimeError, "schema is not ready"):
                crm_db.init_db()
        finally:
            with crm_db.connect() as conn:
                conn.execute(
                    "UPDATE alembic_version SET version_num = ?", (current_head,)
                )


if __name__ == "__main__":
    unittest.main()

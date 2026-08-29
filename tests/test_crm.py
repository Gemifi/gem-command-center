import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import crm_db
import crm_integrations


class CrmTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "crm.db"
        crm_db.init_db(self.path)
        self.conn = crm_db.connect(self.path)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_database_connect_timeout_requires_a_positive_integer(self):
        self.assertEqual(10, crm_db._database_connect_timeout({}))
        for value in ("slow", "0", "-1"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(RuntimeError, "positive integer"):
                    crm_db._database_connect_timeout(
                        {"DATABASE_CONNECT_TIMEOUT": value}
                    )

    def add_prospect(self, **overrides):
        payload = {
            "full_name": "Avery Advisor",
            "email": "avery@example.com",
            "stage": "Demo'd",
            "firm_type": "Independent RIA",
            "priority": "P1 - Follow up now",
            "unique_hook": "The AMT exposure view",
            "client_scenario": "A founder with ISOs and a tender offer",
        }
        payload.update(overrides)
        prospect, _ = crm_db.upsert_prospect(
            self.conn, payload, source="manual", preserve_local=False
        )
        self.conn.commit()
        return prospect

    def test_upsert_preserves_manual_values_during_import(self):
        prospect = self.add_prospect(unique_hook="Manual hook")
        updated, created = crm_db.upsert_prospect(
            self.conn,
            {
                "full_name": "Avery Advisor",
                "email": "avery@example.com",
                "unique_hook": "Imported hook",
                "stage": "Following Up",
            },
            source="attio",
            preserve_local=True,
        )
        self.assertFalse(created)
        self.assertEqual(prospect["id"], updated["id"])
        self.assertEqual("Manual hook", updated["unique_hook"])
        self.assertEqual("Demo'd", updated["stage"])

    def test_activity_records_authenticated_actor(self):
        with crm_db.actor_context("operator@gemifi.co"):
            prospect = self.add_prospect(email="actor-test@example.com")
        loaded = crm_db.get_prospect(self.conn, prospect["id"])
        self.assertEqual("operator@gemifi.co", loaded["activities"][0]["actor_email"])

    def test_sequence_enrollment_creates_four_local_drafts(self):
        prospect = self.add_prospect()
        enrollment = crm_db.enroll_prospect(self.conn, prospect["id"])
        self.conn.commit()
        self.assertEqual("Post-Demo · Independent RIA", enrollment["sequence_name"])
        self.assertEqual(4, len(enrollment["drafts"]))
        self.assertTrue(
            all(draft["status"] == "pending_approval" for draft in enrollment["drafts"])
        )
        self.assertIn("Avery", enrollment["drafts"][0]["body"])

    def test_disqualified_prospect_cannot_generate_drafts(self):
        prospect = self.add_prospect(priority="DQ - Do not pursue")
        with self.assertRaisesRegex(ValueError, "excluded"):
            crm_db.enroll_prospect(self.conn, prospect["id"])

    def test_granola_template_sections_are_extracted(self):
        fields = crm_integrations.parse_template_sections(
            """
            ## The one thing that landed
            AMT exposure across exercises

            ## Client scenario
            Executive with ISOs before an acquisition

            ## Agreed next step
            Send file
            """
        )
        self.assertEqual("AMT exposure across exercises", fields["unique_hook"])
        self.assertEqual("Executive with ISOs before an acquisition", fields["client_scenario"])
        self.assertEqual("Send file", fields["agreed_next_step"])

    def test_calendar_cache_import_stages_past_and_future_demos(self):
        cache = Path(self.tmp.name) / "calendar.json"
        cache.write_text(
            json.dumps(
                {
                    "events": [
                        {
                            "date": "2026-07-20",
                            "time": "10:00",
                            "title": "Past Person and Shane Mason",
                        },
                        {
                            "date": "2026-07-25",
                            "time": "11:00",
                            "title": "Future Person and Shane Mason",
                        },
                        {
                            "date": "2026-07-25",
                            "time": "12:00",
                            "title": "Unrelated meeting",
                        },
                    ]
                }
            ),
            encoding="utf-8",
        )
        result = crm_integrations.import_calendar_cache(
            self.conn, cache, today=date(2026, 7, 23)
        )
        prospects = {
            person["full_name"]: person for person in crm_db.list_prospects(self.conn)
        }
        self.assertEqual(2, result["imported"])
        self.assertEqual("Demo'd", prospects["Past Person"]["stage"])
        self.assertEqual("Demo Scheduled", prospects["Future Person"]["stage"])


if __name__ == "__main__":
    unittest.main()

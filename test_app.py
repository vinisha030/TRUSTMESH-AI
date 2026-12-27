import contextlib
import hashlib
import io
import json
import sqlite3
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

import provision_agent
from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).with_name("app.py")
REAL_CONNECT = sqlite3.connect


class DashboardTests(unittest.TestCase):
    active_database = None

    @classmethod
    def setUpClass(cls):
        def route_database(database, *args, **kwargs):
            if str(database).endswith("trustmesh.db") and cls.active_database:
                return REAL_CONNECT(
                    cls.active_database,
                    uri=True,
                    check_same_thread=False,
                    timeout=10,
                )
            return REAL_CONNECT(database, *args, **kwargs)

        cls._connect_patch = mock.patch.object(sqlite3, "connect", route_database)
        cls._connect_patch.start()

    @classmethod
    def tearDownClass(cls):
        cls._connect_patch.stop()

    def setUp(self):
        self.database_uri = f"file:trustmesh_test_{uuid.uuid4().hex}?mode=memory&cache=shared"
        self.connection = REAL_CONNECT(self.database_uri, uri=True, check_same_thread=False)
        type(self).active_database = self.database_uri

    def tearDown(self):
        type(self).active_database = None
        self.connection.close()

    def open_app(self):
        app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
        next(box for box in app.selectbox if box.label == "Agent runtime").set_value(
            "Local rule-based demo"
        ).run()
        return app

    def assert_no_app_errors(self, app):
        self.assertEqual([], list(app.exception))

    def create_completed_task(self, app):
        app.radio[0].set_value("Task Center").run()
        app.text_input[0].set_value("Create a campus sustainability event plan")
        next(button for button in app.button if "Discover agents and run task" in button.label).click().run()
        self.assert_no_app_errors(app)
        self.assertEqual(
            "COMPLETED",
            self.connection.execute("SELECT status FROM tasks").fetchone()[0],
        )
        self.assertEqual(3, self.connection.execute("SELECT COUNT(*) FROM assignments").fetchone()[0])

    def test_local_ollama_handoff_uses_three_role_calls(self):
        task = "Create a community garden launch plan"
        findings = ["Confirm site access with the owner.", "Identify water and tool needs."]
        outputs = [
            {
                "task": task,
                "objective": task,
                "findings": findings,
                "stakeholders": ["Garden owner", "Volunteers"],
                "assumptions": ["The owner will confirm the site."],
                "risks": ["Water access may be limited."],
                "source_note": "No external sources consulted.",
            },
            {
                "task": task,
                "objective": task,
                "research_basis": findings,
                "steps": [
                    {"action": "Confirm site.", "owner": "Owner", "timeline": "Before launch", "acceptance": "Site approved."},
                    {"action": "Gather tools.", "owner": "Coordinator", "timeline": "Preparation", "acceptance": "Tools checked."},
                    {"action": "Prepare beds.", "owner": "Volunteers", "timeline": "Launch day", "acceptance": "Beds ready."},
                ],
                "dependencies": ["Owner confirms site."],
                "risk_mitigations": ["Arrange alternate water access."],
            },
            {
                "task": task,
                "status": "PASS",
                "issues": [],
                "checks": ["Task identities match.", "Plan follows research."],
            },
        ]
        requests = []

        class FakeResponse:
            def __init__(self, value):
                self.value = value

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return json.dumps({"message": {"content": json.dumps(self.value)}}).encode("utf-8")

        def fake_urlopen(request, timeout):
            requests.append((request, timeout))
            return FakeResponse(outputs[len(requests) - 1])

        app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
        next(box for box in app.selectbox if box.label == "Agent runtime").set_value("Local Ollama").run()
        app.radio[0].set_value("Task Center").run()
        app.text_input[0].set_value(task)
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            next(button for button in app.button if "Discover agents and run task" in button.label).click().run()
        self.assert_no_app_errors(app)
        self.assertEqual(3, len(requests))
        self.assertTrue(all(request.full_url == "http://127.0.0.1:11434/api/chat" for request, _ in requests))
        self.assertEqual("COMPLETED", self.connection.execute("SELECT status FROM tasks").fetchone()[0])
        self.assertEqual(3, self.connection.execute("SELECT COUNT(*) FROM assignments").fetchone()[0])

    def test_authenticated_review_ui_records_feedback_without_changing_trust(self):
        app = self.open_app()
        self.create_completed_task(app)
        token = "test-only-review-credential"
        self.connection.execute(
            "UPDATE agents SET auth_token_hash=? WHERE agent_id='AG-001'",
            (hashlib.sha256(token.encode("utf-8")).hexdigest(),),
        )
        self.connection.commit()
        trust_before = dict(self.connection.execute("SELECT agent_id,trust FROM agents").fetchall())

        app.radio[0].set_value("Trust Passport").run()
        next(box for box in app.selectbox if box.label == "Your authenticated agent").set_value(
            "AG-001"
        ).run()
        next(box for box in app.selectbox if box.label == "Agent to review").set_value(
            "AG-002"
        ).run()
        next(field for field in app.text_input if field.label == "Agent credential").set_value(token)
        app.slider[0].set_value(4)
        app.text_area[0].set_value("Clear and useful contribution.")
        next(button for button in app.button if button.label == "Submit authenticated feedback").click().run()
        self.assert_no_app_errors(app)
        self.assertEqual(1, self.connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0])
        self.assertEqual(
            trust_before,
            dict(self.connection.execute("SELECT agent_id,trust FROM agents").fetchall()),
        )

        next(field for field in app.text_input if field.label == "Agent credential").set_value(token)
        next(field for field in app.text_area if field.label == "Feedback (5–500 characters)").set_value(
            "A duplicate review must be rejected."
        )
        next(button for button in app.button if button.label == "Submit authenticated feedback").click().run()
        self.assert_no_app_errors(app)
        self.assertEqual(1, self.connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0])
        self.assertEqual(
            1,
            self.connection.execute(
                "SELECT COUNT(*) FROM logs WHERE event='REVIEW REJECTED' AND detail LIKE 'Duplicate review%'"
            ).fetchone()[0],
        )

    def test_agent_credential_provisioner_stores_only_a_hash(self):
        app = self.open_app()
        self.assert_no_app_errors(app)
        output = io.StringIO()
        with (
            mock.patch.object(provision_agent, "DB_PATH", Path("trustmesh.db")),
            mock.patch.object(sys, "argv", ["provision_agent.py", "AG-001"]),
            contextlib.redirect_stdout(output),
        ):
            provision_agent.main()
        issued_token = output.getvalue().splitlines()[1]
        row = self.connection.execute(
            "SELECT auth_token,auth_token_hash FROM agents WHERE agent_id='AG-001'"
        ).fetchone()
        self.assertEqual("", row[0])
        self.assertTrue(
            hashlib.sha256(issued_token.encode("utf-8")).hexdigest() == row[1]
        )

    def test_three_stage_task_updates_trust_after_verification(self):
        app = self.open_app()
        self.assert_no_app_errors(app)
        self.create_completed_task(app)
        trust = dict(self.connection.execute("SELECT agent_id, trust FROM agents").fetchall())
        self.assertEqual({"AG-001": 94, "AG-002": 90, "AG-003": 98}, trust)
        history = self.connection.execute(
            "SELECT agent_id,previous_score,new_score,reason,applied FROM trust_history"
        ).fetchall()
        self.assertEqual(3, len(history))
        self.assertTrue(all(item[3] and item[4] == 1 for item in history))
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "UPDATE agents SET trust=trust+1 WHERE agent_id='AG-001'"
            )
        self.assertEqual(
            3,
            self.connection.execute("SELECT COUNT(*) FROM trust_history").fetchone()[0],
        )
        result = self.connection.execute("SELECT result FROM tasks").fetchone()[0]
        result_data = json.loads(result)
        outputs = {
            output["role"]: output["payload"]
            for output in result_data["agent_outputs"]
        }
        self.assertEqual(outputs["Researcher"]["findings"], outputs["Planner"]["research_basis"])
        self.assertIn("acceptance", result)
        self.assertEqual("PASS", result_data["verification"]["status"])
        self.assertEqual(3, len(result_data["discovery"]["selected"]))
        self.assertEqual(
            3,
            len({item["agent_id"] for item in result_data["discovery"]["selected"]}),
        )
        self.assertTrue(all(item["reason"] for item in result_data["discovery"]["selected"]))

    def test_discovery_rejects_an_agent_without_the_required_permission(self):
        app = self.open_app()
        with self.connection:
            self.connection.execute(
                "UPDATE agents SET permissions='planning' WHERE agent_id='AG-001'"
            )
        app.radio[0].set_value("Task Center").run()
        app.text_input[0].set_value("Create a campus sustainability event plan")
        next(button for button in app.button if "Discover agents and run task" in button.label).click().run()
        self.assert_no_app_errors(app)
        self.assertEqual(0, self.connection.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
        self.assertEqual(
            1,
            self.connection.execute(
                "SELECT COUNT(*) FROM logs WHERE event='TASK BLOCKED'"
            ).fetchone()[0],
        )

    def test_security_buttons_exercise_and_log_rejections(self):
        app = self.open_app()
        self.create_completed_task(app)
        app.radio[0].set_value("Security Center").run()
        for label in ("Test impersonation", "Test fake reviews", "Test bad work"):
            next(button for button in app.button if button.label == label).click().run()
            self.assert_no_app_errors(app)

        events = {
            row[0]
            for row in self.connection.execute("SELECT event FROM logs")
        }
        self.assertIn("IMPERSONATION BLOCKED", events)
        self.assertIn("FAKE REVIEW BLOCKED", events)
        self.assertIn("BAD WORK REJECTED", events)
        fake_review_detail = self.connection.execute(
            "SELECT detail FROM logs WHERE event='FAKE REVIEW BLOCKED'"
        ).fetchone()[0]
        self.assertIn("nonparticipant", fake_review_detail)
        self.assertIn("duplicate", fake_review_detail)
        self.assertIn("incomplete task", fake_review_detail)
        self.assertEqual(0, self.connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0])
        self.assertEqual(
            0,
            self.connection.execute(
                "SELECT COUNT(*) FROM agents WHERE agent_id LIKE 'SEC-TEST-%'"
            ).fetchone()[0],
        )
        self.assertEqual(0, self.connection.execute("SELECT COUNT(*) FROM tasks WHERE task_id LIKE 'TASK-SECURITY-%'").fetchone()[0])

        trust = self.connection.execute(
            "SELECT trust FROM agents WHERE agent_id='AG-002'"
        ).fetchone()[0]
        next(button for button in app.button if button.label == "Test bad work").click().run()
        self.assertEqual(
            trust,
            self.connection.execute(
                "SELECT trust FROM agents WHERE agent_id='AG-002'"
            ).fetchone()[0],
        )

    def test_pause_resume_and_refresh_controls(self):
        app = self.open_app()
        app.radio[0].set_value("Activity Logs").run()
        next(button for button in app.button if button.label == "Refresh logs").click().run()
        next(button for button in app.sidebar.button if "Emergency stop" in button.label).click().run()
        self.assertEqual(
            "1",
            self.connection.execute(
                "SELECT value FROM settings WHERE key='paused'"
            ).fetchone()[0],
        )
        app.radio[0].set_value("Task Center").run()
        self.assertTrue(app.button[0].disabled)
        next(button for button in app.sidebar.button if "Resume network" in button.label).click().run()
        self.assertEqual(
            "0",
            self.connection.execute(
                "SELECT value FROM settings WHERE key='paused'"
            ).fetchone()[0],
        )

    def test_legacy_credentials_are_rotated_and_cleared(self):
        self.connection.executescript("""
        CREATE TABLE agents (
            agent_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            skill TEXT NOT NULL,
            description TEXT NOT NULL,
            permissions TEXT NOT NULL,
            owner TEXT NOT NULL DEFAULT 'TRUSTMESH ADMIN',
            trust INTEGER NOT NULL DEFAULT 80,
            active INTEGER NOT NULL DEFAULT 1,
            auth_token TEXT NOT NULL
        );
        CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            result TEXT
        );
        CREATE TABLE assignments (
            task_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            role TEXT NOT NULL,
            output TEXT,
            status TEXT NOT NULL,
            PRIMARY KEY (task_id, agent_id)
        );
        CREATE TABLE reviews (
            review_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            reviewer_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL,
            UNIQUE(task_id, reviewer_id)
        );
        INSERT INTO agents VALUES (
            'OLD-001', 'Legacy Researcher', 'Research', 'Migration fixture',
            'Research tasks only', 'Test owner', 70, 1, 'fixture-only-legacy-token'
        );
        INSERT INTO tasks VALUES (
            'OLD-TASK-001', 'Legacy task migration test', 'COMPLETED', '2026-01-01 10:00:00', 'prior result'
        );
        INSERT INTO assignments VALUES (
            'OLD-TASK-001', 'OLD-001', 'Researcher', 'prior output', 'COMPLETED'
        );
        """)
        app = self.open_app()
        self.assert_no_app_errors(app)
        legacy = self.connection.execute(
            "SELECT auth_token, auth_token_hash, permissions FROM agents WHERE agent_id='OLD-001'"
        ).fetchone()
        self.assertEqual("", legacy[0])
        self.assertEqual(64, len(legacy[1]))
        self.assertEqual("research", legacy[2])
        self.assertEqual(
            1,
            self.connection.execute(
                "SELECT COUNT(*) FROM assignments WHERE task_id='OLD-TASK-001'"
            ).fetchone()[0],
        )
        self.assertEqual(2, len(self.connection.execute("PRAGMA foreign_key_list(assignments)").fetchall()))
        self.assertEqual(3, len(self.connection.execute("PRAGMA foreign_key_list(reviews)").fetchall()))


if __name__ == "__main__":
    unittest.main()

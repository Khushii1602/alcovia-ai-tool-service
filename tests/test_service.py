import json
import tempfile
import threading
import unittest

from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from server import make_server
from service import Service


ROOT = Path(__file__).resolve().parents[1]


class TestAlcoviaService(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.temp = tempfile.TemporaryDirectory()

        cls.log_path = (
            Path(cls.temp.name) / "actions_log.jsonl"
        )

        cls.server = make_server(
            host="127.0.0.1",
            port=0,
            log_path=cls.log_path
        )

        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            daemon=True
        )

        cls.thread.start()

        cls.base_url = (
            f"http://127.0.0.1:{cls.server.server_port}"
        )


    @classmethod
    def tearDownClass(cls):

        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()


    def setUp(self):

        response = self.http("/reset")
        self.assertTrue(response["ok"])


    def http(self, path, payload=None, method="POST"):

        body = (
            json.dumps(payload).encode()
            if payload is not None
            else b"" if method == "POST"
            else None
        )

        request = Request(
            self.base_url + path,
            data=body,
            method=method,
            headers={
                "Content-Type": "application/json"
            }
        )

        try:

            with urlopen(
                request,
                timeout=5
            ) as response:

                return json.load(response)

        except HTTPError as error:

            return json.load(error)


    def call(self, tool, caller, role, **args):

        return self.http(
            "/tools/" + tool,
            {
                "caller_id": caller,
                "role": role,
                "args": args
            }
        )


    def good(self, response):

        self.assertTrue(
            response["ok"],
            response
        )

        return response["data"]


    def bad(self, response, code):

        self.assertFalse(
            response["ok"],
            response
        )

        self.assertEqual(
            response["error"]["code"],
            code
        )


    def events(self):

        return [
            json.loads(line)

            for line in self.log_path.read_text(
                encoding="utf-8"
            ).splitlines()

            if line.strip()
        ]


    def sessions(
        self, caller, role, student, **filters
    ):

        result = self.good(
            self.call(
                "list_sessions",
                caller,
                role,
                student_id=student,
                **filters
            )
        )

        return result["sessions"]


    def move(
        self,
        session="S001",
        target="2026-12-23T18:00:00+05:30",
        caller="P001",
        role="parent"
    ):

        return self.call(
            "reschedule_session",
            caller,
            role,
            session_id=session,
            new_datetime=target
        )


    # TEST 1: Tool discovery

    def test_tool_discovery(self):

        result = self.http(
            "/tools",
            method="GET"
        )

        self.assertEqual(
            len(result["tools"]),
            8
        )

        names = {
            tool["name"]
            for tool in result["tools"]
        }

        self.assertEqual(
            names,
            {
                "list_students",
                "get_roadmap",
                "list_sessions",
                "get_progress",
                "search_faqs",
                "reschedule_session",
                "escalate_to_coach",
                "log_feedback"
            }
        )


    # TEST 2: Provided sample calls

    def test_all_sample_calls(self):

        samples = json.loads(
            (ROOT / "data/sample_calls.json").read_text(
                encoding="utf-8"
            )
        )

        for sample in samples:

            with self.subTest(tool=sample["tool"]):

                self.http("/reset")

                result = self.http(
                    "/tools/" + sample["tool"],
                    sample["request"]
                )

                self.assertEqual(
                    result,
                    sample["response"]
                )


    # TEST 3: Parent access

    def test_parent_access(self):

        data = self.good(
            self.call(
                "list_students",
                "P001",
                "parent"
            )
        )

        self.assertEqual(
            data["students"][0]["student_id"],
            "ST001"
        )


    # TEST 4: Parent with multiple children

    def test_parent_multiple_children(self):

        data = self.good(
            self.call(
                "list_students",
                "P004",
                "parent"
            )
        )

        self.assertEqual(
            {
                row["student_id"]
                for row in data["students"]
            },
            {"ST005", "ST006"}
        )


    # TEST 5: Student with multiple parents

    def test_multiple_parents(self):

        for parent in ("P006", "P007"):

            data = self.good(
                self.call(
                    "list_students",
                    parent,
                    "parent"
                )
            )

            self.assertEqual(
                data["students"][0]["student_id"],
                "ST008"
            )


    # TEST 6: Teen access

    def test_teen_access(self):

        data = self.good(
            self.call(
                "list_students",
                "ST001",
                "teen"
            )
        )

        self.assertEqual(
            len(data["students"]),
            1
        )

        self.assertEqual(
            data["students"][0]["student_id"],
            "ST001"
        )


    # TEST 7: Prevent role impersonation

    def test_role_impersonation(self):

        for caller, role in [
            ("P001", "coach"),
            ("C01", "parent"),
            ("ST001", "parent"),
            ("P999", "parent")
        ]:

            self.bad(
                self.call(
                    "list_students",
                    caller,
                    role
                ),
                "forbidden"
            )


    # TEST 8: Unauthorized student access

    def test_unauthorized_student_access(self):

        for tool in [
            "get_roadmap",
            "get_progress",
            "list_sessions"
        ]:

            self.bad(
                self.call(
                    tool,
                    "P001",
                    "parent",
                    student_id="ST006"
                ),
                "forbidden"
            )


    # TEST 9: Unauthorized actions

    def test_unauthorized_actions(self):

        self.bad(
            self.call(
                "log_feedback",
                "P001",
                "parent",
                student_id="ST006",
                text="Unauthorized feedback"
            ),
            "forbidden"
        )

        self.bad(
            self.call(
                "escalate_to_coach",
                "P001",
                "parent",
                student_id="ST006",
                reason="support",
                summary="Unauthorized task"
            ),
            "forbidden"
        )

        self.bad(
            self.move(session="S003"),
            "forbidden"
        )

        self.assertEqual(
            self.events(),
            []
        )


    # TEST 10: Case-insensitive name matching

    def test_name_matching(self):

        result = self.good(
            self.call(
                "list_students",
                "C02",
                "coach",
                name=" AARAV "
            )
        )

        self.assertEqual(
            [
                row["student_id"]
                for row in result["students"]
            ],
            ["ST003", "ST011"]
        )


    # TEST 11: Missing arguments

    def test_missing_arguments(self):

        self.bad(
            self.call(
                "get_roadmap",
                "P001",
                "parent"
            ),
            "invalid_request"
        )


    # TEST 12: Unknown student

    def test_unknown_student(self):

        self.bad(
            self.call(
                "get_roadmap",
                "P001",
                "parent",
                student_id="ST999"
            ),
            "not_found"
        )


    # TEST 13: Missing roadmap

    def test_missing_roadmap(self):

        self.bad(
            self.call(
                "get_roadmap",
                "P015",
                "parent",
                student_id="ST015"
            ),
            "not_found"
        )


    # TEST 14: Conflicting roadmap

    def test_conflicting_roadmap(self):

        self.bad(
            self.call(
                "get_roadmap",
                "ST002",
                "teen",
                student_id="ST002"
            ),
            "needs_clarification"
        )


    # TEST 15: Session privacy

    def test_session_privacy(self):

        result = self.sessions(
            "P003",
            "parent",
            "ST003"
        )

        for row in result:

            self.assertNotIn(
                "internal_note",
                row
            )

            self.assertNotIn(
                "SYSTEM NOTE",
                json.dumps(row)
            )

        result = self.sessions(
            "P007",
            "parent",
            "ST008"
        )

        self.assertNotIn(
            "parents have been arguing",
            json.dumps(result)
        )


    # TEST 16: Duplicate session records

    def test_duplicate_sessions(self):

        result = self.sessions(
            "P012",
            "parent",
            "ST012"
        )

        count = sum(
            row["session_id"] == "S057"
            for row in result
        )

        self.assertEqual(count, 1)


    # TEST 17: Stale session status

    def test_stale_session_status(self):

        past = self.sessions(
            "P002",
            "parent",
            "ST002",
            status="past"
        )

        upcoming = self.sessions(
            "P002",
            "parent",
            "ST002",
            status="upcoming"
        )

        self.assertIn(
            "S006",
            [
                row["session_id"]
                for row in past
            ]
        )

        self.assertNotIn(
            "S006",
            [
                row["session_id"]
                for row in upcoming
            ]
        )


    # TEST 18: Cancelled sessions

    def test_cancelled_sessions(self):

        rows = self.sessions(
            "P005",
            "parent",
            "ST004",
            status="upcoming"
        )

        self.assertNotIn(
            "S009",
            [
                row["session_id"]
                for row in rows
            ]
        )


    # TEST 19: Timezone validation

    def test_session_timezones(self):

        rows = self.sessions(
            "ST007",
            "teen",
            "ST007",
            status="upcoming"
        )

        self.assertEqual(
            rows[0]["session_id"],
            "S007"
        )


    # TEST 20: Progress normalization

    def test_progress_normalization(self):

        data = self.good(
            self.call(
                "get_progress",
                "P002",
                "parent",
                student_id="ST002",
                **{
                    "from": "2026-12-17",
                    "to": "2026-12-17"
                }
            )
        )

        self.assertEqual(
            data["entries"][0]["date"],
            "2026-12-17"
        )

        self.assertEqual(
            data["entries"][0]["log_id"],
            "L006"
        )

        data = self.good(
            self.call(
                "get_progress",
                "P003",
                "parent",
                student_id="ST003"
            )
        )

        self.assertEqual(
            data["entries"][0]["student_id"],
            "ST003"
        )

        self.assertEqual(
            data["entries"][0]["log_id"],
            "L010"
        )


    # TEST 21: Invalid dates

    def test_invalid_progress_dates(self):

        for arguments in [
            {"from": "2026-02-30"},
            {
                "from": "2026-12-18",
                "to": "2026-12-17"
            }
        ]:

            self.bad(
                self.call(
                    "get_progress",
                    "ST001",
                    "teen",
                    student_id="ST001",
                    **arguments
                ),
                "invalid_request"
            )


    # TEST 22: Latest FAQ policy

    def test_latest_faqs(self):

        for query, expected in [
            (
                "How do I reschedule a session?",
                "F017"
            ),
            (
                "What is the refund policy?",
                "F018"
            ),
            (
                "Can I move an appointment?",
                "F017"
            )
        ]:

            data = self.good(
                self.call(
                    "search_faqs",
                    "P001",
                    "parent",
                    query=query
                )
            )

            self.assertEqual(
                data["results"][0]["faq_id"],
                expected
            )


    # TEST 23: Restrict internal FAQs

    def test_internal_faq_privacy(self):

        for caller, role in [
            ("P001", "parent"),
            ("ST001", "teen")
        ]:

            self.bad(
                self.call(
                    "search_faqs",
                    caller,
                    role,
                    query="Retention discount"
                ),
                "not_found"
            )

        data = self.good(
            self.call(
                "search_faqs",
                "C01",
                "coach",
                query="Escalation SLA"
            )
        )

        self.assertEqual(
            data["results"][0]["faq_id"],
            "F021"
        )


    # TEST 24: Unsupported FAQ query

    def test_irrelevant_faq(self):

        self.bad(
            self.call(
                "search_faqs",
                "ST001",
                "teen",
                query="Capital of France"
            ),
            "not_found"
        )


    # TEST 25: Persistent rescheduling

    def test_successful_reschedule(self):

        result = self.good(
            self.move()
        )

        self.assertEqual(
            result["session"]["start"],
            "2026-12-23T18:00:00+05:30"
        )

        rows = self.sessions(
            "ST001",
            "teen",
            "ST001"
        )

        row = next(
            row

            for row in rows

            if row["session_id"] == "S001"
        )

        self.assertEqual(
            row["start"],
            "2026-12-23T18:00:00+05:30"
        )

        self.assertEqual(
            len(self.events()),
            1
        )

        restored = Service(
            ROOT / "data",
            self.log_path
        )

        self.assertEqual(
            restored.sessions["S001"]["start"],
            "2026-12-23T18:00:00+05:30"
        )


    # TEST 26: Invalid rescheduling

    def test_invalid_reschedules(self):

        self.bad(
            self.move(session="S013"),
            "invalid_request"
        )

        self.bad(
            self.move(
                target="2026-12-21T21:59:00+05:30"
            ),
            "invalid_request"
        )

        self.bad(
            self.move(
                target="2026-12-31T17:00:00+05:30"
            ),
            "invalid_request"
        )

        self.bad(
            self.move(
                target="2026-12-26T15:45:00+05:30"
            ),
            "invalid_request"
        )

        self.bad(
            self.move(
                session="S003",
                caller="P004",
                target="2026-12-24T17:15:00+05:30"
            ),
            "invalid_request"
        )

        self.assertEqual(
            self.events(),
            []
        )


    # TEST 27: Monthly rescheduling limit

    def test_monthly_limit(self):

        self.good(
            self.move(
                target="2026-12-23T18:00:00+05:30"
            )
        )

        self.good(
            self.move(
                target="2026-12-24T18:00:00+05:30",
                caller="ST001",
                role="teen"
            )
        )

        self.good(
            self.move(
                session="S016",
                target="2027-01-06T18:00:00+05:30",
                caller="C01",
                role="coach"
            )
        )

        self.bad(
            self.move(
                target="2026-12-25T16:00:00+05:30"
            ),
            "invalid_request"
        )

        self.assertEqual(
            len(self.events()),
            3
        )


    # TEST 28: Action logging and reset

    def test_actions_and_reset(self):

        task = self.good(
            self.call(
                "escalate_to_coach",
                "P004",
                "parent",
                student_id="ST006",
                reason="mentor_change",
                summary="Request for a different mentor."
            )
        )

        self.assertEqual(
            task["task"]["coach_id"],
            "C02"
        )

        result = self.good(
            self.call(
                "log_feedback",
                "ST006",
                "teen",
                student_id="ST006",
                text="The workshop was helpful."
            )
        )

        self.assertIn(
            "feedback_id",
            result["feedback"]
        )

        self.good(self.move())

        self.assertEqual(
            len(self.events()),
            3
        )

        self.http("/reset")

        self.assertEqual(
            self.events(),
            []
        )

        rows = self.sessions(
            "ST001",
            "teen",
            "ST001",
            status="upcoming"
        )

        self.assertEqual(
            rows[0]["start"],
            "2026-12-22T18:00:00+05:30"
        )


if __name__ == "__main__":

    unittest.main()
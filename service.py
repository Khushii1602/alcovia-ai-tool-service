import json
import os
import re

from pathlib import Path
from threading import RLock
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from faq_search import current_faqs, rank, tokens, GENERIC
from tools_catalog import BY_NAME


# Custom exception for tool errors

class ToolError(Exception):

    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


def fail(code, message):
    raise ToolError(code, message)


def success(data):
    return {
        "ok": True,
        "data": data
    }


def failure(code, message):
    return {
        "ok": False,
        "error": {
            "code": code,
            "message": message
        }
    }


# Helper functions

def select(row, keys):
    return {
        key: row[key]
        for key in keys
    }


def normalized_id(value):
    return value.strip().upper()


def clean_name(value):
    return " ".join(value.casefold().split())


def parse_date(value, source=False):

    try:

        if source and re.fullmatch(
            r"\d{2}/\d{2}/\d{4}", value
        ):
            return datetime.strptime(
                value, "%d/%m/%Y"
            ).date()

        if not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", value
        ):
            raise ValueError

        return date.fromisoformat(value)

    except (ValueError, TypeError):

        fail(
            "invalid_request",
            "Use a valid YYYY-MM-DD date."
        )


def parse_datetime(value):

    try:

        pattern = (
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}"
            r"(?::\d{2}(?:\.\d{1,6})?)?"
            r"(?:Z|[+-]\d{2}:\d{2})"
        )

        if not re.fullmatch(pattern, value):
            raise ValueError

        result = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if result.utcoffset() is None:
            raise ValueError

        return result

    except (ValueError, TypeError):

        fail(
            "invalid_request",
            "Use a valid ISO 8601 datetime with timezone."
        )


def index_rows(rows, key):

    result = {}

    for row in rows:

        identifier = normalized_id(row[key])

        if (
            identifier in result
            and result[identifier] != row
        ):
            raise ValueError(
                f"Conflicting duplicate: {identifier}"
            )

        result[identifier] = row

    return result


# Main service class

class Service:

    def __init__(self, data_dir, log_path):

        self.data_dir = Path(data_dir)
        self.log_path = Path(log_path)

        self.lock = RLock()

        self._load()

        self.events = []

        # Restore previously successful actions

        if self.log_path.exists():

            for line in self.log_path.read_text(
                encoding="utf-8"
            ).splitlines():

                if line.strip():

                    event = json.loads(line)

                    self._apply(event)

                    self.events.append(event)


    # Load JSON datasets

    def _read(self, name):

        path = self.data_dir / f"{name}.json"

        return json.loads(
            path.read_text(encoding="utf-8")
        )


    def _load(self):

        meta = self._read("meta")

        try:

            self.tz = ZoneInfo(meta["timezone"])

        except ZoneInfoNotFoundError:

            if meta["timezone"] != "Asia/Kolkata":
                raise

            self.tz = timezone(
                timedelta(hours=5, minutes=30),
                name="IST"
            )

        self.now = parse_datetime(
            meta["now"]
        ).astimezone(self.tz)

        self.students = index_rows(
            self._read("students"),
            "student_id"
        )

        self.parents = index_rows(
            self._read("parents"),
            "parent_id"
        )

        self.coaches = index_rows(
            self._read("coaches"),
            "coach_id"
        )

        self.roadmaps = index_rows(
            self._read("roadmaps"),
            "student_id"
        )

        self.sessions = index_rows(
            self._read("sessions"),
            "session_id"
        )

        self.progress = index_rows(
            self._read("progress_logs"),
            "log_id"
        )

        self.faqs = current_faqs(
            self._read("faqs"),
            self.now.date().isoformat()
        )


    # Reset service state

    def reset(self):

        with self.lock:

            self._load()

            self.log_path.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            self.log_path.write_text(
                "",
                encoding="utf-8"
            )

            self.events = []

            return success({})


    # Role-based access control

    def _identity(self, caller, role):

        # Teen can only access their own records

        if role == "teen" and caller in self.students:

            return {caller}

        # Parent can access linked children

        if role == "parent" and caller in self.parents:

            linked = set(
                map(
                    normalized_id,
                    self.parents[caller]["student_ids"]
                )
            )

            return {
                sid
                for sid, student in self.students.items()

                if sid in linked

                and caller in map(
                    normalized_id,
                    student["parent_ids"]
                )
            }

        # Coach can access assigned students

        if role == "coach" and caller in self.coaches:

            linked = set(
                map(
                    normalized_id,
                    self.coaches[caller]["student_ids"]
                )
            )

            return {
                sid
                for sid, student in self.students.items()

                if sid in linked

                and normalized_id(
                    student["coach_id"]
                ) == caller
            }

        fail(
            "forbidden",
            "Caller is not authorized for this role."
        )


    def _student(self, student_id, allowed):

        sid = normalized_id(student_id)

        if sid not in self.students:

            fail(
                "not_found",
                "Student ID was not found."
            )

        if sid not in allowed:

            fail(
                "forbidden",
                "You cannot access this student's records."
            )

        return sid, self.students[sid]


    # Validate API requests

    def _validate(self, tool, request):

        if (
            not isinstance(request, dict)
            or set(request) != {
                "caller_id", "role", "args"
            }
        ):

            fail(
                "invalid_request",
                "Provide caller_id, role and args."
            )

        caller = request["caller_id"]
        role = request["role"]
        args = request["args"]

        if (
            not isinstance(caller, str)
            or not caller.strip()
            or not isinstance(role, str)
        ):

            fail(
                "invalid_request",
                "caller_id and role must be strings."
            )

        if role not in ("teen", "parent", "coach"):

            fail(
                "invalid_request",
                "Invalid role."
            )

        caller = normalized_id(caller)

        allowed = self._identity(caller, role)

        schema = BY_NAME[tool]["parameters"]

        if (
            not isinstance(args, dict)
            or set(args) - set(schema["properties"])
        ):

            fail(
                "invalid_request",
                "Unexpected or invalid arguments."
            )

        missing = set(schema["required"]) - set(args)

        if missing:

            fail(
                "invalid_request",
                "Missing arguments: "
                + ", ".join(sorted(missing))
            )

        for key, value in args.items():

            if (
                not isinstance(value, str)
                or not value.strip()
            ):

                fail(
                    "invalid_request",
                    f"{key} must be a nonempty string."
                )

            properties = schema["properties"][key]

            if (
                "enum" in properties
                and value not in properties["enum"]
            ):

                fail(
                    "invalid_request",
                    f"Invalid value for {key}."
                )

        return caller, role, args, allowed


    # Dispatch calls to the appropriate tool

    def call(self, tool, request):

        with self.lock:

            try:

                if tool not in BY_NAME:

                    fail(
                        "not_found",
                        "Unknown tool."
                    )

                caller, role, args, allowed = (
                    self._validate(tool, request)
                )

                handler = getattr(self, tool)

                result = handler(
                    caller,
                    role,
                    args,
                    allowed
                )

                return success(result)

            except ToolError as exc:

                return failure(
                    exc.code,
                    exc.message
                )


    # TOOL 1: List students

    def list_students(
        self, caller, role, args, allowed
    ):

        name = clean_name(
            args.get("name", "")
        )

        students = []

        for sid in sorted(allowed):

            row = self.students[sid]

            if (
                name
                and name not in clean_name(row["name"])
            ):
                continue

            item = select(
                row,
                (
                    "student_id",
                    "name",
                    "grade",
                    "coach_id",
                    "status"
                )
            )

            name_parts = " ".join(
                item["name"].split()
            )

            item["name"] = (
                name_parts.title()
                if name_parts.islower()
                else name_parts
            )

            students.append(item)

        return {
            "students": students
        }


    # TOOL 2: Get roadmap

    def get_roadmap(
        self, caller, role, args, allowed
    ):

        sid, _ = self._student(
            args["student_id"],
            allowed
        )

        roadmap = self.roadmaps.get(sid)

        if roadmap is None:

            fail(
                "not_found",
                "No roadmap is recorded for this student."
            )

        # Identify contradictory records

        for goal in roadmap["goals"]:

            for milestone in goal["milestones"]:

                if milestone["status"] != "done":
                    continue

                for entry in self.progress.values():

                    if normalized_id(
                        entry["student_id"]
                    ) != sid:
                        continue

                    if parse_date(
                        entry["date"],
                        source=True
                    ) <= parse_date(
                        roadmap["updated_at"]
                    ):
                        continue

                    text = entry["text"]

                    if (
                        milestone["title"].casefold()
                        in text.casefold()

                        and re.search(
                            r"\b(pending|not submitted|"
                            r"not complete[d]?)\b",
                            text,
                            re.I
                        )
                    ):

                        fail(
                            "needs_clarification",
                            "Roadmap conflicts with a newer "
                            "progress entry. Ask the coach "
                            "to verify."
                        )

        return {
            "student_id": sid,
            "updated_at": roadmap["updated_at"],

            "goals": [
                {
                    "goal_id": goal["goal_id"],
                    "title": goal["title"],

                    "milestones": [
                        select(
                            milestone,
                            (
                                "milestone_id",
                                "title",
                                "status",
                                "due_date"
                            )
                        )

                        for milestone in goal["milestones"]
                    ]
                }

                for goal in roadmap["goals"]
            ]
        }


    # Return only safe session fields

    @staticmethod
    def _session_view(row):

        return {
            **select(
                row,
                (
                    "session_id",
                    "student_id",
                    "type",
                    "mentor_name",
                    "start",
                    "duration_min",
                    "status"
                )
            ),

            "summary": row["summary_for_family"] or None
        }


    # TOOL 3: List sessions

    def list_sessions(
        self, caller, role, args, allowed
    ):

        sid, _ = self._student(
            args["student_id"],
            allowed
        )

        status = args.get("status")

        rows = []

        for row in self.sessions.values():

            if normalized_id(
                row["student_id"]
            ) != sid:
                continue

            start = parse_datetime(row["start"])

            if status == "upcoming":

                if (
                    start <= self.now
                    or row["status"] != "scheduled"
                ):
                    continue

            if status == "past":

                if start > self.now:
                    continue

            rows.append(row)

        rows.sort(
            key=lambda row: (
                parse_datetime(row["start"]),
                row["session_id"]
            )
        )

        return {
            "sessions": [
                self._session_view(row)
                for row in rows
            ]
        }


    # TOOL 4: Get progress

    def get_progress(
        self, caller, role, args, allowed
    ):

        sid, _ = self._student(
            args["student_id"],
            allowed
        )

        start = (
            parse_date(args["from"])
            if "from" in args
            else date.min
        )

        end = (
            parse_date(args["to"])
            if "to" in args
            else date.max
        )

        if start > end:

            fail(
                "invalid_request",
                "from must be on or before to."
            )

        entries = []

        for row in self.progress.values():

            if normalized_id(
                row["student_id"]
            ) != sid:
                continue

            day = parse_date(
                row["date"],
                source=True
            )

            if start <= day <= end:

                entries.append({
                    "log_id": row["log_id"],
                    "student_id": sid,
                    "date": day.isoformat(),
                    "text": row["text"]
                })

        entries.sort(
            key=lambda row: (
                row["date"],
                row["log_id"]
            )
        )

        return {
            "entries": entries
        }


    # TOOL 5: Search FAQs

    def search_faqs(
        self, caller, role, args, allowed
    ):

        visible = [

            row

            for row in self.faqs

            if row["audience"] == "all"

            or (
                role == "coach"
                and row["audience"] == "internal"
            )
        ]

        matches = rank(
            args["query"],
            visible
        )

        if not matches:

            query_tokens = tokens(args["query"])

            if query_tokens and query_tokens <= GENERIC:

                fail(
                    "needs_clarification",
                    "Please ask a more specific question."
                )

            fail(
                "not_found",
                "No matching FAQ is available."
            )

        best = matches[0][0]

        chosen = [
            row

            for score, row in matches

            if score >= max(2.4, best - 0.65)
        ]

        return {
            "results": [

                select(
                    row,
                    (
                        "faq_id",
                        "question",
                        "answer",
                        "updated_at"
                    )
                )

                for row in chosen[:3]
            ]
        }


    # Retrieve latest rescheduling policy

    def _policy(self):

        policy = next(
            (
                faq

                for faq in self.faqs

                if faq["question"]
                == "How do I reschedule a session?"

                and faq["audience"] == "all"
            ),
            None
        )

        if policy is None:

            fail(
                "needs_clarification",
                "Current rescheduling policy is unavailable."
            )

        notice = re.search(
            r"at least (\d+) hours",
            policy["answer"]
        )

        limit = re.search(
            r"up to (\d+) sessions a month",
            policy["answer"]
        )

        if not (notice and limit):

            fail(
                "needs_clarification",
                "Scheduling policy requires verification."
            )

        return (
            timedelta(hours=int(notice[1])),
            int(limit[1])
        )


    # Winter break validation

    def _winter_break(self, start, end):

        day = start.date()

        last = (
            end - timedelta(microseconds=1)
        ).date()

        while day <= last:

            if (
                (day.month, day.day) >= (12, 30)

                or (day.month, day.day) <= (1, 3)
            ):
                return True

            if day == last:
                break

            day += timedelta(days=1)

        return False


    # TOOL 6: Reschedule session

    def reschedule_session(
        self, caller, role, args, allowed
    ):

        session_id = normalized_id(
            args["session_id"]
        )

        row = self.sessions.get(session_id)

        if row is None:

            fail(
                "not_found",
                "Session was not found."
            )

        sid, student = self._student(
            row["student_id"],
            allowed
        )

        old = parse_datetime(row["start"])

        new = parse_datetime(
            args["new_datetime"]
        ).astimezone(self.tz)

        if student["status"] != "active":

            fail(
                "forbidden",
                "Student is not currently active."
            )

        if (
            row["status"] != "scheduled"
            or old <= self.now
        ):

            fail(
                "invalid_request",
                "Only future scheduled sessions "
                "can be rescheduled."
            )

        notice, limit = self._policy()

        if (
            old - self.now < notice
            or new - self.now < notice
        ):

            fail(
                "invalid_request",
                "Both session times must satisfy "
                "the minimum notice period."
            )

        if old == new:

            fail(
                "invalid_request",
                "The proposed time is unchanged."
            )

        # Count successful reschedules in current month

        used = sum(

            event["tool"] == "reschedule_session"

            and event["student_id"] == sid

            and parse_datetime(
                event["timestamp"]
            ).astimezone(self.tz).strftime(
                "%Y-%m"
            ) == self.now.strftime("%Y-%m")

            for event in self.events
        )

        if used >= limit:

            fail(
                "invalid_request",
                "Monthly rescheduling limit reached."
            )

        duration = timedelta(
            minutes=row["duration_min"]
        )

        end = new + duration

        if self._winter_break(new, end):

            fail(
                "invalid_request",
                "The requested session overlaps "
                "the winter break."
            )

        # Student and mentor conflict detection

        for other in self.sessions.values():

            if other["session_id"] == session_id:
                continue

            if other["status"] != "scheduled":
                continue

            if (
                other["student_id"] != sid

                and other["mentor_id"] != row["mentor_id"]
            ):
                continue

            other_start = parse_datetime(
                other["start"]
            )

            other_end = (
                other_start

                + timedelta(
                    minutes=other["duration_min"]
                )
            )

            if (
                new < other_end
                and other_start < end
            ):

                fail(
                    "invalid_request",
                    "The requested time conflicts "
                    "with another session."
                )

        view = self._session_view({
            **row,
            "start": args["new_datetime"]
        })

        data = {
            "session": view
        }

        self._record(
            "reschedule_session",
            caller,
            role,
            sid,
            args,
            data,
            previous_start=row["start"]
        )

        return data


    # TOOL 7: Escalate to coach

    def escalate_to_coach(
        self, caller, role, args, allowed
    ):

        sid, student = self._student(
            args["student_id"],
            allowed
        )

        coach_id = student["coach_id"]

        if (
            coach_id not in self.coaches

            or sid not in
            self.coaches[coach_id]["student_ids"]
        ):

            fail(
                "needs_clarification",
                "Assigned coach could not be verified."
            )

        count = 1 + sum(

            event["tool"] == "escalate_to_coach"

            for event in self.events
        )

        data = {
            "task": {
                "task_id": f"T-{count:04d}",
                "student_id": sid,
                "coach_id": coach_id,
                "reason": args["reason"].strip()
            }
        }

        self._record(
            "escalate_to_coach",
            caller,
            role,
            sid,
            args,
            data
        )

        return data


    # TOOL 8: Log feedback

    def log_feedback(
        self, caller, role, args, allowed
    ):

        sid, _ = self._student(
            args["student_id"],
            allowed
        )

        count = 1 + sum(

            event["tool"] == "log_feedback"

            for event in self.events
        )

        data = {
            "feedback": {
                "feedback_id": f"FB-{count:04d}",
                "student_id": sid
            }
        }

        self._record(
            "log_feedback",
            caller,
            role,
            sid,
            args,
            data
        )

        return data


    # Append successful actions to JSONL log

    def _record(
        self,
        tool,
        caller,
        role,
        sid,
        args,
        data,
        **extra
    ):

        event = {
            "tool": tool,
            "timestamp": self.now.isoformat(),
            "caller_id": caller,
            "role": role,
            "student_id": sid,
            "args": dict(args),
            "data": data,
            **extra
        }

        self.log_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with self.log_path.open(
            "a",
            encoding="utf-8"
        ) as handle:

            handle.write(
                json.dumps(
                    event,
                    ensure_ascii=False
                ) + "\n"
            )

            handle.flush()

            os.fsync(handle.fileno())

        self._apply(event)

        self.events.append(event)


    # Apply successful state changes

    def _apply(self, event):

        if event["tool"] == "reschedule_session":

            view = event["data"]["session"]

            session_id = view["session_id"]

            self.sessions[session_id]["start"] = (
                view["start"]
            )
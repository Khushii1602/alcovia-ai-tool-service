def string(description, **extra):
    return {
        "type": "string",
        "minLength": 1,
        "description": description,
        **extra
    }


STUDENT = string("Authorized student ID.")
SESSION = string("Session ID returned by list_sessions.")
DATE = string("Date in YYYY-MM-DD format.", format="date")


def tool(name, description, properties, required=()):
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False
        }
    }


TOOLS = [
    tool(
        "list_students",
        "List students accessible to the authenticated caller.",
        {"name": string("Optional student name.") }
    ),

    tool(
        "get_roadmap",
        "Retrieve an authorized student's goals and milestones.",
        {"student_id": STUDENT},
        ["student_id"]
    ),

    tool(
        "list_sessions",
        "Retrieve authorized student sessions chronologically.",
        {
            "student_id": STUDENT,
            "status": string(
                "Filter sessions.",
                enum=["upcoming", "past"]
            )
        },
        ["student_id"]
    ),

    tool(
        "get_progress",
        "Retrieve progress entries within an inclusive date range.",
        {
            "student_id": STUDENT,
            "from": DATE,
            "to": DATE
        },
        ["student_id"]
    ),

    tool(
        "search_faqs",
        "Retrieve relevant and current FAQs permitted for the caller.",
        {"query": string("Programme-related question.")},
        ["query"]
    ),

    tool(
        "reschedule_session",
        "Move a future session after validating authorization, "
        "notice period, monthly limits and availability.",
        {
            "session_id": SESSION,
            "new_datetime": string(
                "ISO 8601 datetime with timezone.",
                format="date-time"
            )
        },
        ["session_id", "new_datetime"]
    ),

    tool(
        "escalate_to_coach",
        "Record a task for the student's assigned coach.",
        {
            "student_id": STUDENT,
            "reason": string("Reason for escalation."),
            "summary": string("Summary of the issue.")
        },
        ["student_id", "reason", "summary"]
    ),

    tool(
        "log_feedback",
        "Record feedback or a complaint for an authorized student.",
        {
            "student_id": STUDENT,
            "text": string("Feedback or complaint.")
        },
        ["student_id", "text"]
    )
]


BY_NAME = {
    item["name"]: item
    for item in TOOLS
}
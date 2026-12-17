import re
import unicodedata


STOP_WORDS = set("""
a an the is are was were be been being to do does
did i my me we our us you your they their it its
of for in on at with can could would should what
when where how which who if and or please tell
about want know need latest current many much
really per required programme program alcovia
""".split())


SYNONYMS = {
    "rescheduling": "reschedule",
    "rescheduled": "reschedule",
    "rebook": "reschedule",
    "move": "reschedule",
    "postpone": "reschedule",
    "sessions": "session",
    "appointments": "session",
    "appointment": "session",
    "mentors": "mentor",
    "coaches": "coach",
    "students": "student",
    "parents": "parent",
    "workshops": "workshop",
    "reports": "report",
    "refunds": "refund",
    "reimbursement": "refund",
    "fees": "fee",
    "payments": "payment",
    "methods": "method",
    "minutes": "duration",
    "minute": "duration",
    "long": "duration",
    "length": "duration",
    "hours": "hour",
    "monthly": "month",
    "times": "time",
    "deadline": "window",
    "missed": "miss",
    "misses": "miss",
    "switch": "change",
    "replace": "change",
    "paused": "pause",
    "install": "download",
    "tracking": "tracked",
    "applications": "application",
    "certificates": "certificate",
    "siblings": "sibling",
    "discounts": "discount",
    "protected": "privacy",
    "protect": "privacy"
}


GENERIC = {
    "session", "mentor", "coach", "student",
    "parent", "time", "data", "fee",
    "policy", "help", "support", "app",
    "progress", "discount", "hour", "report"
}


ALIASES = {
    "F001": ["what is alcovia", "tell me about alcovia"],
    "F004": ["mentor session duration", "coach check in duration"],
    "F005": ["miss session", "no show", "absent from session"],
    "F006": ["contact coach", "message coach", "coach response time"],
    "F007": ["monthly parent report", "progress report", "parent progress report"],
    "F008": ["download app", "app download link", "install app"],
    "F009": ["workshop schedule", "workshop timings"],
    "F010": ["change mentor", "switch mentor", "different mentor"],
    "F011": ["pause programme", "take a break for exams", "pause membership"],
    "F012": ["roadmap meaning", "personal roadmap", "goals and milestones"],
    "F013": ["progress tracked", "how progress is measured"],
    "F014": ["payment method", "pay by card", "pay using upi"],
    "F015": ["sibling discount", "discount for second child"],
    "F016": ["winter break", "holiday schedule", "december holiday"],
    "F017": [
        "reschedule session",
        "change session time",
        "move appointment",
        "reschedule limit",
        "reschedule notice",
        "reschedule session month",
        "reschedule session limit",
        "reschedule session notice",
        "minimum notice period"
    ],
    "F018": ["refund policy", "money back", "get a refund", "refund window"],
    "F019": ["student data privacy", "who can see student data"],
    "F020": ["retention discount", "coach renewal discount", "coach discount"],
    "F021": ["escalation sla", "escalation response time"],
    "F022": ["whatsapp support hours", "whatsapp support timing"],
    "F023": ["completion certificate", "certificate after programme"],
    "F024": ["university application", "college application"]
}


def words(text):
    text = unicodedata.normalize(
        "NFKC", text
    ).casefold()

    return re.findall(r"[\w]+", text)


def tokens(text):
    return {
        SYNONYMS.get(word, word)
        for word in words(text)
        if word not in STOP_WORDS
    }


def canonical(text):
    return " ".join(words(text))


def current_faqs(rows, today):

    versions = {}

    for row in rows:

        if row["updated_at"] > today:
            continue

        key = (
            canonical(row["question"]),
            row["audience"]
        )

        if (
            key not in versions
            or row["updated_at"] > versions[key]["updated_at"]
        ):
            versions[key] = row

    return list(versions.values())


def rank(query, rows):

    query_tokens = tokens(query)

    if not query_tokens:
        return [
            (10.0, row)
            for row in rows
            if canonical(query) in {
                canonical(value)
                for value in [
                    row["question"],
                    *ALIASES.get(row["faq_id"], [])
                ]
            }
        ]

    if query_tokens <= GENERIC and len(query_tokens) == 1:
        return []

    ranked = []

    for row in rows:

        candidates = [
            row["question"],
            *ALIASES.get(row["faq_id"], [])
        ]

        best = 0.0

        for candidate in candidates:

            if canonical(query) == canonical(candidate):
                best = max(best, 10.0)
                continue

            target = tokens(candidate)

            shared = query_tokens & target

            if not shared:
                continue

            if (
                not (shared - GENERIC)
                and not (
                    len(shared) >= 2
                    and target == query_tokens
                )
            ):
                continue

            coverage = len(shared) / len(query_tokens)

            if coverage < 0.60:
                continue

            precision = len(shared) / len(target)

            score = (
                3 * coverage
                + precision
                + 0.15 * len(shared)
            )

            best = max(best, score)

        if best:
            ranked.append((best, row))

    return sorted(
        ranked,
        key=lambda pair: (
            -pair[0],
            pair[1]["faq_id"]
        )
    )
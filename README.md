# Alcovia AI Assistant Tool Service

A deterministic HTTP tool service for Alcovia's AI assistant,
focused on privacy, reliable data retrieval and safe actions.

## Setup

Requires Python 3.10 or higher.
No external dependencies or API keys are required.

Start the service:

```bash
python server.py
```

Run automated tests:

```bash
python -m unittest discover -v
```

## API Endpoints

- GET /tools
- POST /tools/<tool_name>
- POST /reset

All eight tools specified in the assignment are implemented.

## Engineering Decisions

- Role-based authorization verifies student, parent and coach
  relationships before accessing student records.
- Explicit response allowlists prevent exposure of internal notes,
  contact information and embedded prompt injections.
- Duplicate records, mixed date formats, inconsistent IDs and
  timezone differences are handled explicitly.
- Conflicting roadmap information returns needs_clarification
  instead of presenting an unsupported answer.
- FAQ retrieval uses deterministic ranking, paraphrase matching,
  audience filtering and the latest policy versions.
- Rescheduling enforces 12 hours of notice, three successful
  changes per student per action month, winter break and
  student/mentor availability.
- Successful actions are persisted in a JSONL audit log.
  Reset restores the original supplied dataset.
- A process-level lock protects concurrent requests.
- The application clock is taken from meta.json.

## Testing

28 automated tests passed locally, including all eight supplied
sample calls, authorization failures, data inconsistencies,
FAQ privacy, scheduling conflicts, persistence and reset.

## Assumptions and Limitations

The logged-in application is responsible for authenticating
the caller identity. This service enforces authorization.

The implementation is intended for the supplied synthetic
dataset and single-process evaluation. Production deployment
would require a protected reset endpoint and transactional
shared storage.

No external notifications or AI model calls are performed.

## Dataset

The synthetic dataset and assignment brief were provided
by Alcovia.

## Live Demo

[Open Interactive Alcovia Dashboard](https://alcovia-ai-tool-service.onrender.com/dashboard)

The hosted dashboard provides read-only access to synthetic student data, including roadmaps, sessions, progress, FAQ search and an interactive API explorer.

## Project Provenance

This submission builds upon the starter repository and synthetic dataset provided by Alcovia.

Original repository:
https://github.com/gaurav-alcovia/sde-intern-take-home

The original commit history is preserved on the main branch.


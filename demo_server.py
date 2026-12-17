import json
import os

from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from service import Service, failure
from tools_catalog import TOOLS


ROOT = Path(__file__).resolve().parent

CALLER = {
    "caller_id": "P001",
    "role": "parent"
}

EXAMPLES = {

    "list_students": {},

    "get_roadmap": {
        "student_id": "ST001"
    },

    "list_sessions": {
        "student_id": "ST001",
        "status": "upcoming"
    },

    "get_progress": {
        "student_id": "ST001"
    },

    "search_faqs": {
        "query": "How long is a mentor session?"
    }

}

MAX_BODY = 64 * 1024


def make_demo_server(host, port, log_path):

    service = Service(
        ROOT / "data",
        log_path
    )

    class Handler(BaseHTTPRequestHandler):

        def send_json(self, result, status=200):

            payload = json.dumps(
                result,
                ensure_ascii=False
            ).encode("utf-8")

            self.send_response(status)

            self.send_header(
                "Content-Type",
                "application/json; charset=utf-8"
            )

            self.send_header(
                "Content-Length",
                str(len(payload))
            )

            self.send_header(
                "Cache-Control",
                "no-store"
            )

            self.end_headers()

            if self.command != "HEAD":
                self.wfile.write(payload)


        def send_dashboard(self):
            payload = (ROOT / "dashboard.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            if self.command != "HEAD":
                self.wfile.write(payload)

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):

            path = urlsplit(self.path).path

            if path == "/healthz":

                self.send_json({
                    "ok": True
                })

            elif path == "/dashboard" or (
                path == "/" and "text/html" in self.headers.get("Accept", "")
            ):

                self.send_dashboard()

            elif path in ("/", "/api-info"):

                self.send_json({

                    "service": "Alcovia Assistant Tools",

                    "mode": "Public read-only demo",

                    "dataset": "Synthetic student data",

                    "demo_identity": CALLER,

                    "try_in_browser": [
                        "/demo/" + name
                        for name in EXAMPLES
                    ],

                    "tools": "/tools",

                    "example_request": {
                        "method": "POST",
                        "path": "/tools/list_sessions",
                        "body": {
                            **CALLER,
                            "args": EXAMPLES["list_sessions"]
                        }
                    },

                    "disabled": [
                        "reschedule_session",
                        "escalate_to_coach",
                        "log_feedback",
                        "reset"
                    ],

                    "full_service":
                        "https://github.com/Khushii1602/alcovia-ai-tool-service"
                })

            elif path == "/tools":

                self.send_json({

                    "tools": [
                        tool
                        for tool in TOOLS
                        if tool["name"] in EXAMPLES
                    ]
                })

            elif (
                path.startswith("/demo/")
                and path[6:] in EXAMPLES
            ):

                name = path[6:]

                result = service.call(
                    name,
                    {
                        **CALLER,
                        "args": EXAMPLES[name]
                    }
                )

                self.send_json(result)

            else:

                self.send_json(
                    failure(
                        "not_found",
                        "Unknown demo endpoint."
                    ),
                    404
                )


        def do_POST(self):

            path = urlsplit(self.path).path

            # Block all modifying tools and the reset endpoint.

            if (
                not path.startswith("/tools/")
                or path[7:] not in EXAMPLES
            ):

                self.send_json(
                    failure(
                        "forbidden",
                        "The hosted demo is read-only."
                    ),
                    403
                )

                return

            try:

                length = int(
                    self.headers.get(
                        "Content-Length",
                        "0"
                    )
                )

                if not 0 < length <= MAX_BODY:

                    raise ValueError

                request = json.loads(
                    self.rfile.read(length)
                )

            except (ValueError, UnicodeError):

                self.send_json(
                    failure(
                        "invalid_request",
                        "Provide valid JSON."
                    ),
                    400
                )

                return

            # Restrict public access to the synthetic demo parent.

            if (
                not isinstance(request, dict)

                or any(
                    request.get(key) != value

                    for key, value in CALLER.items()
                )
            ):

                self.send_json(
                    failure(
                        "forbidden",
                        "Only demo parent P001 is available."
                    ),
                    403
                )

                return

            self.send_json(
                service.call(
                    path[7:],
                    request
                )
            )


    return ThreadingHTTPServer(
        (host, port),
        Handler
    )


if __name__ == "__main__":

    with TemporaryDirectory() as tmp:

        server = make_demo_server(
            "0.0.0.0",

            int(
                os.environ.get("PORT", "8000")
            ),

            Path(tmp) / "actions_log.jsonl"
        )

        try:

            print(
                f"Read-only demo running on port {server.server_port}",
                flush=True
            )

            server.serve_forever()

        except KeyboardInterrupt:

            pass

        finally:

            server.server_close()
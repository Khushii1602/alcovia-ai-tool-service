import argparse
import json
import logging
import os

from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from service import Service, failure
from tools_catalog import TOOLS


ROOT = Path(__file__).resolve().parent

MAX_BODY = 64 * 1024


def make_server(
    host="localhost",
    port=8000,
    data_dir=ROOT / "data",
    log_path=ROOT / "actions_log.jsonl"
):

    service = Service(
        data_dir,
        log_path
    )

    class Handler(BaseHTTPRequestHandler):

        # Send JSON response

        def send_json(self, value, status=200):

            payload = json.dumps(
                value,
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

            self.wfile.write(payload)


        # GET /tools

        def do_GET(self):

            path = urlsplit(self.path).path

            if path == "/tools":

                self.send_json({
                    "tools": TOOLS
                })

            else:

                self.send_json(
                    failure(
                        "not_found",
                        "Unknown endpoint."
                    ),
                    404
                )


        # POST /tools/<tool_name>
        # POST /reset

        def do_POST(self):

            path = urlsplit(self.path).path

            try:

                length = int(
                    self.headers.get(
                        "Content-Length",
                        "0"
                    )
                )

                if length < 0 or length > MAX_BODY:

                    raise ValueError

                payload = self.rfile.read(length)

                # Reset endpoint

                if path == "/reset":

                    self.send_json(
                        service.reset()
                    )

                    return

                # Validate tool endpoint

                if (
                    not path.startswith("/tools/")

                    or "/" in path.removeprefix("/tools/")
                ):

                    self.send_json(
                        failure(
                            "not_found",
                            "Unknown endpoint."
                        ),
                        404
                    )

                    return

                tool_name = path.removeprefix(
                    "/tools/"
                )

                request = json.loads(payload)

                # Execute requested tool

                result = service.call(
                    tool_name,
                    request
                )

                self.send_json(result)

            except (ValueError, UnicodeError):

                self.send_json(
                    failure(
                        "invalid_request",
                        "Invalid JSON request."
                    ),
                    400
                )

            except Exception:

                logging.exception(
                    "Internal service failure"
                )

                self.send_json(
                    failure(
                        "invalid_request",
                        "Service could not process "
                        "the request."
                    ),
                    500
                )


        # Server logging

        def log_message(self, message, *args):

            logging.info(
                "%s",
                message % args
            )


    return ThreadingHTTPServer(
        (host, port),
        Handler
    )


# Application entry point

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--host",
        default=os.environ.get("HOST", "localhost")
    )

    parser.add_argument(
        "--port",
        type=int,
        default=int(
            os.environ.get("PORT", "8000")
        )
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO
    )

    server = make_server(
        args.host,
        args.port
    )

    print(
        f"Alcovia Tool Service running on port {args.port}"
    )

    try:

        server.serve_forever()

    except KeyboardInterrupt:

        print("Server stopped.")

    finally:

        server.server_close()
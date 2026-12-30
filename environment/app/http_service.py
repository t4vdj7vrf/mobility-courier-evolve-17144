"""Real HTTP transport over ThreadingHTTPServer.

The transport is a thin skin: it parses JSON, routes to the service
facade through an injected factory callback, and writes the facade
(status, body) pair back as JSON. Because the handler calls the
facade methods rather than reimplementing rules, any service
implementation behind the factory serves identical HTTP behaviour.

Endpoints mirror the facade surface. /health probes Postgres with
SELECT 1 and Redis with PING through the facade health method, so a
healthy response proves the whole wiring, not just the listener.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from app.config import load_config
from app.errors import InvalidRequest, error_pair

MAX_BODY_BYTES = 1024 * 1024


def _read_json(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    if length > MAX_BODY_BYTES:
        raise InvalidRequest("request body too large")
    raw = handler.rfile.read(length)
    if not raw:
        return {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise InvalidRequest("request body is not valid JSON")
    if not isinstance(payload, dict):
        raise InvalidRequest("request body must be a JSON object")
    return payload


def route_request(service, method, path, payload):
    """Map one HTTP request onto the facade. Returns (status, body)."""
    parts = [unquote(part) for part in path.split("/") if part]
    if parts[:2] == ["api", "v1"]:
        parts = parts[2:]
    if method == "GET" and parts == ["health"]:
        return service.health()
    if method == "GET" and len(parts) == 2 and parts[0] == "manifests":
        return service.manifest(parts[1])
    if method == "POST" and parts == ["dispatch", "plan"]:
        return service.plan_dispatch(
            payload.get("van_id"), payload.get("now_min", 0.0)
        )
    if method == "POST" and len(parts) == 3 and parts[0] == "vans" \
            and parts[2] == "parcels":
        return service.assign_parcel(parts[1], payload)
    if method == "POST" and parts == ["closures"]:
        return service.post_closure(
            payload.get("closure_id"),
            payload.get("van_id"),
            payload.get("edge_a"),
            payload.get("edge_b"),
            payload.get("dest_node"),
        )
    if method == "GET" and len(parts) == 3 and parts[0] == "vans" \
            and parts[2] == "revisions":
        return service.revisions(parts[1])
    if method == "GET" and parts == ["webhooks"]:
        return service.webhooks()
    if method == "GET" and parts == ["alerts"]:
        return service.alerts()
    if method == "GET" and parts == ["metrics"]:
        return 200, service.metrics_snapshot()
    return 404, {"error": "unknown_route", "path": path}


def build_handler(service_factory):
    """Create a request handler class bound to a service factory."""

    class CourierHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            pass

        def _dispatch(self, method):
            try:
                payload = _read_json(self) if method == "POST" else {}
                path = urlparse(self.path).path
                status, body = route_request(
                    service_factory(), method, path, payload
                )
            except Exception as error:
                status, body = error_pair(error)
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

    return CourierHandler


def make_server(service_factory, host, port):
    server = ThreadingHTTPServer((host, int(port)), build_handler(service_factory))
    server.daemon_threads = True
    return server


def serve_in_thread(service_factory, host, port):
    """Start a listener on a background thread; returns (server, thread)."""
    server = make_server(service_factory, host, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def main():
    config = load_config()
    from app.api import CourierService

    service = CourierService(config=config)
    server = make_server(
        lambda: service, config.api_host, config.api_port
    )
    print(
        "courier api listening on %s:%d" % (config.api_host, config.api_port),
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

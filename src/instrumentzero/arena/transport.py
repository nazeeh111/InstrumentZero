"""Bounded JSON transport. The service accepts actions and predictions, never policy code."""

from __future__ import annotations

import http.client
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .queue import Broker
from .service import dispatch

MAX_REQUEST = 4096
MAX_REPLY = 64 * 1024
ENDPOINT = "/v1/trial"


def encode(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _strict(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate fields.")
    return fields


def parse(data):
    try:
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_strict)
        # Re-encode as strict Unicode too. Escaped lone surrogates cannot
        # safely be bound to SQLite fields, even though the decoder accepts them.
        json.dumps(obj, allow_nan=False, ensure_ascii=False).encode("utf-8")
        if not isinstance(obj, dict):
            raise ValueError
        return obj
    except (ValueError, RecursionError, OverflowError) as exc:
        raise ValueError("Invalid JSON object.") from exc


def respond(broker, data):
    if not 0 < len(data) <= MAX_REQUEST:
        return 413, encode({"error": "Request too large or empty."})
    try:
        req = parse(data)
        if set(req) != {"ticket", "command"}:
            raise ValueError("Expected ticket and command.")
        reply = encode(dispatch(broker, req["ticket"], req["command"]))
        if len(reply) > MAX_REPLY:
            raise RuntimeError("Reply overflow")
        return 200, reply
    except (ValueError, TypeError) as exc:
        return 422, encode({"error": str(exc) if isinstance(exc, ValueError) else "Invalid command."})
    except (OSError, sqlite3.Error, RuntimeError, ArithmeticError):
        return 503, encode({"error": "Service unavailable. Check request status before retrying."})


def serve_stream(broker, source, sink):
    while line := source.readline(MAX_REQUEST + 2):
        if not line.endswith(b"\n") or len(line) > MAX_REQUEST + 1:
            return
        _, body = respond(broker, line[:-1])
        sink.write(body + b"\n")
        sink.flush()


def make_server(broker, port=8766):
    """Bind exclusively to IPv4 loopback. Never expose the Lab itself."""

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass

        def _reply(self, status, body):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                # The durable job, not delivery of a reply, governs recovery.
                return

        def do_POST(self):
            if self.path != ENDPOINT:
                return self._reply(404, encode({"error": "Unknown endpoint."}))
            expected = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get_all("Host") != [expected] or "Origin" in self.headers:
                return self._reply(403, encode({"error": "Use the policy client."}))
            if (
                self.headers.get_content_type() != "application/json"
                or "Transfer-Encoding" in self.headers
                or len(self.headers.get_all("Content-Length", [])) != 1
            ):
                return self._reply(400, encode({"error": "Expected one JSON body with length."}))
            length = self.headers["Content-Length"]
            if (
                not length.isascii()
                or not length.isdigit()
                or len(length) > 4
                or not 0 < int(length) <= MAX_REQUEST
            ):
                return self._reply(413, encode({"error": "Invalid request length."}))
            body = self.rfile.read(int(length))
            if len(body) == int(length):
                self._reply(*respond(broker, body))

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(store, port, stdio):
    if not store.is_file():
        raise ValueError("Start a session before serving this store.")
    broker = Broker(store)
    if stdio:
        serve_stream(broker, sys.stdin.buffer, sys.stdout.buffer)
        return
    with make_server(broker, port) as server:
        print(f"Serving one local trial slot on http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def _unpack(data, ticket):
    if len(data) > MAX_REPLY:
        raise ValueError("Oversized service reply.")
    reply = parse(data)
    if "error" in reply:
        raise ValueError(reply["error"])
    if reply.get("session") != ticket["session"]:
        raise ValueError("Trial mismatch.")
    return reply


def remote(url, ticket, command):
    origin = urlsplit(url)
    if (
        origin.path not in ("", "/")
        or origin.query
        or origin.fragment
        or origin.username is not None
        or not origin.hostname
    ):
        raise ValueError("Use a service origin without a path, parameters or credentials.")
    if origin.scheme == "https":
        connection = http.client.HTTPSConnection(origin.hostname, origin.port, timeout=15)
    elif origin.scheme == "http" and origin.hostname == "127.0.0.1":
        connection = http.client.HTTPConnection("127.0.0.1", origin.port, timeout=15)
    else:
        raise ValueError("Use HTTPS or HTTP on 127.0.0.1 only.")
    try:
        data = encode({"ticket": ticket, "command": command})
        if len(data) > MAX_REQUEST:
            raise ValueError("Command exceeds 4096 bytes.")
        connection.request("POST", ENDPOINT, data, {"Content-Type": "application/json"})
        response = connection.getresponse()
        body = response.read(MAX_REPLY + 1)
        if response.status not in (200, 422):
            raise OSError(f"Service HTTP {response.status}. Inspect the previous request before retrying.")
        return _unpack(body, ticket)
    except http.client.HTTPException as exc:
        raise OSError("Connection interrupted. Inspect the previous request before retrying.") from exc
    finally:
        connection.close()


@contextmanager
def local(store):
    """Real child process speaking the same commands over two pipes."""
    args = [
        sys.executable,
        "-m",
        "instrumentzero.cli",
        "arena",
        "serve",
        "--stdio",
        "--store",
        os.fspath(store),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:

        def request(ticket, command):
            data = encode({"ticket": ticket, "command": command})
            if len(data) > MAX_REQUEST:
                raise ValueError("Command exceeds 4096 bytes.")
            child.stdin.write(data + b"\n")
            child.stdin.flush()
            line = child.stdout.readline(MAX_REPLY + 2)
            if not line.endswith(b"\n"):
                raise OSError("Missing service reply. Check the trial before retrying.")
            return _unpack(line[:-1], ticket)

        try:
            yield request
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

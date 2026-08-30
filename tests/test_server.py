"""HTTP boundary tests for request parsing and service availability."""

from __future__ import annotations

import functools
import http.client
import os
import socket
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server


class ServerBoundaryTestCase(unittest.TestCase):
    def setUp(self):
        self.environment = mock.patch.dict(
            os.environ,
            {
                "COMMAND_CENTER_AUTH_MODE": "disabled",
                "COMMAND_CENTER_ENV": "development",
                "REQUEST_BODY_TIMEOUT_SECONDS": "0.2",
            },
            clear=True,
        )
        self.environment.start()
        handler = functools.partial(server.Handler, directory=str(ROOT / "dashboard"))
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.host, self.port = self.httpd.server_address

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.environment.stop()

    @staticmethod
    def mutation_headers() -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Command-Center-CSRF": "1",
        }

    def request(self, method: str, path: str, body=None, headers=None):
        connection = http.client.HTTPConnection(self.host, self.port, timeout=2)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response.status, payload

    def test_non_utf8_body_is_a_client_error(self):
        status, payload = self.request(
            "POST", "/api/chat", body=b"\xff", headers=self.mutation_headers()
        )
        self.assertEqual(400, status)
        self.assertIn(b"UTF-8", payload)

    def test_normal_json_body_remains_serviceable(self):
        status, payload = self.request(
            "POST",
            "/api/chat",
            body=b'{"messages": []}',
            headers=self.mutation_headers(),
        )
        self.assertEqual(200, status)
        self.assertIn(b"reply", payload)

    def test_incomplete_bodies_time_out_without_blocking_health_checks(self):
        stalled_clients = []
        try:
            for _ in range(8):
                client = socket.create_connection((self.host, self.port), timeout=1)
                client.settimeout(2)
                client.sendall(
                    (
                        "POST /api/chat HTTP/1.1\r\n"
                        f"Host: {self.host}:{self.port}\r\n"
                        "Content-Type: application/json\r\n"
                        "X-Command-Center-CSRF: 1\r\n"
                        "Content-Length: 100\r\n"
                        "Connection: close\r\n\r\n"
                        "{"
                    ).encode("ascii")
                )
                stalled_clients.append(client)

            status, payload = self.request("GET", "/healthz")
            self.assertEqual(200, status)
            self.assertIn(b'"status": "ok"', payload)

            for client in stalled_clients:
                response = client.recv(4096)
                self.assertIn(b" 408 ", response)
        finally:
            for client in stalled_clients:
                client.close()


if __name__ == "__main__":
    unittest.main()

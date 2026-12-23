"""Regression coverage for cross-platform port reservation and repeat launches."""
import json
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import uuid
from unittest.mock import patch

from agentqa.dashboard.launcher import (
    HOST, SESSION_PATH, existing_session, open_dashboard, reserve_socket, try_lock,
)


class LauncherTests(unittest.TestCase):
    def test_preferred_port_is_held_and_loopback_only(self):
        with socket.socket() as available:
            available.bind((HOST, 0))
            port = available.getsockname()[1]
        with reserve_socket(port, fallback=False) as reserved:
            self.assertEqual(reserved.getsockname(), (HOST, port))
            with socket.socket() as contender:
                with self.assertRaises(OSError):
                    contender.bind((HOST, port))

    def test_occupied_port_selects_distinct_available_port(self):
        with socket.socket() as existing:
            existing.bind((HOST, 0))
            existing.listen()
            port = existing.getsockname()[1]
            with reserve_socket(port) as reserved:
                self.assertNotEqual(reserved.getsockname()[1], port)
                self.assertEqual(reserved.getsockname()[0], HOST)
                self.assertEqual(existing.getsockname(), (HOST, port))
                with socket.socket() as contender:
                    with self.assertRaises(OSError):
                        contender.bind(reserved.getsockname())

    def test_explicit_no_fallback_reports_conflict(self):
        with socket.socket() as existing:
            existing.bind((HOST, 0))
            existing.listen()
            with self.assertRaises(OSError):
                reserve_socket(existing.getsockname()[1], fallback=False)

    def test_invalid_ports_rejected(self):
        for port in (0, 80, 65536):
            with self.subTest(port=port), self.assertRaises(ValueError):
                reserve_socket(port)

    def test_workspace_lock_released_without_deleting_lock_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lock"
            lock = try_lock(path)
            self.assertIsNotNone(lock)
            try:
                self.assertIsNone(try_lock(path))
            finally:
                lock.close()
            next_lock = try_lock(path)
            self.assertIsNotNone(next_lock)
            next_lock.close()

    def test_existing_session_requires_exact_identity(self):
        session = uuid.uuid4().hex

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path == SESSION_PATH else 404)
                self.end_headers()
                self.wfile.write(json.dumps({"session": session}).encode())

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as tmp, HTTPServer((HOST, 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                info = Path(tmp) / "session.json"
                port = server.server_port
                info.write_text(json.dumps({"port": port, "session": session}), encoding="utf-8")
                self.assertEqual(existing_session(info, timeout=2), f"http://{HOST}:{port}/#portfolio")
                info.write_text(json.dumps({"port": port, "session": uuid.uuid4().hex}), encoding="utf-8")
                self.assertIsNone(existing_session(info, timeout=0.25))
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_browser_optional(self):
        with patch("agentqa.dashboard.launcher.webbrowser.open") as browser:
            open_dashboard("http://127.0.0.1:8769/#portfolio", browser=False)
            browser.assert_not_called()
            open_dashboard("http://127.0.0.1:8769/#portfolio")
            browser.assert_called_once()

"""Test the probe protocol and failures without requiring an installed snap."""

import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest


spec = importlib.util.spec_from_file_location("smoke_browser", Path(__file__).with_name("smoke-browser.py"))
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


class MemoryConnection:
    """Exercise the actual HTTP parser/handler without binding a network socket."""
    def __init__(self, request):
        self.request = request
        self.response = bytearray()

    def makefile(self, *_args):
        return io.BytesIO(self.request)

    def sendall(self, data):
        self.response.extend(data)


class BrowserProbeTests(unittest.TestCase):
    def setUp(self):
        self.probe = smoke.Probe("restart", "saved-profile-token")

    def request(self, method, path, data=b""):
        connection = MemoryConnection(
            f"{method} {path} HTTP/1.0\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data)
        smoke.make_handler(self.probe)(connection, ("127.0.0.1", 1234),
                                       SimpleNamespace(server_name="localhost", server_port=8765))
        headers, body = bytes(connection.response).split(b"\r\n\r\n", 1)
        return int(headers.split()[1]), body

    def get(self, path):
        status, body = self.request("GET", path)
        self.assertEqual(status, 200)
        return body

    def post(self, value):
        status, _ = self.request("POST", "/result", json.dumps(value).encode())
        return status

    def valid_result(self):
        self.get(f"/?probe={self.probe.nonce}")
        data = json.loads(self.get("/data"))
        return {"nonce": self.probe.nonce, "phase": self.probe.phase,
                "fetched": data["nonce"], "stored": data["storage"],
                "cookie": data["storage"], "error": None}

    def test_browser_must_fetch_page_and_return_expected_state(self):
        self.assertEqual(self.post(self.valid_result()), 200)
        self.assertTrue(self.probe.done.wait(1))
        self.probe.validate()

    def test_process_running_without_page_result_is_not_success(self):
        with self.assertRaisesRegex(RuntimeError, "No JavaScript result"):
            self.probe.validate()

    def test_missing_saved_cookie_fails(self):
        result = self.valid_result()
        result["cookie"] = None
        self.post(result)
        with self.assertRaisesRegex(RuntimeError, "Browser probe failed"):
            self.probe.validate()

    def test_missing_saved_local_storage_fails(self):
        result = self.valid_result()
        result["stored"] = None
        self.post(result)
        with self.assertRaisesRegex(RuntimeError, "Browser probe failed"):
            self.probe.validate()

    def test_javascript_error_fails(self):
        self.post({"nonce": self.probe.nonce, "phase": "restart", "error": "fetch failed"})
        with self.assertRaisesRegex(RuntimeError, "Browser probe failed"):
            self.probe.validate()

    def test_callback_from_previous_page_is_rejected(self):
        result = self.valid_result()
        result["nonce"] = "previous-launch"
        self.assertEqual(self.post(result), 409)
        self.assertFalse(self.probe.done.is_set())

    def test_restored_url_cannot_complete_new_probe(self):
        status, _ = self.request("GET", "/?probe=previous-launch")
        self.assertEqual(status, 409)
        self.assertFalse(self.probe.done.is_set())

    def test_malformed_callback_is_rejected(self):
        self.assertEqual(self.post(["not", "an", "object"]), 400)
        self.assertFalse(self.probe.done.is_set())


if __name__ == "__main__":
    unittest.main()

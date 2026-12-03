#!/usr/bin/env python3
"""Exercise an already running Ladybird snap in a disposable ghvmctl desktop VM.

Run `first`, restart the snap, then run `restart`. Each run serves a local page
and waits for JavaScript to fetch JSON and report its cookie/localStorage state.
No external site or browser automation dependency is needed. Screenshots are
captured separately by ghvmctl while the test page remains open.
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit


PORT = 8765  # A stable origin is required to check storage after restarting.
COOKIE = "ladybird_snap_ci"
PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Ladybird snap smoke test</title>
<style>
body { font: 24px sans-serif; background: #f3f0ff; color: #241347; padding: 4rem; }
h1 { color: #6337bf; } #result { padding: 1rem; background: white; }
</style>
<h1>Ladybird snap smoke test</h1>
<p>Network, JavaScript, cookies and local storage</p>
<p id="result">Testing…</p>
<script>
const config = CONFIG_JSON;
async function run() {
  try {
    const response = await fetch('/data');
    if (!response.ok) throw new Error('Data request failed');
    const data = await response.json();
    if (config.phase === 'first') {
      localStorage.setItem(config.key, data.storage);
      document.cookie = config.key + '=' + data.storage + '; Path=/; Max-Age=3600; SameSite=Lax';
    }
    const stored = localStorage.getItem(config.key);
    const cookie = document.cookie.split(';').map(s => s.trim())
      .find(s => s.startsWith(config.key + '='));
    const cookieValue = cookie ? cookie.slice(config.key.length + 1) : null;
    const ok = stored === data.storage && cookieValue === data.storage;
    document.getElementById('result').textContent = ok
      ? 'PASS: ' + config.phase + ' — page loaded and saved data verified'
      : 'FAIL: browser data was not retained';
    document.title = (ok ? 'PASS' : 'FAIL') + ' — Ladybird snap smoke test';
    await fetch('/result', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({nonce: config.nonce, phase: config.phase,
        fetched: data.nonce, stored: stored, cookie: cookieValue, error: ok ? null : 'Storage mismatch'})});
  } catch (error) {
    document.getElementById('result').textContent = 'FAIL: ' + error;
    await fetch('/result', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({nonce: config.nonce, phase: config.phase, error: String(error)})});
  }
}
run();
</script>
"""


class Probe:
    def __init__(self, phase, storage):
        self.phase = phase
        self.storage = storage
        self.nonce = secrets.token_hex(16)
        self.done = threading.Event()
        self.result = None
        self.requests = []

    def validate(self):
        result = self.result
        if not isinstance(result, dict):
            raise RuntimeError("No JavaScript result received from the browser")
        expected = {"nonce": self.nonce, "phase": self.phase, "fetched": self.nonce,
                    "stored": self.storage, "cookie": self.storage}
        if result.get("error") or any(result.get(k) != v for k, v in expected.items()):
            raise RuntimeError(f"Browser probe failed: {result}")
        if not {"/", "/data"}.issubset(self.requests):
            raise RuntimeError("Browser did not request both the page and JSON data")


def make_handler(probe):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, status, body, mime="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            probe.requests.append(path)
            if path == "/":
                if parse_qs(url.query).get("probe") != [probe.nonce]:
                    self.reply(409, b"{}")
                    return
                config = {"phase": probe.phase, "nonce": probe.nonce, "key": COOKIE}
                self.reply(200, PAGE.replace("CONFIG_JSON", json.dumps(config)).encode(), "text/html; charset=utf-8")
            elif path == "/data":
                self.reply(200, json.dumps({"nonce": probe.nonce, "storage": probe.storage}).encode())
            else:
                self.reply(404, b"{}")

        def do_POST(self):
            if urlsplit(self.path).path != "/result":
                self.reply(404, b"{}")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("Invalid result size")
                result = json.loads(self.rfile.read(length))
                if not isinstance(result, dict):
                    raise ValueError("Expected an object")
            except (ValueError, UnicodeError):
                self.reply(400, b"{}")
                return
            # A restored tab may still run an old page. Only the freshly opened
            # page for this probe is allowed to complete this test.
            if result.get("nonce") != probe.nonce or result.get("phase") != probe.phase:
                self.reply(409, b"{}")
                return
            probe.result = result
            self.reply(200, b"{}")
            probe.done.set()

    return Handler


def make_server(probe, port=PORT):
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(probe))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("first", "restart"))
    args = parser.parse_args()
    if Path.home() != Path("/home/ubuntu") or not Path("/bin/ghvmctl-runner").exists():
        parser.error("Run only inside a disposable ghvmctl guest")
    evidence = Path.home() / "ladybird-smoke"
    evidence.mkdir(exist_ok=True)
    state = evidence / "storage-token.txt"
    if args.phase == "first":
        state.write_text(secrets.token_hex(16))
    if not state.is_file():
        parser.error("Run the first phase before the restart phase")
    probe = Probe(args.phase, state.read_text().strip())
    server = make_server(probe)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # The UI is already running under ghvmctl. This command hands the URL
        # to it, exercising normal single-instance IPC and RequestServer.
        with (evidence / f"{args.phase}-open-url.log").open("w") as log:
            subprocess.run(["snap", "run", "ladybird", "--new-window",
                            f"http://127.0.0.1:{PORT}/?probe={probe.nonce}"],
                           stdout=log, stderr=subprocess.STDOUT, check=True, timeout=45)
        if not probe.done.wait(90):
            raise RuntimeError("Timed out waiting for the browser to execute the test page")
        probe.validate()
        # Allow the compositor to present the result and storage to flush before
        # the workflow captures screenshots or stops the browser.
        time.sleep(3)
        print(f"PASS: {args.phase}: HTTP, JavaScript, cookies and local storage")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        (evidence / f"{args.phase}-result.json").write_text(json.dumps({
            "phase": args.phase, "requests": probe.requests, "result": probe.result,
        }, indent=2))


if __name__ == "__main__":
    main()

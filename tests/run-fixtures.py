#!/usr/bin/env python3
"""Run each template that has a fixture against a local fake server.

tests/fixtures/<template-id>.json holds "positive" and "negative" cases. A case is
{"name": ..., "routes": {path: {"status": 200, "headers": {...}, "body": "..."}}};
any other path answers 404. "body_hex" gives a binary body in place of "body". A positive case must produce a finding, a negative one none.
A positive case may list "extract": the values the template must extract.
Nothing leaves 127.0.0.1.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NUCLEI = os.environ.get("NUCLEI", "nuclei")


def run(template, case, home):
    routes = case["routes"]
    methods = []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            methods.append(self.command)
            route = routes.get(self.path, {"status": 404, "body": "not found"})
            body = (bytes.fromhex(route["body_hex"]) if "body_hex" in route
                    else route.get("body", "").encode())
            self.send_response(route.get("status", 200))
            for name, value in route.get("headers", {}).items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = answer

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        out = subprocess.run(
            [NUCLEI, "-duc", "-ni", "-silent", "-jsonl", "-t", str(template),
             "-u", f"http://127.0.0.1:{server.server_port}"],
            env={**os.environ, "HOME": home}, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60, check=True)
    finally:
        server.shutdown()
        server.server_close()
    findings = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
    extracted = {value for f in findings for value in f.get("extracted-results", [])}
    return findings, extracted, methods


def main():
    templates = {p.stem: p for p in (ROOT / "templates").rglob("*.yaml")}
    failed = total = 0
    with tempfile.TemporaryDirectory() as home:
        for fixture in sorted((ROOT / "tests" / "fixtures").glob("*.json")):
            spec = json.loads(fixture.read_text())
            for kind in ("positive", "negative"):
                if not spec.get(kind):
                    print(f"FAIL {fixture.stem}: no {kind} case")
                    failed += 1
                for case in spec.get(kind, []):
                    total += 1
                    findings, extracted, methods = run(templates[fixture.stem], case, home)
                    ok = bool(findings) == (kind == "positive") and bool(methods)
                    ok = ok and set(methods) <= {"GET", "HEAD"}
                    ok = ok and set(case.get("extract", [])) <= extracted
                    if not ok:
                        failed += 1
                        print(f"FAIL {fixture.stem} {kind} '{case['name']}': "
                              f"findings={len(findings)} extracted={sorted(extracted)} methods={methods}")
    print(f"{total - failed}/{total} cases passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

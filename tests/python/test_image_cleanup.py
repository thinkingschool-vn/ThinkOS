"""tools/image/cleanup.py asks the registry to drop old images and says plainly what happened.
Run: python tests/run.py image_cleanup

What may be deleted is decided in tools/image/registry_cleanup.mjs (tests/js/test_registry_cleanup.mjs). Here: the
request tools/image/cleanup.py sends and what it says for each answer. No network: a local HTTP server stands in for
git.javisos.com. No workflow runs it in ThinkOS (test_ci_policy.py).
"""
from _paths import ROOT  # noqa: E402,F401
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

FAIL = []


def check(label, ok, extra=""):
    print(("PASS" if ok else "FAIL") + ": " + label + ("" if ok or not extra else "  [" + str(extra)[:500] + "]"))
    if not ok:
        FAIL.append(label)


class Registry(BaseHTTPRequestHandler):
    reply = (200, {})
    seen = []

    def do_POST(self):
        Registry.seen.append((self.path, self.headers.get("Authorization")))
        status, body = Registry.reply
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


server = HTTPServer(("127.0.0.1", 0), Registry)
threading.Thread(target=server.serve_forever, daemon=True).start()
summary = Path(tempfile.mkdtemp(prefix="javis-cleanup-test-")) / "summary.md"
os.environ.update(JAVIS_REGISTRY=f"http://127.0.0.1:{server.server_address[1]}", JAVIS_IMAGE_REPO="javis-os",
                  JAVIS_PUSH_TOKEN="t" * 40, GITHUB_STEP_SUMMARY=str(summary), NO_PROXY="127.0.0.1")
os.environ.pop("JAVIS_PUSH_OIDC", None)
sys.path.insert(0, str(ROOT / "tools" / "image"))
import cleanup  # noqa: E402


def run(reply, *args):
    Registry.reply, Registry.seen = reply, []
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cleanup.main(list(args) or ["--keep", "10"])
    return code, out.getvalue()


DONE = {"repository": "javis-os", "keep": 10, "dry_run": False, "kept": [f"0.{n}.0" for n in range(10)] + ["latest"],
        "removed_tags": ["0.9.1"], "removed_manifests": 1, "removed_blobs": 4, "removed_bytes": 61_000_000,
        "waiting_blobs": 0, "left_bytes": 1_532_000_000, "missing_blobs": []}

code, out = run((200, DONE))
check("one request, for this repository, with the push token",
      Registry.seen == [("/_push/cleanup/javis-os?keep=10", "Bearer " + "t" * 40)], Registry.seen)
check("says what went and what is left", code == 0 and "0.9.1" in out and "61 MB" in out and "1,532 MB left" in out, out)
check("the run's summary page says it too", "0.9.1" in summary.read_text(encoding="utf-8"))
check("the token is never printed", "t" * 40 not in out + summary.read_text(encoding="utf-8"))

code, out = run((200, {**DONE, "dry_run": True}), "--keep", "10", "--dry-run")
check("a dry run asks for one and says so", Registry.seen[0][0].endswith("keep=10&dry_run=1") and "would remove 1" in out, out)

code, out = run((200, {**DONE, "waiting_blobs": 3}))
check("unused files too young to go are mentioned", code == 0 and "3 unused files" in out, out)

code, out = run((404, {"errors": [{"code": "UNSUPPORTED", "message": "unknown push call"}]}))
check("a registry without the cleanup yet is not an error", code == 0 and "::notice::" in out, out)

code, out = run((404, {"errors": [{"code": "NAME_UNKNOWN", "message": "not found"}]}))
check("any other 404 is", code == 1 and "::warning::" in out, out)

for reply in ((500, {"errors": [{"code": "UNKNOWN", "message": "unknown kind of manifest"}]}), (502, b"<html>bad gateway"),
              (401, {"errors": [{"code": "UNAUTHORIZED", "message": "push needs a publisher token"}]}), (200, b"[]")):
    try:
        code, out = run(reply)
    except Exception as e:  # noqa: BLE001
        code, out = "raised", repr(e)
    check(f"HTTP {reply[0]} {str(reply[1])[:30]}: a warning and exit 1", code == 1 and "::warning::" in out, (code, out))

code, out = run((200, {**DONE, "missing_blobs": ["a" * 64]}))
check("a kept image with a missing file is an error with its name", code == 1 and "::error::" in out and "a" * 64 in out, out)

server.shutdown()
server.server_close()
code, out = run((200, DONE))
check("a registry that can not be reached: a warning and exit 1", code == 1 and "::warning::" in out, (code, out))
if FAIL:
    print(f"\nFAIL - test_image_cleanup: {len(FAIL)}")
    sys.exit(1)
print("\nOK - test_image_cleanup: all pass")

"""tools/image/publish.py with JAVIS_PUSH_OIDC=1 asks for a short-lived token and renews it.
Run: python tests/run.py publish_image

No workflow publishes an image in ThinkOS (test_ci_policy.py); this covers the tool alone.
"""
from _paths import ROOT  # noqa: E402,F401
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

FAIL = []


def check(label, ok):
    print(("PASS" if ok else "FAIL") + ": " + label)
    if not ok:
        FAIL.append(label)


# publish.py with JAVIS_PUSH_OIDC=1: asks GitHub's token endpoint for the git.javisos.com audience and renews the token.
sys.path.insert(0, str(ROOT / "tools" / "image"))
import publish  # noqa: E402

asked = []


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append((self.path, self.headers.get("Authorization")))
        body = json.dumps({"value": "tok%d" % len(asked)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), _Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] = "http://127.0.0.1:%d/token?api-version=2.0" % srv.server_port
os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"] = "runner-secret"
os.environ["JAVIS_PUSH_OIDC"] = "1"
tok = publish.push_token()
check("JAVIS_PUSH_OIDC=1 gives a renewable token, not a fixed string", callable(tok))
first = tok()
check("the token is asked for the git.javisos.com audience with the runner's bearer",
      first == "tok1" and asked[0][0].endswith("audience=git.javisos.com") and asked[0][1] == "bearer runner-secret")
check("it is reused while fresh", tok() == "tok1" and len(asked) == 1)
tok.at -= 1000
check("and fetched again once it ages", tok() == "tok2" and len(asked) == 2)


class _FakeRegistry(publish.Registry):
    def __init__(self, token):
        self.token = token


check("the Authorization header is read on every call", _FakeRegistry(tok).auth == {"Authorization": "Bearer tok2"})
check("a fixed token still works", _FakeRegistry("x" * 40).auth == {"Authorization": "Bearer " + "x" * 40})
srv.shutdown()

if FAIL:
    print("\nFAILED:", ", ".join(FAIL))
    sys.exit(1)
print("\nOK - test_publish_image: all passed")

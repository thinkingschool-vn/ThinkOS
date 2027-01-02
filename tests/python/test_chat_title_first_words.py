"""A chat is named after the person's words as soon as they are sent, also when the AI then fails.

    python tests/run.py chat_title_first      (no network, a stand-in engine)

The name was set only once an answer was saved. Until then, and for ever when the turn failed, the history showed the raw
start of the message, which for a chat begun on another page is the machine's "[NGỮ CẢNH GIAO DIỆN: trang=today]".
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-chat-title-")
import main  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


class FailingEngine:
    def __init__(self, **kw):
        self.system_prompt, self.model, self.session_id, self.effort, self.mcp_config = None, None, None, None, None

    def reset_session(self):
        pass

    def __getattr__(self, name):
        return None

    async def query(self, prompt):
        yield {"type": "error", "content": "no engine here"}


main.cfgmod.gate_active = lambda: False
main.claude_engine = lambda **kw: FailingEngine(**kw)
main._apply_mcp = lambda *a, **k: None
client = TestClient(main.app, base_url="http://127.0.0.1")
store = main.get_store()
HEAD = {"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}


def say(text, title=""):
    sid = store.create_session(brain="brain", channel="web", **({"title": title} if title else {}))
    with client.websocket_connect("/ws", headers=HEAD) as ws:
        ws.send_text(json.dumps({"message": text, "brain": "brain", "session_id": sid}))
        t0 = time.time()
        while time.time() - t0 < 20:
            if json.loads(ws.receive_text()).get("type") in ("turn_done", "error"):
                break
    return store.get_session(sid)["title"]


got = say("[NGỮ CẢNH GIAO DIỆN: trang=today]\n\nViết lời mời hội thảo tháng Hai")
check("a failed first turn still leaves the person's words as the name", got == "Viết lời mời hội thảo tháng Hai", got)
got = say("Câu khác", title="Tên tự đặt")
check("a chat that has a name keeps it", got == "Tên tự đặt", got)

print()
if fails:
    print(f"FAILED {len(fails)}: {fails}")
    sys.exit(1)
print("ALL PASS")

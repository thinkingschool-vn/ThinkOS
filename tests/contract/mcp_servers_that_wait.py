"""Two MCP servers for mcp_sessions.py whose tools do what their arguments say. As a program, the stdio one; `Web` is the
HTTP one. Each request runs in a thread of its own, so answers come in any order.

    python mcp_servers_that_wait.py LOG [refuse] [decimal]

refuse: `initialize` is answered with an error. decimal: the id 1 comes back as 1.0. Only HTTP: sticky: without the cookie
of the handshake a request ends at a machine that does not know the session.
"""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_lock = threading.Lock()
DEEP = 300
LONG_NUMBER = "9" * 5000        # Python reads no integer with more than 4,300 digits


def _deep(levels: int) -> str:
    return "[" * levels + "]" * levels


def inherited_files() -> list:
    """Windows: the files among the handles that this process was given when it was started."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetHandleInformation.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel.GetFileType.argtypes = [wintypes.HANDLE]
    kernel.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    flags, found = wintypes.DWORD(), []
    for handle in range(4, 8000, 4):
        # 1: may be inherited, which a handle opened by this process may not. And a file on a disk.
        if kernel.GetHandleInformation(handle, ctypes.byref(flags)) and flags.value & 1 and kernel.GetFileType(handle) == 1:
            path = ctypes.create_unicode_buffer(1000)
            kernel.GetFinalPathNameByHandleW(handle, path, 1000, 0)
            found.append(os.path.basename(path.value))
    return found


class Stdio:
    def __init__(self, log: str, *flags):
        self._log, self._refuse, self._decimal = log, "refuse" in flags, "decimal" in flags
        self._files = inherited_files() if os.name == "nt" else []

    def note(self, what) -> None:
        with _lock, open(self._log, "a", encoding="utf-8") as file:
            file.write(json.dumps(what) + "\n")

    def _say(self, number, result: str, kind: str = "result", end: str = "\n") -> None:
        number = float(number) if self._decimal else number
        with _lock:
            sys.stdout.write(f'{{"jsonrpc":"2.0","id":{number},"{kind}":{result}}}{end}')
            sys.stdout.flush()

    def handle(self, line: str) -> None:
        message = json.loads(line)
        number, method = message.get("id"), message["method"]
        if number is None:
            return
        if method == "initialize" and self._refuse:
            return self._say(number, '{"code":-32602,"message":"Unsupported protocol version"}', "error")
        if method != "tools/call":
            return self._say(number, '{"tools":[{"name":"t"}]}')
        tool, arguments = message["params"]["name"], message["params"]["arguments"]
        self.note({"call": tool, "line": line.strip()[:4000]})
        text = tool
        if tool == "deep":
            return self._say(number, _deep(DEEP))
        if tool == "long_number":
            return self._say(number, LONG_NUMBER)
        if tool == "files":
            text = json.dumps(self._files)
        if tool == "child":
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            text = str(child.pid)
        time.sleep(arguments.get("wait", 0))
        self._say(number, json.dumps({"content": [{"type": "text", "text": text}]}), end="" if tool == "last_word" else "\n")
        if tool == "last_word":
            os._exit(0)
        if tool == "leave":
            time.sleep(0.2)
            os._exit(3)

    def run(self) -> None:
        self.note({"pid": os.getpid()})
        for line in sys.stdin:
            threading.Thread(target=self.handle, args=(line,), daemon=True).start()


class Web:
    """`calls`: (tool, session, body) in the order they came. `left`: callers that hung up."""

    def __init__(self, *flags):
        self.calls, self.sessions, self.left = [], 0, 0
        self.sticky, self.decimal = "sticky" in flags, "decimal" in flags
        self._http = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        self._http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._http.server_address[1]}/mcp"
        threading.Thread(target=self._http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self) -> None:
        self._http.shutdown()
        self._http.server_close()


def _handler(web: Web):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            message = json.loads(body)
            number, session = message.get("id"), self.headers.get("Mcp-Session-Id")
            if message["method"] == "initialize":
                with _lock:
                    web.sessions += 1
                    session = f"s{web.sessions}"
            elif web.sticky and "node=7" not in (self.headers.get("Cookie") or ""):
                return self._answer(404, '{"error":{"code":-32001,"message":"Session not found"}}', None)
            if number is None:
                return self._answer(202, "", session)
            if message["method"] != "tools/call":
                return self._answer(200, f'{{"jsonrpc":"2.0","id":{number},"result":{{"tools":[{{"name":"t"}}]}}}}', session)
            tool, arguments = message["params"]["name"], message["params"]["arguments"]
            web.calls.append((tool, session, body))
            if tool == "long_number":
                return self._answer(200, f'{{"jsonrpc":"2.0","id":{number},"result":{LONG_NUMBER}}}', session)
            answer = json.dumps({"jsonrpc": "2.0", "id": float(number) if web.decimal else number,
                                 "result": {"content": [{"type": "text", "text": f"{tool} in {session}"}]}})
            if tool == "pings":
                return self._stream(arguments["wait"], answer)
            if tool == "latin" or web.decimal:
                return self._stream(0, answer.replace(f"{tool} in", "café in"), "iso-8859-1")
            time.sleep(arguments.get("wait", 0))
            self._answer(200, answer, session)

        def _answer(self, status: int, body: str, session) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body.encode())))
            if session:
                self.send_header("Mcp-Session-Id", session)
            if web.sticky:
                self.send_header("Set-Cookie", "node=7; Path=/; HttpOnly")
            self.end_headers()
            self.wfile.write(body.encode())

        def _stream(self, seconds: float, answer: str, charset: str = "utf-8") -> None:
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", f"text/event-stream; charset={charset}")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                for _ in range(int(seconds / 0.25)):
                    self.wfile.write(b": ping\n\n")
                    time.sleep(0.25)
                self.wfile.write(f"data: {answer}\n\n".encode(charset))
            except OSError:
                web.left += 1

    return Handler


if __name__ == "__main__":
    Stdio(*sys.argv[1:]).run()

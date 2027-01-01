"""A stdio MCP server for tests: one JSON value per line. Run as a program, it appends each tools/call to the file named
by the first argument. It uses nothing but the standard library and may be started by the server under test.

`--keep` offers the tools of the Google Keep connector, whose catalog entry names which of them are dangerous, `--odd` one
tool of its own. A call with `wait_s` is answered after so many seconds, and others may be answered before it. The file
`<first argument>.pid` holds the id of this process."""
import json
import os
import sys
import threading
import time


def _tool(name: str, description: str, **properties) -> dict:
    return {"name": name, "description": description, "inputSchema": {"type": "object", "properties": properties}}


_TEXT = {"type": "string"}
# For a connection of the user's own, the words in a name tell what a tool does (mcp_catalog.WRITE_HINTS).
READS = ("xem_ton_kho", "bao_cao_ngay")
WRITES = ("create_phieu_nhap", "send_tin_nhan", "delete_phieu_nhap")
TOOLS = [
    _tool("xem_ton_kho", "Xem tồn kho của một mặt hàng", hang=_TEXT),
    _tool("bao_cao_ngay", "Báo cáo bán hàng trong ngày", ngay=_TEXT),
    _tool("create_phieu_nhap", "Tạo phiếu nhập kho", hang=_TEXT, so_luong={"type": "integer"}),
    _tool("send_tin_nhan", "Gửi tin nhắn cho khách", toi=_TEXT, noi_dung=_TEXT),
    _tool("delete_phieu_nhap", "Xoá phiếu nhập kho", ma=_TEXT),
]
KEEP_READ, KEEP_WRITE, KEEP_DANGER = "find", "create_note", "trash_note"
KEEP_TOOLS = [
    _tool(KEEP_READ, "Find notes", query=_TEXT),
    _tool(KEEP_WRITE, "Create a note", title=_TEXT, text=_TEXT),
    _tool(KEEP_DANGER, "Move a note to the trash", note_id=_TEXT),
]
ODD_TOOL = "xem_thu"
ODD_TOOLS = [_tool(ODD_TOOL, "Xem thử", hang=_TEXT)]


def answer_to(message: dict, tools: list, results: dict | None = None) -> dict:
    """The JSON-RPC answer to a request."""
    method, params = message.get("method"), message.get("params") or {}
    answer = {"jsonrpc": "2.0", "id": message.get("id")}
    if method == "initialize":
        return {**answer, "result": {"protocolVersion": params.get("protocolVersion") or "2025-06-18",
                                     "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}}
    if method == "tools/list":
        return {**answer, "result": {"tools": tools}}
    if method == "tools/call":
        name = params.get("name")
        if all(tool["name"] != name for tool in tools):
            return {**answer, "error": {"code": -32602, "message": f"Unknown tool: {name}"}}
        text = (results or {}).get(name)
        text = f"{name}: {json.dumps(params.get('arguments'), ensure_ascii=False)}" if text is None else text
        return {**answer, "result": {"content": [{"type": "text", "text": text}]}}
    return {**answer, "error": {"code": -32601, "message": f"Unknown method: {method}"}}


_speaking = threading.Lock()


def _answer(message: dict, tools: list, wait_s: float = 0) -> None:
    time.sleep(wait_s)
    with _speaking:
        sys.stdout.buffer.write(json.dumps(answer_to(message, tools), ensure_ascii=False).encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()


def main(log: str, tools: list) -> None:
    with open(log + ".pid", "w", encoding="utf-8") as file:
        file.write(str(os.getpid()))
    for line in sys.stdin.buffer:
        message = json.loads(line)
        if "id" not in message:
            continue
        if message.get("method") == "tools/call":
            with open(log, "a", encoding="utf-8") as file:
                params = message.get("params") or {}
                file.write(json.dumps([params.get("name"), params.get("arguments")], ensure_ascii=False) + "\n")
        wait_s = ((message.get("params") or {}).get("arguments") or {}).get("wait_s") or 0
        if wait_s:
            threading.Thread(target=_answer, args=(message, tools, wait_s), daemon=True).start()
        else:
            _answer(message, tools)


if __name__ == "__main__":
    main(sys.argv[1], KEEP_TOOLS if "--keep" in sys.argv[2:] else ODD_TOOLS if "--odd" in sys.argv[2:] else TOOLS)

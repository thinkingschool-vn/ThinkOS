"""Who a request comes from behind proxies: thinkos-server and Python must agree, or a limit of one of them counts the
wrong visitor. The cases lie with the Rust code, whose own test reads them too (rust/crates/thinkos-server/src/visitor.rs).
Run this file with --write after a change of the Python side."""
import asyncio
import json
import re
import sys
from pathlib import Path

import pytest
from starlette.requests import Request
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

import security_log  # noqa: E402

CRATE = ROOT / "rust" / "crates" / "thinkos-server"
CASES = CRATE / "tests" / "fixtures" / "visitors.json"


def seen_by_python(case: dict) -> str:
    seen = []

    async def app(scope, receive, send):
        seen.append(security_log.client_ip(Request(scope)))

    headers = [(name.encode(), value.encode("latin-1")) for name, value in case["headers"]]
    scope = {"type": "http", "client": (case["peer"], 1234), "headers": headers, "scheme": "http"}
    asyncio.run(ProxyHeadersMiddleware(app, trusted_hosts=case["trusted"])(scope, None, None))
    return seen[0]


def cases() -> list:
    return json.loads(CASES.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", cases(), ids=lambda case: f"{case['peer']}-{len(case['headers'])}")
def test_the_expected_visitor_is_the_one_python_sees(case):
    assert seen_by_python(case) == case["visitor"]


def test_both_sides_know_the_same_networks():
    source = (CRATE / "src" / "visitor.rs").read_text(encoding="utf-8")
    found = re.findall(r"\d+\.\d+\.\d+\.\d+/\d+|[0-9a-f:]+::?[0-9a-f]*/\d+", source.split("#[cfg(test)]")[0])
    wanted = [str(net) for net in security_log.CLOUDFLARE_NETS + security_log.PROXY_NETS]
    assert set(found) - {"100.64.0.0/10"} == set(wanted)


if __name__ == "__main__":
    if "--write" in sys.argv:
        written = [{**case, "visitor": seen_by_python(case)} for case in cases()]
        lines = ",\n".join("  " + json.dumps(case) for case in written)
        CASES.write_text(f"[\n{lines}\n]\n", encoding="utf-8", newline="\n")
        raise SystemExit(0)
    raise SystemExit(pytest.main([__file__, "-q"]))

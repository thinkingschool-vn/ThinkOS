"""The requests test_read_parity.py sends to two servers: the five read routes with every parameter and odd value."""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from urllib.parse import quote

import golden_data
import parity_data as data
from harness import NEIGHBOUR
from parity import OWN_ETAG, Ask

ZIPPED = {"Accept-Encoding": "gzip, deflate, br"}
ENGLISH = {"Cookie": "javis_lang=en"}
_BIG = 2**63
NUMBERS = ("", "0", "1", "3", "-1", "-5", "500", "1000000", str(2**31), str(_BIG - 1), str(_BIG), str(-_BIG - 1), "abc",
           "1.0", "1.5", "%205%20", "%2B5", "1_000", "0x10", "1e3", "007", "true", "null", "%D9%A3", "%EF%BC%95", "-", "%00",
           "NaN", "2&limit=4")
FLAGS = ("1", "0", "true", "false", "yes", "on", "T", "off", "2", "-1", "", "maybe", "1.0", "%201")
FTS_TRICKS = (
    "đơn AND hàng", "đơn NOT hàng", "đơn AND", "OR", "AND", "NOT", "NOT đơn", "NEAR(đơn hàng)", "NEAR(đơn hàng, 2)", "NEAR",
    "content:đơn", "{content}: đơn", "^đơn", "^ đơn", "đơn*", "đơn *", "*", "**", "đơn + hàng", "đơn+hàng", "-đơn", "+", "-",
    '"', '""', '"" ""', '"đơn', 'đơn"', '"đơn"*', '"đơn" "hàng"', '"đơn""hàng"', '"đơn " hàng"', "'", "''", "đơn'hàng", "\\",
    "x\\y", "%", "_", "%%", "\\%", "a:b", "(đơn)", "((đơn) hàng", ")", "[đơn]", "đơn, hàng", "đơn; hàng", "a.b", "a/b", "#đơn",
    "@", "&", "|", "~", "<thẻ>", "<<<", ">>>", "🙂", "🙂🙂", "x🙂", "\u200b", "\ufeff", "\u00a0", "\u2028", "đơn\nhàng", "đơn\thàng",
    "a\x00b", "\x00", "\x1f", "100", "1.5", "İstanbul", "istanbul", "straße", "STRASSE", "dài", "tin 7", "hỏi", "đáp 1",
    "đuôi", "xxxxxxxx", "\u0301", "e\u0301", "NULL", "true", "đơn hàng OR", "đơn OR OR hàng", "or", "not and near",
)
# Few words that are found: the time Python takes grows with the square of their number.
LONG_QUERIES = ("đơn " * 40, "khôngcó " * 700, "đ" * 2500, "a" * 9000, "%" * 3000, '"đơn" ' * 40, "đơn OR " * 40 + "hàng", "(" * 3000)
CONTENT_QUERIES = ("kim đáy bể", "KIM ĐÁY BỂ", "kim day be", "  kim đáy bể  ", "đáy bể\n", "kim\tđáy", "[[", "không dấu", "🙂",
                   "i̇", "İ", "ß", "ẞ", "ss", "σ", "ς", "\ufeff", "\u2028", "\x00", "\\", "/", ".", "*", "md", ".md", " ",
                   "Ghi chú 1", "ghi 1 chú", "chu ghi", "giá bảng", "bang gia", "dịch vụ &", "100%", "d", "Đ", "z" * 300, "x" * 6000)


def _q(value) -> str:
    return quote(str(value), safe="")


def _both_forms(texts) -> list:
    """Each text as people type it on Windows and as macOS writes it."""
    return list(dict.fromkeys(form for text in texts for form in (
        text, unicodedata.normalize("NFC", text), unicodedata.normalize("NFD", text))))


def brains(root: Path) -> list:
    default, folder = root / "brains" / golden_data.DEFAULT_BRAIN, root / "brains"
    return ["", "brain", " brain ", "BRAIN", str(default), default.as_posix(), str(default) + "/", str(default).upper(),
            str(folder / data.OTHER_BRAIN), str(folder / data.LINKED_BRAIN), f"path:{default}", data.OTHER_BRAIN, "không có",
            str(folder / "đã xoá"), str(folder), str(root / "outside"), str(root / "state"), str(default / "wiki"),
            str(default / ".." / data.OTHER_BRAIN), str(default / "wiki" / "Khách hàng.md"), f"brains/{data.OTHER_BRAIN}", ".", "..", "/", "~", "\x00"]


def _session_lists(root: Path) -> list:
    channels = [*dict.fromkeys(data.CHANNELS), "*", "owner", "dashboard", " web ", "agent:", "agent:không-có", "workflow:x", "%",
                "agent:javis", "agent:viet-email ", "'", "\x00"]
    found = ["/sessions", "/sessions?", "/sessions?unknown=1", "/sessions?limit=9&limit=2", "/sessions?limit=%FF", "/sessions?limit"]
    found += [f"/sessions?limit={n}" for n in NUMBERS] + [f"/sessions?brain=brain&limit={n}" for n in ("2", "20", "-1", "0")]
    found += [f"/sessions?limit=200&{name}={flag}" for name in ("archived", "unread_first", "bots") for flag in FLAGS]
    found += [f"/sessions?limit=200&brain={_q(b)}" for b in brains(root)]
    found += [f"/sessions?limit=200&brain={_q(b)}&unread_first=1&archived={a}" for b in brains(root)[:9] for a in (0, 1)]
    found += [f"/sessions?limit=200&channel={_q(c)}{more}" for c in channels for more in ("", "&bots=1", "&brain=brain&bots=1")]
    found += [f"/sessions?limit=200&channel=agent:viet-email&bots=1&brain={_q(b)}" for b in brains(root)]
    found += [f"/sessions?project={_q(p)}{more}" for p in ("none", "NONE", " none", "không-có", "", "0")
              for more in ("", "&unread_first=1&limit=5", "&brain=brain", "&archived=1", "&channel=web")]
    found += [f"/sessions?unread_first=1&limit={n}{more}" for n in (1, 2, 5, 13, 14, 15, 40, 500) for more in ("", "&brain=brain")]
    return found


def _session_searches(root: Path) -> list:
    plain = _both_forms((*golden_data.SEARCH_QUERIES, *FTS_TRICKS))
    found = [f"/sessions/search?limit=500&q={_q(q)}" for q in (*plain, *LONG_QUERIES)]
    found += ["/sessions/search", "/sessions/search?q=", "/sessions/search?q=+", "/sessions/search?q=%FF%C4", "/sessions/search?q=%",
              f"/sessions/search?q=tin&q={_q('khách')}", f"/sessions/search?q={_q('đơn')}+{_q('hàng')}"]
    for q in ("đơn hàng", "50%"):       # the index, and the plain look through every message
        found += [f"/sessions/search?q={_q(q)}&limit={n}" for n in NUMBERS]
        found += [f"/sessions/search?q={_q(q)}&brain={_q(b)}" for b in brains(root)]
        found += [f"/sessions/search?q={_q(q)}&limit=200&channel={_q(c)}{more}" for c in (*dict.fromkeys(data.CHANNELS), "*", " web ")
                  for more in ("", "&bots=1&brain=brain")]
    return found


def _session_gets() -> list:
    special = (data.LONG, data.TOOLS, data.BAD_NUMBER, data.BAD_TEXT, data.REACTIONS, data.ODD_TIMES)
    found = [f"/sessions/{chat}{more}" for chat in special
             for more in ("", "?limit=1", "?limit=2", "?limit=5", "?limit=5&tools=0", "?limit=400", "?tools=0", "?limit=-3&tools=0")]
    found += [f"/sessions/{data.LONG}?limit={n}" for n in (*NUMBERS, "229", "230", "231")]
    found += [f"/sessions/{data.LONG}?limit=20&tools={n}" for n in (*NUMBERS[:6], "abc", "true", "2")]
    found += [f"/sessions/{data.chat_id(n)}{more}" for n in range(30) for more in ("", "?limit=2")]
    found += [f"/sessions/golden-000{n}{more}" for n in range(1, 7) for more in ("", "?limit=30&tools=0")]
    words = ("new", "search", "unread-summary", "pin-order", "none", "messages", "..", ".", "%2e%2e", "%2F", "a%2Fb", "%00", "%20",
             "%FF", "golden%2D0001", "GOLDEN-0001", "golden-0001%20", "golden-0001/", "golden-0001//", "golden-0001;x=1", "-1", "1",
             "%C4%91%C6%A1n", "%27", "%25", "x" * 3000, "golden-0001%3Flimit=1", "golden-0001%23", "null")
    return found + [f"/sessions/{word}" for word in words] + ["/sessions/", "//sessions", "/SESSIONS", "/sessions/?limit=1"]


def _file_searches(root: Path) -> list:
    found = [f"/files/search?limit=200&mode={mode}&q={_q(q)}" for q in _both_forms(CONTENT_QUERIES) for mode in ("name", "content")]
    found += [f"/files/search?limit=200&q={_q(q)}" for q in CONTENT_QUERIES[:8]]
    kim = f"q={_q('kim đáy bể')}"
    found += [f"/files/search?{kim}&mode={_q(mode)}{more}" for mode in ("name", "content", "all", "NAME", " content ", "", "xyz")
              for more in ("", "&include_dirs=1", "&only_dirs=1", "&include_dirs=true&only_dirs=true&limit=2", "&limit=3")]
    found += [f"/files/search?{kim}&mode=name&{name}={flag}" for name in ("include_dirs", "only_dirs") for flag in FLAGS]
    found += [f"/files/search?{kim}&mode=name&limit={n}" for n in NUMBERS]
    found += [f"/files/search?{kim}&include_dirs=1&brain={_q(b)}" for b in brains(root)]
    found += [f"/files/search?q=nh%C3%B3m&{more}" for more in ("include_dirs=1&limit=200", "only_dirs=1&limit=7", "mode=content&only_dirs=1")]
    return found + ["/files/search", "/files/search?q=", "/files/search?q=+&mode=xyz", "/files/search?q=%FF", "/files/search/"]


def _graphs(root: Path) -> list:
    found = ["/graph", "/graph/", "/graph?source=", "/graph?source=BRAIN", "/graph?source=x"]
    found += [f"/graph?source={source}&orphans={n}" for source in ("all", "brain", "vault") for n in ("0", "1", "2", "-1")]
    found += [f"/graph?source=brain&orphans={n}" for n in ("", "abc", "true", "1.0", str(_BIG), "%201")]
    found += [f"/graph?path={_q(b)}{more}" for b in brains(root) for more in ("", "&orphans=1")]
    big = _q(root / "brains" / data.BIG_BRAIN)
    return found + [f"/graph?path={big}", f"/graph?path={big}&orphans=1", f"/graph?source=vault&path={big}"]


def _representative(root: Path) -> list:
    """A few addresses of each route, for the things that hold for every address."""
    return ["/sessions", "/sessions?brain=brain&limit=200&unread_first=1", f"/sessions/search?q={_q('đơn hàng')}", "/sessions/search?q=",
            f"/sessions/{data.LONG}", f"/sessions/{data.LONG}?limit=30&tools=0", "/sessions/nosuchchat", "/sessions?limit=abc",
            f"/files/search?q={_q('kim đáy bể')}", "/files/search?q=", f"/files/search?q=a&brain={_q(root / 'outside')}",
            "/graph?source=brain", f"/graph?path={_q(root / 'outside')}", "/graph?source=vault&orphans=1"]


def _conditional(target: str) -> list:
    tags = (OWN_ETAG, f"W/{OWN_ETAG}", f'"x", {OWN_ETAG}', f'{OWN_ETAG},"y"', "*", '"x"', "", f" {OWN_ETAG} ", f"x{OWN_ETAG}y")
    return [Ask(target, headers={"If-None-Match": tag, **ZIPPED}) for tag in tags] + [
        Ask(target, headers={"If-Modified-Since": "Fri, 01 Jan 2100 00:00:00 GMT"}), Ask(target, headers={"Range": "bytes=0-9"})]


def _callers(root: Path, with_neighbour: bool) -> list:
    few = _representative(root)
    asks = [Ask(t, who=who, headers=ZIPPED) for t in few for who in ("nobody", "full", "old cookie")]
    asks += [Ask(t, who="chat", headers=ZIPPED) for t in few if t.startswith("/sessions")]
    asks += [Ask(t, who="owner", headers=extra) for t in few for extra in (
        {"X-Forwarded-For": "203.0.113.7"}, {"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"},
        {"X-Thinkos-Can": "sessions.list, sessions.get, graph"}, {"X-Thinkos-Plan": "graph"}, {"x-thinkos-key": "0" * 64},
        {"User-Agent": "Mozilla/5.0 (compatible; GPTBot/1.2)", "X-Forwarded-For": "203.0.113.7"},
        {"Accept-Encoding": "gzip;q=0"}, {"Accept-Encoding": "br"}, {"Accept-Encoding": "GZIP"}, {"Accept": "text/html"})]
    asks += [Ask(t, who="owner in English") for t in few]
    asks += [Ask(t, method="HEAD", headers=extra) for t in few for extra in ({}, ZIPPED)]
    asks += [Ask(t, method=method) for t in (few[0], few[2], few[4], few[8], few[11]) for method in ("OPTIONS", "PUT", "DELETE")]
    if with_neighbour:
        asks += [Ask(t, who=who, source=NEIGHBOUR) for t in few for who in ("owner", "nobody", "full")]
    # Ten refused tokens close the door for this address. After nine a good one still works, unless a server asked twice.
    asks += [Ask(t, who="chat") for t in few[8:11]] + [Ask(t, who="sync") for t in few[:3]]
    asks += [Ask(t, who="wrong token") for t in (few[4], few[8], few[11])]
    return asks + [Ask(few[0], who="full"), Ask(few[2], who="wrong token"), Ask(few[0], who="full")]


def _batches(root: Path) -> list:
    paths = [t for t in (*_representative(root), f"/sessions/{data.REACTIONS}", f"/sessions/{data.TOOLS}", f"/sessions/{data.BAD_NUMBER}",
                         "/sessions?archived=1", f"/graph?path={_q(root / 'brains' / data.OTHER_BRAIN)}")]
    return [Ask("/batch", who=who, method="POST", headers={"Content-Type": "application/json"},
                body=json.dumps({"paths": paths}).encode()) for who in ("owner", "nobody")]


def every(root: Path, with_neighbour: bool) -> list:
    targets = _session_lists(root) + _session_searches(root) + _session_gets() + _file_searches(root) + _graphs(root)
    asks = [Ask(target, headers=ZIPPED) for target in dict.fromkeys(targets)]
    asks += [Ask(target) for target in targets[::4]]
    for target in ("/graph?source=brain", "/graph?source=brain&orphans=1", "/graph?source=vault"):
        asks += _conditional(target)
    asks += _conditional("/sessions")
    return asks + _batches(root) + _callers(root, with_neighbour)

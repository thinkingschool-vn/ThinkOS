"""Writes tests/fixtures/permission.json and sql.json: what server/mcp_catalog.py answers, for tests/permission.rs.

    python rust/crates/thinkos-hub/tests/permission_fixtures.py

Run it again after a change of `classify`, `allowed`, `is_read_only_sql` or the catalog. Same input, same files.
"""
import fnmatch
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "server"))

import mcp_catalog as cat  # noqa: E402

# `fnmatch.fnmatch` changes slashes on Windows only.
cat.fnmatch = fnmatch.fnmatchcase

RNG = random.Random(20270101)
PERMS = ("readonly", "safe", "full")
MODES = ("suggest", "auto", "full", "gated")
RULE_KEYS = ("tool_meta", "call_rules", "arg_rules", "sql_read_tools")
NEUTRAL = ("list", "get", "orders", "settings", "note", "find", "tool", "x", "Đơn", "ſet", "İmport", "a.b", "a/b", "7")
VERBS = ("GET", "LIST", "FETCH", "SEARCH", "SEND", "DELETE", "CREATE", "SHARE", "SHARE_POINT", "POINT", "GMAIL", "FOO",
         "update", "ß", "ĐỌC", "", " ", "-", "__")

# Shapes that no catalog entry has today but a pack may bring.
MADE_UP = {
    "made-up-actions": {
        "tool_meta": {"read": ["help"], "write": ["pos_note"], "danger": ["pos_order", "pos_[!n]*"]},
        "arg_rules": {"param": "action", "read_values": ["list", "GET", True], "read_prefixes": ["find_", "q"]}},
    "made-up-gateway": {
        "tool_meta": {"danger": ["run*"]},
        "call_rules": {
            "run_many": {"items": "calls", "key": "name", "default": "GET_ALL", "read_tokens": ["GET", "list"],
                         "write_tokens": ["send", "SHARE"], "joined_words": ["SHARE_POINT", "a-b c"]},
            "run_[ab]": {"key": "op", "else": "write", "read_values": ["peek", 1, True], "danger_values": ["drop"],
                         "write_values": ["add"]},
            "run_read": {"key": "op", "else": "read", "danger_values": ["drop"]},
            "run_nothing": {}}},
    "made-up-sql": {"sql_read_tools": ["Execute_SQL"], "tool_meta": {"read": ["list_*"]}},
    "made-by-hand": {},
}


def rules():
    found = {cid: {k: c[k] for k in RULE_KEYS if k in c} for cid, c in cat.load().items()}
    return {**found, **MADE_UP}


class Table:
    """Values that repeat are written once."""

    def __init__(self):
        self.values, self.index = [], {}

    def add(self, value):
        key = json.dumps(value, ensure_ascii=False)
        if key not in self.index:
            self.index[key] = len(self.values)
            self.values.append(value)
        return self.index[key]


def declared_tools(rule):
    patterns = list(rule.get("call_rules") or {}) + list(rule.get("sql_read_tools") or [])
    for listed in (rule.get("tool_meta") or {}).values():
        patterns += listed
    for pattern in patterns:
        yield pattern.replace("[ab]", "a").replace("[!n]", "x").replace("*", "")
        yield pattern.replace("[ab]", "b").replace("[!n]", "n").replace("*", "Abc").upper()


def random_name(words, count):
    return "_".join(RNG.choice(words) for _ in range(RNG.randint(1, count)))


def action_value():
    return RNG.choice((None, True, False, 0, 1, "true", "list", "GET", "get ", "\x1cpeek\x1f", "drop", "add", "delete",
                       "find_x", "create", "list_sharing", "", "HEAD", random_name(VERBS, 4), random_name(VERBS, 4)))


def sample_args(rule, tool):
    yield None
    yield {}
    param = (rule.get("arg_rules") or {}).get("param")
    if param:
        for _ in range(4):
            yield {param: action_value()}
    call_rule = cat.call_rule(rule, tool)
    if call_rule:
        key = call_rule.get("key") or ""
        listed = [v for k in ("read_values", "write_values", "danger_values") for v in call_rule.get(k, [])]
        actions = [{key: v} for v in listed] + [{key: action_value()} for _ in range(10)]
        if not call_rule.get("items"):
            yield from actions
            return
        for size in (0, 1, 1, 1, 2, 3, 12):
            yield {call_rule["items"]: [RNG.choice(actions) for _ in range(size)]}
        yield {call_rule["items"]: [None]}
        yield {call_rule["items"]: ["GET_ALL", {}]}
        yield {call_rule["items"]: {"0": {}}}
        for _ in range(10):
            yield {call_rule["items"]: [{key: random_name(VERBS, 4)} for _ in range(RNG.randint(1, 3))]}
    if tool.lower() in [str(t).lower() for t in rule.get("sql_read_tools") or []]:
        for query in ("select 1", "delete from t", None, 5, ["select 1"]):
            yield {"query": query}
            yield {"sql": query}


def verdict(rule, perm, mode, tool, args, unknown):
    """The sentence, True, or None where Python stops with an exception."""
    try:
        ok, why = cat.allowed(rule, perm, mode, tool, args, unknown)
    except (AttributeError, TypeError):
        return None
    return True if ok else why.replace(f"'{tool}'", "'%T'")


def permission():
    connectors, args_table, verdicts, rows = rules(), Table(), Table(), []
    hints = list(cat.WRITE_HINTS) + list(NEUTRAL) * 6
    for cid, rule in connectors.items():
        tools = list(declared_tools(rule)) + [random_name(hints, 3) for _ in range(40)]
        for tool in dict.fromkeys(tools):
            for args in sample_args(rule, tool):
                for unknown in ("read", "write"):
                    answers = [verdicts.add(verdict(rule, perm, mode, tool, args, unknown))
                               for perm in PERMS for mode in MODES]
                    rows.append([cid, tool, args_table.add(args), unknown, cat.classify(rule, tool, args, unknown),
                                 answers])
    levels = [[perm, mode, cat.effective_perm(perm, mode)] for perm in PERMS for mode in MODES]
    return {"connectors": connectors, "perms": PERMS, "modes": MODES, "levels": levels, "args": args_table.values,
            "verdicts": verdicts.values, "rows": rows}


SQL_PARTS = (
    "select", "SELECT", "with a as (", ")", "(", "explain", "values", "table t", "delete", "insert into", "update", "for update",
    "for share", "for no key  update", "into", "analyze", "created_at", "updates", "pg_sleep(1)", "pg_sleepé (1)", "http_get ('x')", "net.http(1)",
    "setval('a', 1)", "nextval", "dblink_x(", "lock table t", "comment on", "security\tdefiner", "1", "*", "from t", "t.reset", "ſelect",
    "reſet", "ınsert", "éinsert", "insertﬁ", "insert\u0301", "lock\u00a0table", "select²", "a$b", "$1", "'x'", "'it''s'",
    "'delete", "'", '"update"', '"', '""', "$$ drop $$", "$$", "$a$", "$a$ ; $a$", "$é$", "-- x\n", "--", "-- delete\r\n", "-- x\r",
    "/* a */", "/*", "*/", "/* /* */", "E'a\\'", "E'\\''", "e'x'", "a$$", ";", "; ;", "\x1c", "\u2003", "\\", "🙂", ",")


def sql():
    texts = ["", "select 1", "  (select 1);", ";"]
    for _ in range(6000):
        start = [RNG.choice(SQL_PARTS[:8])] if RNG.random() < 0.8 else []
        parts = start + [RNG.choice(SQL_PARTS) for _ in range(RNG.randint(0, 7))]
        texts.append(RNG.choice((" ", " ", " ", "")).join(parts))
    return [[text, cat.is_read_only_sql(text)] for text in dict.fromkeys(texts)]


def write(name, value):
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    (HERE / "fixtures" / name).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(name, len(text))


if __name__ == "__main__":
    write("permission.json", permission())
    write("sql.json", sql())

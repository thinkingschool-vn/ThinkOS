"""The tools of a turn that answers in a group chat with people: reads only, and only what everybody there may read.

    python tests/run.py group_tools      (no network)

Everybody in the group reads the answer, and the turn reads what everybody wrote. So the hub holds such a turn to one
list, whoever asks, the owner included.

Contract:
1. The mark is on the turn the server bound (group_turn.mark), never in a header. A mark that cannot be read, nobody
   to ask who is present, or an error: closed.
2. The list: the three file reads, the skill loader, and the read tools the catalog declares of the connections
   everybody present was granted. No plugin, web, terminal, connection list or stored results, no gateway, own-made
   connection or address tool. The same over HTTP as in the process, and behind the tool search.
3. Every call is checked again: a grant taken back or a person added closes the tool at the next call. A closed tool
   answers one sentence that says nothing about who lacks what.
4. Files: the group's brain only, read only, without the owner's private folders, the asker's drafts, the upload area
   or the main brain of a sub brain.
5. A connection a call was sent to is noted for the turn (`used`), whatever came back; a refused call is not.
6. Outside a group turn nothing changes, and the lists never share a cache entry.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-group-tools-")).resolve()
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
(_TMP / "state").mkdir()
MAIN, BRAIN, OTHER = (_TMP / "brains" / n for n in ("Company", "Sales", "Other"))

import access               # noqa: E402
import account_agents       # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import group_turn           # noqa: E402
import identity             # noqa: E402
import key_box              # noqa: E402
import mcp_catalog          # noqa: E402
import mcp_client           # noqa: E402
import mcp_hub              # noqa: E402
import mcp_store            # noqa: E402
import plugins_host         # noqa: E402
import sub_brain            # noqa: E402
import tool_images          # noqa: E402
import turn_context         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


put(MAIN / "notes" / "plan.md", "MAINBRAIN plan")
put(MAIN / "skills" / "mainskill" / "SKILL.md", "---\nname: mainskill\ndescription: MAINBRAIN wholesale\n---\nMAINBRAIN steps")
put(BRAIN / "notes" / "ok.md", "price list")
put(BRAIN / "inbox" / "x.md", "PRIVATE letter")
put(BRAIN / "memory" / "conversations" / "2027-01-01.md", "PRIVATE talk")
put(BRAIN / "skills" / "ownskill" / "SKILL.md", "---\nname: ownskill\ndescription: how we sell\n---\nown steps")
put(OTHER / "notes" / "o.md", "OTHERBRAIN")
sub_brain.write_parent(BRAIN, "Company")
STAGED = _TMP / "state" / ".staging" / "paste.txt"
put(STAGED, "PRIVATE upload")

cfg = c.read_settings()
cfg["mcp"] = {**(cfg.get("mcp") or {}), "lazy_tools": False}      # every tool in sight; the tool search has its own part
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
for uid in ("an", "ha"):
    accounts.create(uid, uid.title())
AN, HA, OWNER, TEAM = "an", "ha", identity.OWNER_ID, "team-1"

# ---- connections and what they serve ----
CATALOG = {
    "sales": {"name": "Sales", "tool_meta": {"read": ["get_*", "manage_*", "act"], "danger": ["create_order"]},
              "call_rules": {"manage_*": {"key": "op", "read_values": ["list"]}},
              "arg_rules": {"param": "action", "read_values": ["list"]}},
    "mail": {"name": "Mail", "tool_meta": {"read": ["list_*", "open_link", "confirm_google_action"]}},
}
_real_get = mcp_catalog.get
mcp_catalog.get = lambda cid: CATALOG.get(cid) or _real_get(cid)
PLAIN = {"type": "object", "properties": {"q": {"type": "string"}}}


def takes(*names):
    return {"type": "object", "properties": {n: {"type": "string"} for n in names}}


CONNS = {cid: {"id": "c-" + cid, "namespace": cid, "slug": cid, "label": cid, "connector_id": cid, "perm": "full",
               "enabled": True}
         for cid in ("sales", "mail", "composio", "http-api", "custom", "google-maps")}
CONNS["boxed"] = {**CONNS["mail"], "id": "c-boxed", "namespace": "boxed", "slug": "boxed", "label": "boxed",
                  "owner_only": True}
TOOLS = {
    "c-sales": {"get_orders": PLAIN, "get_stock": PLAIN, "fetch_things": PLAIN, "create_order": PLAIN,
                "manage_tab": takes("op"), "act": takes("action")},
    "c-mail": {"list_mail": PLAIN, "send_mail": PLAIN, "open_link": takes("url"), "confirm_google_action": PLAIN,
               "list_deep": {"type": "object", "properties": {"where": {"type": "array", "items": takes("URLs")}}}},
    "c-boxed": {"list_mail": PLAIN},
    "c-composio": {"COMPOSIO_SEARCH_TOOLS": PLAIN},
    "c-http-api": {"api_search": PLAIN},
    "c-custom": {"get_x": PLAIN},
    "c-google-maps": {"search_places": PLAIN, "resolve_maps_urls": takes("urls")},
}
DECLARED_MAIL_READS = {"mail__list_mail"}
DIALLED, RAN, REPLY = [], [], {}


async def fake_discover(conns, bo_qua=None):
    tools, route = [], {}
    for conn in conns:
        DIALLED.append(conn["id"])
        for tool, schema in TOOLS[conn["id"]].items():
            fn = f"{conn['namespace']}__{tool}"
            tools.append({"fn": fn, "name": tool, "namespace": conn["namespace"], "label": conn["label"],
                          "connector_id": conn["connector_id"], "description": tool, "schema": schema})
            route[fn] = {"conn": conn, "tool": tool, "spec": {"transport": "http", "url": "http://invalid/" + conn["id"]}}
    return tools, route


async def fake_call(spec, tool, args):
    RAN.append((tool, tool_images.current()[0]))
    return REPLY.get(tool, f"ran:{tool}")


mcp_client.discover_resolved = fake_discover
mcp_client.pool.call_tool = fake_call
mcp_store.resolved = lambda enabled_only=True: [dict(x) for x in CONNS.values()]
mcp_store.list_connections = lambda: [dict(x) for x in CONNS.values()]

GRANTS = {(u, "c-" + x) for u in (AN, HA) for x in CONNS if x != "sales"} | {(AN, "c-sales")}


def provider(q):
    if q.get("kind") == "connection":
        return (q["user_id"], q["connection"]) in GRANTS
    return q.get("kind") in ("brain", "brain_write") and q.get("brain") in ("Sales", "Company")


access.set_provider(provider, "test-group")
HERE, ASKED_ON = {"people": [AN, HA]}, set()


def who_is_here(team_id):
    ASKED_ON.add(threading.current_thread() is threading.main_thread())
    people = HERE["people"]
    if isinstance(people, Exception):
        raise people
    return people if team_id == TEAM else None


group_turn.set_present(who_is_here)


# ---- turns ----
def plain_turn(user_id):
    turn = turn_context.make("dashboard", session_id="s-" + user_id, la_chu=user_id == OWNER)
    identity.stamp_turn(turn, identity.user(user_id, "session"), str(BRAIN))
    turn["brain_name"] = "Sales"
    return turn


def group(user_id, answer="a-1", team=TEAM, kenh="team"):
    turn = {**plain_turn(user_id), "kenh": kenh, "la_chu": False}
    return group_turn.mark(turn, team, answer)


async def in_turn(turn, work):
    tok = turn_context.bind(turn)
    try:
        return await work()
    finally:
        turn_context.reset(tok)


class Request:
    def __init__(self, headers, body):
        self.headers = {k.lower(): v for k, v in headers.items()}
        self._body = body
        self.client = type("C", (), {"host": "127.0.0.1"})()
        self.url = type("U", (), {"path": "/hub/mcp"})()

    async def json(self):
        return self._body

    async def body(self):
        return json.dumps(self._body).encode()


async def post(method, params, headers=None, key=None):
    """One hub call the way a CLI engine makes it: with the key of the turn that is running now."""
    key = key or turn_context.issue_key()
    return await mcp_hub.handle_http(Request({"Authorization": f"Bearer {key}", "X-Javis-Mode": "suggest",
                                              "X-Javis-Vault": str(BRAIN), **(headers or {})},
                                             {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))


async def in_process(name=None, args=None, **kw):
    """(tools) or, with a name, the answer of a call, the way an API engine gets it."""
    kw = {"vault_root": str(BRAIN), "mode": "full", **kw}
    tools, route = await mcp_hub.discover_all(**kw)
    if name is None:
        return {t["fn"] for t in tools}
    with mcp_hub.tool_result_shaper.for_model():
        return str(await mcp_client.call_route(route, name, args or {}))


async def over_http(name=None, args=None, **headers):
    if name is None:
        res = await post("tools/list", {}, headers)
        return {t["name"] for t in json.loads(res.body)["result"]["tools"]} if res.status_code == 200 else res.status_code
    res = await post("tools/call", {"name": name, "arguments": args or {}}, headers)
    return json.loads(res.body)["result"]["content"][0]["text"] if res.status_code == 200 else res.status_code


def conn_tools(names):
    return {n for n in names if "__" in n}


def drop_cache():
    mcp_hub._cache.clear()


REFUSED = "ERROR: This is not available in a group. Ask in your private chat."
CLOSED = ["sales__get_orders", "sales__create_order", "mail__send_mail", "mail__open_link", "mail__list_deep",
          "mail__confirm_google_action", "boxed__list_mail", "composio__COMPOSIO_SEARCH_TOOLS", "http-api__api_search",
          "custom__get_x", "google-maps__resolve_maps_urls", "javis_web_fetch", "javis_web_search", "javis_connections",
          "javis_query", "javis_code", "javis_terminal", "javis_run_command", "javis_schedule", "javis_task",
          "javis_team", "javis_write_file", "javis_edit_file", "inbox_find", "no_such_tool"]

SHEETS_READS = {"get_sheet_data", "get_sheet_formulas", "get_multiple_sheet_data", "get_multiple_spreadsheet_summary",
                "list_sheets", "list_spreadsheets", "list_folders", "search_spreadsheets", "find_in_spreadsheet"}
SEARCH_CONSOLE_READS = {"list_sites", "search_analytics", "detect_quick_wins", "compare_periods", "detect_traffic_drops",
                        "detect_content_decay", "find_cannibalization", "find_ctr_opportunities", "brand_split",
                        "multi_site_overview", "diagnose_site"}

# Every read the built-in catalog declares: (connector, name or pattern). A new entry turns this test red until somebody
# looks at it: does it only read, and can it send data to an address the asker chooses? The comments name the ones a
# group does not get. For a pattern (WILDCARDS below) that holds the pattern, not each tool: a tool the server adds later
# under such a name is open without anybody looking, and only the address rule of `tool_open` still judges it.
REVIEWED = {
    # closed: gateways and the custom API card (they run or describe anything behind them)
    ("composio", "COMPOSIO_SEARCH_TOOLS"), ("composio", "COMPOSIO_GET_TOOL_SCHEMAS"),
    ("composio", "COMPOSIO_WAIT_FOR_CONNECTIONS"), ("http-api", "api_search"),
    ("cloudflare", "docs"), ("cloudflare", "search"), ("cloudflare-oauth", "docs"), ("cloudflare-oauth", "search"),
    ("zalo", "zalo_get_messages"), ("zalo", "zalo_get_history"), ("zalo", "zalo_search_history"),
    ("zalo", "zalo_get_group_joins"), ("zalo", "zalo_list_join_requests"), ("zalo", "zalo_list_threads"),
    ("zalo", "zalo_search_threads"), ("zalo", "zalo_get_labels"),
    ("zalo", "zalo_view_media"),     # closed: opens the picture on the screen of the server (CLOSED_TOOLS)
    *{("google-workspace-official", t) for t in (
        "calendar_get_event", "calendar_list_calendars", "calendar_list_events", "calendar_search_events",
        "calendar_suggest_time", "chat_list_messages", "chat_search_conversations", "chat_search_messages",
        "docs_read_doc", "drive_download_file_content", "drive_get_file_metadata", "drive_get_file_permissions",
        "drive_get_shared_drive_metadata", "drive_list_file_revisions", "drive_list_recent_files",
        "drive_list_shared_drives", "drive_read_file_content", "drive_search_files", "gmail_get_draft",
        "gmail_get_message", "gmail_get_thread", "gmail_list_drafts", "gmail_list_filters", "gmail_list_labels",
        "gmail_search_threads", "people_get_user_profile", "people_search_contacts", "people_search_directory_people",
        "sheets_get_spreadsheet", "sheets_get_values", "slides_read_presentation", "slides_read_slide_page",
        "slides_read_slide_page_thumbnail", "tasks_get_task", "tasks_list_task_lists", "tasks_list_tasks",
        "confirm_google_action")},   # closed: confirms a change that waits (CLOSED_TOOLS)
    ("google-workspace", "get_drive_shareable_link"), ("google-workspace", "list_script_deployments"),
    ("google-tasks", "list_*"), ("google-tasks", "get_*"),
    ("google-ads", "customers_*"), ("google-ads", "metadata_*"), ("google-ads", "search_*"),
    ("google-analytics", "get_*"), ("google-analytics", "list_*"), ("google-analytics", "run_*"),
    *{("google-maps", t) for t in ("search_places", "search_along_route", "compute_routes", "lookup_weather",
                                   "resolve_names")},
    ("google-maps", "resolve_maps_urls"),     # closed: takes addresses
    *{("google-calendar", t) for t in ("list_events", "get_event", "list_calendars", "suggest_time")},
    *{("gmail", t) for t in ("list_drafts", "get_draft", "get_thread", "get_message", "search_threads", "list_labels",
                             "list_filters")},
    ("substack", "substack_list_drafts"),
    *{("google-keep", t) for t in ("find", "get_note", "list_labels", "list_note_collaborators", "list_note_media")},
    *{("notebooklm", t) for t in ("notebook_list", "notebook_describe", "source_list", "source_read", "source_wait",
                                  "await_upload", "studio_list", "studio_status", "research_status", "share_status",
                                  "suggest_prompts", "server_info")},
    # mcp-google-sheets 0.6.3, its source read 2027-01-02: each only calls the get or list of Google's Sheets and Drive
    # APIs, with ids and names, no address. All of them carry readOnlyHint.
    *{("google-sheets", t) for t in SHEETS_READS},
    # mcp-server-gsc 0.4.0, the same: reports on a property the account already has in Search Console. Left out: the
    # tools that take a whole address (index_inspect, batch_url_inspect, get_sitemap, list_sitemaps).
    *{("google-search-console", t) for t in SEARCH_CONSOLE_READS},
    ("asana", "get_*"), ("asana", "list_*"), ("asana", "search_*"), ("asana", "*_typeahead*"),
}


WILDCARDS = {("google-tasks", "list_*"), ("google-tasks", "get_*"), ("google-ads", "customers_*"),
             ("google-ads", "metadata_*"), ("google-ads", "search_*"), ("google-analytics", "get_*"),
             ("google-analytics", "list_*"), ("google-analytics", "run_*"), ("asana", "get_*"), ("asana", "list_*"),
             ("asana", "search_*"), ("asana", "*_typeahead*")}


def declared_reads_of_the_catalog():
    return {(cid, p) for cid, con in mcp_catalog.tat_ca().items() for p in (con.get("tool_meta") or {}).get("read") or []}


def open_(cid, tool):
    conn = next(x for x in CONNS.values() if x["connector_id"] == cid)
    return group_turn.tool_open(mcp_catalog.get(cid), conn, tool, TOOLS[conn["id"]].get(tool, PLAIN))


def rules():
    marked = group(OWNER)
    check("1. the mark names the team and the answer, and the lowest level",
          marked["group"]._asdict() == {"team_id": TEAM, "answer_id": "a-1"} and marked["hub_mode"] == "suggest")
    check("1. a marked turn is never the owner's own", marked["la_chu"] is False
          and group_turn.mark(plain_turn(OWNER), TEAM, "a")["la_chu"] is False)
    check("1. no turn, no mark", group_turn.current() is None)
    tok = turn_context.bind(marked)
    group_turn.current()["team_id"] = "edited"
    try:            # the copies of a turn share the mark, so it must not be one that can be written to
        turn_context.current()["group"].team_id = "edited"
        check("1. the mark itself is read-only", False)
    except AttributeError:
        check("1. the mark itself is read-only", True)
    check("1. a reader cannot edit the mark", group_turn.current()["team_id"] == TEAM)
    turn_context.reset(tok)
    for bad in ({}, None, "x", {"team_id": TEAM}, {"team_id": TEAM, "answer_id": "a"}, (TEAM, "a"), group_turn.Mark(TEAM, ""),
                group_turn.Mark(7, "a")):
        tok = turn_context.bind({**plain_turn(OWNER), "group": bad})
        now = group_turn.current()
        check(f"1. a mark that cannot be read is still a group turn ({bad!r})", now == {"team_id": "", "answer_id": ""}, now)
        turn_context.reset(tok)
    for people, want in (([AN, HA], False), ([AN], True), ([], True), (None, False), ("an", False), ([AN, 7], False),
                         ([AN, ""], False), (RuntimeError("x"), False)):
        HERE["people"] = people
        check(f"1. Sales is shared with {people!r}: {want}", group_turn.shared(TEAM, CONNS["sales"]) is want)
    HERE["people"] = []
    check("1. a connection with no id is shared with nobody", not group_turn.shared(TEAM, {}))
    check("1. nor is anything in a team nobody knows", not group_turn.shared("", CONNS["mail"]))
    group_turn.set_present(None)
    check("1. nothing plugged in: nobody can be asked", group_turn.present(TEAM) is None)
    group_turn.set_present(who_is_here)
    HERE["people"] = [AN, HA]

    check("2. a declared read is open", open_("sales", "get_orders") and open_("mail", "list_mail")
          and open_("google-maps", "search_places"))
    check("2. an undeclared tool is a write, for the owner too", not open_("sales", "fetch_things"))
    check("2. gateway, own-made and address tools are closed", not any(open_(*x) for x in (
        ("composio", "COMPOSIO_SEARCH_TOOLS"), ("http-api", "api_search"), ("custom", "get_x"),
        ("google-maps", "resolve_maps_urls"), ("mail", "open_link"), ("mail", "list_deep"))))
    check("2. a tool with many actions is closed, by rule or by argument",
          not open_("sales", "manage_tab") and not open_("sales", "act"))
    check("2. the confirm button of Google Workspace and the picture viewer of the server are closed",
          not open_("mail", "confirm_google_action")
          and not group_turn.tool_open(mcp_catalog.get("zalo"), {"id": "z", "connector_id": "zalo"}, "zalo_view_media", PLAIN))
    check("2. a connection made from the owner's key box is closed",
          not group_turn.tool_open(CATALOG["mail"], CONNS["boxed"], "list_mail", PLAIN))
    check("2. no connector, no arguments known: closed", not group_turn.tool_open(None, CONNS["mail"], "list_mail", PLAIN)
          and not group_turn.tool_open(CATALOG["mail"], CONNS["mail"], "list_mail", None))
    check("2. declared_read: with many-action rules the arguments must be known",
          not mcp_catalog.declared_read(CATALOG["sales"], "get_orders")
          and mcp_catalog.declared_read(CATALOG["mail"], "LIST_mail") and not mcp_catalog.declared_read(None, "x"))
    for cid, reads, closed in (
            ("google-sheets", SHEETS_READS, ("update_cells", "batch_update_cells", "add_rows", "add_columns", "copy_sheet",
                                             "rename_sheet", "create_spreadsheet", "create_sheet", "share_spreadsheet",
                                             "batch_update", "add_chart")),
            ("google-search-console", SEARCH_CONSOLE_READS, ("index_inspect", "batch_url_inspect", "get_sitemap",
                                                             "list_sitemaps", "submit_sitemap", "delete_sitemap", "add_site",
                                                             "delete_site"))):
        con, conn = mcp_catalog.get(cid), {"id": "x", "connector_id": cid}
        check(f"2. {cid}: its plain reads are open, for a read-only grant too", all(
            group_turn.tool_open(con, conn, t, PLAIN) and mcp_catalog.allowed(con, "readonly", "full", t, {}, "write")[0]
            for t in reads))
        check(f"2. {cid}: everything else stays closed", not [
            t for t in closed if group_turn.tool_open(con, conn, t, PLAIN)
            or mcp_catalog.allowed(con, "readonly", "full", t, {}, "write")[0]])
    missing, extra = REVIEWED - declared_reads_of_the_catalog(), declared_reads_of_the_catalog() - REVIEWED
    check("2. every declared entry was looked at", not missing and not extra, (missing, extra))
    patterns = {x for x in REVIEWED if set(x[1]) & set("*?[")}
    check("2. and the ones that are patterns are these", patterns == WILDCARDS, patterns ^ WILDCARDS)

    con, conn = CATALOG["mail"], CONNS["mail"]
    for name in ("page_url", "webhook_url", "callbackUrl", "file_url", "endpoint_url", "imageURL", "URLs", "URLFilter", "url2",
                 "callbackurl", "web-hook-link", "hostname", "sourceUris", "siteUrl", "callback", "proxy", "http_proxy",
                 "onCallback"):
        deep = {"type": "object", "properties": {"a": {"type": "array", "items": {"anyOf": [takes("q"), takes(name)]}}}}
        check(f"2. an address by any name closes a tool: {name}", not group_turn.tool_open(con, conn, "list_mail", takes(name))
              and not group_turn.tool_open(con, conn, "list_mail", deep)
              and not group_turn.call_open(TEAM, con, conn, "list_mail", PLAIN, {"q": {name: "x"}}))
    for name in ("curly", "hosted", "linked", "security", "q", "max_results", "pageToken"):
        check(f"2. a name that is no address does not: {name}", group_turn.tool_open(con, conn, "list_mail", takes(name)))
    for fmt in ("uri", "url", "iri", "URI", "uri-reference"):
        deep = {"type": "object", "properties": {"q": {"type": "array", "items": {"type": "string", "format": fmt}}}}
        check(f"2. nor may a field say it is one: {fmt}", not group_turn.tool_open(con, conn, "list_mail", deep))
    check("2. a date field may", group_turn.tool_open(con, conn, "list_mail", {
        "type": "object", "properties": {"day": {"type": "string", "format": "date"}}}))
    for schema in ({}, {"type": "object"}, {"$ref": "#/$defs/A", "$defs": {"A": PLAIN}}, {"anyOf": [PLAIN]}, {"properties": []}):
        check(f"2. a schema that does not say its arguments is closed {schema}",
              not group_turn.tool_open(con, conn, "list_mail", schema))

    def called_by(user_id, args):
        tok = turn_context.bind(group(user_id))
        try:
            return group_turn.call_open(TEAM, con, conn, "list_mail", PLAIN, args)
        finally:
            turn_context.reset(tok)

    check("2. nor does an argument the schema does not say get through",
          not called_by(AN, {"other": "x"}) and called_by(AN, {"q": "x"}))
    HERE["people"] = [HA]
    check("2. nor a call for somebody who is not in the group any more; the owner always is",
          not called_by(AN, {"q": "x"}) and called_by(OWNER, {"q": "x"}))
    HERE["people"] = [AN, HA]
    check("2. nor a call no turn stands behind", not group_turn.call_open(TEAM, con, conn, "list_mail", PLAIN, {"q": "x"}))
    gsc, site = mcp_catalog.get("google-search-console"), {"id": "g", "connector_id": "google-search-console"}
    check("2. Search Console's siteUrl is the one exemption, by exact name", group_turn.tool_open(
        gsc, site, "search_analytics", takes("siteUrl", "days")) and not any(
        group_turn.tool_open(gsc, site, "search_analytics", takes(n)) for n in ("site_url", "siteUrls", "pageUrl", "siteurl"))
        and set(group_turn.ADDRESS_EXEMPT) == {("google-search-console", "siteUrl")})


async def lists():
    before = {u: await in_turn(plain_turn(u), lambda: in_process(force_lazy=False)) for u in (OWNER, AN)}
    before_keys = set(mcp_hub._cache)
    for asker in (AN, OWNER):
        for way in (in_process, over_http):
            label = f"{asker} {way.__name__}"
            HERE["people"] = [AN, HA]
            got = await in_turn(group(asker), way)
            check(f"2. {label}: a connection Ha lacks is not there", "sales__get_orders" not in got, got)
            check(f"2. {label}: one everybody has is, reads only",
                  {n for n in got if n.startswith("mail__")} == DECLARED_MAIL_READS, got)
            check(f"2. {label}: nothing else of any connection",
                  conn_tools(got) == DECLARED_MAIL_READS | {"google-maps__search_places"}, got)
            check(f"2. {label}: nothing else of ThinkOS", got - conn_tools(got) == group_turn.BUILTIN_TOOLS, got)
            RAN.clear()
            out = {n: await in_turn(group(asker), lambda: way(n)) for n in CLOSED}
            check(f"3. {label}: naming a closed tool is refused with the one sentence",
                  all(str(r).startswith(REFUSED) for r in out.values()) and not RAN, (out, RAN))
            ok = await in_turn(group(asker), lambda: way("mail__list_mail", {"q": "x"}))
            check(f"3. {label}: an open one answers", ok.startswith("ran:list_mail"), ok)
            check(f"4. {label}: a picture a tool returns is not written into the brain", RAN[-1] == ("list_mail", ""), RAN)
            bad = await in_turn(group(asker), lambda: way("mail__list_mail", {"where": [{"URL": "http://x"}]}))
            check(f"3. {label}: an address the tool did not declare is refused too", bad.startswith(REFUSED), bad)

            # somebody leaves, somebody comes
            HERE["people"] = [AN]
            check(f"2. {label}: Ha leaves: Sales opens at the next turn",
                  "sales__get_orders" in await in_turn(group(asker), way))

            async def joined():
                HERE["people"] = [AN]
                if way is over_http:
                    first = await way("sales__get_orders")
                    HERE["people"] = [AN, HA]
                    return first, await way("sales__get_orders")
                _, route = await mcp_hub.discover_all("full", vault_root=str(BRAIN))
                first = await mcp_client.call_route(route, "sales__get_orders", {})
                HERE["people"] = [AN, HA]
                return first, await mcp_client.call_route(route, "sales__get_orders", {})
            first, then = await in_turn(group(asker), joined)
            check(f"3. {label}: somebody added mid-turn closes it at the next call",
                  first.startswith("ran:") and then.startswith(REFUSED), (first, then))
            HERE["people"] = None
            got = await in_turn(group(asker), way)
            check(f"1. {label}: nobody to ask: no connection", conn_tools(got) == set() and got, got)
            HERE["people"] = []
            got = await in_turn(group(asker), way)
            check(f"1. {label}: only locked people in the group: Sales is there", "sales__get_orders" in got, got)
            HERE["people"] = [AN, HA]
            for bad in ({}, {"team_id": "", "answer_id": "a"}):
                got = await in_turn({**group(asker), "group": bad}, way)
                check(f"1. {label}: a mark that cannot be read opens nothing", got == set(), got)
    after = {u: await in_turn(plain_turn(u), lambda: in_process(force_lazy=False)) for u in (OWNER, AN)}
    check("6. owner and staff lists outside a group are as before", before == after and "sales__create_order" in after[OWNER])
    check("6. and come from the same cache entries", before_keys <= set(mcp_hub._cache))
    group_keys = [k for k in mcp_hub._cache if any(isinstance(x, tuple) and x[:1] == ("group",) for x in k)]
    check("6. a group's list has entries of its own", group_keys and not set(group_keys) & before_keys, group_keys)
    check("1. permissions are never asked on the event loop", ASKED_ON and True not in ASKED_ON, ASKED_ON)

    # only what everybody has is dialled
    drop_cache()
    DIALLED.clear()
    await in_turn(group(AN), in_process)
    check("2. a connection somebody lacks is not even dialled", "c-sales" not in DIALLED and "c-mail" in DIALLED, DIALLED)

    # a turn that names nobody
    drop_cache()
    for turn in (group_turn.mark(turn_context.make("team"), TEAM, "a"),
                 group_turn.mark(turn_context.make("dashboard", la_chu=True), TEAM, "a"),
                 group_turn.mark(identity.stamp_turn(turn_context.make("team"), identity.NOBODY, str(BRAIN)), TEAM, "a")):
        got = await in_turn(turn, in_process)
        text = await in_turn(turn, lambda: in_process("javis_read_file", {"path": "notes/ok.md"}))
        check("1. a group turn that names nobody gets no tool at all", got == set() and "price" not in text, (got, text))

    # the tool search
    cfg = c.read_settings()
    c.write_settings({**cfg, "mcp": {**(cfg.get("mcp") or {}), "lazy_tools": True}})
    drop_cache()
    try:
        for asker in (AN, OWNER):
            got = await in_turn(group(asker), in_process)
            check(f"2. {asker}: with the tool search on, the closed tools are not behind it", conn_tools(got) == set()
                  and {"javis_search_tools", "javis_run_tool"} <= got, got)
            found = await in_turn(group(asker), lambda: in_process("javis_search_tools", {"query": "sales orders send mail"}))
            check(f"2. {asker}: nor told about", "sales" not in found.lower().replace("sales orders", "")
                  and "send_mail" not in found and "create_order" not in found, found)
            for name in ("sales__get_orders", "mail__send_mail", "get_orders", "javis_write_file", "javis_web_fetch"):
                out = await in_turn(group(asker), lambda: in_process("javis_run_tool", {"name": name, "args": {}}))
                check(f"3. {asker}: nor run by name ({name})", out.startswith(REFUSED), out)
            out = await in_turn(group(asker), lambda: in_process("javis_run_tool", {"name": "mail__list_mail", "args": {}}))
            check(f"3. {asker}: an open one runs through it", out.startswith("ran:"), out)
    finally:
        c.write_settings(cfg)
        drop_cache()


async def doors():
    async def key_of():
        return (await post("tools/list", {})).status_code
    check("1. the owner's plain turn key still opens nothing", await in_turn(plain_turn(OWNER), key_of) == 401)
    check("1. the key of the owner's group turn opens the hub", await in_turn(group(OWNER), key_of) == 200)
    check("1. so does a person's, as before", await in_turn(plain_turn(AN), key_of) == 200)
    check("1. a group turn that names nobody does not", await in_turn(
        group_turn.mark(turn_context.make("team"), TEAM, "a"), key_of) == 401)
    dead = []

    async def keep():
        dead.append(turn_context.issue_key())
    await in_turn(group(OWNER), keep)
    check("1. the key dies with the turn", (await post("tools/list", {}, key=dead[0])).status_code == 401)

    plain = await in_turn(group(OWNER), over_http)
    for headers in ({"X-Javis-Mode": "full"}, {"X-Javis-Mode": "read_docs"}, {"X-Javis-Engine": "claude"},
                    {"X-Javis-Bot": "0", "X-Javis-Group": "", "X-Javis-No-Plugins": "0"}, {"X-Javis-Turn": "made-up"}):
        got = await in_turn(group(OWNER), lambda: over_http(**headers))
        check(f"1. a header cannot leave a group turn {headers}", got == plain, got)

    async def with_token():
        return await over_http(**{"Authorization": f"Bearer {mcp_hub.hub_token()}", "X-Javis-Mode": "full",
                                  turn_context.HEADER: turn_context.issue_key()})
    check("1. an engine that holds the install's token and the turn's key gets the same list",
          await in_turn(group(OWNER), with_token) == plain)
    outside = _TMP / "elsewhere"
    put(outside / "notes" / "ok.md", "kept outside the list")

    async def read_outside():
        return await over_http("javis_read_file", {"path": "notes/ok.md"}, **{"X-Javis-Vault": str(outside)})
    out = await in_turn({**group(OWNER), "brain": str(outside), "brain_name": ""}, read_outside)
    check("4. the owner's brain kept outside the list works in its own group", out.startswith("kept outside"), out)
    got = await in_turn(plain_turn(AN), lambda: over_http(**{"X-Javis-Group": TEAM}))
    check("1. nor make one", got == await in_turn(plain_turn(AN), over_http) and "sales__get_orders" in got, got)
    for asker in (AN, OWNER):
        out = await in_turn(group(asker), lambda: over_http("javis_read_file", {"path": "notes/o.md"},
                                                            **{"X-Javis-Mode": "full", "X-Javis-Vault": str(OTHER)}))
        check(f"4. {asker}: another brain named in the header is refused", "OTHERBRAIN" not in out and out.startswith("ERROR"), out)
        out = await in_turn(group(asker), lambda: in_process("javis_read_file", {"path": "notes/o.md"}, vault_root=str(OTHER)))
        check(f"4. {asker}: and by a caller in the process", "OTHERBRAIN" not in out and out.startswith("ERROR"), out)
        out = await in_turn(group(asker), lambda: over_http("javis_read_file", {"path": "notes/ok.md"}, **{"X-Javis-Vault": ""}))
        check(f"4. {asker}: no header is the group's brain", out.startswith("price list"), out)


async def files():
    for asker in (AN, OWNER):
        async def run(tool, **args):
            return await in_turn(group(asker), lambda: in_process(tool, args, staging=True, workspace_root=[str(OTHER)]))
        check(f"4. {asker}: a note of the brain is read", await run("javis_read_file", path="notes/ok.md") == "price list")
        for path in ("inbox/x.md", "memory/conversations/2027-01-01.md", str(STAGED), "paste.txt", str(OTHER / "notes" / "o.md")):
            out = await run("javis_read_file", path=path)
            check(f"4. {asker}: closed to read: {Path(path).name}", out.startswith("ERROR") and "PRIVATE" not in out
                  and "OTHERBRAIN" not in out, out)
        out = await run("javis_list_dir", path="inbox")
        check(f"4. {asker}: a private folder is not listed", out.startswith("ERROR"), out)
        out = await run("javis_search_files", pattern="PRIVATE|MAINBRAIN|price")
        check(f"4. {asker}: a search leaves them out", "ok.md" in out and "PRIVATE" not in out and "MAINBRAIN" not in out, out)
        hits = [await run("javis_read_file", path=p) for p in ("../Company/notes/plan.md", str(MAIN / "notes" / "plan.md"))]
        for path in ("../Company", str(MAIN)):
            hits.append(await run("javis_search_files", pattern="MAINBRAIN", path=path))
            hits.append(await run("javis_list_dir", path=path))
        hits.append(await run("javis_use_skill", name="mainskill"))
        hits.append(await run("javis_use_skill", find="wholesale"))
        check(f"4. {asker}: no main brain from a sub brain, by path, search or skill",
              not [h for h in hits if "MAINBRAIN" in h or "plan.md" in h and not h.startswith("ERROR")], hits)
        counted = []
        real_bump, mcp_hub.skill_usage.bump = mcp_hub.skill_usage.bump, lambda *a: counted.append(a)
        loaded = await run("javis_use_skill", name="ownskill")
        check(f"4. {asker}: a skill of the brain itself loads", "own steps" in loaded, loaded)
        check(f"4. {asker}: and is not counted: that would write into the brain", not counted, counted)
        await in_turn(plain_turn(asker), lambda: in_process("javis_use_skill", {"name": "ownskill"}))
        check(f"6. {asker}: in a private chat it is, as before", len(counted) == 1, counted)
        mcp_hub.skill_usage.bump = real_bump
        for name, args in (("javis_write_file", {"path": "note.md", "content": "x"}),
                           ("javis_edit_file", {"path": "notes/ok.md", "old_string": "price", "new_string": "x"})):
            out = await run(name, **args)
            check(f"4. {asker}: writing is refused ({name})", out.startswith("ERROR"), out)
        check(f"4. {asker}: and nothing was written", not (BRAIN / "note.md").exists()
              and (BRAIN / "notes" / "ok.md").read_text(encoding="utf-8") == "price list")

        async def write_rule():
            return mcp_hub._ghi_vung_bao_ve(BRAIN / "note.md", str(BRAIN), None, "full")
        check(f"4. {asker}: at no level", (await in_turn(group(asker), write_rule)).startswith("ERROR"))

        async def side():
            mine = mcp_hub.staging_area.area(STAGED.parent, mcp_hub._hub_account()) / "paste.txt"
            return (mcp_hub._owner_side_turn(), mcp_hub._own_upload(mine), mcp_hub._customer_turn(True),
                    sub_brain.readable_parent(BRAIN), sub_brain.readable_parent(BRAIN, asker))
        check(f"4. {asker}: not the owner's side, no upload, not a customer, no main brain",
              await in_turn(group(asker), side) == (False, False, False, None, None))
    check("6. outside a group the main brain is read as before", await in_turn(
        plain_turn(AN), lambda: in_process("javis_read_file", {"path": "../Company/notes/plan.md"})) == "MAINBRAIN plan")

    # An's own draft of an assistant is An's, not the group's
    real = account_agents.read_path
    account_agents.read_path = lambda who, rel, root: STAGED
    try:
        put(BRAIN / "agents" / "helper.md", "approved")
        read = lambda: in_process("javis_read_file", {"path": "agents/helper.md"})     # noqa: E731
        check("4. the asker's draft stays out of the group", await in_turn(group(AN), read) == "approved")
        check("6. and in their private chat as before", await in_turn(plain_turn(AN), read) == "PRIVATE upload")
    finally:
        account_agents.read_path = real


async def notes():
    group_turn.forget("a-1")
    HERE["people"] = [AN]
    REPLY["get_stock"] = "ERROR: shop is down"
    try:
        for asker in (AN, OWNER):
            async def work():
                for name in ("mail__list_mail", "mail__list_mail", "sales__get_stock", "mail__send_mail"):
                    await in_process(name)
                await over_http("google-maps__search_places")
            await in_turn(group(asker, "ans-" + asker), work)
            got = group_turn.used("ans-" + asker)
            check(f"5. {asker}: what was called is noted once, what was refused is not", got == [
                {"id": "c-mail", "connector_id": "mail"}, {"id": "c-sales", "connector_id": "sales"},
                {"id": "c-google-maps", "connector_id": "google-maps"}], got)
            check("5. another answer has its own", group_turn.used("ans-none") == [])
            group_turn.forget("ans-" + asker)
            check("5. and it can be forgotten", group_turn.used("ans-" + asker) == [])
        await in_turn(plain_turn(AN), lambda: in_process("mail__list_mail"))
        check("5. nothing is noted outside a group", not group_turn._USED, group_turn._USED)
    finally:
        REPLY.clear()
        HERE["people"] = [AN, HA]


async def leftovers():
    """What a route handed out earlier does when the turn around it is another one, or over."""
    _, owner_route = await in_turn(plain_turn(OWNER), lambda: mcp_hub.discover_all("full", vault_root=str(BRAIN)))
    for asker in (AN, OWNER):
        for name in ("sales__create_order", "mail__send_mail", "mail__open_link"):
            out = await in_turn(group(asker), lambda: owner_route[name]["call"]({}))
            check(f"3. {asker}: {name} of the owner's own list is refused in a group", out == REFUSED, out)
    _, route = await in_turn(group(OWNER), lambda: mcp_hub.discover_all("full", vault_root=str(BRAIN)))
    for name, args in (("mail__list_mail", {}), ("javis_read_file", {"path": "inbox/x.md"}), ("javis_use_skill", {"name": "ownskill"})):
        check(f"3. {name} of a group's list answers nobody once the turn is over",
              (await route[name]["call"](args)) == REFUSED)
        out = await in_turn(group(OWNER, team="team-2"), lambda: route[name]["call"](args))
        check(f"3. {name}: nor another group", out == REFUSED, out)
    tools, _ = await asyncio.to_thread(plugins_host.plugin_tools, "full", str(BRAIN))
    _, p_route = await asyncio.to_thread(plugins_host.plugin_tools, "full", str(BRAIN))
    name = tools[0]["fn"]
    out = await in_turn(group(OWNER), lambda: p_route[name]["call"]({}))
    check("3. a plugin tool reached some other way is refused, for the owner too", out == REFUSED, (name, out))


async def ended():
    """The turn ends while its list is being built: the caller gets nothing, never the owner's or a bot's list."""
    def killing(real, token):
        def stop(*a, **kw):
            token[0]._binding.alive = False
            return real(*a, **kw)
        return stop
    steps = [(mcp_hub, "_account_vault"), (mcp_hub, "_group_shared"), (mcp_store, "resolved"),
             (mcp_client, "discover_resolved"), (mcp_hub, "_builtin_tools")]
    for make, who in ((group, OWNER), (group, AN), (plain_turn, AN)):
        for module, name in steps:
            if make is plain_turn and name in ("_account_vault", "_group_shared"):
                continue
            drop_cache()
            real, token = getattr(module, name), [None]
            setattr(module, name, killing(real, token))
            token[0] = turn_context.bind(make(who))
            try:
                got = await mcp_hub.discover_all("full", vault_root=str(BRAIN))
            finally:
                turn_context.reset(token[0])
                setattr(module, name, real)
            check(f"3. {make.__name__} {who}: the turn ends at {name}: no list", got == ([], {}), sorted(got[1]))
            check(f"3. {make.__name__} {who}: and nothing is kept of it ({name})", not mcp_hub._cache, list(mcp_hub._cache))

    # a list made for one person's private chat
    drop_cache()
    RAN.clear()
    _, route = await in_turn(plain_turn(AN), lambda: mcp_hub.discover_all("full", vault_root=str(BRAIN)))
    for name, args in (("sales__create_order", {}), ("javis_read_file", {"path": "notes/ok.md"}), ("javis_use_skill", {"name": "ownskill"}),
                       ("javis_query", {"ref": "r"})):
        for turn in (None, plain_turn(OWNER), plain_turn(HA), group(AN)):
            out = await in_turn(turn, lambda: route[name]["call"](args))
            check(f"3. {name} of An's own list runs for nobody else", str(out).startswith("ERROR: the turn this") and not RAN, (turn, out))
    out = await in_turn(plain_turn(AN), lambda: route["sales__create_order"]["call"]({}))
    check("6. and for An as before", out == "ran:create_order", out)

    # the turn ends while a write is on its way
    token, real_call = [turn_context.bind(plain_turn(AN))], mcp_client.pool.call_tool

    async def ends_the_turn(spec, tool, args):
        turn_context.reset(token[0])
        token[0] = turn_context.bind(plain_turn(OWNER))
        return await fake_call(spec, tool, args)
    mcp_client.pool.call_tool = ends_the_turn
    try:
        out = await route["sales__create_order"]["call"]({})
    finally:
        mcp_client.pool.call_tool = real_call
        turn_context.reset(token[0])
    check("3. a write whose turn ends on the way says it may be done", out.startswith("ERROR: the turn this")
          and "may already have been done" in out and RAN, out)

    # the turn ends during the check of a call
    _, route = await in_turn(group(AN), lambda: mcp_hub.discover_all("full", vault_root=str(BRAIN)))
    RAN.clear()
    real, token = group_turn.call_open, [turn_context.bind(group(AN))]
    group_turn.call_open = killing(real, token)
    try:
        out = await route["mail__list_mail"]["call"]({})
    finally:
        group_turn.call_open = real
        turn_context.reset(token[0])
    check("3. a turn that ends during the check of a call: refused, nothing sent", out == REFUSED and not RAN, (out, RAN))


async def large():
    rows = json.dumps({"rows": [{"id": i, "name": f"order {i}", "total": i * 1000} for i in range(3000)]})
    limit = int(mcp_hub.tool_result_shaper.settings()["inline"])
    for body in (rows, "line of a log\n" * 9000):
        REPLY["list_mail"] = body
        for way in (in_process, over_http):
            for asker in (AN, OWNER):
                out = await in_turn(group(asker), lambda: way("mail__list_mail"))
                check(f"5. {asker} {way.__name__}: a large result is cut, says so, and names no tool the group lacks",
                      len(out) <= limit and "javis_query" not in out and "not shown" in out, (len(out), out[-300:]))
        out = await in_turn(plain_turn(AN), lambda: in_process("mail__list_mail"))
        check("6. in a private chat it can be read on, as before", "javis_query" in out, out[:300])
    REPLY.clear()


async def main():
    for step in (lists, doors, files, notes, leftovers, ended, large):
        HERE["people"] = [AN, HA]
        await step()


rules()
ASKED_ON.clear()
asyncio.run(main())
print("\n" + ("ALL OK" if not _fails else f"{len(_fails)} FAILED: " + "; ".join(_fails)))
raise SystemExit(1 if _fails else 0)

"""The group chats a manager runs: what they may pick, who may edit which group, and the change itself. The routes are in
group_routes.py.

- Who runs a group is asked at every call and never kept (access.team_chat_manage), and again in the hold of the lock
  the change is made in: the owner may take the group off its team in between.
- A group the caller neither runs nor may enter is answered like one that does not exist (`find` gives None).
- What the plugin offers is only what to ask about. Every person is checked with team_people.may_be_added and every
  assistant with access.agent_allowed (`TeamApiDeps.member_agent`), when it is offered and when it is saved. An assistant
  that a Sub Brain takes from its main brain does not answer in a group, so it is never offered nor taken.
- A change is one transaction of the store, with its limits (team_store.STAFF_LIMITS): all of it or nothing.
- `Refused` names only what the caller sent, and not more than WHO_MAX of it.
- What was sent is looked at by itself first (`_lists`, `_only`): its shape and how much it is, before the group is looked
  up and before any lock. The lock is one for every group, and such a refusal says nothing about whether there is one.

Everything here blocks: call it on a worker thread.
"""
from __future__ import annotations

from typing import Any, Callable, NamedTuple, Optional

import access
import localefmt
import team_people
from team_store import STAFF_LIMITS, NobodyLeft, TeamLimit, clean_name

REMOVE_MAX = 200        # taken out in one call. More than a group of staff holds: the owner may have put in more
WHO_MAX = 20            # wrong choices sent back
ID_CHARS = 200          # an account id, a slug

LIMITS = {"people": STAFF_LIMITS["people"], "agents": STAFF_LIMITS["agents"]}      # as the page gets them


class Refused(Exception):
    """An answer for the caller: the HTTP code, its words, and for a wrong choice `who` of what they sent."""

    def __init__(self, status: int, vi: str, en: str, **extra: Any):
        super().__init__(en)
        self.status, self.body = status, {"ok": False, "error": localefmt.chu(vi, en), **extra}


class Found(NamedTuple):
    team: dict
    row: Optional[dict]         # theirs in the group, None when they may not enter it
    manage: bool


def _not_a_manager() -> Refused:
    return Refused(403, "Chỉ quản lý của team này sửa được nhóm.", "Only a manager of this team can change the group.")


def _wrong_shape() -> Refused:
    return Refused(400, "Yêu cầu không đúng dạng. Tải lại trang rồi thử lại.",
                   "The request is not understood. Reload the page and try again.")


def _too_many(what: str) -> Refused:
    n = STAFF_LIMITS[what]
    if what == "groups":
        return Refused(409, f"Team đã có {n} nhóm đang mở. Lưu trữ bớt một nhóm rồi lập lại.",
                       f"The team has {n} open groups. Archive one, then try again.", code="too_many_groups")
    if what == "people":
        return Refused(400, f"Một nhóm có tối đa {n} người.", f"A group has at most {n} people.", code="too_many_people")
    return Refused(400, f"Một nhóm có tối đa {n} trợ lý.", f"A group has at most {n} assistants.", code="too_many_agents")


def _too_many_at_once() -> Refused:
    return Refused(400, f"Mỗi lần bớt được tối đa {REMOVE_MAX}.", f"At most {REMOVE_MAX} can be taken out at a time.",
                   code="too_many_at_once")


def _bad_people(who: list) -> Refused:
    return Refused(400, "Có người không chọn được. Họ phải đang hoạt động, ở trong team và mở được bộ não của nhóm.",
                   "Somebody cannot be picked. They must be active, in the team, and able to open the group's brain.",
                   code="bad_people", who=who[:WHO_MAX])


def _bad_agents(who: list) -> Refused:
    return Refused(400, "Có trợ lý không chọn được: không có trong bộ não của nhóm, hoặc bạn chưa được dùng.",
                   "An assistant cannot be picked: it is not in the group's brain, or you may not use it.",
                   code="bad_agents", who=who[:WHO_MAX])


def _is_text(value: Any) -> bool:
    """Text that can be stored and sent: JSON may hold half of a character (a lone surrogate)."""
    return isinstance(value, str) and not any("\ud800" <= ch <= "\udfff" for ch in value)


def _ids(value: Any, most: int, too_many: Refused) -> list:
    """A list of ids as it was sent, each once."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise _wrong_shape()
    ids = list(dict.fromkeys(value))
    if len(ids) > most:
        raise too_many
    if not all(v and len(v) <= ID_CHARS and _is_text(v) for v in ids):
        raise _wrong_shape()
    return ids


def _lists(body: Any, what: str, bad: Callable[[list], Refused]) -> tuple:
    """(add, remove) of a change of the `what` ("people", "agents") of a group. `bad`: the refusal for wrong ones."""
    _only(body, "add", "remove")
    add = _ids(body.get("add"), STAFF_LIMITS[what], _too_many(what))
    remove = _ids(body.get("remove"), REMOVE_MAX, _too_many_at_once())
    both = set(add) & set(remove)
    if both:
        raise bad([v for v in add if v in both])
    return add, remove


def _only(body: Any, *fields: str) -> dict:
    if not isinstance(body, dict) or set(body) - set(fields):
        raise _wrong_shape()
    return body


def _name(value: Any) -> str:
    name = clean_name(value) if _is_text(value) else ""
    if not name:
        raise Refused(400, "Nhóm cần một cái tên.", "The group needs a name.")
    return name


def _by_name(rows: list) -> list:
    return sorted(rows, key=lambda r: (r["name"].casefold(), *map(str, r.values())))


class StaffGroups:
    """One for each TeamApi (`api.staff_groups`)."""

    def __init__(self, api: Any):
        self.api, self.deps = api, api.deps

    # ---- who may ----
    def can_manage(self, uid: str, team: dict) -> bool:
        if not team["business_team"] or self.deps.group_brain_name is None:
            return False
        return access.team_chat_manage(uid, team["business_team"], self.deps.group_brain_name(team["brain_id"]))

    def find(self, uid: str, team_id: str) -> Optional[Found]:
        """The group, when the caller may enter it or runs it, else None."""
        team = self.api.teams().get(team_id) if self.api.exists() else None
        if not team:
            return None
        with access.one_batch():
            row = self.api.teams().person(team_id, uid)
            found = Found(team, row if self.api.may_enter(uid, team, row) else None, self.can_manage(uid, team))
        return found if found.row or found.manage else None

    def _managed(self, uid: str, team_id: str) -> Optional[dict]:
        """The group when the caller runs it, None when it is none to them. Raises Refused for one they are only in."""
        found = self.find(uid, team_id)
        if found is not None and not found.manage:
            raise _not_a_manager()
        return found.team if found else None

    def edit(self, uid: str, team_id: str, change: Callable[[dict], Any],
             before: Optional[Callable[[dict], None]] = None) -> Any:
        """`change(team)` in one hold of the lock with the question who runs the group. None: no such group. `before(team)`
        is for what takes long and may be a moment old: it runs without the lock."""
        team = self._managed(uid, team_id)              # before the lock: one is kept for every id it is taken for
        if team is None:
            return None
        if before is not None:
            before(team)
        self.api.group_queue()                          # made before the lock is held, it takes one of its own
        with self.api.runner().people_lock(team_id):
            team = self._managed(uid, team_id)
            if team is None:
                return None
            try:
                return change(team)
            except TeamLimit as e:
                raise _too_many(e.what) from None
            except NobodyLeft:
                raise Refused(400, "Nhóm phải còn ít nhất một người. Muốn thôi dùng nhóm thì lưu trữ.",
                              "Somebody has to stay in the group. To stop using it, archive it.",
                              code="last_person") from None

    # ---- what may be picked ----
    def _agents(self, uid: str, brain_id: str) -> list:
        """The assistants of this brain itself that the person may use."""
        if self.deps.group_agents is None or self.deps.member_agent is None:
            return []
        return [{"slug": a["slug"], "name": a["name"]} for a in self.deps.group_agents(brain_id)
                if self.deps.member_agent(uid, brain_id, a["slug"])]

    def _may_join(self, uid: str, brain_id: str, business_team: str) -> bool:
        return team_people.may_be_added(uid, {"brain_id": brain_id, "business_team": business_team}, self.deps.member_brain)

    def _brains(self) -> dict:
        return {b["id"]: b for b in self.deps.group_brains()} if self.deps.group_brains is not None else {}

    def _open_brains(self, uid: str, row: dict, brains: dict) -> list:
        """The brains of one of their teams where they may make a group, and be in it."""
        return [brains[b] for b in row["brains"] if b in brains
                and access.team_chat_manage(uid, row["business_team"], b)
                and self._may_join(uid, brains[b]["root"], row["business_team"])]

    def may_create(self, uid: str) -> bool:
        with access.one_batch():
            rows = access.team_chat_teams(uid)
            brains = self._brains() if rows else {}
            return any(self._open_brains(uid, row, brains) for row in rows)

    def options(self, uid: str) -> dict:
        """What a new group can be made of. The caller is in every one they make and is not listed."""
        out = []
        with access.one_batch():
            rows = access.team_chat_teams(uid)
            brains = self._brains() if rows else {}
            for row in rows:
                open_brains = self._open_brains(uid, row, brains)
                if not open_brains:
                    continue
                people = [p for p in row["people"] if p != uid and any(
                    self._may_join(p, b["root"], row["business_team"]) for b in open_brains)]
                out.append({"business_team": row["business_team"], "name": row["name"],
                            "brains": [{"id": b["id"], "name": b["name"], "agents": _by_name(self._agents(uid, b["root"]))}
                                       for b in open_brains],
                            "people": _by_name([{"user_id": p, "name": team_people.display_name(p)} for p in people])})
        return {"teams": out, "limits": LIMITS}

    def _more(self, uid: str, team: dict) -> dict:
        """What can still be put in this group."""
        here = {p["user_id"] for p in self.api.teams().people(team["team_id"])}
        inside = {a["slug"] for a in self._members(team).values()}
        with access.one_batch():
            people = [p for row in access.team_chat_teams(uid) if row["business_team"] == team["business_team"]
                      for p in row["people"] if p not in here and self._may_join(p, team["brain_id"], team["business_team"])]
            agents = [a for a in self._agents(uid, team["brain_id"]) if a["slug"] not in inside]
        return {"people": _by_name([{"user_id": p, "name": team_people.display_name(p)} for p in people]),
                "agents": _by_name(agents), "limits": LIMITS}

    # ---- a group as its people see it ----
    def people(self, team_id: str) -> list:
        name = self.api.names(team_id)
        return _by_name([{"user_id": p["user_id"], "name": name(p["user_id"])} for p in self.api.teams().people(team_id)])

    def _members(self, team: dict) -> dict:
        """{ref: {"slug": now, "" for one that is gone; "name"; "keys"}}. One deleted and made again under its slug can be
        in the group twice: the one that answers stands for both, as when it is called (TeamApi.called_agents)."""
        out: dict = {}
        for m in self.api.teams().members(team["team_id"]):
            slug, ref = self.api.slug_of(team, m["agent_key"]), m["slug_at_join"]
            one = {"slug": slug, "name": str((m["identity"] or {}).get("name") or ref), "keys": [m["agent_key"]]}
            held = out.get(ref)
            if held is None or (slug and not held["slug"]):
                out[ref] = {**one, "keys": one["keys"] + (held["keys"] if held else [])}
            elif not slug:
                out[ref] = {**held, "keys": held["keys"] + one["keys"]}
        return out

    def agents(self, uid: str, team: dict) -> list:
        """`mine`: this person may call it here."""
        names = {a["slug"]: a["name"] for a in self.deps.agents_meta(team["brain_id"]) or []}
        with access.one_batch():
            usable = {a["slug"] for a in self._agents(uid, team["brain_id"])}
        return _by_name([{"ref": ref, "name": names.get(a["slug"]) or a["name"], "mine": a["slug"] in usable}
                         for ref, a in self._members(team).items()])

    def about(self, uid: str, team: dict, inside: bool, manage: Optional[bool] = None) -> dict:
        """What the list and the page of a group both say of it."""
        now = self.api.business_team_view(team)
        return {"business_team_name": now["name"] if now else "", "inside": inside,
                "can_manage": self.can_manage(uid, team) if manage is None else manage}

    def outside(self, uid: str, inside: set) -> list:
        """The groups they run and are not in, for their list: that it is there, and nothing of what happens in it."""
        teams = self.api.teams().of_business_teams(r["business_team"] for r in access.team_chat_teams(uid))
        return [{"team_id": t["team_id"], "name": t["name"], "description": t["description"], "status": t["status"],
                 "avatar_image": t.get("avatar_image") or "", **self.about(uid, t, False, True)}
                for t in sorted(teams, key=lambda t: t["name"].casefold())
                if t["team_id"] not in inside and self.can_manage(uid, t)]

    def detail(self, uid: str, team_id: str) -> Optional[dict]:
        found = self.find(uid, team_id)
        if found is None:
            return None
        team, inside = found.team, found.row is not None
        out = {"team": {"team_id": team_id, "name": team["name"], "status": team["status"],
                        "muted": bool(inside and found.row["muted"]), **self.about(uid, team, inside, found.manage)},
               "people": self.people(team_id), "agents": self.agents(uid, team)}
        if found.manage and team["status"] != "archived":
            out["options"] = self._more(uid, team)
        return out

    # ---- changes ----
    def _check_people(self, people: list, brain_id: str, business_team: str) -> None:
        with access.one_batch():
            bad = [p for p in people if not self._may_join(p, brain_id, business_team)]
        if bad:
            raise _bad_people(bad)

    def _check_agents(self, uid: str, slugs: list, brain_id: str) -> None:
        with access.one_batch():
            usable = {a["slug"] for a in self._agents(uid, brain_id)} if slugs else set()
        bad = [s for s in slugs if s not in usable]
        if bad:
            raise _bad_agents(bad)

    def create(self, uid: str, body: Any) -> dict:
        import team_api                                 # it imports this module
        body = body if isinstance(body, dict) else {}
        _only(body, "client_req_id", "name", "business_team", "brain", "people", "agents")
        business_team, brain, req = body.get("business_team"), body.get("brain"), body.get("client_req_id")
        name = _name(body.get("name"))
        people = _ids(body.get("people"), STAFF_LIMITS["people"], _too_many("people"))
        agents = _ids(body.get("agents"), STAFF_LIMITS["agents"], _too_many("agents"))
        if len({uid, *people}) > STAFF_LIMITS["people"]:
            raise _too_many("people")
        if not _is_text(req) or not req.strip():
            raise _wrong_shape()
        with access.one_batch():
            root = (self._brains().get(brain) or {}).get("root") if isinstance(brain, str) else None
            # What they run may be a brain they cannot open themselves: nobody makes a group they cannot be in.
            if (not root or not access.team_chat_manage(uid, business_team, brain)
                    or not self._may_join(uid, root, business_team)):
                raise Refused(403, "Bạn không lập được nhóm cho team này trong bộ não này.",
                              "You cannot make a group for this team in this brain.")
            team_now = access.team_chat_team(business_team)
        old = (self.api.teams().find_by_request(root, team_api.request_key(uid, req)) if self.api.exists() else None)
        if old is not None:         # before the checks: somebody picked then may be refused by now
            return self._made_before(uid, old)
        self._check_people(people, root, business_team)
        self._check_agents(uid, agents, root)
        try:
            got = self.api.ops.create(root, root, name, agents, client_req_id=req, by=uid, business_team=business_team,
                                      business_team_name=team_now["name"] if team_now else "", people=people)
        except TeamLimit as e:
            raise _too_many(e.what) from None
        except team_api.OpError as e:                   # somebody or something went since it was checked above
            raise Refused(e.code, e.vi, e.en) from None
        return self._made_before(uid, got["team"]) if got["duplicate"] else {"team_id": got["team"]["team_id"]}

    def _made_before(self, uid: str, team: dict) -> dict:
        """The answer for a request id that made a group already, whatever was sent with it now."""
        if not self.can_manage(uid, team):
            raise Refused(403, "Bạn không còn quản lý nhóm đã lập từ lần gửi trước.",
                          "You no longer manage the group that was made before with this request.")
        return {"team_id": team["team_id"], "duplicate": True}

    def update(self, uid: str, team_id: str, body: Any) -> Optional[dict]:
        _only(body, "name", "archived")
        if not body or body.get("archived", True) is not True:
            raise _wrong_shape()
        fields = {**({"name": _name(body["name"])} if "name" in body else {}),
                  **({"status": "archived"} if "archived" in body else {})}

        def change(team: dict) -> dict:
            if team["status"] == "archived" and "name" not in fields:
                return {}
            self._must_be_open(team)
            self.api.ops.update(team["brain_id"], team_id, by=uid, **fields)
            return {}
        return self.edit(uid, team_id, change)

    def change_people(self, uid: str, team_id: str, body: Any) -> Optional[dict]:
        add, remove = _lists(body, "people", _bad_people)

        def change(team: dict) -> tuple:
            self._must_be_open(team)
            here = {p["user_id"] for p in self.api.teams().people(team_id)}
            bad = [p for p in remove if p not in here]
            if bad:
                raise _bad_people(bad)
            self._check_people(add, team["brain_id"], team["business_team"])
            return self.api.change_people(team_id, add, remove, uid, STAFF_LIMITS)
        done = self.edit(uid, team_id, change)
        if done is None:
            return None
        self.api.people_changed(team_id, *done, uid)
        return {"people": self.people(team_id)}

    def change_agents(self, uid: str, team_id: str, body: Any) -> Optional[dict]:
        """Who may use which assistant is read from their files, so without the lock; it is asked again when one is
        called."""
        add, remove = _lists(body, "agents", _bad_agents)

        def before(team: dict) -> None:
            self._must_be_open(team)
            self._check_agents(uid, add, team["brain_id"])

        def change(team: dict) -> dict:
            self._must_be_open(team)
            held = self._members(team)
            bad = [r for r in remove if r not in held]
            if bad:
                raise _bad_agents(bad)
            self.api.ops.change_members(team["brain_id"], team_id, add, [k for r in remove for k in held[r]["keys"]], uid,
                                        STAFF_LIMITS)
            return team
        team = self.edit(uid, team_id, change, before)
        return None if team is None else {"agents": self.agents(uid, team)}

    @staticmethod
    def _must_be_open(team: dict) -> None:
        if team["status"] == "archived":
            raise Refused(409, "Nhóm đã lưu trữ. Chỉ chủ máy mở lại được.",
                          "The group is archived. Only the owner can open it again.", code="archived")

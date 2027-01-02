"""The Activity tab: how much each team uses AI, and who is stuck. Numbers, days and names only.

Who may see what is asked of the register at every request, after the logs were read (readings.py keeps raw numbers
for a minute, never an answer):

- The owner sees everybody with a record. A manager sees the people of the teams they run, and of each of them only what
  was done since they came into that team: from the day after, or from that day when the account was made on it. Days,
  never times.
- A manager gets the name and the numbers of a connection only when the team they look at was granted it; any other is
  one yes, `other_connections`. Group chats follow the rule of their own page (team_chat.answer).
- Of somebody who was not told yet (told.py) there is no number, in no sum either. `untold` says how many of them could
  not be told, `untold_locked` how many are locked and are told when they are open again.
- A log that cannot be read gives None, never 0."""
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from typing import Optional

from . import attention, dates, grants, rules, team_chat, told
from .errors import Refused
from .readings import NEVER, PERIODS, READ_DAYS, Reading, day_of, days_after, groups_now

LOOSE = ""                  # in place of a team's id: people who are in none
MAX_ID = 200
_PERIODS = {str(days): days for days in PERIODS}


class Activity:
    """One request. `actions`: people.Actions of whoever asks."""

    def __init__(self, actions, live, ctx):
        self._actions, self._live, self._ctx, self._accounts = actions, live, ctx, ctx.accounts()

    def overview(self, days: Optional[str]) -> dict:
        self._actions.caller()
        return self._page(_period(days)).overview()

    def team(self, team_id: Optional[str], days: Optional[str], person: Optional[str] = None) -> dict:
        view, who = self._actions.caller()
        period = _period(days)
        _check_id("id", team_id)
        if person is not None and not person:
            raise Refused("bad_value", field="person")
        _check_id("person", person or "")
        _check_team(view, who, team_id)             # before the logs are read for nothing
        return self._page(period).team(team_id, person)

    def _page(self, days: int) -> "_Page":
        """Tell who was not told, read the logs, and ask the register again: both take a while."""
        view = self._live.store.read()
        if any(self._can_be_told(view, account) for account in self._accounts.listed()):
            told.tell_all(self._live, self._ctx)
            view = self._live.store.read()
        if not self._accounts.readable():
            raise Refused("failed")                 # without the accounts everybody would look gone
        reading = self._live.readings.get(self._ctx, self._accounts.listed(), team_chat.teams_by_uid(view))
        view, who = self._actions.caller()
        return _Page(view, who, self._accounts, reading, days, self._actions.known)

    def _can_be_told(self, view: Mapping, account: Mapping) -> bool:
        return (told.why_not(rules.record_of(view, account), account) == "failed"
                and account["id"] not in self._live.leaving)


def _period(days: Optional[str]) -> int:
    if days is None:
        return PERIODS[0]
    if days not in _PERIODS:
        raise Refused("bad_value", field="days")
    return _PERIODS[days]


def _check_id(field: str, value: Optional[str]) -> None:
    """U+FFFD stands for bytes of the address that were no text."""
    if value is None or len(value) > MAX_ID or not value.isprintable() or "\ufffd" in value:
        raise Refused("bad_value", field=field)


def _check_team(view: Mapping, who: rules.Caller, team_id: str) -> None:
    """A team that is not theirs is, to a manager, no team."""
    known = team_id == LOOSE or team_id in view["teams"] if who.owner else team_id in who.teams
    if not known:
        raise Refused("unknown_team", status=404)


@dataclass(frozen=True)
class _Person:
    account: Mapping
    record: Mapping
    has: grants.Effective

    @property
    def id(self) -> str:
        return self.account["id"]


class _Seen:
    """What may be seen of one person: everything from the day `start` on ("" for all there is)."""

    def __init__(self, person: _Person, start: str, reading: Reading):
        self.person, self.start, self.today = person, start, reading.today
        came_in = rules.joined(person.record, person.account)       # who never did has no numbers
        days, self._last_used = reading.use_of(person.account) if came_in else ({}, None)
        self.use = self._cut(days)
        self.calls = self._cut(reading.calls_of(person.account)) if came_in else {}
        written = reading.messages_of(person.account) if came_in else {}
        self.messages = {group: cut for group, by_day in written.items() if (cut := self._cut(by_day))}
        self.jobs = reading.jobs_of(person.account) if start <= self.today else None

    def _cut(self, by_day: Mapping) -> dict:
        return {day: value for day, value in by_day.items() if day >= self.start}

    def sum(self, what: str, days: set) -> float:
        return sum(bucket[what] for day, bucket in self.use.items() if day in days)

    def wrote(self, days: set) -> bool:
        return any(day in days for by_day in self.messages.values() for day in by_day)

    def calls_by_connection(self, days: set) -> dict:
        """{connection: [label in the log, reads, writes, failed]}."""
        found: dict = {}
        for day, connections in self.calls.items():
            for cid, n in connections.items() if day in days else ():
                row = found.setdefault(cid, [n["label"], 0, 0, 0])
                found[cid] = [row[0], row[1] + n["reads"], row[2] + n["writes"], row[3] + n["failed"]]
        return found

    @property
    def held_back(self) -> bool:
        """Is there a time of theirs before `start`. Not when the account was made on that day."""
        return self.start > day_of(self.person.account["created"])

    @cached_property
    def last(self) -> tuple:
        """(the last day of any use or None, the time of it when it is known)."""
        used = day_of(self._last_used) if self._last_used is not None else ""
        used = used if used >= self.start else ""
        last = max([used, *self.use, *(day for by_day in self.messages.values() for day in by_day)])
        return last or None, self._last_used if used and used == last else None


class _Page:
    """The answers to one caller, from one view of the register and one reading."""

    def __init__(self, view: Mapping, who: rules.Caller, accounts, reading: Reading, days: int, known):
        self._view, self._who, self._accounts, self._reading = view, who, accounts, reading
        self._known, self._teams_by_uid = known, team_chat.teams_by_uid(view)
        self._last = reading.today
        self._days = [days_after(self._last, back) for back in range(1 - days, 1)]
        self._before = [days_after(self._days[0], back) for back in range(-days, 0)]
        log_from = reading.usage.get("log_from") or ""
        self._compare = self._readable("usage") and bool(log_from) and log_from <= self._before[0]
        listed = accounts.listed()
        everybody = [_Person(account, record, grants.effective(view, account["id"], account["created"]))
                     for account in listed if (record := rules.record_of(view, account)) is not None]
        self._no_record = len(listed) - len(everybody)
        mine = [p for p in everybody if who.owner or who.teams.intersection(p.has.teams)]
        # Nothing of theirs is shown.
        self._untold = {p.id: why for p in mine if (why := told.why_not(p.record, p.account))}
        self._people = sorted(mine, key=lambda p: (p.account["name"].casefold(), p.id))

    def _readable(self, *parts: str) -> bool:
        return all(self._reading.readable[part] for part in parts)

    def _not_told(self, people: list) -> dict:
        """How many of them have no number here: they could not be told, or are locked and told when they are open again."""
        why = [self._untold.get(p.id) for p in people]
        return {"untold": why.count("failed"), "untold_locked": why.count("locked")}

    # ---- who is seen, and since when ----

    def _start(self, person: _Person, team_id: str) -> str:
        """The first day of this person in that team that its manager may see."""
        if self._who.owner:
            return ""
        made = day_of(person.account["created"])
        came = day_of(dates.team_since(person.record, team_id))
        return made if came <= made else days_after(came, 1)

    def _members(self, team_id: str) -> list:
        return [p for p in self._people if (team_id in p.has.teams if team_id else not p.has.teams)]

    def _seen(self, people: list, team_id: str) -> list:
        return [_Seen(p, self._start(p, team_id), self._reading) for p in people if p.id not in self._untold]

    # ---- all teams ----

    def overview(self) -> dict:
        teams = [team_id for team_id in self._view["teams"] if self._who.owner or team_id in self._who.teams]
        found, more = attention.lines([facts for p in self._people if (facts := self._facts(p))], self._who.owner)
        return {"ok": True, "days": len(self._days), "from": self._days[0], "to": self._last,
                "readable": dict(self._reading.readable), "compare": self._compare, **self._not_told(self._people),
                "teams": [{"id": team_id, "name": self._name(team_id), **self._sums(self._members(team_id), team_id)}
                          for team_id in teams],
                **(self._for_owner() if self._who.owner else {}), "attention": found, "attention_more": more}

    def _for_owner(self) -> dict:
        gone = None
        if self._readable("usage"):
            left = [bucket for day, bucket in self._reading.usage["gone"]["days"].items() if day in self._days]
            gone = {"asks": sum(b["asks"] for b in left), "cost_usd": _usd(sum(b["cost_usd"] for b in left))}
        return {"loose": self._sums(self._members(LOOSE), LOOSE), "gone": gone or {"asks": None, "cost_usd": None},
                "total": self._sums(self._people, LOOSE), "no_record": self._no_record}

    def _name(self, team_id: str) -> str:
        return str(self._view["teams"][team_id].get("name") or team_id) if team_id else ""

    def _sums(self, people: list, team_id: str) -> dict:
        seen, now, before = self._seen(people, team_id), set(self._days), set(self._before)
        # `held_back`: a part of these days is not shown to the manager, so a 0 is no "never".
        out = {"members": len(people), "held_back": any(one.held_back and one.start > self._days[0] for one in seen),
               "active": None, **dict.fromkeys(
            ("asks", "asks_before", "cost_usd", "cost_before", "estimated", "plan_asks", "unpriced_asks"))}
        if self._readable("usage", "groups"):
            out["active"] = sum(1 for one in seen if one.sum("asks", now) or one.wrote(now))
        if not self._readable("usage"):
            return out
        out.update({key: sum(one.sum(key, now) for one in seen) for key in ("asks", "plan_asks", "unpriced_asks")})
        out["cost_usd"] = _usd(sum(one.sum("cost_usd", now) for one in seen))
        out["estimated"] = any(one.sum("estimated", now) for one in seen)
        # A time before of which a part is kept from the manager is nothing to compare with.
        if self._compare and not any(one.held_back and one.start > self._before[0] for one in seen):
            out["asks_before"] = sum(one.sum("asks", before) for one in seen) or None
            out["cost_before"] = _usd(sum(one.sum("cost_usd", before) for one in seen)) or None
        return out

    # ---- one team, or one person of it ----

    def team(self, team_id: str, person: Optional[str]) -> dict:
        _check_team(self._view, self._who, team_id)
        people = self._members(team_id)
        if person is not None:
            people = [p for p in people if p.id == person]
            if not people:
                raise Refused("unknown_person")
        seen = self._seen(people, team_id)
        answer = {"ok": True, "id": team_id, "name": self._name(team_id), "from": self._days[0], "to": self._last,
                  "readable": dict(self._reading.readable), **self._not_told(people),
                  "days": [{"day": day, "asks": sum(one.sum("asks", {day}) for one in seen)
                            if self._readable("usage") else None} for day in self._days],
                  "people": [self._row(one, team_id) for one in seen],
                  "connections": self._connections(seen, team_id), "connections_from": self._connections_from(team_id),
                  "connections_log": self._connections_log(team_id)}
        return answer if person is not None else {**answer, "groups": self._groups(seen, team_id)}

    def _may_call(self, team_id: str) -> bool:
        """Are there connections the one who asks knows these people could call."""
        labels = self._known.connection_labels
        return bool(labels if self._who.owner else labels.keys() & grants.team_connections(self._view, team_id))

    def _connections_from(self, team_id: str) -> str:
        """When a team was given none, its manager is not told since when others call theirs."""
        since = self._reading.connections["log_from"]
        return since if since > self._days[0] and (self._who.owner or self._may_call(team_id)) else ""

    def _connections_log(self, team_id: str) -> bool:
        """False: there is no log of calls although there are connections these people could call, so a 0 means little."""
        return not self._may_call(team_id) or not self._readable("connections") or bool(self._reading.connections["log_from"])

    def _none_in_days(self, one: _Seen) -> int:
        """In how many days nothing was found, of somebody who was here before those: they may have used it earlier. 0: what
        is known of them is known from the beginning."""
        came_in = dates.joined_at(one.person.record)
        begin = max(one.start, day_of(came_in)) if came_in else NEVER
        return READ_DAYS if one.last[0] is None and begin < self._reading.first else 0

    def _row(self, one: _Seen, team_id: str) -> dict:
        now, usage = set(self._days), self._readable("usage")
        last_day, last_at = one.last if self._readable("usage", "groups") else (None, None)
        named, others = self._split(one.calls_by_connection(now), team_id)
        return {
            "id": one.person.id, "name": one.person.account["name"],
            **{key: one.sum(key, now) if usage else None for key in ("asks", "plan_asks", "unpriced_asks")},
            "cost_usd": _usd(one.sum("cost_usd", now)) if usage else None,
            "calls": sum(row[1] + row[2] for row in named.values()) if self._readable("connections") else None,
            "failed": sum(row[3] for row in named.values()) if self._readable("connections") else None,
            "other_connections": others if self._readable("connections") else None,
            "jobs": dict(one.jobs) if one.jobs is not None and self._readable("background") else None,
            "last_day": last_day, **({"last_at": last_at} if self._who.owner else {}),
            "also_elsewhere": len(one.person.has.teams) > 1,
            "seen_from": one.start if one.start > self._days[0] else "", "held_back": one.held_back,
            "none_in_days": self._none_in_days(one),
        }

    # ---- connections ----

    def _split(self, calls: dict, team_id: str) -> tuple:
        """(the connections the one who asks may know by name, was any other used)."""
        if self._who.owner:
            return calls, False
        granted = [cid for cid in grants.team_connections(self._view, team_id) if cid in self._known.connection_labels]
        named = {cid: row for cid, row in calls.items() if cid in granted}
        return named, any(row[1] + row[2] for cid, row in calls.items() if cid not in named)

    def _label(self, cid: str, in_log: str) -> str:
        """What it is called now; for one that is gone what the log says, "" when its name was taken out (the page has words for it)."""
        return self._known.connection_labels.get(cid, in_log).strip()

    def _connections(self, seen: list, team_id: str) -> Optional[list]:
        if not self._readable("connections"):
            return None
        found: dict = {}
        for one in seen:
            for cid, (label, *numbers) in self._split(one.calls_by_connection(set(self._days)), team_id)[0].items():
                before = found.get(cid, (label, 0, 0, 0))
                found[cid] = (label, *(a + b for a, b in zip(before[1:], numbers)))
        rows = [{"label": self._label(cid, label), "reads": reads, "writes": writes, "failed": failed}
                for cid, (label, reads, writes, failed) in found.items()]
        return sorted(rows, key=lambda row: row["label"].casefold())

    # ---- group chats ----

    def _groups(self, seen: list, team_id: str) -> Optional[list]:
        """The group chats of this team with what these people did there; for the owner, what anybody did there."""
        uids = [uid for uid, team in self._teams_by_uid.items() if team == team_id]
        groups = groups_now(uids, self._who.owner and team_id == LOOSE)
        if groups is None or not self._readable("groups"):
            return None
        # What people who left wrote is in the owner's numbers, and nowhere in a manager's.
        writers = [*self._seen(self._people, LOOSE), self._reading.gone] if self._who.owner else seen
        rows = [self._group(group, writers) for group in groups if self._who.owner or self._manages(group)]
        return sorted((row for row, archived in rows if row["messages"] or not archived),
                      key=lambda row: row["name"].casefold())

    def _manages(self, group: Mapping) -> bool:
        account = self._accounts.get(self._who.id)
        person = grants.effective(self._view, self._who.id, account["created"]) if account else grants.NOBODY
        return team_chat.answer(self._view, person, {"what": "manage", "user_id": self._who.id, "brain": group["brain"],
                                                     "business_team": group["business_team"]}, self._accounts) is True

    def _group(self, group: Mapping, writers: list) -> tuple:
        gid, now = group["team_id"], set(self._days)
        written = [(day, n) for one in writers for day, n in one.messages.get(gid, {}).items()]
        asked = [(day, n) for one in writers for day, bucket in one.use.items()
                 if (n := (bucket.get("groups") or {}).get(gid))]
        return {"name": group["name"], "messages": sum(n for day, n in written if day in now),
                "asks": sum(n for day, n in asked if day in now) if self._readable("usage") else None,
                "last_day": max((day for day, _ in written), default=None)}, group["status"] == "archived"

    # ---- who needs help ----

    def _facts(self, person: _Person) -> Optional[attention.Facts]:
        """None for somebody locked, being let go, or not told yet."""
        account, record = person.account, person.record
        if (person.id in self._untold or account["status"] != self._accounts.ACTIVE or rules.LEAVING in record):
            return None
        teams = [t for t in person.has.teams if self._who.owner or t in self._who.teams]
        # Somebody in two teams of this manager: whoever sees more of them says what may be known.
        by_team = {t: _Seen(person, self._start(person, t), self._reading) for t in teams or [LOOSE]}
        team = min(by_team, key=lambda t: by_team[t].start)
        one, days = by_team[team], set(self._days)
        usage, joined = self._readable("usage"), rules.joined(record, account)
        made, came_in = day_of(account["created"]), dates.joined_at(record)
        return attention.Facts(
            id=person.id, name=account["name"], team=team, today=self._last,
            seen_from=max(one.start, self._reading.first), limit=person.has.spend_usd,
            costs={day: bucket["cost_usd"] for day, bucket in one.use.items() if day in days} if usage else None,
            jobs=sum(one.jobs[key] for key in ("failed", "asks", "stopped_loops"))
            if one.jobs is not None and self._readable("background") else None,
            connections=self._failing(by_team) if self._readable("connections") else (),
            invited="" if joined else max(made, one.start), may_link=rules.may_hold_link(self._who, record, account),
            came_in=day_of(came_in) if joined and came_in else "", use_known=self._readable("usage", "groups"),
            last_day=one.last[0])

    def _failing(self, by_team: Mapping) -> tuple:
        """(label, calls, those that did not go through) of each connection, from the team that shows most of it."""
        found: dict = {}
        for team in sorted(by_team, key=lambda t: by_team[t].start, reverse=True):
            found.update(self._split(by_team[team].calls_by_connection(set(self._days)), team)[0])
        return tuple((self._label(cid, label), reads + writes + failed, failed)
                     for cid, (label, reads, writes, failed) in found.items())


def _usd(amount: float) -> float:
    return round(amount, 4)

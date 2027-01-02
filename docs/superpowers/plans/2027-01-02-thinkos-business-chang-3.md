# ThinkOS Business, chặng 3: trang hoạt động - Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chủ và quản lý thấy team nào dùng AI bao nhiêu, ai đang kẹt, không thấy nội dung.

**Architecture:** Lõi thêm các phép đếm gộp chỉ đọc trên nhật ký và kho đã có, đưa cho plugin đi kèm qua `ctx`. Plugin `thinkos-business` gộp số theo team, chọn phần người xem được thấy, và vẽ tab Hoạt động trong trang Nhân viên.

**Tech Stack:** Python FastAPI, JS thuần không build, CSS; không thêm thư viện.

**Spec:** `docs/superpowers/specs/2027-01-02-thinkos-business-chang-3-design.md`

## Global Constraints

- Đặc tả là luật. Không tìm, đọc hay chép gói `javis.business`.
- Không có chữ trong chat, tên việc, tham số, kết quả hay chữ báo lỗi trong câu trả lời của route hoặc trong log mới.
- Quản lý: chỉ team mình phụ trách, hỏi lại ở mỗi lần gọi; chỉ ngày, không giờ; không tên kết nối hay nhóm ngoài quyền. Không chắc là không cho.
- Nhật ký không đọc được thì nói "chưa đọc được", không trả số 0.
- Máy không bật ThinkOS Business, hoặc dùng nhà cấp quyền khác: y như trước.
- Hợp đồng plugin chỉ thêm: phương thức mới, tham số mới có mặc định ở cuối, khóa mới. `VERSION` giữ nguyên.
- Kho `.business_people.json` chỉ thêm khóa; bản cũ đọc được và giữ lại.
- Đọc nhật ký và kho ngoài vòng lặp sự kiện. 50 người, 200.000 dòng: lần đầu dưới 3 giây, trong 60 giây sau dưới 0,2 giây trên máy phát triển.
- Không sửa `server/turn_context.py`, tệp bị ghim mã băm, mã Rust, `VERSION`, `CHANGELOG`.
- Tên, chú thích, test bằng tiếng Anh; chữ cho người dùng có vi và en; không ký tự U+2014; repo công khai, chỉ tên bịa (An, Hà, Bình).
- Test trước, đỏ đúng lý do, rồi mới viết mã. Chạy `PYTHONUTF8=1 .venv/Scripts/python.exe tests/run.py <từ khóa>` (JS thêm `--js`).
- Máy chủ thử: `JAVIS_STATE_DIR` và nhà tạm, tệp `watchdog-off` có sẵn trước khi bật, `JAVIS_PORT` đặt lại sau `_business.boot()`, mọi engine AI bị thay bằng bản giả, không bao giờ cổng 7787.
- Hai PR: `feat/business-activity` (Task 1 đến 4), `feat/business-activity-page` (Task 5 đến 6). Gộp khi rà độc lập đồng ý và cả bộ test xanh trên đúng commit cuối.

## Review Focus

1. **Quản lý lấy hiệu hai con số** để biết việc của team khác: trang chỉ cho biết đúng điều mục 5 đặc tả đã nói. (Task 4)
2. **Mã tài khoản dùng lại** trong cùng ngày người cũ nghỉ: người mới bằng 0. (Task 1, 4)
3. **Đổi giờ máy hoặc múi giờ**: không ngày nào bị đếm hai lần hay âm. (Task 1)
4. **Máy mới cài, chưa có nhật ký**: trang trống nói rõ, không báo lỗi, không ghi phần trăm. (Task 4, 5)
5. **Báo cho nhân viên bị lỗi giữa chừng rồi khởi động lại**: không báo hai lần, không hiện số trước khi báo. (Task 3)

---

# PR 1: Số liệu

### Task 1: Lượt AI đếm đúng, theo người, nhóm và ngày

**Files:**
- Modify: `server/usage_store.py` (`who`), `server/account_activity.py` (`usage_for`), `server/plugins_host.py` (`usage_for`), `server/plugin_api.py`, `tests/python/plugin_api_contract.json`, chỗ tạo mã lượt (`server/ai_accounts.py` hoặc nơi `track()` được gọi)
- Test: `tests/python/test_activity_usage.py`

**Interfaces:**
- `usage_for(user_ids=None, days=7, *, last_used=True, since=None)`; `since: Mapping[user_id, epoch]`: dòng cũ hơn mốc của người đó không tính cho họ. `ctx.usage_for(user_ids=None, days=7, since=None, last_used=True)`.
- Mỗi ngày và `total` có thêm `asks: int` (lượt) và `plan_asks: int`, `unpriced_asks: int`; mỗi ngày có thêm `groups: {team_id: asks}` khi có. Câu trả lời có thêm `log_from: "YYYY-MM-DD" | ""` (ngày sớm nhất của nhật ký), `readable: bool`, và `gone: {"days": {...}, "total": {...}}` chỉ khi `since` được đưa: dòng của mã không có trong `since` cùng các dòng cũ hơn mốc, không tính chủ.
- Dòng dùng AI của mọi lượt có người mang `who.ai_turn`, kể cả khi không có `ai_account`. Một lượt nhiều lần gọi là một `ask`; dòng không có mã là một `ask` mỗi dòng. Số cũ (`turns`, `ai_accounts`...) không đổi nghĩa.

- [ ] **Step 1: Test đỏ**

```python
check("three model calls of one answer: one ask, three turns", (d["asks"], d["turns"]) == (1, 3))
check("an old line without an id is one ask each", old["asks"] == 2)
check("one ask over midnight is counted on the day it began, once", sum(x["asks"] for x in days.values()) == 1)
check("a line with a person always names its turn", all(r["who"].get("ai_turn") for r in lines if r["who"].get("user")))
check("two answers in groups: under their group", day["groups"] == {"tm_a": 1, "tm_b": 1})
check("lines from before the account was made are not its own", new["total"]["asks"] == 0)
check("they and removed ids are in gone; the owner never is", (gone["total"]["asks"], "owner" in str(gone)) == (4, False))
check("the log's first day", u["log_from"] == "2026-12-20")
check("no log: nothing, readable", (empty["readable"], empty["log_from"]) == (True, ""))
check("a log that cannot be opened says so", broken["readable"] is False)
check("every older key has its old value", old_keys(new_answer) == old_answer)
check("the day follows the configured time zone, also when it changes", no_day_twice)
```

- [ ] **Step 2: Viết mã, chạy** `activity`, `usage`, `ai_accounts`, `plugin_api`, `business`, `spend`. **Commit** `feat: usage per person counts answers, not model calls`

### Task 2: Kết nối, nhóm chat và việc nền, chỉ số đếm

**Files:**
- Modify: `server/account_activity.py`, `server/team_store.py`, `server/sessions.py`, `server/plugins_host.py`, `server/plugin_api.py`, `tests/python/plugin_api_contract.json`
- Create: `server/work_counts.py`
- Test: `tests/python/test_activity_counts.py`

**Interfaces** (cả ba trên `ctx`, chỉ plugin đi kèm hoặc của gói đã cài, không ném lỗi, gọi từ luồng phụ):
- `connection_counts(since: Mapping[user_id, epoch], days: int) -> {"readable": bool, "covers_from": "YYYY-MM-DD" | "", "people": {user_id: {day: {connection: {"label", "reads", "writes", "failed"}}}}}`. `covers_from` chỉ khác rỗng khi nhật ký đã xoay vòng. Lần không thành chỉ vào `failed`.
- `group_activity(business_teams: list[str], days: int, owner_groups: bool = False) -> {"readable": bool, "groups": [{"team_id", "name", "business_team", "brain", "status", "people": int, "days": {day: {user_id: messages}}, "last": epoch | None}]}`. Chỉ tin do nhân viên viết. `owner_groups`: thêm nhóm không gắn team mà có người. Nhóm lưu trữ chỉ có mặt khi có tin trong kỳ.
- `background_counts(user_ids) -> {"readable": bool, "people": {user_id: {"running", "waiting", "failed", "asks", "stopped_loops"}}}`: `failed` là việc trên bảng bị lỗi; `asks` là việc chờ người trả lời; `waiting` gồm chờ hạn mức và vừa chuyển giao; `stopped_loops` là vòng lặp tự dừng vì lỗi. Một lượt quét cho mọi người.

- [ ] **Step 1: Test đỏ**

```python
check("reads, writes and failures apart", c["sales"] == {"label": "Bán hàng", "reads": 2, "writes": 1, "failed": 3})
check("a refused call is a failure and nothing else", refused == {"reads": 0, "writes": 0, "failed": 1})
check("calls of the owner, of nobody and from before the account are not there", set(people) == {"an"})
check("covers_from only after the log turned over", (fresh["covers_from"], turned["covers_from"]) == ("", "2026-12-30"))
check("only messages staff wrote", g["days"][DAY] == {"an": 2, "ha": 1})
check("the owner's groups only when asked, and only with people in", (names_without, names_with) == (["A"], ["A", "Của chủ"]))
check("an unknown or empty team id matches no group", group_activity([""], 7)["groups"] == [])
check("blocked jobs by their reason", b["an"] == {"running": 1, "waiting": 2, "failed": 1, "asks": 1, "stopped_loops": 1})
check("one sweep for fifty people", reads_of_each_file == 1)
check("no title, text, argument or error anywhere", leaks(all_answers) == [])
check("a store that cannot be read: readable False, no exception", states == [False, False, False])
check("an ordinary plugin may not ask", refused_plugin)
```

- [ ] **Step 2: Viết mã, chạy** `activity`, `group_`, `tasks`, `handover`, `plugin_api`, `route_`. **Commit** `feat: counts of connections, group messages and background work per person`

### Task 3: Ngày tháng trong kho, và báo cho nhân viên

**Files:**
- Modify: `system/plugins/thinkos-business/people.py`, `live.py`, `store.py` (nếu cần), `plugin.py`, `server/plugins_host.py` và chỗ trả thông tin lời mời của lõi, `dashboard/set-password.js`, `dashboard/i18n/vi.json`, `en.json`
- Create: `system/plugins/thinkos-business/told.py`
- Test: `tests/python/test_business_told.py`, `tests/js/` phần lời mời có sẵn

**Interfaces:**
- Trong hồ sơ một người, tất cả có thể thiếu: `joined_at: float`, `team_since: {team_id: float}`, `told: float`. Người có từ trước: coi như `joined_at` và `team_since` bằng lúc lập tài khoản. Mọi chỗ đổi `teams` giữ ngày của team còn lại, ghi ngày cho team mới, bỏ team đã rời; rời rồi vào lại là ngày mới.
- `ctx.set_invite_note(vi: str, en: str) -> None`: câu thêm trên trang nhận lời mời, chỉ khi plugin gọi nó đang là nhà cấp quyền; chữ thuần, tối đa 400 ký tự. Lõi trả nó cùng thông tin lời mời.
- `told.tell_all(live, ctx) -> None`: báo cho mọi người đã vào mà chưa có `told`, ghi `told` theo từng người ngay sau khi báo được. Chạy ở luồng phụ lúc plugin khởi động và trước khi trả số liệu. Người nhận lời mời từ bản này được ghi `told` khi đã vào, vì trang lời mời có câu đó.
- Câu cố định: "Chủ và quản lý team của bạn thấy bạn dùng AI và kết nối nào, bao nhiêu, và lần dùng gần nhất, kể cả việc cho team khác. Quản lý không thấy nội dung chat riêng." / "The owner and the managers of your team see which AI and connections you use, how much, and the last day, work for other teams included. Managers do not see what you write in private chats."

- [ ] **Step 1: Test đỏ**

```python
check("everybody who is in is told once", bells == {"an": 1, "ha": 1})
check("somebody who never came in is not", "binh" not in bells)
check("a restart tells nobody again", bells_after_restart == bells)
check("one failed: only that one is told next time", bells_second_try == {"ha": 1})
check("the register cannot be written: nobody is told twice in this run", ...)
check("an account made again under the id is told too", bells["an"] == 2)
check("a new team gets today's date, the other keeps its own", since == {"kd": OLD, "nd": NOW})
check("out and in again: a new date", since["kd"] == LATER)
check("the invite page has the sentence with this provider, not with another or none", notes == [SENTENCE, None, None])
check("an older version reads the register and keeps the new keys", kept)
```

- [ ] **Step 2: Viết mã, chạy** `business`, `invite`, `accounts`, `plugin_api`, `--js password`, `--js i18n`. **Commit** `feat: staff are told what the owner and managers see`

### Task 4: Gộp số, cần chú ý, route

**Files:**
- Create: `system/plugins/thinkos-business/activity.py` (gộp và phần người xem được thấy), `attention.py` (luật mục 7, thuần)
- Modify: `routes.py`, `provider.py` (`MANAGER_PATHS`), `errors.py` nếu cần câu mới
- Test: `tests/python/test_business_activity.py`

**Interfaces:**
- `GET api/activity?days=7|30` → `{ok, days, from, to, readable: {usage, connections, groups, background}, compare: bool, untold: int, teams: [{id, name, members, active, asks, asks_before, cost_usd, cost_before, estimated, plan_asks, unpriced_asks}], loose?: {...}, gone?: {asks, cost_usd}, total?: {...}, attention: [{kind, person?, team?, count?, connection?, since?, action}], attention_more: int}`. `loose` (chưa vào team), `gone`, `total` chỉ cho chủ. `*_before` là `null` khi không so được.
- `GET api/activity-team?id=&days=` → `{ok, id, name, days: [{day, asks}], people: [{id, name, asks, cost_usd, plan_asks, unpriced_asks, calls, other_connections: bool, jobs: {running, waiting, failed, asks}, last_day, last_at?, also_elsewhere: bool}], groups: [{name, messages, asks, last_day}], connections: [{label, reads, writes, failed}], connections_from}`. `id=""` là người chưa vào team, chỉ chủ. `last_at` chỉ cho chủ. Một người: thêm `&person=` trả đúng dòng của họ cùng `days` và `connections` của riêng họ.
- `kind`: `limit_today`, `limit_days`, `jobs`, `connection`, `not_joined`, `never_used`, `quiet`. `action`: `limit`, `person`, `new_link`. Thứ tự đúng như liệt kê; tối đa 10.
- Số cho quản lý tính từ ngày người đó vào team của họ: cùng ngày lập tài khoản thì tính cả ngày đó, khác thì từ ngày kế tiếp. Người ở hai team của cùng quản lý: mỗi team một mốc.
- Nhóm chat: hỏi lại luật chặng 2 (`team_chat.answer`, bộ não còn thuộc team). Hai team trùng `uid`: cả hai không có số nhóm.
- Bộ nhớ 60 giây giữ số gộp theo người và ngày, không giữ quyền, không giữ câu trả lời.

- [ ] **Step 1: Test đỏ**

```python
check("numbers equal a log counted by hand", answer == BY_HAND)
check("a person in two teams is in both, and once in the total", (kd, nd, total) == (5, 5, 5))
check("a manager gets only teams they run, no loose, gone or total", keys_for_manager == EXPECTED)
check("another team, no team, no longer a manager, a member, locked, signed out", codes == [404, 404, 403, 403, 403, 401])
check("work from before they came into this manager's team is not shown", asks_seen_by_manager == 2)
check("days only for a manager", "last_at" not in text_for_manager and not any_epoch(text_for_manager))
check("other connections: a yes, no name, no number", (row["other_connections"], "Kế toán" in text) == (True, False))
check("a group of another team or a brain the team lost is not there", names == ["Nội dung tuần"])
check("no percent when the time before is not covered or was nothing", (a["asks_before"], b["asks_before"]) == (None, None))
check("somebody not told yet: no number of theirs, and the page knows", (untold, "ha" in str(numbers)) == (1, False))
check("limit 0 is never called used up", no_attention_for_zero)
check("each rule, one below and one at its threshold", results == EXPECTED_RULES)
check("a link can be made only by who may", actions == {"owner": "new_link", "manager_of_two_teams": "person"})
check("a log that cannot be read is said, not shown as nothing", readable["connections"] is False and row["calls"] is None)
check("days=8, days=x, an id that is no text", codes_bad == [400, 400, 400])
check("fifty people, 200,000 lines: one reading of the log, the second answer reads nothing", (reads_first, reads_second) == (1, 0))
check("a right taken away counts at once, also within the minute", after == 404)
check("none of the secret words in any answer", leaks == [])
```

- [ ] **Step 2: Viết mã, chạy** `business`, `activity`, `route_`, `identifiers`. **Commit** `feat: the activity of each team for the owner and its managers`. Thêm `changelog.d/business-activity.md`.

---

# PR 2: Màn hình

### Task 5: Tab Hoạt động

**Files:**
- Create: `system/plugins/thinkos-business/page-activity.js`, `tests/js/test_business_activity_page.js`
- Modify: `page.html`, `page-app.js` (tab, đường dẫn), `page-words.js`, `page.css`, `page-people.js` (mục Hoạt động ở trang từng người)

**Interfaces:**
- Consumes: hai route của Task 4; `ThinkStaff` (`P.el`, `P.w`, `P.get`, `P.go`, `P.button`, `P.empty`).
- Produces: `P.activity = {tab(), team(id), person(id)}`; hàm thuần `change(now, before)`, `bars(days)`, `line(item)`.
- Đường dẫn `#activity` và `#activity/<team>`; kỳ 7 hay 30 ngày nhớ trong phiên.

- [ ] **Step 1: Test đỏ**

```js
check("the tab stands between teams and settings, for a manager too", () => assert.deepEqual(tabs(OWNER), ["people", "teams", "activity", "settings"]));
check("no percent without a time before", () => assert.equal(P.change(5, null), ""));
check("more and less look the same but for the sign", () => assert.equal(cls(P.change(5, 4)), cls(P.change(4, 5))));
check("unread is said, not zero", () => assert.ok(html(UNREADABLE).includes(vi.act_unreadable) && !html(UNREADABLE).includes(">0<")));
check("each attention line has its words and its button", () => assert.deepEqual(kindsDrawn, ALL_KINDS));
check("nobody used it yet: one sentence", () => assert.ok(html(EMPTY).includes(vi.act_none7)));
check("two teams, one person: said under the table", () => assert.ok(html(TWO).includes(vi.act_twice)));
check("bars have a table for a screen reader", () => assert.equal(rowsForReader, 7));
check("a slow answer of 30 days does not replace the 7 days asked later", () => assert.equal(shown, 7));
check("names go in as text", () => assert.ok(!html(HOSTILE).includes("<b>")));
check("every word in vi and en", () => assert.deepEqual(missing, []));
```

- [ ] **Step 2: Viết trang** theo mục 8 của đặc tả và `docs/dev/design-style.md`. **Chạy** `--js business`, `business`, `--js i18n`. **Commit** `feat: the Activity tab of the Staff page`

### Task 6: Hướng dẫn và thử trọn luồng

**Files:**
- Modify: `docs/39-thinkos-business.md`, `docs/en/39-thinkos-business.md`, `docs/quy-uoc-dev.md`, `changelog.d/business-activity.md`

- [ ] **Step 1: Hướng dẫn:** mục Hoạt động (từng con số nghĩa là gì, ai thấy gì, cần chú ý, giới hạn nhật ký, chi phí là ước tính), bỏ dòng "chưa có". Hai thứ tiếng cùng mục, mỗi câu đối chiếu với mã.
- [ ] **Step 2: Thử trên trình duyệt** với dữ liệu tạm: chủ; An quản lý Kinh doanh; Hà ở hai team; Bình chưa vào; một người đã nghỉ và một người mới cùng mã. 375 và 1440, sáng và tối, vi và en, một lượt chỉ dùng bàn phím.
  1. Số trên trang khớp với nhật ký đếm tay.
  2. An chỉ thấy Kinh doanh, không giờ, không tên kết nối hay nhóm khác.
  3. Mỗi dòng Cần chú ý bấm tới đúng chỗ.
  4. Chủ bỏ quyền quản lý của An khi trang đang mở: lần tải sau bị từ chối gọn gàng.
  5. Nhân viên thấy thông báo ở chuông một lần; lời mời mới có câu báo.
  6. Xóa nhật ký kết nối: trang nói rõ.
- [ ] **Step 3: Commit** `docs: the Activity tab`.

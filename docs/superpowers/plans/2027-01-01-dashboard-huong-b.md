# Dashboard hướng B, bước 1 tới 4: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Đưa dashboard sang menu 7 mục và trang Hôm nay, không làm mất trang, link, lệnh giọng nói hay plugin nào.

**Architecture:** Giữ JavaScript thuần và kho Alpine `nav` đang có. Phần tính toán tách thành module thuần test được bằng node (`nav-map.js`, `task-model.js`, `today-model.js`); phần vẽ dùng chúng. Máy chủ thêm đúng một route chỉ đọc, `GET /attention`, gom việc chờ người dùng.

**Tech Stack:** JavaScript thuần kiểu IIFE, Alpine 3.14.1 đã vendor, CSS với biến trong `style.css`, FastAPI, test chạy qua `tests/run.py`.

**Spec:** [2027-01-01-dashboard-huong-b-design.md](../specs/2027-01-01-dashboard-huong-b-design.md). Bản mẫu: [dashboard-huong-b.html](../../design/dashboard-huong-b.html).

**Phạm vi:** bước 1 tới 4 ở mục 8 của thiết kế. Bước 5 (Công việc, Trò chuyện) và bước 6 (bốn nhóm còn lại) có kế hoạch riêng, viết sau khi PR 4 đã gộp.

## Global Constraints

- Không thêm thư viện, không có bước build, không đổi framework.
- Không đổi id trang, route đang có, kho dữ liệu, khoá `javis_*`, `window.Javis*`, hợp đồng 5 nhóm của `plugin_menu.py`.
- Cỡ chữ trong mã mới chỉ dùng 13, 14, 16, 20, 28, 36px. Bo góc 4px cho nút và ô nhập, 8px cho thẻ.
- Màu chỉ lấy từ biến của `dashboard/style.css`.
- Nút cao 40px; tới 860px thì vùng bấm từ 44px. Ô nhập 16px.
- Chữ trên màn hình có trong cả `dashboard/i18n/vi.json` và `en.json`, gọi qua `t()` hoặc `tw()`. Không có ký tự gạch ngang dài.
- Chú thích và tên mới trong mã viết tiếng Anh.
- Mỗi PR có một `changelog.d/<slug>.md` theo `changelog.d/README.md`, không sửa `VERSION` hay `CHANGELOG`. PR chờ trưởng kỹ thuật gộp, không tự gộp.
- Test cũ chỉ sửa khi nó kiểm đúng thứ thiết kế cố ý đổi, và mô tả PR ghi lý do. Không xoá hay `skip`.
- Chạy thử luôn với `JAVIS_STATE_DIR`, `BRAINS_DIR`, `USERPROFILE` và `HOME` tạm, cổng khác 7777. Cổng 7777 là bản đang dùng thật.

## Review Focus

1. Bấm "Duyệt" hai lần liền: chỉ một yêu cầu được gửi. (Task 3)
2. Đổi brain khi câu trả lời của brain cũ còn đang tải: dữ liệu cũ không được hiện dưới tên brain mới. (Task 11)
3. Đang gõ câu trả lời thì trang tự làm mới: chữ và con trỏ còn nguyên. (Task 11)
4. Thành viên chỉ mở được Trò chuyện và Tài khoản: không có mục rỗng, không có hàng tab một tab. (Task 5)
5. Tên việc dài không dấu cách và nhãn plugin dài 40 ký tự ở màn 390px: xuống dòng hoặc cắt gọn, trang không cuộn ngang. (Task 7 và 11)

## Các tệp

| Tệp | Việc |
|---|---|
| `dashboard/ui-kit.css`, `ui-kit.js` | Thành phần dùng chung |
| `dashboard/task-model.js` | Đọc nguồn và tính mô hình việc, tách từ `tasks.js` |
| `dashboard/ask-actions.js` | Hành động trên thẻ Cần bạn, tách từ `agent-jobs.js` |
| `server/attention.py` | Gom việc chờ người dùng |
| `dashboard/nav-map.js` | Bảng nhóm, tab và phép đổi id cũ |
| `dashboard/app-shell.js`, `app-shell.css` | Menu trái, hàng tab, thanh dưới điện thoại, menu người dùng |
| `dashboard/go-to.js` | Hộp Ctrl K |
| `dashboard/today-model.js`, `today.js`, `today.css` | Trang Hôm nay |

## Chuẩn bị

Tạo worktree từ `origin/main` mới nhất bằng `superpowers:using-git-worktrees`. Tạo `.venv` trong đó, cài `requirements.txt` và `pytest`. Mỗi PR một nhánh: `feat/giao-dien-thanh-phan`, `feat/giao-dien-du-lieu`, `feat/giao-dien-khung`, `feat/giao-dien-hom-nay`. Chạy `python tests/run.py --js --jobs 4` trước khi sửa và lưu danh sách test đang đỏ sẵn.

---

## PR 1: thành phần dùng chung

### Task 1: Bộ thành phần và test đếm

**Files:**
- Create: `dashboard/ui-kit.css`, `dashboard/ui-kit.js`, `tests/js/test_ui_kit.js`, `tests/js/test_ui_ratchet.js`, `tests/js/ui_ratchet.json`
- Modify: `dashboard/index.html` (nạp hai tệp sau `style.css` và `icons.js`)

**Interfaces:**
- Produces: `window.JavisUiKit`, cũng là `module.exports`. Mọi hàm trả về chuỗi HTML đã escape:
  - `tabs(items: {id, label, dot?, locked?}[], active: string, attr: string): string`
  - `segment(items: {id, label}[], active: string, attr: string): string`
  - `chip({id, label, count?, on}, attr: string): string`
  - `empty({icon?, text, button?: {label, attr}}): string`
  - `error({text, retryAttr}): string`
  - `skeleton(rows: number): string`
  - `toast(text: string, opts?: {undo?: () => void}): void`, tự ẩn sau 6 giây
- Lớp CSS mở đầu bằng `uk-`. Khung tổng quan `uk-page` tối đa 1180px, `uk-read` 820px, `uk-wide` không giới hạn.

- [ ] **Step 1: Viết test đỏ**

```js
// test_ui_kit.js
const K = require("../../dashboard/ui-kit.js");
const h = K.tabs([{ id: "files", label: "Tệp <b>" }, { id: "learn", label: "Tự học", dot: true }], "files", "data-tab");
check("selected tab", /role="tab"[^>]*aria-selected="true"[^>]*data-tab="files"|data-tab="files"[^>]*aria-selected="true"/.test(h));
check("one selected", (h.match(/aria-selected="true"/g) || []).length === 1);
check("escaped", h.includes("Tệp &lt;b&gt;") && !h.includes("<b>"));
check("error has retry", K.error({ text: "x", retryAttr: 'data-retry="a"' }).includes('data-retry="a"'));
check("error is announced", K.error({ text: "x", retryAttr: "" }).includes('role="alert"'));

// test_ui_ratchet.js: đếm trên dashboard/*.css, so với ui_ratchet.json
check("font sizes do not grow", count.fontSizes <= base.fontSizes, count.fontSizes);
check("radius values do not grow", count.radii <= base.radii, count.radii);
check("kit uses the scale only", kitSizes.every(s => [13, 14, 16, 20, 28, 36].includes(s)), kitSizes);
```

Cách đếm: số giá trị `font-size: <số>px` khác nhau, và số giá trị `border-radius` khác nhau sau khi bỏ khoảng trắng thừa. `ui_ratchet.json` ghi số đo được trên `main` lúc làm; mốc đo được là 43 và 40.

- [ ] **Step 2:** `python tests/run.py ui_ -v`. Expected: đỏ vì chưa có `ui-kit.js`.
- [ ] **Step 3:** Viết `ui-kit.js` và `ui-kit.css` theo bảng thành phần ở mục 7 của thiết kế và hình dáng trong bản mẫu (`.tabs`, `.chip`, `.btn`, `.row`, `.none`, `.toast`).
- [ ] **Step 4:** `python tests/run.py ui_ -v` rồi `python tests/run.py --js --jobs 4`. Expected: không có test đỏ mới.
- [ ] **Step 5: Commit** `feat: shared dashboard components and a style ratchet`

---

## PR 2: dữ liệu dùng chung

### Task 2: Tách mô hình việc khỏi `tasks.js`

**Files:**
- Create: `dashboard/task-model.js`, `tests/js/test_task_model_sources.js`
- Modify: `dashboard/tasks.js` (bỏ phần đã chuyển, gọi module mới), `dashboard/index.html` (thêm vào nhóm nạp của trang Nhiệm vụ)

**Interfaces:**
- Produces: `window.JavisTaskModel`:
  - `model(src, nowSec?)`, `mineModel(my, today, hm)`, `inList(it, list, today)`, `byTime(a, b)`: chuyển nguyên, không đổi hành vi
  - `loadSources(brain: string, want: string[], fetchJson?): Promise<{data: object, errors: {[name]: string}}>`
  - Tên nguồn hợp lệ: `kanban`, `viec`, `rems`, `watch`, `incidents`, `loopLog`, `agents`, `my`, `bots`, `machine`, `calendar`
- `module.exports` của `tasks.js` vẫn có đủ các tên như trước để test cũ chạy.

- [ ] **Step 1: Viết test đỏ**

```js
const M = require("../../dashboard/task-model.js");
const r = await M.loadSources("b", ["kanban", "viec"], async (u) => { if (u.startsWith("/kanban")) throw new Error("down"); return { ok: true, brains: [] }; });
check("failed source is named", r.errors.kanban && !r.errors.viec);
check("failed source has no fake data", r.data.kanban === null);
check("http error counts", (await M.loadSources("b", ["my"], async () => ({ ok: false, error: "x" }))).errors.my === "x");
// loop log: text time becomes a real time
const m = M.model({ loopLog: { entries: ["## [2027-01-01 08:05] Dọn wiki · xong\nok"] } }, Date.parse("2027-01-01T12:00:00") / 1000);
check("loop log has a time", m.log[0].at === Date.parse("2027-01-01T08:05:00") / 1000, m.log[0].at);
check("unreadable log time stays 0", M.model({ loopLog: { entries: ["## [hôm qua] x\n"] } }).log[0].at === 0);
```

Dạng ghi thật là `## [YYYY-MM-DD HH:MM] <tiêu đề>` (`server/self_improve.py`), theo múi giờ của máy chủ. Trình duyệt ở múi giờ khác có thể lệch giờ hiển thị; chấp nhận như trang Nhiệm vụ hiện nay.

- [ ] **Step 2:** `python tests/run.py task_model -v`. Expected: đỏ, chưa có module.
- [ ] **Step 3:** Chuyển mã, thêm `loadSources`. `tasks.js` vẫn đối xử với nguồn lỗi như danh sách rỗng, để trang Nhiệm vụ không đổi hành vi.
- [ ] **Step 4:** `python tests/run.py tasks -v` và `python tests/run.py task_model -v`. Expected: tất cả xanh, không sửa test cũ nào.
- [ ] **Step 5: Commit** `refactor: move the task model out of the Tasks page`

### Task 3: Tách hành động trên thẻ Cần bạn

**Files:**
- Create: `dashboard/ask-actions.js`, `tests/js/test_ask_actions.js`
- Modify: `dashboard/agent-jobs.js` (`askDo` gọi module mới), `dashboard/index.html`

**Interfaces:**
- Consumes: `JavisAgentJobs.askHtml`, `askKind`, `fixNote` đang có.
- Produces: `window.JavisAskActions.create(o)`, với `o = {brain: () => string, ui: object, draw: () => void, done: (job, what, res) => void, post?: (url, fields) => Promise<{ok, j}>, confirm?: (text) => boolean}`, trả về `{run(job, what: "send"|"redo"|"accept"|"approve"|"grant"|"retry"): Promise<boolean>}`.
- `ui` giữ các khoá `busy`, `askErr`, `askDraft`, `askBox`, `askPick` như trong `agent-jobs.js`.

- [ ] **Step 1: Viết test đỏ**

```js
const job = { id: "kanban:7", ask: { task_id: "7", kind: "review" } };
const a = A.create({ brain: () => "b", ui, draw() {}, done() { n++; }, post: (u, f) => { calls.push([u, f]); return gate; } });
a.run(job, "approve"); a.run(job, "approve");
check("double click sends once", calls.length === 1);
check("approve route", calls[0][0] === "/kanban/task/move" && calls[0][1].status === "done" && calls[0][1].brain === "b");
// sau khi post trả {ok:false, j:{error:"x"}}
check("failure keeps the draft", ui.askDraft["kanban:7"] === "giữ tôi" && ui.askErr["kanban:7"] && !ui.busy["kanban:7"]);
check("empty answer is not sent", callsAfterEmptyAnswer === 0);
check("grant asks first", grantCallsWhenConfirmFalse === 0);
```

- [ ] **Step 2:** `python tests/run.py ask_actions -v`. Expected: đỏ.
- [ ] **Step 3:** Chuyển thân `askDo` sang module, giữ nguyên route và tham số của từng hành động. Xong việc thì module phát `javis:agent-jobs-changed`, mỗi lần quyết đúng một lần.
- [ ] **Step 4:** `python tests/run.py agent_jobs -v` và `python tests/run.py ask_actions -v`. Expected: xanh.
- [ ] **Step 5: Commit** `refactor: share the decision actions of the Needs you card`

### Task 4: Route `GET /attention`

**Files:**
- Create: `server/attention.py`, `tests/python/test_attention.py`
- Modify: `server/main.py` (route đăng ký ở cuối, sau `/batch`), `server/route_access.json`, `tests/python/route_table.json`, `tests/contract/route_inventory.json`

**Interfaces:**
- Consumes: `agent_jobs.collect(..., history=False)`, `agent_jobs.ask_of`, `TaskStore.waits_for_owner`, `incident_desk.list`, và các hàm `_agent_jobs_*`, `_agent_schedules`, `_brain_keys` trong `main.py`.
- Produces: `attention.collect(agents: list[dict], *, jobs_of, kanban, loops, incidents, now: float) -> dict`
  - `agents`: `[{"slug", "name"}]`; `jobs_of(slug) -> dict` là kết quả của `agent_jobs.collect`; `kanban()`, `loops()`, `incidents()` trả list
  - Kết quả và cũng là thân trả lời của `GET /attention?brain=`:

```json
{"ok": true, "count": 2, "at": 0.0, "errors": [{"source": "loops", "error": "..."}],
 "items": [{"key": "kanban:7", "source": "team|chat|auto|workflow|loop|kanban|incident", "title": "", "who": {"slug": "", "name": ""},
            "since": 0.0, "ask": null, "open": {"kind": "work", "task_id": "7"}, "job": null, "incident": null}]}
```

  - `job` là nguyên bản ghi của `agent_jobs`; việc Kanban không thuộc cộng sự nào thì dựng bản ghi cùng dạng. `incident` là `{id, source, ref, message}`.

Luật gom:
- Việc Kanban chỉ vào danh sách khi `waits_for_owner` đúng, hoặc đã xong nhưng kết quả có `[[NEEDS_INPUT]]`. Việc dừng vì lỗi tạm hay hết hạn mức đang tự chạy lại nên không tính là chờ người dùng, giống trang Nhiệm vụ hiện nay.
- Việc lặp: mọi việc đang bật mà có `auto_paused_reason`, kể cả của cộng sự. `collect(history=False)` bỏ nhóm này nên phải đọc từ `loops()`.
- Sự cố: `status == "needs_you"` và thuộc brain đang xem (so với `_brain_keys`).
- Trùng: sự cố có cùng nguồn và `ref` với một mục đã có thì bỏ sự cố.
- `collect` có phân trang: đọc tiếp theo `next` tới hết. Kanban và lịch chỉ đọc một lần cho cả brain, như `active_counts` đang làm.
- Xếp theo `since` tăng dần.

- [ ] **Step 1: Viết test đỏ** (theo mẫu `test_agent_jobs_schedule.py`: brain tạm, gọi qua route thật)

```python
check("workflow waiting for review is listed", "workflow" in sources)
check("unowned kanban question has an ask", item("kanban:" + tid)["ask"]["kind"] == "question")
check("auto-paused loop is listed once", keys.count("loop:don-wiki") == 1)
check("a transient block is not the owner's", "kanban:" + transient_id not in keys)
check("incident of the same job is not counted twice", count_for(tid) == 1)
check("incident of another brain is left out", "incident:" + other_id not in keys)
check("count is the number of items", j["count"] == len(j["items"]))
check("oldest first", [i["since"] for i in j["items"]] == sorted(i["since"] for i in j["items"]))
# loops() ném lỗi
check("a broken source is named, the rest stays", j["errors"][0]["source"] == "loops" and j["count"] > 0)
check("a member is refused", member_client.get("/attention", params={"brain": B}).status_code == 403)
```

- [ ] **Step 2:** `python tests/run.py attention -v`. Expected: đỏ, route trả 404.
- [ ] **Step 3:** Viết `attention.py` (không import `main`) và route gọi nó trong `asyncio.to_thread`.
- [ ] **Step 4:** Chụp lại sổ route: `python tests/python/test_route_table.py --update`, `python tests/python/test_route_access.py --update`; thêm dòng vào `route_inventory.json` theo hướng dẫn trong `tests/contract/README.md`. Diff chỉ được có đúng route này, quyền `owner`.
- [ ] **Step 5:** `python tests/run.py attention -v`, `python tests/run.py route -v`, rồi `python -m pytest tests/contract/test_route_surface.py -q`. Expected: xanh.
- [ ] **Step 6: Commit** `feat: one read-only list of what waits for the owner`

---

## PR 3: khung mới

Các task 5 tới 10 chung một PR, vì nửa khung cũ nửa khung mới thì không dùng được.

### Task 5: Bảng nhóm và tab

**Files:**
- Create: `dashboard/nav-map.js`, `tests/js/test_nav_map.js`
- Modify: `dashboard/index.html`

**Interfaces:**
- Consumes: `JavisRailLayout.pluginItems`, `lockedItems`, `applyOrder`, `memberPage` trong `rail-layout.js`.
- Produces: `window.JavisNavMap`:
  - `SECTIONS: {id, icon, tabs: string[]}[]`, id theo thứ tự `today, chat, work, customers, team, knowledge, settings`
  - `build({member: boolean, canOpen: (id) => boolean, plugins, locked, order, hasToday: boolean}): Section[]`, với `Section = {id, icon, labelKey?, label?, tabs: Tab[]}`, `Tab = {id, labelKey?, label?, locked?}`. `today` của thành viên luôn bị bỏ
  - `sectionOf(pageId: string, sections): {section: string, tab: string} | null`
  - `LEGACY_GROUP = {viec: "work", bo_nao: "knowledge", nang_luc: "team", ket_noi: "settings", he_thong: "settings"}`
  - `ADVANCED = ["webhooks", "logins", "terminal", "browser", "resources"]`, chúng thuộc tab `advanced`
  - Quy trình là tab id `workspace:workflow`; `sectionOf("workspace")` trả tab `workspace`

- [ ] **Step 1: Viết test đỏ**

```js
const owner = N.build({ member: false, canOpen: () => true, plugins: [], locked: [], order: null, hasToday: true });
check("seven sections", owner.map(s => s.id).join() === "today,chat,work,customers,team,knowledge,settings");
check("no today before it exists", !N.build({ ...o, hasToday: false }).some(s => s.id === "today"));
for (const id of RAIL_IDS) check("reachable: " + id, N.sectionOf(id, owner) !== null);   // RAIL_IDS đọc từ RAIL_ITEMS trong console.js
check("advanced page lights its tab", N.sectionOf("terminal", owner).tab === "advanced");
check("hidden pages", N.sectionOf("usage", owner).tab === "settings" && N.sectionOf("chatbots", owner).section === "customers" && N.sectionOf("coding", owner).section === "chat");
const mem = N.build({ member: true, canOpen: id => ["chat", "account"].includes(id), plugins: [], locked: [], order: null, hasToday: true });
check("member: chat and settings only", mem.map(s => s.id).join() === "chat,settings" && mem[1].tabs.length === 1);
check("plugin in viec is its own section after customers", ids(withPlugin("viec")).indexOf("ext:x") === ids(withPlugin("viec")).indexOf("customers") + 1);
check("plugin in nang_luc is the last team tab", last(tabs("team", withPlugin("nang_luc"))).id === "ext:x");
check("locked staff sits after general", tabs("settings", withStaff)[1].id === "lock:staff");
check("saved order applies inside a section", tabs("knowledge", withOrder(["share", "files"]))[0].id === "share");
```

- [ ] **Step 2:** `python tests/run.py nav_map -v`. Expected: đỏ.
- [ ] **Step 3:** Viết `nav-map.js` theo bảng ở mục 3 của thiết kế.
- [ ] **Step 4:** Chạy lại. Expected: xanh.
- [ ] **Step 5: Commit** `feat: the map from pages to the new menu`

### Task 6: Menu trái và hàng tab

**Files:**
- Create: `dashboard/app-shell.js`, `dashboard/app-shell.css`, `tests/js/test_app_shell.js`
- Modify: `dashboard/index.html` (`<nav class="rail">`, thêm chỗ cho đầu nhóm trên `#cview` và màn chính), `dashboard/console.js` (kho `nav`, `RAIL_GROUPS`, `navigateTo`, `JavisNav.openGroup`), `dashboard/console.css`, `dashboard/style.css`
- Sửa test: `test_rail_groups_daily_first.js`, `test_no_page_heading.js`, và các test menu khác kiểm đúng cấu trúc cũ

**Interfaces:**
- Consumes: `JavisNavMap`, `JavisUiKit.tabs`.
- Produces: `window.JavisShell`:
  - `sections(): Section[]`, `openSection(id: string): boolean`, `setAction(pageId: string, html: string): void` (nút chính ở đầu nhóm), `relocate(): void`
  - Kho Alpine `nav` giữ `active`, `go(id)`, `unread`, `collapsed`, `toggleCollapsed`, `settingsTab`, `i18nTick`; thêm `section`, `tab`
  - Tab gần nhất của nhóm: `localStorage["javis_section_tab.<section>"]`

- [ ] **Step 1: Viết test đỏ**

```js
check("deep link lights section and tab", after(go("learn")) === "knowledge/learn");
check("menu click opens the last tab used", (go("share"), go("chat"), click("knowledge"), active()) === "share");
check("a saved tab that can no longer open falls back", clickWithSaved("knowledge", "gone") === "files");
check("voice group opens a section", (JavisNav.openGroup("nang_luc"), nav.section) === "team");
check("unread dot on section and tab", dots({ workspace: true }).join() === "section:team,tab:workspace");
check("chat and today have no heading", !heading("chat") && !heading("today"));
check("a one-tab section draws no tab row", !tabRow("work"));
check("workflow tab opens workspace in workflow mode", openTab("workspace:workflow") === "workspace|workflow");
```

- [ ] **Step 2:** `python tests/run.py app_shell -v`. Expected: đỏ.
- [ ] **Step 3:** Vẽ menu trái rộng 232px và đầu nhóm theo bản mẫu. `navigateTo` vẫn là đường duy nhất đổi trang. Với `home`, đầu nhóm nằm trên khoang não và `#cview` vẫn ẩn như hiện nay; mở `home` rồi quay lại `files` không được tải lại trình duyệt.
- [ ] **Step 4:** Trang Nâng cao là một danh sách dẫn tới 5 trang trong `ADVANCED`, mỗi dòng có tên và một câu mô tả lấy từ `page.<id>.sub`. Trang con có link quay lại danh sách.
- [ ] **Step 5:** Bỏ tiêu đề riêng của Nhiệm vụ, Chatbot, Công cụ. Nút chính của chúng đưa lên bằng `setAction`.
- [ ] **Step 6:** Sửa `test_no_page_heading.js` theo luật mới: cho phép đúng một dòng tên nhóm trong khung, cấm thân trang vẽ lại tên tab. Cập nhật luật ở `docs/quy-uoc-dev.md` và `docs/dev/design-style.md` kèm ngày 2027-01-01.
- [ ] **Step 7:** `python tests/run.py --js --jobs 4`. Expected: không đỏ mới. Ghi vào mô tả PR từng test đã sửa và lý do.
- [ ] **Step 8: Commit** `feat: the new menu and section tabs`

### Task 7: Thanh dưới trên điện thoại

**Files:**
- Modify: `dashboard/app-shell.js`, `dashboard/app-shell.css`, `dashboard/index.html`, `dashboard/mobile-chat.js` (bỏ ngăn kéo), `dashboard/install-nudge.js` (bỏ `nav-open`)
- Test: `tests/js/test_phone_bar.js`; thay `test_ngan_keo_mobile_ket_cung.js` bằng kiểm tra tương đương cho tấm "Thêm"

**Interfaces:**
- Produces: `JavisShell.phoneItems(sections): {bar: Section[], more: Section[]}`

- [ ] **Step 1: Viết test đỏ**

```js
check("owner bar", P(owner).bar.map(s => s.id).join() === "today,chat,work,customers");
check("the rest is in More", P(owner).more.map(s => s.id).join() === "team,knowledge,settings");
check("plugin section goes to More", P(withPlugin("viec")).more.some(s => s.id === "ext:x"));
check("four or fewer sections: no More", P(member).more.length === 0 && P(member).bar.length === 2);
check("back closes the More sheet first", backWithSheetOpen() === "sheet closed, page kept");
check("bar hides while the keyboard is open", barHidden({ keyboard: true }) === true);
```

- [ ] **Step 2:** Chạy `python tests/run.py phone_bar -v`. Expected: đỏ.
- [ ] **Step 3:** Viết. Dùng lại cách `mobile-chat.js` đang nhận biết bàn phím và `--app-h`. Chừa `env(safe-area-inset-bottom)`. Ô chat và nút nổi nằm trên thanh dưới.
- [ ] **Step 4:** Chạy lại và `python tests/run.py mobile -v`. Expected: xanh.
- [ ] **Step 5:** Chụp 390px với nhãn plugin dài 40 ký tự: không cuộn ngang, nhãn cắt bằng dấu ba chấm.
- [ ] **Step 6: Commit** `feat: a bottom bar on phones`

### Task 8: Ctrl K

**Files:**
- Create: `dashboard/go-to.js`, `dashboard/page-aliases.json`, `tests/js/test_go_to.js`, `tests/python/test_page_aliases.py`
- Modify: `dashboard/index.html`, `dashboard/app-shell.css`, `server/ui_targets.py` và `dashboard/ui-actions.js` (nguồn bí danh)

**Interfaces:**
- Consumes: `JavisShell.sections()`, `nav.go(id)`.
- Produces: `window.JavisGoTo`: `open()`, `close()`, `match(query: string, pages: {id, label, section, aliases: string[]}[]): Page[]`. Bí danh nằm trong `dashboard/page-aliases.json`; `server/ui_targets.py` đọc cùng tệp đó, nên chỉ có một bảng.

- [ ] **Step 1: Viết test đỏ**

```js
check("no accents needed", ids(G.match("ung dung", pages))[0] === "mcp");
check("old name works", ids(G.match("trợ lý", pages)).includes("workspace"));
check("label match ranks above alias match", ids(G.match("công việc", pages))[0] === "tasks");
check("pages the account cannot open are absent", !ids(G.match("models", memberPages)).includes("models"));
check("Ctrl K in the chat box opens it, Esc returns focus there", focusAfterEsc === "chatInput");
```

```python
# các test đang nhắc tới ui_targets (git grep -l ui_targets tests) phải xanh nguyên, không sửa; thêm tests/python/test_page_aliases.py:
check("the alias file is the one table", ui_targets.ALIASES == json.loads(alias_file.read_text("utf-8")))
```

- [ ] **Step 2:** `python tests/run.py go_to -v`. Expected: đỏ.
- [ ] **Step 3:** Viết hộp tìm theo bản mẫu (`.pal`): mũi tên lên xuống, Enter, Esc, bấm ra ngoài để đóng, `role="dialog"`. Chuyển `ALIASES` sang JSON mà không đổi một cặp nào. Kiểm rằng tệp JSON có trong gói cài và ảnh Docker.
- [ ] **Step 4:** `python tests/run.py go_to -v`, `python tests/run.py page_aliases -v`, và từng test nhắc tới `ui_targets`. Expected: xanh.
- [ ] **Step 5: Commit** `feat: find a page with Ctrl K`

### Task 9: Dời những thứ trên thanh cũ

**Files:**
- Modify: `dashboard/index.html`, `dashboard/app-shell.js`, `dashboard/app-shell.css`, `dashboard/status-line.js`, `dashboard/background-strip.js`, `dashboard/notifications.js`, `dashboard/console-settings.js`
- Test: `tests/js/test_shell_relocated.js`

**Interfaces:**
- Consumes: các nút đang có `#graphSource`, `#notificationTrigger`, `#soundToggle`, `#themeToggle`, `#installAppBtn`, `#railLang`, `#railVersion`.
- Produces: `JavisShell.openUserMenu(anchor)`. Các phần tử trên giữ nguyên id và được dời chỗ, không nhân bản, nên handler cũ vẫn chạy.

- [ ] **Step 1: Viết test đỏ**

```js
for (const id of ["graphSource", "notificationTrigger", "soundToggle", "themeToggle", "installAppBtn", "railLang", "railVersion"])
  check("exactly one #" + id, (HTML.match(new RegExp('id="' + id + '"', "g")) || []).length === 1);
check("hud-top is gone", !/class="hud-top"/.test(HTML));
check("unread notices show on the avatar", avatarDot({ unread: 3 }) === true && avatarDot({ unread: 0 }) === false);
check("brain picker moves between phone and desktop", brainParent(390) === "phone-top" && brainParent(1440) === "side");
check("background work strip is not shown on pages", stripVisible("files") === false);
```

- [ ] **Step 2:** Chạy `python tests/run.py shell_relocated -v`. Expected: đỏ.
- [ ] **Step 3:** Dời theo bảng ở mục 4 của thiết kế. Lịch sắp tới và thông báo mới dùng `JavisUiKit.toast`. Khoang tên người dùng của chủ máy hiện tên và ảnh tài khoản. Dải việc nền trong khung chat (`chat-viec.js`) không đổi.
- [ ] **Step 4:** `python tests/run.py --js --jobs 4`. Expected: không đỏ mới.
- [ ] **Step 5: Commit** `refactor: move the top bar into the menu`

### Task 10: Một dải cảnh báo AI

**Files:**
- Modify: `dashboard/console.js` (`refreshEngineBanner`, `drawEngineBanner`), `dashboard/app-shell.css`, `dashboard/model-picker.js` (chấm trạng thái), `dashboard/status-line.js`
- Test: `tests/js/test_ai_banner.js`

**Interfaces:**
- Produces: sự kiện `javis:ai-health` với `detail = {down: boolean, engine: string, message: string}`; `window.JavisAiHealth.down(): boolean`.

- [ ] **Step 1: Viết test đỏ**

```js
check("one banner, no close button", count(".ai-banner") === 1 && !q(".ai-banner [data-close]"));
check("its button opens the AI tab", clickBanner() === "models");
check("gone when health returns", afterHealthy() === 0);
check("member never asks", calls(member).length === 0);
check("no green dot", dot({ down: false }) === null);
check("red dot with words", dot({ down: true }).text === t("cs.ai_not_connected"));
check("the matching notice is not floated while the banner shows", floated({ source: "connect", down: true }) === false);
check("the notice stays in the inbox", inboxHas("connect") === true);
```

- [ ] **Step 2:** Chạy `python tests/run.py ai_banner -v`. Expected: đỏ.
- [ ] **Step 3:** Viết. Giữ nhịp hỏi và nguồn `/connect/health` đang có.
- [ ] **Step 4:** Chạy lại cùng `python tests/run.py connect -v`. Expected: xanh.
- [ ] **Step 5: Commit** `fix: one warning when the AI is not connected`

**Trước khi mở PR 3:** chạy bản tạm, mở đủ 22 trang bằng menu, bằng `#p=<id>` và bằng Ctrl K, với cả chủ máy và một tài khoản thành viên. Chụp 390, 1024, 1440px, sáng và tối. Không có lỗi trong console trình duyệt.

---

## PR 4: trang Hôm nay

### Task 11: Trang Hôm nay

**Files:**
- Create: `dashboard/today-model.js`, `dashboard/today.js`, `dashboard/today.css`, `tests/js/test_today_model.js`, `tests/js/test_today_page.js`
- Modify: `dashboard/console.js` (`RAIL_ITEMS`, `ICON`, `renderPage`), `dashboard/index.html` (nhóm `today` trong `javis-lazy`), `server/ui_targets.py`, `dashboard/ui-actions.js`, `dashboard/page-aliases.json`

**Interfaces:**
- Consumes: `GET /attention` (Task 4), `JavisTaskModel` (Task 2), `JavisAskActions` (Task 3), `JavisAgentJobs.askHtml`, `JavisUiKit`, `JavisAiHealth` (Task 10).
- Produces:
  - `JavisTodayModel.build({attention, tasks, mine, errors, now}): {headline: {kind: "count"|"clear"|"unknown"|"loading", n}, need: Item[], schedule: Row[], running: Row[], done: Row[], boardOff: number, errors}`
  - `JavisTodayModel.isNewUser({aiDown, sessions, tasks}): boolean`
  - `JavisTodayModel.fixTarget(incident): {page: string, hash?: string}`
  - `JavisToday.mount(el)`, `unmount()`

`fixTarget` xét theo thứ tự: nội dung nhắc tới model, Claude, Codex, Grok, quota hay API key của AI thì `models`; nhắc tới kết nối, token hay phiên đăng nhập hết hạn thì `mcp`; còn lại theo nguồn: `webhook` tới `webhooks`, `workflow` tới `workspace`, `kanban` tới `#task=k:<ref>`, `reminder` tới `#task=r:<ref>`, `loop` tới `tasks`.

- [ ] **Step 1: Viết test đỏ cho mô hình**

```js
check("attention failed: never says clear", T.build({ ...b, attention: null, errors: { attention: "x" } }).headline.kind === "unknown");
check("partly failed: never says clear", T.build({ ...b, attention: { items: [], count: 0, errors: [{ source: "loops" }] } }).headline.kind === "unknown");
check("no items and no error: clear", T.build({ ...b, attention: { items: [], count: 0, errors: [] } }).headline.kind === "clear");
check("count comes from attention", T.build({ ...b, attention: three }).headline.n === 3);
check("a loop of every 5 minutes shows once", T.build(fiveMinuteLoop).schedule.filter(r => r.ref === "x").length === 1);
check("untimed own tasks come last", T.build(mixed).schedule.at(-1).time === "");
check("done: 24 hours, five at most, newest first", T.build(eightDone).done.length === 5);
check("steps only when real", T.build(running).running[0].steps === null);
check("new user without AI", T.isNewUser({ aiDown: true, sessions: 9, tasks: 9 }) === true);
check("quiet but used brain is not new", T.isNewUser({ aiDown: false, sessions: 3, tasks: 0 }) === false);
check("expired connection", T.fixTarget({ source: "reminder", ref: "1", message: "Google Calendar token expired" }).page === "mcp");
check("AI key", T.fixTarget({ source: "loop", ref: "x", message: "Claude not logged in" }).page === "models");
```

- [ ] **Step 2: Viết test đỏ cho trang**

```js
check("late answer of the old brain is dropped", screenAfterSwitch().brain === "B" && !screenAfterSwitch().text.includes("việc của A"));
check("refresh keeps the draft and the caret", afterRefresh().value === "đang gõ" && afterRefresh().caret === 4 && afterRefresh().focused);
check("one solid button", count(".today .uk-btn-main") === 1);
check("no undo after approve", !afterApprove().html.includes("data-undo"));
check("a decided card becomes one result line", afterApprove().card === "line");
check("unsupported kinds open the right place", button({ source: "workflow", ask: null }).label === t("today.open_to_decide"));
check("incident has fix and mark handled", labels(incident).length === 2 && resolvePost === "/incidents/resolve");
check("give work opens a new chat with the same words, no Kanban job", sent().join() === "new-chat,Tóm tắt email" && kanbanPosts === 0);
check("calendar not connected: one invitation line", text().includes(t("today.connect_calendar")));
```

- [ ] **Step 3:** `python tests/run.py today -v`. Expected: đỏ.
- [ ] **Step 4:** Viết `today-model.js`, rồi `today.js` và `today.css` theo bản mẫu và mục 5 của thiết kế. Mở cuộc trò chuyện mới dùng hàm có sẵn của `app.js` và `sessions-ui.js`. Làm mới theo nhịp của `schedulePoll` trong `tasks.js` (5 giây khi có việc chạy, 30 giây khi không), dừng khi tab trình duyệt ẩn, làm mới ngay khi có `javis:agent-jobs-changed`.
- [ ] **Step 5:** Thêm `today` vào `PAGES` ở cả ba nơi, kèm bí danh `hom nay`, `today`, `tong quan`. `trang chu` vẫn mở `home`.
- [ ] **Step 6:** `python tests/run.py today -v`, `python tests/run.py ui_ -v`. Expected: xanh.
- [ ] **Step 7:** Chụp 390, 1024, 1440px, sáng và tối, ở bốn tình huống: 50 việc, trống, một nguồn lỗi, người mới. Có một việc tên 120 ký tự không dấu cách. Không cuộn ngang.
- [ ] **Step 8: Commit** `feat: the Today page`

### Task 12: Con số trên menu, trang mở đầu, linh vật

**Files:**
- Modify: `dashboard/app-shell.js` (số ở Hôm nay), `dashboard/console.js` (`khoiPhucTrang`, `navigateTo`), `server/main.py` (`_settings_set`, mục `general`)
- Test: `tests/js/test_start_page.js`, `tests/js/test_attention_badge.js`, `tests/python/test_pet_default_new_install.py`

**Interfaces:**
- Produces: `window.JavisAttention`: `count(): number | null`, `refresh(): Promise<void>`, `set(answer): void`. Trang Hôm nay gọi `set` với câu trả lời nó vừa đọc, nên không hỏi hai lần và hai con số luôn bằng nhau. Trang đang xem nhớ ở `sessionStorage["javis_page"]`.

- [ ] **Step 1: Viết test đỏ**

```js
check("new visit opens Today", start({ session: null, hash: "" }) === "today");
check("reload stays", start({ session: "files", hash: "" }) === "files");
check("a deep link wins", start({ session: "files", hash: "#p=models" }) === "models");
check("member opens Chat", start({ member: true, session: null, hash: "" }) === "chat");
check("badge equals the page", badge() === headlineCount());
check("unknown count shows no number", badge({ errors: [{ source: "loops" }], count: 0 }) === null);
check("no call while the tab is hidden", callsWhileHidden === 0);
check("one call a minute away from Today", callsIn(180) === 3);
```

```python
check("new install starts without the mascot", after_first_setup()["dashboard"]["pet"]["enabled"] is False)
check("finishing setup again keeps the owner's choice", after_second_setup(enabled=True)["dashboard"]["pet"]["enabled"] is True)
check("an old install that never chose keeps it", "pet" not in existing_install_after_update()["dashboard"])
```

- [ ] **Step 2:** `python tests/run.py start_page -v`, `python tests/run.py attention_badge -v`, `python tests/run.py pet_default -v`. Expected: đỏ.
- [ ] **Step 3:** Viết. Đặt linh vật tắt đúng lúc `setup_done` chuyển từ sai sang đúng và chưa có lựa chọn `pet`. Truyền `hasToday: true` cho `JavisNavMap.build`.
- [ ] **Step 4:** `python tests/run.py --js --jobs 4` và ba lệnh trên. Expected: không đỏ mới.
- [ ] **Step 5:** Cập nhật `docs/01-bat-dau-thiet-lap.md` và `docs/21-viec-kanban.md` (tiếng Việt, và bản `docs/en/` tương ứng) cho menu mới và trang Hôm nay. Rà các tài liệu khác còn chỉ đường theo nhóm cũ bằng `grep -rnE "Năng lực|Kết nối >|Bộ não >|Hệ thống >" docs`, và các câu chỉ đường tương tự trong `dashboard/i18n/*.json`.
- [ ] **Step 6: Commit** `feat: open on Today and count what waits`

**Trước khi mở PR 4:** chạy lại lượt thử của PR 3, thêm: duyệt, trả lời, yêu cầu sửa một việc thật trên brain mẫu rồi xem tab Công việc của cộng sự và trang Nhiệm vụ có đổi theo không.

## Sau kế hoạch này

Con số Cần bạn ở chip của trang Công việc, cột lọc mới và khung ngoài của Trò chuyện thuộc bước 5. Cho tới lúc đó trang Nhiệm vụ còn đếm theo cách cũ, nên con số ở đó có thể khác Hôm nay.

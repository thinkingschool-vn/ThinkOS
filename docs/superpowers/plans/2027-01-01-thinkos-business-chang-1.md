# ThinkOS Business, chặng 1: kế hoạch làm

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chủ mời được người vào ThinkOS, cấp đúng phần họ được dùng, và lượt AI của họ dừng khi chạm trần chi tiêu.

**Architecture:** Lõi nhận bốn sửa nhỏ: đo phí từng vòng, trần chi tiêu, giới hạn model, việc nền biết chờ. Plugin đi kèm `thinkos-business` giữ người, team, quyền và trả lời câu hỏi của `access.py`. Trang Nhân viên là trang riêng của plugin dưới `/ext/thinkos-business/`.

**Tech Stack:** Python 3.10+, FastAPI/Starlette, JavaScript thuần, test bằng `tests/run.py`. Không thêm thư viện.

**Spec:** [2027-01-01-thinkos-business-chang-1-design.md](../specs/2027-01-01-thinkos-business-chang-1-design.md)

## Global Constraints

- Không tìm, đọc hay chép gói `javis.business`. Chỉ dùng mã trong repo này.
- Mọi trường hợp không chắc về quyền là "không".
- Plugin tắt, hoặc nhà cấp quyền không khai loại câu hỏi mới: hành vi y như hôm nay. Lượt của Chủ không đổi.
- Plugin `enabled: false` sẵn. Trần chung mặc định **1.0** USD mỗi ngày, ngày tính theo `localefmt.now()`.
- Không sửa mã Rust.
- Tên, chú thích và test mới bằng tiếng Anh. Chữ cho người dùng có cả tiếng Việt và tiếng Anh. Không dùng ký tự gạch ngang dài (U+2014).
- Không ghi khóa, token, link mời vào log, câu trả lời API hay thông báo lỗi. Ngoại lệ duy nhất: link mời trả một lần cho người vừa tạo.
- Test theo khuôn có sẵn: một tệp `tests/python/test_*.py` tự chạy, `check(name, cond)`, `JAVIS_STATE_DIR` tạm. Chạy: `python tests/run.py <từ khóa>`, đạt khi in `ALL OK` và thoát mã 0. Trên Windows đặt `PYTHONUTF8=1`.
- Mỗi PR một nhánh từ `main` mới nhất, có một tệp `changelog.d/<slug>.md`, không tự gộp. PR quá khoảng 400 dòng thay đổi thì tách theo task.
- Route mới của lõi phải khai trong `server/route_access.json`.

## Review Focus

1. **Một người mở hai cuộc chat cùng lúc:** hai lượt cộng chung một tổng, lượt sau dừng theo phần lượt trước đã tiêu. (Task 2)
2. **Máy chạy qua nửa đêm:** tổng về 0 mà không cần khởi động lại; vòng ghi sau 0 giờ tính cho ngày mới. (Task 2)
3. **Hai tab cùng sửa quyền:** tab lưu sau nhận báo dữ liệu đã đổi, không ghi đè lặng lẽ. (Task 6, 8)
4. **Chủ xóa khóa API rồi thêm lại:** quyền cũ không sống lại; nhân viên nhận câu nhờ Chủ cấp, không phải lỗi kỹ thuật. (Task 7)
5. **Người bị gỡ khỏi mọi team:** vẫn đăng nhập, chỉ còn bộ não công ty, bộ não riêng và quyền riêng; lượt kế tiếp đã theo quyền mới. (Task 7)

## Bản đồ tệp

| Tệp | Việc |
|---|---|
| `server/round_meter.py` (mới) | Chỗ cắm để vòng gọi model báo phí từng vòng và nhận lệnh dừng |
| `server/account_spend.py` (mới) | Tổng đã tiêu hôm nay, câu từ chối, báo 80% |
| `server/access.py`, `plugin_api.py` | Loại câu hỏi `model_limit` |
| `server/member_models.py` | Cấu hình model chỉ gồm model được cấp |
| `server/engine.py`, `usage_store.py`, `main.py` | Gọi các phần trên |
| `server/reminders.py`, `self_improve.py`, `tasks.py`, `task_store.py`, `account_background.py` | Chờ hạn mức thay vì tạm dừng |
| `system/plugins/thinkos-business/store.py` | Đọc ghi dữ liệu, bản lưu |
| `.../grants.py` | Hợp quyền, hàm thuần |
| `.../provider.py` | Trả lời câu hỏi của lõi |
| `.../people.py` | Mời, khóa, cho nghỉ, team, kiểm ai được làm gì |
| `.../routes.py`, `plugin.py`, `plugin.yaml` | Route HTTP, đăng ký |
| `.../page.html`, `page.js`, `page.css`, `ai.js` | Giao diện |

Plugin nhập tệp cạnh nhau bằng `from . import store` (lõi đã đặt `submodule_search_locations`).

---

# PR 1: Trần chi tiêu trong lõi

Nhánh `feat/account-spend`.

### Task 1: Đo phí từng vòng

**Files:**
- Create: `server/round_meter.py`
- Modify: `server/engine.py` (`_cc_tool_loop` quanh 2815, 2883, 2965; `anthropic_chat_with_mcp` quanh 3593, 3687)
- Test: `tests/python/test_round_meter.py`

**Interfaces:**
- Produces:
  - `round_meter.bind(fn: Callable[[int, int], str]) -> Token`, `round_meter.reset(token) -> None`, `round_meter.active() -> bool`
  - `round_meter.note(tokens_in: int, tokens_out: int) -> str`: gọi `fn`, trả câu lý do nếu phải dừng, `""` nếu đi tiếp. `fn` ném lỗi thì trả câu chung "Chưa kiểm được hạn mức." (dừng).
  - Sự kiện engine mới `{"type": "spend_stop", "content": <lý do>}`

- [ ] **Step 1: Viết test đỏ.** Dùng cách giả máy chủ như `tests/python/test_engine_cache.py`. Ba vòng, mỗi vòng `100/10` token, hai vòng đầu gọi công cụ. Chạy mỗi ca cho **cả hai** vòng lặp (`openai_chat_with_mcp`, `anthropic_chat_with_mcp`):

```python
# no meter bound: as today
check("one usage event with the whole turn", usages == [(300, 30)])
# meter that never stops
check("the meter hears every round", heard == [(100, 10)] * 3)
check("nothing is reported twice", usages == [])
# meter that stops at the 2nd round
check("stops before that round's tools run", tools_called == ["t1"])
check("says why, and never asks the model again", kinds[-1] == "spend_stop" and requests == 2)
# meter that stops at the last round (no tool call in it)
check("a finished answer is still given", texts == ["done"] and "spend_stop" not in kinds)
# a meter is bound and the Rust engine is on
check("a metered turn stays in Python", opened_lines == [])
```

- [ ] **Step 2: Chạy, thấy đỏ.** `python tests/run.py round_meter` → `ModuleNotFoundError: round_meter`
- [ ] **Step 3: Viết `round_meter.py`** bằng `contextvars.ContextVar`, mặc định `None`.
- [ ] **Step 4: Sửa hai vòng lặp.** Khi `active()`: phí của vòng đi vào `note()` thay vì cộng vào `usage_in/usage_out`. Có lý do dừng **và** vòng đó có gọi công cụ: phát chữ vòng đó đã có, phát `spend_stop`, `return` trước khi chạy công cụ. Lần thử lại rỗng của Ollama (2883) cũng đi qua `note()`. Điều kiện `thinkos_line.available("engine")` thêm `and not round_meter.active()`.
- [ ] **Step 5: Chạy.** `python tests/run.py round_meter`, rồi `engine_cache`, `api_stream_vong`, `anthropic_thinking_binding`, `groq_provider`: tất cả `ALL OK`.
- [ ] **Step 6: Commit** `feat: an API turn can report what each model round used`

### Task 2: Tổng đã tiêu của từng người

**Files:**
- Create: `server/account_spend.py`
- Modify: `server/usage_store.py` (`record`, ngay sau `_append_event` ở nhánh thường)
- Test: `tests/python/test_account_spend.py`

**Interfaces:**
- Consumes: `access.spend_limit(who)`, `access.spend_verdict(limit, spent)`, `account_activity.usage_for(ids, days=1)`
- Produces:
  - `account_spend.spent_today(user_id: str) -> float`
  - `account_spend.add(user_id: str, usd: float) -> None` (an toàn nhiều luồng; `owner` và mã rỗng bỏ qua)
  - `account_spend.capped(user_id: str) -> bool`: nhà cấp quyền có khai `spend` và người này có trần
  - `account_spend.unpriced(provider: str, model: str) -> bool`: thuộc `PER_TOKEN_PROVIDERS` và `cost_or_none(model, 1, 1, prices)` là `None`
  - `account_spend.refusal(user_id: str, provider: str = "", model: str = "") -> str`: `""` là được chạy
  - `account_spend.set_notifier(fn: Callable[[str, str, str], None])`: `fn(user_id, title, text)`

- [ ] **Step 1: Viết test đỏ.** Nhà cấp quyền giả trả trần `1.0` cho `an`, `True` cho `binh`:

```python
check("under the limit runs", spend.refusal("an") == "")
spend.add("an", 0.8)
check("80% is told once", notices == [("an", 1)])           # a second add below 1.0 adds no notice
spend.add("an", 0.2)
check("at the limit stops", "hết hạn mức hôm nay" in spend.refusal("an"))
check("no limit never stops", spend.refusal("binh") == "")
check("the owner never stops", spend.refusal("owner") == "")
check("rebuilt from the file after a restart", abs(fresh.spent_today("an") - 1.0) < 1e-6)
check("a new day starts at zero without a restart", at_next_day(lambda: spend.spent_today("an")) == 0.0)
check("two turns at once share one total", run_in_threads(50, 0.01) == 0.5)
check("unpriced model refused with a limit", "no-such-model" in spend.refusal("an2", "openrouter", "no-such-model"))
check("unpriced model allowed without one", spend.refusal("binh", "openrouter", "no-such-model") == "")
check("a plan card is not unpriced", not spend.unpriced("anthropic-cli", "opus"))
check("a provider without 'spend' changes nothing", no_spend_kind(lambda: spend.refusal("an")) == "")
check("a provider that raises stops", raising(lambda: spend.refusal("an")) != "")
check("record() feeds the total", recorded_turn_cost == spend.spent_today("chi"))
```

- [ ] **Step 2: Chạy, thấy đỏ.** `python tests/run.py account_spend`
- [ ] **Step 3: Viết module.** Một dict `{user_id: (day, usd)}` sau một khóa. Lần hỏi đầu trong ngày của mỗi người dựng lại bằng `usage_for`, sau đó chỉ cộng. Câu từ chối đúng nguyên văn:
  - vi: `Bạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng.`
  - en: `You have used up today's limit. It opens again at midnight, or ask the owner to raise it.`
  - model không giá, vi: `Model {model} chưa có trong bảng giá nên không tính được hạn mức. Chọn model khác hoặc nhờ chủ máy.`
- [ ] **Step 4: Nối `usage_store.record`:** sau khi ghi sự kiện, `account_spend.add(who().get("user"), cost)` với `cost` đã quy đổi; gói cá nhân cộng 0. Lỗi ở đây không làm hỏng lượt ghi.
- [ ] **Step 5: Chạy** `account_spend`, `access_kinds`: `ALL OK`. **Commit** `feat: count what an account spends today`

### Task 3: Hỏi trần ở ba đường chạy

**Files:**
- Modify: `server/main.py` (`_member_message` sau `_member_engine`; `_member_channel_turn` cùng chỗ; `_member_answer`; `_account_background_stream`), `server/account_background.py` (`AccountEngine`)
- Test: `tests/python/test_account_spend_turns.py`

**Interfaces:**
- Consumes: Task 1, Task 2
- Produces: `AccountEngine.spend_stopped: bool`, `True` khi lượt bị dừng hoặc từ chối vì trần. Hàm trong `main.py`: `_member_meter(uid, prov, model) -> Optional[Token]` (gắn `round_meter` khi `capped(uid)`).

- [ ] **Step 1: Viết test đỏ** theo khuôn `test_member_chat.py` với engine giả:

```python
check("dashboard: refused before the message is stored", reply["type"] == "error" and stored == [])
check("channel: the reason is the answer", answer.startswith("Bạn đã dùng hết hạn mức"))
check("background: nothing reaches the model", model_calls == 0 and engine.spend_stopped)
check("stopped between rounds keeps the text and says why",
      saved == "Đang xem số liệu.\n\nBạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng.")
check("Stop after two rounds still counts both", abs(spent - 2 * ROUND_USD) < 1e-9)
check("a whole turn is counted once", abs(spent_full - 3 * ROUND_USD) < 1e-9)
check("an account with no limit gets no meter", meters == [])
```

- [ ] **Step 2: Chạy, thấy đỏ.**
- [ ] **Step 3: Nối mã.** Hàm của meter gọi `usage_store.record(prov, actual_model or api_model, tin, tout)` rồi trả `account_spend.refusal(uid)`. Gắn sau `turn_context.bind`, gỡ trong `finally`. Hai nơi đọc sự kiện nhận thêm `spend_stop`: nối câu lý do sau phần chữ, cách một dòng trống. `account_spend.set_notifier` nối vào `invite_delivery.notify_account(..., level="important")`.
- [ ] **Step 4: Chạy** `account_spend`, `member_chat`, `account_background`, `ai_accounts`: `ALL OK`.
- [ ] **Step 5: Commit** `feat: an account's turns stop at its daily limit`, thêm `changelog.d/account-spend.md`, mở PR 1. PR này cần rà bảo mật độc lập.

---

# PR 2: Model cứng, việc nền chờ, bảo vệ dữ liệu quyền

Nhánh `feat/account-limits`, sau PR 1. Trước khi bắt đầu, xem các PR #41, #43, #44 (nhịp việc nền bằng Rust) đã vào `main` chưa. Chúng sửa cùng `reminders.py` và `self_improve.py`. Nếu đã vào và Rust giữ nhịp, test ở Task 5 phải chạy thêm với nhịp đó.

### Task 4: Danh sách model là giới hạn cứng

**Files:**
- Modify: `server/access.py`, `server/plugin_api.py`, `tests/python/plugin_api_contract.json`, `server/member_models.py`, `server/main.py` (`_member_engine`, `_member_answer` chỗ `_bot_xem_ho`, `_member_models_view`)
- Test: `tests/python/test_model_limit.py`

**Interfaces:**
- Produces:
  - `access.model_limited(who) -> bool`: loại khai mới `"model_limit"`, câu hỏi `{"need": "member", "kind": "model_limit"}`. Không khai: `False`. Chủ: `False`. Nhà cấp quyền ném lỗi: `True`.
  - `member_models.limited(m: dict, allowed: Callable[[str, str], bool], first_of: Callable[[str], str]) -> Optional[dict]`: bản sao `m` chỉ còn thẻ có model được cấp, giữ thứ tự; `None` khi không còn thẻ nào.

- [ ] **Step 1: Viết test đỏ:**

```python
check("the install's model is replaced by the first granted one", picked == ("openrouter", "cheap/model"))
check("a card with nothing granted is passed over", picked_2[0] == "deepseek")
check("the fallback card keeps to the list", fallback == ("deepseek", "deepseek-chat"))
check("nothing granted: refused, ask the owner", "nhờ chủ máy" in why.lower())
check("background work keeps to the list", background_pick == ("openrouter", "cheap/model"))
check("no other model describes pictures for them", vision_helper_calls == 0)
check("provider without model_limit: as today", legacy_pick == INSTALL_DEFAULT)
check("m is not changed", m == m_before)
```

- [ ] **Step 2: Chạy, thấy đỏ.**
- [ ] **Step 3: Viết mã.** `_member_engine` áp `limited()` trước `_chat_provider`, rồi **hỏi lại** `access.model_allowed(uid, prov, api_model)` trên lựa chọn cuối; không được thì từ chối. Câu từ chối dùng lại câu "chưa được cấp bộ não này" ở `_member_model_refusal`. Trang Models của nhân viên không hiện model mặc định khi nó ngoài danh sách.
- [ ] **Step 4: Chạy** `model_limit`, `member_models`, `access_kinds`, `plugin_api`: `ALL OK`. **Commit** `feat: a permission provider can hold an account to its granted models`

### Task 5: Việc nền chờ hạn mức

**Files:**
- Modify: `server/account_background.py`, `server/tasks.py` (`_account_hold_reason`, chỗ xử lý lượt hỏng), `server/task_store.py`, `server/reminders.py` (`_fire`), `server/self_improve.py` (`run_cycle`, `_finish`)
- Test: `tests/python/test_account_spend_background.py`

**Interfaces:**
- Consumes: `account_spend.refusal`, `AccountEngine.spend_stopped`
- Produces: `account_background.spend_wait(user_id) -> str`; `TaskStore.wait_again(task_id, worker_id, reason) -> Optional[dict]` đưa việc đang chạy về `ready`, không tính một lần hỏng.

- [ ] **Step 1: Viết test đỏ:**

```python
check("board job waits, then starts by itself", (held, later) == ("ready", "running"))
check("board job stopped mid-run waits again, no failure counted", (row["status"], failures) == ("ready", 0))
check("loop skips the round and stays on", state["auto_paused_reason"] == "" and state["fail_streak"] == 0)
check("loop stopped mid-run is not a failure", state_2["fail_streak"] == 0)
check("loop runs at its next time once there is money", rounds_next_day == 1)
check("repeating reminder moves to its next time, still pending", rem["status"] == "pending" and rem["due_at"] > now)
check("one-off AI reminder waits, then fires once", (rem_2["status"], fired_next_day) == ("pending", 1))
check("text-only reminder is still sent", sent == ["Họp lúc 9 giờ"])
check("a locked account is still paused, as today", rem_3["status"] == "paused")
check("nothing ran as the owner", owner_engine_calls == 0)
```

- [ ] **Step 2: Chạy, thấy đỏ.**
- [ ] **Step 3: Viết mã.** Kiểm trần **sau** `hold_reason` (khóa vẫn thắng). Nhắc hẹn lặp dời bằng `_next_regular`. Việc lặp ghi `last_run` là lúc này, `last_status` là "Chờ hạn mức". Nhắc hẹn một lần giữ nguyên `pending`.
- [ ] **Step 4: Chạy** `account_spend`, `account_background`, `account_pause`, `reminder`, `loop`: `ALL OK`. **Commit** `feat: background work of an account waits for its limit`

### Task 6: Kho dữ liệu của plugin và hai rào của lõi

**Files:**
- Create: `system/plugins/thinkos-business/plugin.yaml`, `plugin.py` (chỉ `register` rỗng), `store.py`
- Modify: `server/secret_guard.py` (`_ALWAYS`), `.gitignore`, `.dockerignore`, `server/plugins_host.py` (`describe`), `dashboard/console.js` (`toggle`, `setRemoved`), `dashboard/i18n/vi.json`, `en.json`
- Test: `tests/python/test_business_store.py`, `tests/js/test_plugin_off_confirm.js`

**Interfaces:**
- Produces, trong `store.py`:
  - Tệp `ctx.data_dir / ".business_people.json"`, bản lưu `.business_people.json.1` tới `.5`
  - `class Store(path: Path)` với `read() -> dict` (ảnh chụp bất biến trong bộ nhớ, đọc lại khi tệp đổi), `healthy() -> bool`, `change(edit: Callable[[dict], dict], rev: Optional[int] = None) -> dict`
  - `class Conflict(Exception)`, `class Unreadable(Exception)`
  - Khuôn dữ liệu như mục 11 của đặc tả, thêm `"rev": int` tăng một mỗi lần ghi
  - `describe()` của mỗi plugin có `holds_accounts: bool`: đang là nhà cấp quyền và `accounts.count() > 0`

- [ ] **Step 1: Viết test đỏ:**

```python
check("empty store", s.read() == {"version": 1, "rev": 0, "default_spend_usd": 1.0, "company_brain": "", "people": {}, "teams": {}})
check("a stale rev is refused and nothing is written", raises(Conflict) and s.read()["rev"] == 3)
check("five copies, newest first", copies == [7, 6, 5, 4, 3])
check("a broken file is never written over", raises(Unreadable) and path.read_bytes() == BROKEN)
check("a crash while writing leaves the old file", s2.read()["rev"] == 3)
check("the caller cannot change the snapshot", s.read()["people"] == {})
check("engines are kept away", secret_guard.check_text("cat plugin-data/thinkos-business/.business_people.json") != "")
```

JS: `toggle` và `setRemoved` với `holds_accounts: true` mở hộp xác nhận, chỉ gọi mạng sau khi bấm; `false` thì gọi ngay như cũ. Chữ: "Tắt {ten}? {n} tài khoản sẽ không đăng nhập được cho tới khi bật lại. Không mất dữ liệu."

- [ ] **Step 2: Chạy, thấy đỏ.** `python tests/run.py business_store` và `python tests/run.py plugin_off`
- [ ] **Step 3: Viết mã.** Ghi bằng `private_files.staged_bytes` như `accounts._write`.
- [ ] **Step 4: Chạy** thêm `ignore_files`, `plugin_menu`: `ALL OK`. **Commit** `feat: the store of ThinkOS Business, kept away from the engines`, mở PR 2.

---

# PR 3: Nhà cấp quyền

Nhánh `feat/business-provider`.

### Task 7: Hợp quyền và trả lời câu hỏi

**Files:**
- Create: `system/plugins/thinkos-business/grants.py`, `provider.py`, `tests/python/_business.py`
- Modify: `plugin.py`
- Test: `tests/python/test_business_grants.py`, `tests/python/test_business_provider.py`

**Interfaces:**
- Consumes: `store.Store`, `access.model_limited`
- Produces:
  - `grants.effective(data: dict, user_id: str) -> Effective`, dataclass đóng băng: `role: str`, `teams: tuple`, `brains: dict[str, str]`, `connections: dict[str, str]`, `ai_accounts: frozenset[tuple[str, str, float]]`, `models: dict[str, Optional[frozenset]]` (`None` là mọi model), `background: str`, `channels: frozenset`, `spend_usd: Optional[float]` (`None` là không giới hạn)
  - `grants.sources(data, user_id) -> dict`: mỗi quyền đến từ `"person"` hay mã team nào
  - `provider.make(store, accounts) -> Callable[[dict], object]`
  - `provider.KINDS = ["background", "spend", "agent", "ai_account", "model_limit"]`
  - `_business.py`: `boot(owner=True) -> SimpleNamespace` dựng thư mục tạm, bật plugin qua `plugins.json`, trả `main`, `access`, `accounts`, `store`, `client(user_id)`

Quy tắc hợp: bậc lấy cao nhất (`view < edit`, `readonly < safe < full`, `"" < reminder < loop`). Model: tài khoản AI được cấp mà nơi cấp không ghi danh sách cho thẻ đó thì là mọi model; nhiều nơi cấp thì lấy hợp, và "mọi model" thắng. Trần: trần riêng của người; không có thì trần cao nhất của các team **có đặt**; không có thì trần chung. Tài khoản AI người đó tự đăng nhập: mọi model của thẻ đó.

- [ ] **Step 1: Viết test đỏ cho `effective`:** hai team khác bậc; gỡ một team; trần riêng thấp hơn trần team vẫn thắng; `"unlimited"` ở một team thắng; `since` khác thì `Effective` rỗng; người không thuộc team nào còn đúng quyền riêng.
- [ ] **Step 2: Viết test đỏ cho nhà cấp quyền.** Bảng `CASES = [(who, question, want)]` phủ **mọi dòng** của bảng mục 6 trong đặc tả, với `quan-ly`, `thanh-vien`, `bi-khoa`, `nguoi-la`. Hỏi qua các hàm thật của `access` (`brain_allowed`, `connection_level`, ...). Thêm:

```python
check("company brain: read, never write", access.brain_allowed("tv", "Cong-ty") and not access.brain_writable("tv", "Cong-ty"))
check("a key removed and added again is not granted", not access.ai_account_allowed("tv", "use", provider="openrouter", account="main", holder="owner", added_at=NEW))
check("Antigravity is never shared or added", not any(antigravity_answers))
check("someone else's own plan is refused", not access.ai_account_allowed("tv", "use", provider="anthropic-cli", account="acc_1", holder="quan-ly", added_at=T))
check("out of every team: only own grants at the next question", brains_after == {"Cong-ty"})
check("a broken store refuses everybody", not any(ask_all(CASES)))
check("a question never seen before is no", ask({"need": "member", "kind": "new-kind", "user_id": "tv"}) is not True)
check("a grant on a deleted brain is gone for a new one of that name", not access.brain_allowed("tv", "Shop"))
```


- [ ] **Step 3: Chạy, thấy đỏ.** `python tests/run.py business`
- [ ] **Step 4: Viết mã.** Nhà cấp quyền chỉ đọc ảnh chụp trong bộ nhớ, không chạm đĩa hay mạng ở mỗi câu hỏi. `register` gọi `register_permission_provider`, `on_brain_deleted` (gỡ quyền và `company_brain`), `on_ai_account(added, removed)` (`added` không tự chia sẻ gì; `removed` gỡ quyền trỏ tới nó). Lõi không báo khi xóa kết nối: quyền trỏ tới mã kết nối không còn được gỡ ở lần đọc `api/state` kế tiếp (Task 8); tới lúc đó nó vô hại vì hub không có kết nối đó.
- [ ] **Step 5: Chạy** `business`, `access`, `ai_accounts`, `route_access`: `ALL OK`. **Commit** `feat: ThinkOS Business answers who may use what`, mở PR 3. PR này cần rà bảo mật độc lập.

---

# PR 4: Quản lý người

Nhánh `feat/business-people`.

### Task 8: Người, team và quyền

**Files:**
- Create: `system/plugins/thinkos-business/people.py`, `routes.py`
- Modify: `plugin.py`
- Test: `tests/python/test_business_people.py`

**Interfaces:**
- Consumes: Task 6, 7; `ctx.accounts()`, `ctx.create_invite`, `ctx.own_sub_brains()`, `ctx.invite_status`
- Produces: route dưới `/ext/thinkos-business/` (mã người, team nằm trong body hay query, vì lõi chỉ khớp đường chính xác). Mọi câu trả lời `{"ok": bool, "error"?: str, "rev"?: int, ...}`; lệnh ghi nhận `rev`, lệch thì 409.

| Route | Ai gọi được | Việc |
|---|---|---|
| `GET api/state` | Chủ, Quản lý | Người, team, quyền, nguồn quyền, đã tiêu hôm nay. Quản lý chỉ nhận team mình |
| `GET api/options` | Chủ | Bộ não, kết nối, tài khoản AI, model để chọn. Không có khóa |
| `POST api/setup` | Chủ | `{company_brain}` |
| `POST api/invite` | Chủ, Quản lý | `{id, name, role, teams}` → `{url_path, expires}` |
| `POST api/invite-again` | Chủ, Quản lý | `{id}`, chỉ người chưa từng vào |
| `POST api/reset-password` | Chủ | `{id}` → `{url_path, expires}` |
| `POST api/lock`, `api/unlock` | Chủ, Quản lý | `{id}` |
| `POST api/person` | Chủ | `{id, name?, role?, teams?, grants?, spend_usd?}` |
| `POST api/team`, `api/team-delete` | Chủ | `{id?, name, managers, grants, spend_usd}` |
| `POST api/settings` | Chủ | `{default_spend_usd}` |

- [ ] **Step 1: Viết test đỏ.** Gọi qua HTTP với phiên của từng vai trò:

```python
for route, body in OWNER_ONLY:                     # every owner-only row of the table
    check(f"{route}: manager refused", client("ql").post(route, json=body).status_code == 403)
    check(f"{route}: member refused", client("tv").post(route, json=body).status_code == 403)
check("no company brain: no invite", invite().json()["ok"] is False)
check("invite makes the account, the private brain and the link once", made == (True, "Cong-ty", 1))
check("a failed private brain leaves no account behind", accounts.get("moi") is None)
check("manager invites into own team only, as a member only", codes == [200, 403, 403])
check("manager cannot lock someone who is also in another team", lock_shared == 403)
check("manager cannot lock a manager or the owner", lock_up == [403, 403])
check("new link for someone who never came in, after lock and unlock too", again == 200)
check("no link for someone who came in, after an owner's reset too", again_joined == 403)
check("a stale rev is refused", client("owner").post(PERSON, json={**body, "rev": 1}).status_code == 409)
check("unknown brain, connection, level, role, negative or NaN limit: 400", set(bad) == {400})
check("a grant on a deleted connection is dropped", "gone-id" not in state["teams"]["kd"]["grants"]["connections"])
check("the answer never holds a key", SECRET not in everything_returned)
check("each change leaves one security line without the link", lines == EXPECTED and "/invite#" not in str(lines))
```

- [ ] **Step 2: Chạy, thấy đỏ.**
- [ ] **Step 3: Viết mã.** `people.py` kiểm quyền bằng vai trò của người gọi (`identity.of(request)`), không dựa vào giao diện. `joined` đặt `True` khi `accounts.get(id)["has_password"]`, kiểm ở mỗi lần đọc danh sách và **ngay trước** khi khóa, đặt lại mật khẩu hay tạo link; không bao giờ về `False`. Thứ tự mời: tạo tài khoản, ghi hồ sơ, tạo bộ não riêng, tạo link; lỗi thì gỡ ngược lại. Hồ sơ ghi trước link để người mới không có lúc nào thiếu hồ sơ.
- [ ] **Step 4: Chạy** `business`, `invites`, `accounts`: `ALL OK`. **Commit** `feat: invite people and manage teams`

### Task 9: Cho nghỉ

**Files:**
- Modify: `people.py`, `routes.py`
- Test: `tests/python/test_business_offboard.py`

**Interfaces:**
- Consumes: `ctx.owned_items(id)`, `ctx.hand_over(id, "")`, `ctx.ai_accounts()`, `ctx.remove_ai_account(provider, account)`, `accounts.remove(id)`
- Produces: `GET api/owned?id=`; `POST api/offboard {id}` → `{"ok": bool, "done": [bước], "left": {loại: [tên]}}`, chỉ Chủ

- [ ] **Step 1: Viết test đỏ:**

```python
check("order", steps == ["lock", "hand_over", "ai_accounts", "remove"])
check("everything is the owner's and nothing runs", all_owner and loops_off and reminders_paused)
check("something left: stops, still locked, account kept", left == {"tasks": ["Báo cáo tuần"]} and not removed)
check("pressed again it goes on", second["ok"] and accounts.get("tv") is None)
check("the private brain stays, the owner's only", folder.is_dir() and not access.brain_allowed("ql", folder.name))
check("the same id again gets nothing old", grants_of_new == EMPTY)
```

- [ ] **Step 2: Chạy, thấy đỏ.**
- [ ] **Step 3: Viết mã.** Chạy trong luồng phụ. `errors`, `skipped` hay `pending` khác rỗng thì dừng trước bước gỡ tài khoản AI.
- [ ] **Step 4: Chạy** `business`, `handover`: `ALL OK`. **Commit** `feat: a person leaves and their work goes to the owner`, mở PR 4. PR này cần rà bảo mật độc lập.

---

# PR 5: Giao diện và tài liệu

Nhánh `feat/business-page`. Dùng skill `tks-brand` và theo `docs/dev/design-style.md`.

### Task 10: Trang Nhân viên

**Files:**
- Create: `page.html`, `page.js`, `page.css` trong plugin; `tests/js/test_business_page.js`
- Modify: `plugin.yaml` (`page: ""`, `menu: {label: staff, icon: users, unlocks: staff}`, `strings` vi và en), `routes.py` (phục vụ ba tệp, danh sách tên cố định)

**Interfaces:**
- Consumes: route ở Task 8, 9; `POST /brains/new` của lõi để tạo bộ não công ty
- Produces: hàm thuần xuất cho node: `money(v, limit, lang)`, `inviteUrl(origin, urlPath)`, `isLocalOrigin(origin)`, `grantRows(person, options)`, `stateOf(person)`

- [ ] **Step 1: Viết test đỏ:**

```js
check("limit text", () => assert.equal(P.money(0.42, 2, "vi"), "0,42 / 2 USD"));
check("no limit", () => assert.equal(P.money(0.42, null, "vi"), "0,42 USD, không giới hạn"));
check("a local address is warned about", () => assert.ok(P.isLocalOrigin("http://127.0.0.1:7787")));
check("states", () => assert.deepEqual(PEOPLE.map(P.stateOf), ["active", "invited", "expired", "capped", "locked"]));
check("where a grant comes from", () => assert.equal(P.grantRows(AN, OPT)[0].from, "Kinh doanh"));
check("names go in as text", () => assert.ok(!/innerHTML/.test(source)));
check("every word has vi and en", () => assert.deepEqual(missingWords, []));
```

- [ ] **Step 2: Chạy, thấy đỏ.** `python tests/run.py business_page`
- [ ] **Step 3: Viết trang** theo mục 9 của đặc tả: bước chọn bộ não công ty, ba tab, mời, trang một người (nút Xem chat mở `/view-as?id=<mã>`, chỉ hiện với Chủ), trang một team, cài đặt. Ba hộp bắt buộc có chữ:
  - cấp bộ não: "Người này sẽ đọc được mọi ghi chú và trí nhớ trong bộ não {ten}."
  - chia sẻ gói cá nhân: "Nhiều người dùng chung một gói cá nhân nằm ngoài cách dùng thông thường của nhà cung cấp. Tài khoản có thể bị khóa."
  - trần: "Trần chỉ tính tiền API. Lượt chạy bằng gói cá nhân không bị chặn."
- [ ] **Step 4: Chạy** `business_page`, `plugin_menu`, `locked_slots`: `ALL OK`. **Commit** `feat: the Staff page`

### Task 11: Trang Models và trang nhận lời mời

**Files:**
- Create: `ai.js` trong plugin; `tests/js/test_business_ai.js`
- Modify: `routes.py` (`GET ai.js`, `GET api/ai`: mọi người có hồ sơ), `dashboard/set-password.js`, `dashboard/i18n/vi.json`, `en.json`, `tests/js/test_set_password.js`

**Interfaces:**
- Consumes: khuôn `window.JBAI` trong `dashboard/ai-share-slot.js`
- Produces: `window.JBAI = {load, accounts, decorate, decorateStaff}`; `load()` trả `{supported: true, own_accounts: true, may_add: ["anthropic-cli", "openai-oauth", "grok-cli"], accounts: [...]}`. Nhân viên chỉ nhận tài khoản mình được dùng; Chủ nhận thêm tên người đang dùng.

- [ ] **Step 1: Viết test đỏ:** `decorate` ghi ai đang dùng và dẫn sang trang Nhân viên; `decorateStaff` không có nút chia sẻ; `may_add` không có `antigravity-cli`; `GET api/ai` của Thành viên không có tài khoản của người khác. Trang nhận lời mời ở chế độ `invite` có câu: "Chủ máy có thể xem các cuộc chat và bộ não riêng của bạn. Khi chủ xem chat, bạn được báo, tối đa một lần mỗi giờ."; chế độ `change` không có câu này.
- [ ] **Step 2: Chạy, thấy đỏ.** `python tests/run.py business_ai`, `python tests/run.py set_password`
- [ ] **Step 3: Viết mã, chạy lại:** `ALL OK`. **Commit** `feat: who uses each AI account, and what an invited person is told`

### Task 12: Tài liệu và thử thật

**Files:**
- Create: `docs/39-thinkos-business.md`, `docs/en/39-thinkos-business.md`, `changelog.d/thinkos-business.md`
- Modify: `docs/README.md`, `docs/20-plugins.md` (bảng plugin), `docs/quy-uoc-dev.md` (loại `model_limit`, chờ hạn mức)

- [ ] **Step 1: Viết hướng dẫn:** bật plugin, bộ não công ty, mời, cấp quyền, trần, dùng gói cá nhân, cho nghỉ, và điều kiện để người ở máy khác vào được (tên miền, HTTPS).
- [ ] **Step 2: Thử trên trình duyệt** với thư mục dữ liệu tạm và engine giả, ở 375px và 1440px, sáng và tối. Chụp màn hình từng bước: Chủ bật plugin, chọn bộ não công ty, mời một người; người đó mở link ở cửa sổ khác, đặt mật khẩu, chat; không thấy bộ não của Chủ; chạm trần 0,01 USD; Chủ khóa và phiên kia bị đẩy ra; Chủ cho nghỉ.
- [ ] **Step 3: Chạy cả bộ trên CI** (Run workflow, cả bộ Python). Plugin tắt thì không có test cũ nào đổi kết quả.
- [ ] **Step 4: Commit** `docs: how to use ThinkOS Business`, mở PR 5 kèm ảnh chụp.

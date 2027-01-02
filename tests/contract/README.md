# Test hợp đồng (hộp đen)

Bộ test này nói chuyện với máy chủ ThinkOS **chỉ qua HTTP và WebSocket**. Hôm nay nó ghi lại hành vi thật của máy chủ
Python (bản 0.817.0). Sau này nó chấm máy chủ Rust bằng đúng những câu hỏi đó.

Không test nào nạp mô-đun trong `server/`, trừ hai chỗ: `golden/generate.py`, vì việc của nó là chụp dữ liệu do mã Python ghi
ra, và phép so vòng lặp công cụ (`engine_runner.py`), chạy trong tiến trình riêng.

## Chạy với máy chủ Python

```
pip install -r requirements.txt pytest
python -m pytest tests/contract
```

Test tự mở máy chủ ở một cổng trống, chờ sẵn sàng, rồi luôn tắt cả cây tiến trình và xoá thư mục tạm. Cả bộ mất ba đến
bốn phút (gồm tám lần khởi động máy chủ).

`tests/run.py` **không** chạy thư mục này: nó chỉ quét `tests/python/test_*.py` và `tests/js/`. Muốn chạy trong CI thì thêm
một bước riêng với lệnh ở trên.

## Chạy với máy chủ Rust

**Cách 1, nên dùng: để test tự mở máy chủ.** `{port}` được thay bằng số cổng. Cách này chạy đủ mọi test, kể cả lần cài
đầu tiên và dữ liệu mẫu.

```
THINKOS_CONTRACT_SERVER_CMD="target/release/thinkos --port {port}" python -m pytest tests/contract
```

Dùng đường dẫn tuyệt đối tới file chạy: máy chủ được mở trong một thư mục tạm, không phải trong repo. Nó nhận cùng các
biến môi trường như bản Python: `JAVIS_STATE_DIR`, `BRAINS_DIR`, `JAVIS_HOST`, `JAVIS_PORT`, `JAVIS_FILES_ROOT=brain`... (danh
sách đủ ở `build_env` trong `harness.py`). Máy chủ được coi là sẵn sàng khi `GET /health` trả 200.

**Cách 2: trỏ vào máy chủ đang chạy.** Test sẽ không mở hay tắt gì.

```
THINKOS_CONTRACT_BASE_URL=http://127.0.0.1:7777 python -m pytest tests/contract
```

> **Đừng trỏ vào máy đang dùng thật.** Test tạo và xoá brain, hội thoại, tệp, và ghi đè khoá OpenRouter trong Cài đặt.
> Địa chỉ không phải máy này sẽ bị từ chối, trừ khi đặt `THINKOS_CONTRACT_ALLOW_REMOTE=1`.

| Biến | Dùng khi |
|---|---|
| `THINKOS_CONTRACT_USERNAME`, `THINKOS_CONTRACT_PASSWORD` | Máy chủ ở cách 2 đã có tài khoản. Máy chủ mới thì test tự tạo tài khoản với mật khẩu ngẫu nhiên. |
| `THINKOS_CONTRACT_HUB_TOKEN` | Cách 2, muốn kiểm cả ca `/hub/mcp` nhận đúng token. |
| `THINKOS_CONTRACT_READY_TIMEOUT` | Máy chậm: số giây chờ máy chủ sẵn sàng (mặc định 180). |

Ở cách 2, máy chủ phải chạy với `JAVIS_FILES_ROOT=brain`, nếu không các test đi ra ngoài brain sẽ đỏ: bản chạy tại máy mặc
định cho chủ máy duyệt cả ổ đĩa. Test nào cần thư mục dữ liệu hay cần máy chủ mới tinh thì tự bỏ qua và nói lý do. Chạy đi
chạy lại nhiều lần trong 15 phút trên cùng một máy chủ có thể chạm ngưỡng chống dò mật khẩu.

## Đọc kết quả

- **passed**: giống máy chủ Python.
- **failed**: khác. Hoặc máy chủ mới sai, hoặc hợp đồng cần sửa có chủ ý.
- **xfailed / xpassed**: các lỗi đã biết, đánh dấu `known_issue`. Test khẳng định cách làm **an toàn**, nên bản Python trượt
  (xfailed) và bản làm đúng sẽ đậu (xpassed). Rust phải ra **xpassed** ở nhóm này, đừng chép lại lỗi:
  `python -m pytest tests/contract -m known_issue`.

## Có gì trong thư mục

| Tệp | Nội dung |
|---|---|
| `test_first_run.py` | Máy chưa có tài khoản, tạo tài khoản chủ |
| `test_sign_in.py` | Đăng nhập, đăng xuất, cờ cookie, khoá khi sai mật khẩu nhiều lần |
| `test_request_guards.py` | Chặn khi chưa đăng nhập, chặn trang khác gọi vào, Host méo, 5 WebSocket, token của hub |
| `test_proxy_boundary.py` | Ai được coi là "trên máy này": người gọi từ `127.0.0.2`, header chuyển tiếp và các cách giấu nó, Host lạ, đường dẫn lạ; máy chưa có mật khẩu nhìn từ mạng; giả header `x-thinkos-*`; khoá theo địa chỉ; cổng Python bên trong |
| `test_two_factor.py` | Xác thực 2 lớp: bật, đăng nhập, mã dùng một lần, mã khôi phục, đổi mật khẩu, tắt (máy chủ riêng) |
| `test_streaming.py` | Câu trả lời về từng mẩu, người gọi ngắt giữa chừng, `/batch`, tải lên 20 MB, WebSocket đóng theo phiên |
| `bridge_forgery.py`, `process_ports.py` | Dựng header giả của cầu nối; tìm cổng mà một cây tiến trình đang mở |
| `test_health_and_version.py` | `/health`, phiên bản, chặn bot |
| `test_settings.py` | Ghi và đọc Cài đặt, khoá bí mật không bao giờ đi ra |
| `test_sessions_brains_files.py` | Hội thoại, brain, tệp |
| `test_path_traversal.py` | Không đường dẫn nào ra khỏi brain |
| `test_static_files.py` | Tệp tĩnh và header cache |
| `test_route_surface.py`, `route_inventory.json` | Danh sách mọi route |
| `test_golden_data.py`, `golden/` | Dữ liệu mẫu do Python ghi |
| `test_read_parity.py` | Các route đọc chuyển sang Rust: so từng câu trả lời với Python, đọc thấy ngay thứ vừa ghi, đọc trong lúc ghi, quay lại Python |
| `parity.py`, `parity_requests.py`, `parity_data.py` | Cách so, danh sách yêu cầu, dữ liệu có ca khó của tệp trên |
| `test_engine_parity.py` | Vòng lặp công cụ trong Rust so với `engine.py`: gần 300 ca có tên và các lượt ngẫu nhiên; kèm các bản cố ý làm sai để chắc phép so bắt được lỗi |
| `engine_parity.py` | Chạy phép so đó từ dòng lệnh: nhiều lượt ngẫu nhiên hơn, hoặc một ca theo tên |
| `engine_cases.py`, `engine_named_cases.py`, `engine_hard_cases.py`, `engine_random_cases.py` | Dữ liệu của các lượt; `engine_hard_cases.py`: JSON khó, proxy, TLS, câu trả lời nén, yêu cầu rất dài |
| `tls_front.py` | TLS và proxy `CONNECT` trước nhà cung cấp giả, chứng chỉ tạo lúc chạy |
| `engine_runner.py`, `engine_compare.py`, `engine_line.py`, `engine_variants.py` | Chạy một lượt và ghi lại; so; nối tới Rust; các bản làm sai |
| `standstill.py`, `test_standstill.py` | Lượt so đứng yên 3 phút thì tự dừng, in ngăn xếp của mọi luồng và mọi tác vụ đang chờ |
| `loop_sockets.py` | Trên Windows, `asyncio.run` có thể đứng mãi khi cặp cổng nó chọn vừa dùng xong; tệp này làm việc đó không bị treo |
| `test_chat_turn.py`, `chat_world.py` | Lượt chat thật qua `/ws`: có công cụ, mức quyền, đóng trang, dừng, hai tab, chen lời, đứt mạng, máy chủ chết giữa lượt |
| `test_mcp_sessions.py`, `mcp_sessions.py`, `mcp_servers_that_wait.py` | Phiên MCP của Python và của Rust chạy cùng kịch bản: dừng, gọi song song, số lớn, máy chủ im lặng, đóng giữa lời gọi, tiến trình tự thoát, lần xét quyền cuối |
| `fake_provider.py`, `fake_mcp.py`, `fake_stdio_mcp.py`, `test_fakes.py` | Nhà cung cấp AI giả, máy chủ MCP giả (HTTP và stdio), và test của chúng |
| `test_cli_process.py`, `cli_player.py` | Tiến trình `claude`, `codex` do Rust giữ: so với Python, việc nền, dừng, máy chủ chết |
| `test_cli_turn.py` | Lượt chat qua `/ws` với `claude` giả. Đặt `THINKOS_RUST_ENGINE=api,mcp,process` để Rust giữ tiến trình |
| `fake_cli.py`, `fake_claude.py`, `fake_codex.py` | `claude` và `codex` giả |
| `test_background_work.py`, `background_plays.py`, `background_pairs.py` | Việc nền: nhắc hẹn, script, vòng lặp chạy thật; giết máy chủ giữa chừng, hai máy chủ cùng lúc, tệp hỏng, đúng giờ |
| `background_world.py`, `background_jobs.py`, `background_evidence.py` | Máy chủ với các việc tới hạn trong vài giây; bộ việc; đếm báo cáo, lượt AI, lời gọi công cụ, và so hai máy chủ |
| `background_crash.py` | Bộ giết máy chủ, chạy được từ dòng lệnh |
| `test_background_kanban.py`, `background_kanban.py`, `background_kanban_job.py` | Việc Kanban trong Cổng 5: cắt ở từng bước, hai máy chủ cùng lúc, và vài lần cắt ngẫu nhiên trong mỗi lần chạy |
| `background_turns.py`, `gentle_stop.py` | Chuyện xảy ra giữa chừng: kết nối đóng, tệp viết tay hoặc ghi dở, tạm dừng rồi chạy tiếp, làm lại vòng lặp cũ, máy chủ được yêu cầu tắt |
| `background_switch.py` | Công tắc `WAVE_5_MERGED`: hành vi mới của Đợt 5 là tuỳ chọn hay bắt buộc |
| `server_hooks/` | Chạy bên trong tiến trình Python của máy chủ: nhịp nhanh, đứng yên ở một thời điểm, các lỗi cố ý |
| `test_background_tools.py` | Test của chính các công cụ trên |
| `bench_reads.py` | Đo tốc độ các route đọc, không phải test |

### Người gọi không phải máy này

`127.0.0.2` cũng là máy này nhưng luật của máy chủ chỉ nhận `127.0.0.1` và `::1`, nên gọi từ đó là đóng vai người ngoài mạng
mà không cần máy thứ hai. macOS không có sẵn địa chỉ này: các test đó tự bỏ qua.

Header `Connection` nêu tên một header cần giữ (`Connection: X-Forwarded-For`): Python bỏ qua, Rust trả 400. Test nhận cả
hai, miễn là người gọi không được coi là máy này. Test về cổng Python bên trong chỉ chạy khi `THINKOS_CONTRACT_SERVER_CMD`
mở máy chủ Rust (nhận ra nhờ `GET /healthz`).

### Danh sách route

`route_inventory.json` sinh từ `tests/python/route_table.json`. Mỗi route có phương thức, đường dẫn và lớp quyền đo được khi
gọi **không đăng nhập**: `sign_in` (bị chặn), `public` (có trả lời), `not_probed` (chưa bao giờ gọi). Chỉ GET an toàn và bắt tay
WebSocket được gọi. POST, PUT, DELETE, PATCH, HEAD và hai GET có tác dụng phụ (`/workflows/run`, `/workflows/resume`) không
bao giờ được gọi. `public` không có nghĩa là hở: nhiều route tự kiểm chữ ký hay mã riêng.

Khi cố ý đổi route: cập nhật `route_table.json` như thường lệ, rồi chạy `python tests/contract/route_inventory.py`.

### So sánh các route đọc

`test_read_parity.py` mở Python một mình, hỏi khoảng 1.800 câu, tắt, trả thư mục trạng thái về như cũ, mở máy chủ của
`THINKOS_CONTRACT_SERVER_CMD` **ở đúng đường dẫn đó** rồi hỏi lại. Phải giống mã, thân sau khi giải nén và mọi header, trừ
`date`, `server`, `server-timing`, `content-length`. Giá trị `etag` được phép khác, nhưng `If-None-Match` phải ra cùng kết quả.
Không đặt biến thì phần so được bỏ qua, các test còn lại chạy với Python.

- Test không biết câu nào do Rust tự trả, câu nào Rust chuyển cho Python. Muốn biết thì xem tốc độ bằng `bench_reads.py`.
- Đổi danh sách yêu cầu hay dữ liệu xong thì so Python với chính nó trước, để chắc phép so ổn định:
  `THINKOS_CONTRACT_SERVER_CMD="python -m uvicorn main:app --app-dir <repo>/server --host 127.0.0.1 --port {port}"`.
- Python trả 500 ở vài câu (số quá 64 bit, `NaN` trong JSON đã lưu, byte 0 trong đường dẫn). Đó là hành vi hôm nay, được so
  như mọi câu khác, không phải điều mong muốn.

```
THINKOS_CONTRACT_SERVER_CMD="..." python tests/contract/bench_reads.py    # bản release, máy đang rảnh
```

### So sánh vòng lặp công cụ

`test_engine_parity.py` cho Python chạy từng lượt với nhà cung cấp giả, rồi cho Rust chạy đúng lượt đó, và so: sự kiện, từng
yêu cầu gửi đi, từng lời gọi công cụ, thứ tự của chúng, điều được nhớ sau lượt, số đo token, phần tiết kiệm, thời gian chờ trước khi gửi lại.
Không đặt `THINKOS_CONTRACT_SERVER_CMD` thì so Python với chính nó.

```
python tests/contract/engine_parity.py                                          # Python với chính nó
python tests/contract/engine_parity.py --with variants                          # bản làm sai phải bị bắt
THINKOS_CONTRACT_SERVER_CMD="..." python tests/contract/engine_parity.py --with rust --random 2000 --seed 7
... --only "random 7/123"                                                       # chạy lại một ca
```

| Biến | Dùng khi |
|---|---|
| `THINKOS_PARITY_RANDOM`, `THINKOS_PARITY_SEED` | Số lượt ngẫu nhiên và hạt giống khi chạy bằng pytest (mặc định 60 và 1) |
| `THINKOS_RUST_ENGINE` | Chuyển tới máy chủ Rust. `0`: các test cần Rust tự chạy vòng lặp được bỏ qua |
| `THINKOS_TEST_PAUSE_SCALE` | Rust phải nhân mọi khoảng chờ với số này, ví dụ `0.05`. Thiếu thì Rust chờ đủ giây, test vẫn đúng nhưng chậm hơn |

- Riêng `engine_runner.py` và `engine_variants.py` có nạp mô-đun trong `server/`, trong một tiến trình con với môi trường của
  `build_env`. Khi `engine.py` đổi dòng mà một bản làm sai dựa vào, test báo rõ cần viết lại bản đó.
- `engine_line.py` mở máy chủ Rust thật với một phần Python giả chỉ để nhận khoá và cổng của đường nối. Mỗi lượt phải đi qua
  đường nối, nếu không là lỗi: tránh trường hợp Python lặng lẽ tự làm và mọi thứ trông như giống hệt.
- Khác có chủ ý: `KNOWN` trong `engine_compare.py`. Surrogate lẻ được coi bằng U+FFFD. Lỗi mạng chỉ so loại lỗi, không so chữ
  của thư viện HTTP.
- Trên Windows, lượt chạy dài tự chậm lại vì hệ điều hành giữ cổng của kết nối đã đóng trong hai phút.

### Việc nền

`test_background_work.py` tạo việc qua đúng các route của dashboard, rồi nhìn từ ngoài: chuông, khung chat, yêu cầu tới AI giả,
lời gọi MCP giả, `reminders.json`, `loop-state.json`. Các máy chủ chạy song song, cả tệp mất khoảng hai phút trên máy 32 luồng.

```
python -m pytest tests/contract/test_background_work.py
python tests/contract/background_crash.py --runs 50 --seed 7                     # giết ở thời điểm ngẫu nhiên
python tests/contract/background_kanban.py --runs 50 --seed 7                    # như trên, với việc Kanban
THINKOS_CRASH_RUNS=200 THINKOS_CRASH_SEED=7 python -m pytest tests/contract/test_background_work.py -k random
```

- **Công tắc.** `WAVE_5_MERGED = False`: test của hành vi mới vẫn chạy nhưng được phép trượt (xfail), test cần kết nối `clock`
  được bỏ qua nếu máy chủ chưa có. Người gộp phần cuối của Đợt 5 đổi thành `True`; từ đó thiếu gì cũng là đỏ. Thử trước bằng
  `THINKOS_WAVE_5=1`.
- **Nhịp nhanh.** `server_hooks/sitecustomize.py` được Python tự nạp nhờ `PYTHONPATH`, cả khi Rust mở Python. Nó đổi nhịp 30 giây
  của `_scheduler_loop` thành 0,3 giây. Nhịp 5 giây của Rust giữ nguyên. Test đúng giờ dùng nhịp thật.
- **Thời điểm.** Máy chủ đứng yên trước hoặc sau khi ghi một tệp, hoặc ở một khung của kết nối `clock`, rồi mới bị giết: cả
  hai, chỉ Python, hoặc chỉ Rust.
- **Lỗi cố ý.** `broken_server.py` có 15 lỗi, mỗi lỗi chỉ đụng một brain. Test phải nhận ra cả 15.
- **Windows.** Khi chương trình khác (test, phần mềm diệt virus) đang đọc một tệp, lần ghi tệp đó bị từ chối. Máy chủ tự thử
  lại khoảng một giây (`server/replace_file.py`). `inside_server.py` không thử hộ máy chủ, chỉ thử lại với bản sao của chính
  nó, và test đọc bản sao đó.

### Dữ liệu mẫu

`golden/` do `golden/generate.py` sinh ra, mọi khoá và mật khẩu trong đó đều là giả:

- `state/settings.golden.json` và `state/secret_key.txt`: cài đặt có trường mã hoá Fernet (`enc:`) và khoá dùng một lần để mở. Tên tệp khác tên thật vì repo cấm theo dõi `settings.json` và `conversations.db`; `golden_data.install` đặt lại tên đúng.
- `state/conversations.golden.db`: `conversations.db` với hội thoại tiếng Việt kèm chỉ mục tìm kiếm FTS5.
- `brain/`: một brain nhỏ, có tên tệp tiếng Việt, một tệp xuống dòng kiểu Windows.
- `expected.json`: thứ phải đọc ra được, gồm mẫu mã hoá, mã băm từng tệp, và câu trả lời HTTP của máy chủ Python.

```
python tests/contract/golden/generate.py --check   # dữ liệu còn khớp với mã Python không
python tests/contract/golden/generate.py           # sinh lại, chỉ khi cố ý đổi định dạng
```

Ba điều bản Rust dễ làm khác mà dữ liệu này bắt được:

1. Tìm `tieng viet` **không** ra `tiếng Việt` gõ dựng sẵn, chỉ ra bản gõ tổ hợp (dấu rời). Ngược lại cũng vậy. Đây là cách
   FTS5 bỏ dấu, không phải ý muốn: muốn cải thiện thì làm có chủ ý và sửa `expected.json`.
2. Câu tìm không hợp cú pháp FTS5 (`50%`, `a-b`) chuyển sang tìm chuỗi thường, đoạn trích khi đó không có `>>>` `<<<`.
3. `status: off` trong YAML là `false`, nhưng `/workflows` trả chữ `"off"`.

## Chưa kiểm

- Terminal, giọng nói, trình duyệt: chỉ kiểm việc mở kết nối.
- Lượt chat: chỉ với nhà cung cấp tương thích OpenAI, MCP qua HTTP và stdio. Chưa kiểm ảnh trong câu hỏi, hết hạn mức giữa lượt,
  đổi bộ não, `claude`, `codex`, bot của khách và Telegram.
- Tài khoản phụ và quyền của họ (gồm trần tải lên cần `Content-Length`), API token hợp lệ, tắt mật khẩu, thu hồi từng
  thiết bị, 2 lớp khi mất `.secret_key`.
- Người gọi qua IPv6 (`::1`), và địa chỉ thật ngoài máy này.
- Mọi POST ngoài những cái test gọi đích danh. Danh sách route không cho biết POST nào mở công khai.
- Webhook và OAuth của các kênh, link chia sẻ, plugin, cửa hàng, Kanban, nhóm chat, sao lưu.
- Việc nền: lượt kiểm chứng của vòng lặp bị ném lỗi, giờ mùa hè, nhắc hẹn của tài khoản phụ, tin thoại, báo ra Telegram hay Zalo.
- Danh sách công cụ của `/hub/mcp`: chỉ kiểm token và lời chào.
- Các kho SQLite khác ngoài `conversations.db`.
- Chạy sau reverse proxy thật (chỉ giả header của nó), HTTPS, cookie `Secure`, máy chủ nghe ở `0.0.0.0`.

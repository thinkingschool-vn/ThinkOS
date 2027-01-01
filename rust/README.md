# Phần Rust của ThinkOS

Vỏ ngoài của máy chủ ThinkOS viết bằng Rust: nhận mọi kết nối, tự mở và trông tiến trình Python trong `server/`, rồi chuyển yêu cầu sang đó. Python vẫn làm toàn bộ nghiệp vụ và quyết định quyền. Cách cài mặc định vẫn chạy Python thẳng; từng phần sẽ được chuyển dần sang đây. Đặc tả: [dot-2-dac-ta.md](../docs/dev/rust/dot-2-dac-ta.md).

## Chuẩn bị

Cài [rustup](https://rustup.rs). Bộ công cụ được ghim ở `rust-toolchain.toml` (Rust 1.101.0, kèm rustfmt và clippy): lần đầu chạy `cargo` trong thư mục này, rustup tự tải đúng bản đó. Trên Windows cần thêm Visual Studio Build Tools (phần C++).

## Dựng và chạy

Mọi lệnh chạy trong thư mục `rust/`:

```bash
cargo build --workspace --locked
THINKOS_APP_ROOT=.. THINKOS_PORT=7788 cargo run -p thinkos-server
curl http://127.0.0.1:7788/healthz    # {"status":"ok","ready":true}
```

Máy chủ mở cổng trước, rồi chạy `server/thinkos_bridge.py`. Trong lúc Python chưa sẵn sàng, mọi đường trả 503 kèm `Retry-After: 1`, trừ `/healthz` (`ready` là `false`); trình duyệt mở một trang thì thấy trang chờ tự tải lại. Cứ mỗi phút nhật ký ghi một dòng rằng Python vẫn đang khởi động; sau 30 phút mà chưa sẵn sàng thì nó bị tắt và mở lại. Python tắt bất ngờ thì được mở lại sau 1, 2, 4, 8 giây. Quá 5 lần trong 5 phút, hoặc quá 5 lần mở liên tiếp mà chưa lần nào sẵn sàng, thì máy chủ thoát mã 1.

Python đã sẵn sàng thì máy chủ không bao giờ tự tắt nó, dù nó bận, quá tải hay im lặng bao lâu: không phân biệt chắc được bận với treo, và tắt nhầm thì mất việc đang làm. `server/accept_guard.py` giữ cho Python tiếp tục nhận kết nối; việc mở lại một Python treo thuộc về bộ canh bên ngoài, hỏi qua `/health`: tác vụ Windows, `docker/guard.py`, `watchdog.sh` trên Mac. Bản cài systemd chưa có bộ canh như vậy, giống khi chạy Python thẳng: `Restart=always` chỉ mở lại tiến trình đã kết thúc.

Python vừa kết thúc thì không yêu cầu nào đi tới cổng cũ nữa. Yêu cầu đang chờ kết nối nhận 503 ngay.

Khách bỏ đi khi Python chưa kịp nhận kết nối: kết nối đó được giữ cho tới khi biết Python đã nhận, rồi mới ngắt ngang, nên cổng của máy được trả lại ngay. Để biết, máy chủ mở một kết nối rồi đóng ngay (gõ cửa), tối đa 10 lần mỗi giây; chờ lâu thì nhật ký ghi mỗi phút một dòng. Chỉ những lần gõ này để lại cổng ở trạng thái chờ, khoảng 1200 cổng là nhiều nhất khi hệ điều hành giữ mỗi cổng hai phút. Cùng lúc mở tối đa 256 kết nối sang Python. Kết nối đang giữ vẫn tính vào số chỗ của khách đã mở nó, nên người bỏ đi nhiều chạm giới hạn của chính mình trước: một trình duyệt là 256. Đang giữ từ 3072 kết nối đã bỏ thì yêu cầu mới chờ. Chờ kết nối quá 5 giây, vì bất cứ lý do nào, thì trả 503.

Dừng bằng Ctrl+C. Máy chủ ngừng nhận, báo Python tắt êm, chờ tối đa 10 giây rồi mới buộc tắt.

| Biến | Tên cũ vẫn nhận | Mặc định |
|---|---|---|
| `THINKOS_HOST` | `JAVIS_HOST` | `127.0.0.1` (chỉ máy này truy cập được) |
| `THINKOS_PORT` | `JAVIS_PORT` | `7787` |
| `THINKOS_APP_ROOT` | | tìm `server/thinkos_bridge.py` từ thư mục hiện tại, rồi từ chỗ tệp chạy, đi ngược lên |
| `THINKOS_PYTHON` | | Python trong `.venv` của `THINKOS_APP_ROOT` |
| `THINKOS_RUST_READS` | | bật. `0` (hoặc `false`, `no`, `off`) để Python tự làm mọi việc đọc |
| `THINKOS_RUST_ENGINE` | | `api,mcp,jobs`. Danh sách phần mà Rust làm, chọn trong `api`, `mcp`, `process` (ba phần của lượt chat), `jobs` (đồng hồ của nhắc hẹn và vòng lặp); `0` để Python tự làm hết |
| `FORWARDED_ALLOW_IPS` | | `127.0.0.1`. Proxy nào được nói khách đến từ đâu, đọc giống uvicorn |
| `RUST_LOG` | | `info` |

Bốn biến đầu có cờ tương ứng: `--host`, `--port`, `--app-root`, `--python` (xem `--help`). Cờ thắng biến. `--version` in mã bản: 12 chữ tính từ mã nguồn Rust (`build_id.rs`), nên cùng mã nguồn thì cùng mã bản. Python nhận số tiến trình của máy chủ này qua `THINKOS_FRONT_PID`.

Trên Windows chương trình gói sẵn thư viện C. Thiết lập đó nằm ở `.cargo/config.toml`, mà cargo chỉ thấy khi **chạy trong thư mục `rust/`**, và biến `RUSTFLAGS` sẽ thay nó.

Tên mới được ưu tiên. Biến để trống coi như chưa đặt. Cổng mặc định trùng với bản Python, nên muốn chạy hai bản cùng lúc thì đặt `THINKOS_PORT` khác đi. Máy chủ này không đọc tệp `.env`.

## Giới hạn với người gọi

Các số nằm ở `limits.rs`, test ở `tests/limits.rs` và `tests/crowd.rs`. Giới hạn nào cũng chỉ đếm việc của người gọi: AI trả lời chậm, luồng sự kiện hay WebSocket im lặng hàng giờ không bao giờ bị cắt. Khách chậm chỉ bị cắt khi cần chỗ cho người khác.

| Giới hạn | Số | Vì sao đủ cho việc thật |
|---|---|---|
| Tệp mở của tiến trình | nâng lên 8192 (Unix) | Bằng `server/fd_limit.py` |
| Kết nối cùng lúc | (tệp mở - 512) / 2, tức 3840 | Mỗi khách có thể cần hai: của họ và sang Python |
| Kết nối từ một địa chỉ | một phần tư, tức 960 | Một văn phòng 100 người, mỗi người 9 kết nối |
| Yêu cầu đang chạy, gồm cả yêu cầu đã bỏ mà Python chưa nhận xong | 2048, một khách 256. Ít hơn khi hệ điều hành cho mở dưới 8192 tệp | Trình duyệt gửi tối đa 6 yêu cầu cùng lúc. Sau proxy thì đếm theo từng khách |
| WebSocket đang mở | một nửa số kết nối, tức 1920, một khách 1024 | Mỗi tab một cái, có chỗ riêng nên không lấy chỗ của yêu cầu. Khách nối thẳng thì gặp giới hạn 960 kết nối trước |
| Một địa chỉ gần (máy này, mạng riêng, 100.64/10) | ba phần tư mỗi loại: 2880 kết nối, 1536 yêu cầu, 1440 WebSocket | Cả văn phòng có thể đến từ một địa chỉ: proxy không gửi header, đường hầm, cổng mạng của Docker Desktop. Vẫn còn một phần tư cho người khác |
| Một mạng IPv6 /48 | 1920 kết nối, 1024 yêu cầu, 1440 WebSocket | Một chủ thuê bao có nhiều /64, mỗi /64 tính như một địa chỉ. Có nhà mạng chia một /48 cho nhiều thuê bao, nên cả mạng được tới một nửa số chỗ |
| Proxy có tên trong `FORWARDED_ALLOW_IPS`, Cloudflare | không giới hạn kết nối riêng | Khách sau đó được đếm từng người. Proxy ở địa chỉ gần thì theo dòng "địa chỉ gần" |
| Yêu cầu còn đang tải lên | một nửa số trên | Gửi xong thân là hết bị tính, nên chỉ đường truyền chậm mới chiếm lâu |
| Phần đầu yêu cầu | 64 KB, 512 header, 30 giây | Cookie và địa chỉ dài vẫn lọt. Quá nửa số kết nối đã dùng thì còn 5 giây, như uvicorn |
| Khách ngừng gửi hoặc ngừng nhận, khi còn chỗ | 1 giờ | Còn chỗ là khi mỗi loại (kết nối, yêu cầu, yêu cầu đang tải lên, WebSocket) chưa dùng tới một nửa, tính chung mọi người và tính riêng từng khách, từng mạng /48. Điện thoại khoá màn hình hay mất sóng vẫn tiếp tục được |
| Khách ngừng gửi thân, khi cần chỗ | 120 giây, trung bình từ 1 KB/giây | Chậm hơn mọi đường truyền thật. Ai chậm lâu nhất bị cắt trước, chỉ cắt đủ số cần. Một khách dùng tới nửa giới hạn của mình thì chỉ cắt trong nhóm khách đó |
| Khách ngừng nhận câu trả lời, khi cần chỗ | 300 giây, trung bình từ 1 KB/giây | Như trên. Chỉ tính lúc có dữ liệu chờ gửi |
| Gửi thêm khi chưa có câu trả lời | 64 KB | Trình duyệt và proxy không gửi gì thêm |
| Yêu cầu đã gửi đủ rồi ngắt | thêm 3 giây để tới Python | Chỉ với yêu cầu có thể thay đổi dữ liệu. `GET` thì dừng ngay |
| Dành cho kiểm tra sức khoẻ | 16 kết nối, 16 chỗ cho máy này; 16 và 16 cho mạng riêng, mỗi địa chỉ 4 | Chỉ hỏi được `/health` và `/healthz`, không qua proxy, mỗi kết nối một câu hỏi trong 5 giây. `/healthz` lúc nào cũng đóng kết nối sau khi trả lời |

Hết chỗ thì trả 503 kèm `Retry-After: 1` (trình duyệt mở một trang thì thấy trang chờ tự tải lại) và ghi log tối đa mỗi phút một dòng.

"Khách" là địa chỉ mà `client_ip` trong `server/security_log.py` tìm ra (IPv6 tính theo /64). Sửa hàm đó hoặc dải Cloudflare thì sửa `visitor.rs` và chạy `python tests/python/test_rust_visitor.py --write`.

## Kiểm tra trước khi mở PR

CI chạy đúng ba lệnh này, cảnh báo của clippy cũng tính là lỗi:

```bash
cargo fmt --all --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
```

## Các crate

| Crate | Việc |
|---|---|
| `thinkos-types` | Kiểu dữ liệu dùng chung, không đọc ghi gì. Hiện có `EngineEvent`, khớp JSON với sự kiện của `server/claude_sdk_engine.py`. |
| `thinkos-config` | Cấu hình khởi động và đọc `settings.json` (không bao giờ ghi). |
| `thinkos-server` | Máy chủ HTTP (hyper): trông tiến trình Python, chuyển HTTP và WebSocket, kiểm mật khẩu lúc đăng nhập, làm các việc đọc Python giao, `GET /healthz`. |
| `thinkos-store` | Đọc `conversations.db` (không bao giờ ghi) và dựng thân JSON của `GET /sessions`, `/sessions/search`, `/sessions/{id}` giống Python từng byte. |
| `thinkos-brain` | Phần đọc brain của Đợt 3: `files_search` và `GraphCache` (đồ thị note), trả đúng từng byte như Python; gặp thứ không chắc thì báo lỗi để Python làm. So với Python: `cargo build --release -p thinkos-brain --example brain_probe`, rồi `python crates/thinkos-brain/parity/compare.py --probe target/release/examples/brain_probe`. |
| `thinkos-engine` | Vòng gọi công cụ của các nhà cung cấp dùng API key (dạng OpenAI và Anthropic): gửi yêu cầu, đọc chữ chạy về, phanh, thử lại. Công cụ và dữ liệu vẫn do Python giữ. So với Python: `tests/contract/engine_parity.py`. |
| `thinkos-process` | Chạy một chương trình thay cho Python và giữ cả cây tiến trình của nó: Job Object trên Windows, tiến trình canh trên Unix (`guard::run`, phải gọi `set_guard` trước). |
| `thinkos-jobs` | Đồng hồ của nhắc hẹn và vòng lặp, và sổ ghi từng lần chạy (`firings.sqlite3`, chỉ Rust ghi). Python nói việc nào tới hạn và chạy việc đó. Đặc tả: [dot-5-dac-ta.md](../docs/dev/rust/dot-5-dac-ta.md). |
| `thinkos-http` | Client HTTP với proxy và chứng chỉ do Python gửi sang; đồng hồ chờ, giải nén và cách đọc câu trả lời sớm như httpx. Dùng chung cho `thinkos-engine` và `thinkos-hub`. |
| `thinkos-hub` | Phiên MCP (stdio, HTTP) và lần xét quyền cuối trước khi gửi, giống `mcp_catalog.py` hoặc chặt hơn. Sửa `classify`, `allowed` hay catalog bên Python thì chạy lại `python crates/thinkos-hub/tests/permission_fixtures.py`. |

Trong `thinkos-server`, mỗi tệp một việc: `python.rs` (tiến trình Python), `line/` (cổng nội bộ để Python giao lượt chat, phiên MCP và tiến trình, xem [dot-4-dac-ta.md](../docs/dev/rust/dot-4-dac-ta.md), mục 3), `listen.rs` (mở cổng), `serve.rs` (nhận kết nối), `caller.rs` (socket của khách: ai đã bỏ đi, ai không nhận nữa), `exchange.rs` (một yêu cầu, kể cả khi khách ngắt sớm), `gate.rs` (đếm chỗ), `room.rs` (có những chỗ nào, ai phải nhường), `patience.rs` (chờ khách chậm bao lâu), `visitor.rs` (khách là ai khi có proxy), `proxy.rs` (đường đi của một yêu cầu), `headers.rs` (header nào được đi tiếp, đọc kỹ trước khi sửa), `upstream.rs` (gửi yêu cầu sang Python), `link.rs` (kết nối sang Python và cách đóng nó, đọc kỹ trước khi sửa), `deaf.rs` và `work.rs` (Python còn nhận kết nối không, đang làm dở gì), `tunnel.rs` (WebSocket), `sign_in.rs`, `static_files/` (Rust tự trả lời không hỏi Python) và `reads/` (việc đọc Python giao bằng phiếu sau khi đã kiểm quyền, xem [dot-3-dac-ta.md](../docs/dev/rust/dot-3-dac-ta.md), mục 3). Việc trong `reads/` mà lỗi thì yêu cầu được gửi lại cho Python làm.

Test không cần Python: `tests/lifecycle.rs` tự đóng vai tiến trình Python, các tệp test khác dùng socket thô ở cả hai đầu.

So `thinkos-store` với Python (cần Python có các gói của `server/`; chỉ dùng thư mục tạm):

```bash
cargo build -p thinkos-store --example store_parity
python crates/thinkos-store/tests/parity.py
```

## Quy tắc

- Chỉ thêm crate khi có mã thật cần nó, không tạo crate rỗng để dành chỗ. Crate mới nằm trong `crates/`, tên bắt đầu bằng `thinkos-`.
- `thinkos-types` không phụ thuộc crate nào khác của ThinkOS.
- Phiên bản thư viện khai báo một chỗ ở `[workspace.dependencies]`; crate dùng `ten.workspace = true`. `Cargo.lock` luôn được commit.
- Mỗi crate có `[lints] workspace = true`. Cấm `unsafe`. Không dùng `unwrap()` ngoài test: trả `Result` và để `main` báo lỗi.
- Tên trong mã bằng tiếng Anh. Khoá JSON giữ nguyên theo bản Python (ví dụ `dua_token`), đổi tên phía Rust bằng `#[serde(rename = "...")]`.
- Khi sự kiện bên Python đổi khoá, cập nhật `crates/thinkos-types/tests/fixtures/claude_sdk_events.json` (kết quả thật của hàm `map_message`) cùng lúc với kiểu Rust.

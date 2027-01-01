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

Máy chủ mở cổng trước, rồi chạy `server/thinkos_bridge.py`. Trong lúc Python chưa sẵn sàng, mọi đường trả 503 kèm `Retry-After: 1`, trừ `/healthz` (`ready` là `false`). Python không sẵn sàng sau 5 phút thì bị tắt và mở lại. Python tắt bất ngờ thì được mở lại sau 1, 2, 4, 8 giây; quá 5 lần trong 5 phút thì máy chủ thoát mã 1.

Dừng bằng Ctrl+C. Máy chủ ngừng nhận, báo Python tắt êm, chờ tối đa 10 giây rồi mới buộc tắt.

| Biến | Tên cũ vẫn nhận | Mặc định |
|---|---|---|
| `THINKOS_HOST` | `JAVIS_HOST` | `127.0.0.1` (chỉ máy này truy cập được) |
| `THINKOS_PORT` | `JAVIS_PORT` | `7787` |
| `THINKOS_APP_ROOT` | | tìm `server/thinkos_bridge.py` từ thư mục hiện tại, rồi từ chỗ tệp chạy, đi ngược lên |
| `THINKOS_PYTHON` | | Python trong `.venv` của `THINKOS_APP_ROOT` |
| `THINKOS_RUST_READS` | | bật. `0` (hoặc `false`, `no`, `off`) để Python tự làm mọi việc đọc |
| `THINKOS_RUST_ENGINE` | | `api,mcp,jobs`. Danh sách phần mà Rust làm, chọn trong `api`, `mcp`, `process` (ba phần của lượt chat), `jobs` (đồng hồ của nhắc hẹn và vòng lặp); `0` để Python tự làm hết |
| `RUST_LOG` | | `info` |

Bốn biến đầu có cờ tương ứng: `--host`, `--port`, `--app-root`, `--python` (xem `--help`). Cờ thắng biến.

Tên mới được ưu tiên. Biến để trống coi như chưa đặt. Cổng mặc định trùng với bản Python, nên muốn chạy hai bản cùng lúc thì đặt `THINKOS_PORT` khác đi. Máy chủ này không đọc tệp `.env`.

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

Trong `thinkos-server`, mỗi tệp một việc: `python.rs` (tiến trình Python), `line/` (cổng nội bộ để Python giao lượt chat, phiên MCP và tiến trình, xem [dot-4-dac-ta.md](../docs/dev/rust/dot-4-dac-ta.md), mục 3), `serve.rs` (nhận kết nối), `proxy.rs` (đường đi của một yêu cầu), `headers.rs` (header nào được đi tiếp, đọc kỹ trước khi sửa), `upstream.rs` (kết nối sang Python), `tunnel.rs` (WebSocket), `sign_in.rs`, `static_files/` (Rust tự trả lời không hỏi Python) và `reads/` (việc đọc Python giao bằng phiếu sau khi đã kiểm quyền, xem [dot-3-dac-ta.md](../docs/dev/rust/dot-3-dac-ta.md), mục 3). Việc trong `reads/` mà lỗi thì yêu cầu được gửi lại cho Python làm.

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

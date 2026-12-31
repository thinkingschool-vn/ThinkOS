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
| `THINKOS_PORT` | `JAVIS_PORT` | `7777` |
| `THINKOS_APP_ROOT` | | tìm `server/thinkos_bridge.py` từ thư mục hiện tại, rồi từ chỗ tệp chạy, đi ngược lên |
| `THINKOS_PYTHON` | | Python trong `.venv` của `THINKOS_APP_ROOT` |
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
| `thinkos-server` | Máy chủ HTTP (hyper): trông tiến trình Python, chuyển HTTP và WebSocket, kiểm mật khẩu lúc đăng nhập, `GET /healthz`. |

Trong `thinkos-server`, mỗi tệp một việc: `python.rs` (tiến trình Python), `serve.rs` (nhận kết nối), `proxy.rs` (đường đi của một yêu cầu), `headers.rs` (header nào được đi tiếp, đọc kỹ trước khi sửa), `upstream.rs` (kết nối sang Python), `tunnel.rs` (WebSocket), `sign_in.rs`, và `static_files/` (chỗ duy nhất Rust được tự trả lời thay Python, ngoài `/healthz`).

Test không cần Python: `tests/lifecycle.rs` tự đóng vai tiến trình Python, các tệp test khác dùng socket thô ở cả hai đầu.

## Quy tắc

- Chỉ thêm crate khi có mã thật cần nó, không tạo crate rỗng để dành chỗ. Crate mới nằm trong `crates/`, tên bắt đầu bằng `thinkos-`.
- `thinkos-types` không phụ thuộc crate nào khác của ThinkOS.
- Phiên bản thư viện khai báo một chỗ ở `[workspace.dependencies]`; crate dùng `ten.workspace = true`. `Cargo.lock` luôn được commit.
- Mỗi crate có `[lints] workspace = true`. Cấm `unsafe`. Không dùng `unwrap()` ngoài test: trả `Result` và để `main` báo lỗi.
- Tên trong mã bằng tiếng Anh. Khoá JSON giữ nguyên theo bản Python (ví dụ `dua_token`), đổi tên phía Rust bằng `#[serde(rename = "...")]`.
- Khi sự kiện bên Python đổi khoá, cập nhật `crates/thinkos-types/tests/fixtures/claude_sdk_events.json` (kết quả thật của hàm `map_message`) cùng lúc với kiểu Rust.

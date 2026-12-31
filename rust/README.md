# Phần Rust của ThinkOS

Khung ban đầu của máy chủ ThinkOS viết bằng Rust. Bản đang phục vụ người dùng vẫn là Python trong `server/`; từng phần sẽ được chuyển dần sang đây.

## Chuẩn bị

Cài [rustup](https://rustup.rs). Bộ công cụ được ghim ở `rust-toolchain.toml` (Rust 1.101.0, kèm rustfmt và clippy): lần đầu chạy `cargo` trong thư mục này, rustup tự tải đúng bản đó. Trên Windows cần thêm Visual Studio Build Tools (phần C++).

## Dựng và chạy

Mọi lệnh chạy trong thư mục `rust/`:

```bash
cargo build --workspace --locked
cargo run -p thinkos-server
curl http://127.0.0.1:7777/healthz    # {"status":"ok","version":"0.1.0"}
```

Dừng bằng Ctrl+C. Máy chủ chạy nốt các yêu cầu dở dang rồi mới thoát.

| Biến | Tên cũ vẫn nhận | Mặc định |
|---|---|---|
| `THINKOS_HOST` | `JAVIS_HOST` | `127.0.0.1` (chỉ máy này truy cập được) |
| `THINKOS_PORT` | `JAVIS_PORT` | `7777` |
| `RUST_LOG` | | `info` |

Tên mới được ưu tiên. Biến để trống coi như chưa đặt. Cổng mặc định trùng với bản Python, nên muốn chạy hai bản cùng lúc thì đặt `THINKOS_PORT` khác đi.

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
| `thinkos-server` | Máy chủ HTTP (axum). Hiện chỉ có `GET /healthz`. |

## Quy tắc

- Chỉ thêm crate khi có mã thật cần nó, không tạo crate rỗng để dành chỗ. Crate mới nằm trong `crates/`, tên bắt đầu bằng `thinkos-`.
- `thinkos-types` không phụ thuộc crate nào khác của ThinkOS.
- Phiên bản thư viện khai báo một chỗ ở `[workspace.dependencies]`; crate dùng `ten.workspace = true`. `Cargo.lock` luôn được commit.
- Mỗi crate có `[lints] workspace = true`. Cấm `unsafe`. Không dùng `unwrap()` ngoài test: trả `Result` và để `main` báo lỗi.
- Tên trong mã bằng tiếng Anh. Khoá JSON giữ nguyên theo bản Python (ví dụ `dua_token`), đổi tên phía Rust bằng `#[serde(rename = "...")]`.
- Khi sự kiện bên Python đổi khoá, cập nhật `crates/thinkos-types/tests/fixtures/claude_sdk_events.json` (kết quả thật của hàm `map_message`) cùng lúc với kiểu Rust.

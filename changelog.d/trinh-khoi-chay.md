---
bump: minor
title: One launcher for ThinkOS, with an optional Rust server
---
## vi
### Thêm mới
- **Thử được máy chủ Rust.** Thêm `THINKOS_SERVER=rust` vào `.env` rồi khởi động lại. Mặc định vẫn là Python. Thiếu chương trình hoặc máy chặn nó thì ThinkOS vẫn chạy bằng Python và ghi lý do vào log.
### Sửa lỗi
- **`JAVIS_STATE_DIR` chỉ khai trong `.env` giờ có hiệu lực cho mọi dữ liệu trên bản cài mới.** Máy đã có dữ liệu trong thư mục mặc định thì giữ nguyên như trước, kèm một dòng cảnh báo nêu tên hai thư mục.

## en
### Added
- **You can try the Rust server.** Add `THINKOS_SERVER=rust` to `.env` and restart. Python stays the default. When the program is missing or blocked, ThinkOS still runs in Python and writes the reason to the log.
### Fixed
- **`JAVIS_STATE_DIR` set only in `.env` now counts for all data on a new install.** An install with data in the default folder stays as it was, with one warning that names both folders.

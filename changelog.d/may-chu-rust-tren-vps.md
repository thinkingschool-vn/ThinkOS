---
bump: minor
title: Docker and VPS installs can run the Rust server
---
## vi
### Thêm mới
- **Docker và VPS chạy được máy chủ Rust.** Đặt `THINKOS_SERVER=rust`, rồi chạy `docker compose up -d --build` (Docker) hoặc chạy lại `./install.sh` (không dùng Docker). Trên Hostinger, dán lại tệp compose mới trước khi bật. Mặc định vẫn là Python và không biên dịch gì thêm.
- **Biên dịch Rust nhường chỗ cho ThinkOS đang chạy.** Máy còn dưới 1000 MB bộ nhớ (tính cả swap) hoặc 2000 MB ổ đĩa thì không biên dịch và nói rõ lý do.
### Cải thiện
- **Dừng ThinkOS trong Docker được chờ tới 30 giây.** Việc đang ghi dở có thời gian xong, thay vì bị cắt sau 10 giây.

## en
### Added
- **Docker and VPS installs can run the Rust server.** Set `THINKOS_SERVER=rust`, then run `docker compose up -d --build` (Docker) or `./install.sh` again (without Docker). On Hostinger, paste the new compose file first. Python stays the default, and nothing extra is compiled.
- **Compiling Rust gives way to the ThinkOS that runs.** With less than 1000 MB of memory (swap counts) or 2000 MB of disk free, it does not compile and says why.
### Improved
- **Docker now waits up to 30 seconds when ThinkOS stops.** Work that is being written gets time to finish instead of being cut off after 10 seconds.

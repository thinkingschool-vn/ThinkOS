---
bump: minor
title: Updates back up your data first and can be undone
---
## vi
### Thêm mới
- **Sao lưu trước khi cập nhật.** ThinkOS chép cài đặt, tài khoản, hội thoại và nhắc hẹn vào thư mục `backup/` trong thư mục dữ liệu, giữ 3 bản gần nhất. Không sao lưu được thì không cập nhật, nói rõ lý do và cho bạn chọn cập nhật không sao lưu. Docker chưa có bước này.
- **Quay về bản trước bằng một lệnh.** Chạy `python server/updater.py --rollback` trong thư mục ThinkOS. Dữ liệu giữ nguyên. Lệnh này cũng sửa được lần cập nhật bị ngắt vì mất điện.
### Cải thiện
- **Báo cập nhật thành công chính xác hơn.** ThinkOS chỉ báo xong khi chính bản mới đang chạy trả lời, và dừng hẳn bản lỗi trước khi quay về bản cũ.
- **Tệp đang mở ở chương trình khác không còn làm ThinkOS nằm im.** Cập nhật dở dang thì ThinkOS về trọn bản cũ, mở lại và nói tệp nào bị giữ.
- **Bật Rust mà máy chủ Rust không chạy được thì ThinkOS tự chạy bằng Python** và ghi lý do cạnh số phiên bản.

## en
### Added
- **A backup before every update.** ThinkOS copies settings, accounts, chats and reminders to the `backup/` folder inside the data folder and keeps the last 3 copies. If that fails, nothing is updated, the reason is shown, and you can choose to update without a backup. Docker does not have this step yet.
- **Go back to the previous version with one command.** Run `python server/updater.py --rollback` in the ThinkOS folder. Your data stays as it is. It also repairs an update that a power cut interrupted.
### Improved
- **An update is only called done when it is.** ThinkOS waits for an answer from the new version itself, and stops a broken one fully before it goes back to the old one.
- **A file that another program has open no longer leaves ThinkOS down.** ThinkOS goes back to the whole old version, starts again and names the file.
- **When the Rust server is on but does not run, ThinkOS runs in Python** and shows the reason beside the version number.

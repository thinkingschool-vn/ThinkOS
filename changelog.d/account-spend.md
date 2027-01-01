---
bump: minor
title: An account's turns stop at its daily spending limit
---
## vi
### Thêm mới
- **Tài khoản nhân viên có thể bị đặt trần chi tiêu mỗi ngày.** Khi dùng hết, câu hỏi mới bị từ chối, câu đang trả lời dừng trước bước kế tiếp, giữ phần đã viết và nói rõ lý do. Chỉ model trả tiền theo API key được tính; gói cá nhân và model chạy ngay trên máy tính là 0. Hạn mức mở lại lúc 0 giờ. Việc nền của người đó chờ chứ không bị tính là lỗi: việc trên bảng tự chạy lại khi có hạn mức, vòng lặp và nhắc hẹn lặp bỏ qua lần đó, nhắc hẹn chỉ có chữ vẫn gửi. Việc nào bị dừng giữa chừng ba lần vì hết hạn mức thì dừng hẳn và hỏi người đặt việc. Chưa có app quản lý người nào đặt hạn mức thì mọi thứ vẫn như cũ.

## en
### Added
- **A staff account can now have a daily spending limit.** Once it is used up, new questions are refused and an answer in progress stops before its next step, keeping what was written and saying why. Only models paid by API key count; personal plans and models on the machine itself count as 0. The limit opens again at midnight. That person's background work waits and is not counted as failed: a job on the board starts again by itself once there is money, a loop or repeating reminder skips that time, and a text-only reminder is still sent. A job cut short by the limit three times stops and asks the person who set it up. Nothing changes until an app that manages people sets a limit.

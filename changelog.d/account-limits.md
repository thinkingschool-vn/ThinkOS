---
bump: minor
title: An app that manages people can hold accounts to their granted models and limits
---
## vi
### Thêm mới
- **Danh sách model được cấp có thể là giới hạn cứng.** Khi app quản lý người yêu cầu, mỗi lượt của tài khoản nhân viên chỉ chạy model đã cấp cho họ, kể cả model mặc định của máy và thẻ dự phòng. Không được cấp gì thì lượt bị từ chối; model được cấp đang hết lượt hoặc chưa kết nối thì ThinkOS nói đúng như vậy. Trang Models của họ nói rõ model nào đang chạy. Chưa có app quản lý người nào đặt giới hạn thì không có gì thay đổi.
### Cải thiện
- **Việc nền chờ khi chạm trần chi tiêu.** Việc trên bảng tự chạy lại khi có hạn mức, vòng lặp và nhắc hẹn lặp bỏ qua lần đó, nhắc hẹn chỉ có chữ vẫn gửi. Việc bị dừng giữa chừng ba lần vì hết hạn mức thì dừng hẳn và hỏi người đặt việc.
- **Tắt hoặc gỡ app đang quản lý các tài khoản khác thì ThinkOS hỏi lại trước.** Hộp hỏi nói rõ bao nhiêu tài khoản sẽ không đăng nhập được cho tới khi bật lại, không mất dữ liệu.

## en
### Added
- **The list of granted models can be a hard limit.** When the app that manages people asks for it, every turn of a staff account runs only a model granted to them, the machine's default and fallback cards included. With nothing granted the turn is refused; when the granted models are out of quota or not connected, ThinkOS says so. Their Models page says which model is running. Nothing changes until an app that manages people sets limits.
### Improved
- **Background work waits at the spending limit.** A job on the board starts again by itself once there is money, a loop or repeating reminder skips that time, and a text-only reminder is still sent. A job cut short by the limit three times stops and asks the person who set it up.
- **ThinkOS asks before you turn off or remove the app that manages other accounts.** The box says how many accounts will not be able to sign in until it is on again. No data is lost.

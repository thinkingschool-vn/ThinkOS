---
bump: patch
title: An added brain waits for your permission, and clearer download errors
---
## vi
### Bảo mật
- **Bộ não bạn chép tay vào máy sẽ chờ bạn cho phép.** Nhắc hẹn, vòng lặp, việc nền và lời nhắc trong đó chỉ tự chạy sau khi bạn bấm **Cho phép tự chạy** trên trang Việc. Bộ não nhận qua đồng bộ GitHub hoặc nằm ngoài thư mục bộ não cũng vậy.
- **Việc đang tự chạy vẫn chạy như trước sau khi cập nhật.** Chỉ khác ở vòng lặp đang bật mà trước nay chưa chạy, vì ThinkOS chưa từng biết bộ não đó có vòng lặp. Nếu bộ não đó không có việc tự chạy nào khác, nó chờ bạn cho phép. Nếu có, vòng lặp bắt đầu chạy và chuông báo tên của nó.
- **Lần đồng bộ GitHub đầu tiên không tự khởi động việc của máy khác.** Một bộ não chưa có việc tự chạy mà nhận việc từ máy khác thì chờ bạn cho phép.
- **Bảng việc đi kèm một bộ não vừa thêm luôn ở trạng thái tắt.** Bật "AI tự vận hành" nếu bạn muốn các việc đó chạy.
- **Báo lỗi tải tệp ở các kênh gọn hơn.** Chỉ còn mã lỗi, không kèm địa chỉ tải.

## en
### Security
- **A brain that you copy onto this machine waits for your permission.** Its reminders, loops, background jobs and nudges start by themselves only after you press **Allow automatic runs** on the Tasks page. The same goes for a brain that arrives through the GitHub sync or lies outside the folder of brains.
- **Work that runs by itself today still does after the update.** The one difference is a loop that is switched on but has never run, because ThinkOS did not know that its brain had one. If that brain has no other work that runs by itself, it waits for your permission. If it has, the loop starts to run and the bell tells you its name.
- **The first GitHub sync does not start the work of another machine.** A brain without work of this kind that receives some from another machine waits for your permission.
- **The job board that comes with an added brain is always switched off.** Turn on automatic operation if you want those jobs to run.
- **Download errors in the channels are shorter.** They show the status code, not the address.

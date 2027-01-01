---
bump: minor
title: Two servers never run the same jobs
---
## vi
### Cải thiện
- **Một thư mục dữ liệu chỉ có một máy chủ.** Bật thêm một bản ThinkOS trên cùng dữ liệu thì bản mới chờ tối đa 60 giây rồi dừng, kèm một dòng nói rõ. Trước đây hai bản có thể cùng chạy một việc.
- **Hai máy chủ dùng chung bộ não thì chỉ một bên tự chạy nhắc hẹn, vòng lặp và lời nhắc thói quen.** Trang Việc nói rõ lý do ở bên còn lại. Bên đó tự chạy tiếp khi máy chủ kia tắt, hoặc khi bạn tắt lịch trên máy kia. Tắt lịch trên một máy giờ cũng tắt lời nhắc thói quen và lịch hẹn ở máy đó.
- **Cập nhật và dừng chắc chắn hơn.** `update.sh` và nút dừng trên Mac chờ máy chủ cũ tắt hẳn, quá 15 giây thì ép dừng. **Riêng lần cập nhật này:** nếu bạn tự bật ThinkOS bằng tay, hãy dừng nó trước khi cập nhật.
### Sửa lỗi
- **Việc nền xong đúng lúc máy chủ tắt vẫn được báo.** ThinkOS báo lại ở lần chạy sau.
- **Dừng ThinkOS giữa chừng không còn làm việc nền bị tính là hỏng.** Nhắc hẹn, vòng lặp và việc trên trang Việc chạy lại sau khi bật.
- **Chuông ghi chậm không còn làm đứng trang và khung chat.**

## en
### Improved
- **One server per data folder.** Start a second ThinkOS on the same data and the new one waits up to 60 seconds, then stops with one clear line. Before, both could run the same job.
- **When two servers share their brains, only one starts reminders, loops and habit nudges by itself.** The Tasks page of the other one says why. It takes over by itself once the first one stops, or once you switch scheduled jobs off there. Switching them off on a machine now also stops its nudges for habits and appointments.
- **Updating and stopping are more reliable.** `update.sh` and the stop button on a Mac wait until the old server is gone, and end it after 15 seconds. **For this one update:** if you started ThinkOS by hand, stop it before you update.
### Fixed
- **A background job that finishes just as the server stops is still reported.** ThinkOS tells you at the next start.
- **Stopping ThinkOS in the middle of a background job no longer counts it as failed.** Reminders, loops and jobs on the Tasks page run again after the start.
- **A slow write of the bell no longer freezes pages and chats.**

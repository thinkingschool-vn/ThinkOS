---
bump: minor
title: The GitHub sync asks before it deletes many files
---
## vi
### Thêm mới
- **Đồng bộ GitHub dừng lại hỏi trước khi xoá nhiều tệp.** Khi một bộ não bị mất thư mục, trống hoặc thiếu phần lớn tệp, ThinkOS không xoá gì, báo ở chuông và chờ bạn ở trang Tự học: lấy lại tệp, hoặc xác nhận xoá. Các bộ não khác vẫn đồng bộ.
- **Lệnh xoá hàng loạt từ GitHub cũng phải chờ bạn**, kể cả khi đến từ máy chạy bản ThinkOS cũ. Nếu xoá thật, mỗi máy hỏi một lần.
### Cải thiện
- **Thư mục bộ não bị mất không còn tự được chép lại**, vì có thể ổ đĩa chưa gắn. ThinkOS hỏi bạn trước. Xoá bộ não bằng nút trong ThinkOS vẫn như cũ.

## en
### Added
- **The GitHub sync stops and asks before it deletes many files.** When the folder of a brain is gone, empty or lacks most of its files, ThinkOS deletes nothing, rings the bell and waits for you on the Self-learning page: take the files back, or confirm. Other brains still sync.
- **A mass deletion that comes from GitHub waits for you too**, also from a machine with an older ThinkOS. If you meant it, each machine asks once.
### Improved
- **The folder of a brain that is gone is no longer copied back unasked**, because its disk may just not be there. ThinkOS asks you first. Deleting a brain with the button in ThinkOS works as before.

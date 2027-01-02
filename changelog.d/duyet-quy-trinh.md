---
bump: minor
title: Approve or stop a waiting workflow from Today and after a reload
---
## vi
### Thêm mới
- **Duyệt quy trình ngay ở trang Hôm nay.** Thẻ cho thấy bước nào chờ duyệt, bản nháp hoặc thông tin sẽ gửi đi, kèm hai nút Duyệt và Dừng quy trình. Quy trình tự chạy từ webhook, không có khung chat, cũng duyệt được ở đây.

### Cải thiện
- **Tải lại trang vẫn duyệt được.** Mở lại khung chat của quy trình là thấy thẻ chờ duyệt. Một khung chat có hai lần chạy cùng chờ thì hiện đủ hai thẻ.
- **Mỗi lần duyệt chỉ chạy bước đó một lần.** Bấm trễ hoặc bấm ở hai cửa sổ thì ThinkOS báo bước này đã được quyết. Máy chủ tắt giữa chừng thì ThinkOS không làm lại bước đã duyệt, mà báo bạn kiểm tra.

### Bảo mật
- **Chỉ bạn duyệt được, trên trang ThinkOS đang mở.** AI, token API và tài khoản khác không duyệt thay được. Nhắn "duyệt" qua Telegram hay Zalo thì ThinkOS chỉ chỗ để bạn bấm.
- **Lần chạy đang chờ duyệt từ trước bản này sẽ được đóng lại** kèm lời nhắc. Chạy lại quy trình nếu vẫn cần.

## en
### Added
- **Approve a workflow right on the Today page.** The card shows which step waits, the draft or the information that will be sent, with Approve and Stop workflow. A workflow started by a webhook, which has no chat, can be approved here too.

### Improved
- **Approving still works after a reload.** Open the workflow's chat again and the card is there. When two runs of one chat wait, both cards show.
- **One approval runs that step once.** Press late, or in two windows, and ThinkOS says the step was already decided. If the server stops part-way, ThinkOS does not repeat the approved step and asks you to check.

### Security
- **Only you can approve, on the ThinkOS page you have open.** AI, API tokens and other accounts cannot approve for you. Write "approve" in Telegram or Zalo and ThinkOS tells you where to press.
- **Runs that were already waiting before this version are closed** with a note. Run the workflow again if you still need it.

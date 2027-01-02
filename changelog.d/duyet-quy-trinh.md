---
bump: minor
title: Approve or stop a waiting workflow from Today and after a reload
---
## vi
### Thêm mới
- **Duyệt quy trình ngay ở trang Hôm nay.** Thẻ cho thấy bước nào chờ duyệt, bản nháp và thông tin sẽ gửi đi, kèm hai nút Duyệt và Dừng quy trình. Chỉ áp dụng cho quy trình có bước chờ duyệt, chạy bằng bộ chạy quy trình mới. Bộ chạy này mặc định đang tắt, nên nếu bạn chưa bật thì chưa thấy gì khác.

### Cải thiện
- **Tải lại trang vẫn duyệt được.** Mở lại khung chat của quy trình là thấy thẻ chờ duyệt. Quy trình chạy từ webhook, không có khung chat, thì duyệt ở trang Hôm nay.
- **Mỗi lần duyệt chỉ chạy bước đó một lần.** Bấm trễ thì ThinkOS báo bước này đã được quyết. Bước đã duyệt bị lỗi hoặc bị ngắt giữa chừng thì ThinkOS nói rõ bước nào và hỏi bạn, không tự làm lại.

### Bảo mật
- **Công cụ của ThinkOS không duyệt thay bạn.** Nhắn "duyệt" cho AI trong chat, Telegram hay Zalo thì ThinkOS chỉ chỗ để bạn tự bấm. Hãy đặt mật khẩu đăng nhập để chương trình khác trên cùng máy cũng không duyệt được.
- **Lần chạy đang chờ duyệt từ trước bản này sẽ được đóng lại** kèm lời nhắc. Chạy lại quy trình nếu vẫn cần.

## en
### Added
- **Approve a workflow right on the Today page.** The card shows which step waits, the draft and the information that will be sent, with Approve and Stop workflow. This concerns workflows with an approval step on the new workflow runner. That runner is off by default, so nothing changes for you unless you turned it on.

### Improved
- **Approving still works after a reload.** Open the workflow's chat again and the card is there. A workflow started by a webhook, which has no chat, is approved on the Today page.
- **One approval runs that step once.** Press late and ThinkOS says the step was already decided. If an approved step fails or is cut short, ThinkOS names the step and asks you. It does not repeat it by itself.

### Security
- **ThinkOS's own tools cannot approve for you.** Write "approve" to the AI in chat, Telegram or Zalo and ThinkOS tells you where to press. Set a sign-in password so that other programs on the same machine cannot approve either.
- **Runs that were already waiting before this version are closed** with a note. Run the workflow again if you still need it.

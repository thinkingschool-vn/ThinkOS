---
bump: patch
title: The ThinkOS icon on Windows no longer uses a script that antivirus programs delete
---
## vi
### Sửa lỗi
- **Biểu tượng ThinkOS trên Windows không còn bị Windows Defender xoá nhầm.** ThinkOS giờ mở bằng chính chương trình đã cài cùng nó. Biểu tượng cũ vẫn dùng được sau khi cập nhật.
- **Mở không được thì có thông báo.** ThinkOS nói rõ khi cổng đang bị chương trình khác dùng, khi máy chủ không lên, hoặc khi máy không có trình duyệt. Trước đây cửa sổ mở ra trống.
- **Bấm biểu tượng lúc ThinkOS còn đang khởi động không làm nó chạy lại từ đầu.** Cổng đặt trong tệp `.env` cũng được nhận đúng.

## en
### Fixed
- **Windows Defender no longer deletes the ThinkOS icon's opener by mistake.** ThinkOS now opens with the program that was installed with it. Your old icon keeps working after the update.
- **You are told when it cannot open.** ThinkOS says so when another program uses its port, when its server does not start, or when no browser is found. Before, an empty window opened.
- **Clicking the icon while ThinkOS is still starting no longer starts it over.** A port set in the `.env` file is now used too.

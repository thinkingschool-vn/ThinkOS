---
bump: patch
title: The ThinkOS icon on Windows no longer uses the script that Defender deleted
---
## vi
### Sửa lỗi
- **Biểu tượng ThinkOS trên Windows không còn dùng tệp từng bị Windows Defender xoá.** ThinkOS giờ mở bằng chính chương trình đã cài cùng nó. Biểu tượng cũ vẫn dùng được sau khi cập nhật.
- **Máy từng bị xoá tệp có thể thấy một thông báo về sửa đổi cục bộ** ở lần cập nhật đầu tiên. Thông báo này vô hại, bản mới vẫn đã cài xong.
- **Mở không được thì có thông báo.** ThinkOS nói rõ khi cổng đang bị chương trình khác dùng, khi máy chủ không lên, hoặc khi máy không có trình duyệt.
- **Bấm biểu tượng lúc ThinkOS còn đang khởi động thì nó chờ tới 90 giây**, không chạy lại từ đầu ngay. Cổng và địa chỉ đặt trong tệp `.env` cũng được nhận đúng.

## en
### Fixed
- **The ThinkOS icon on Windows no longer uses the script that Windows Defender deleted.** ThinkOS now opens with the program that was installed with it. Your old icon keeps working after the update.
- **A PC where that file was deleted may show one message about local changes** during the first update. It is harmless, the new version is installed.
- **You are told when it cannot open.** ThinkOS says so when another program uses its port, when its server does not start, or when no browser is found.
- **Clicking the icon while ThinkOS is still starting waits up to 90 seconds** instead of starting it over at once. A port and an address set in the `.env` file are now used too.

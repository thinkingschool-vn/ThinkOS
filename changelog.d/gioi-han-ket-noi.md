---
bump: patch
title: The Rust server holds up better under slow and broken connections
---
## vi
### Cải thiện
- **Máy chủ Rust (đang thử nghiệm) chịu tải tốt hơn.** Kết nối chậm hoặc đã bỏ không còn chiếm chỗ của người khác, và yêu cầu gửi ngay trước lúc đóng trang vẫn tới nơi. Khi còn chỗ, tải lên hay tải về được dừng tới một giờ. Python khởi động lâu được chờ 30 phút.
- **Trang chờ lúc khởi động.** Mở ThinkOS khi máy chủ Rust đang lên thì thấy trang chờ tự tải lại, không còn dòng chữ kỹ thuật.

## en
### Improved
- **The Rust server (still being tried out) copes better with load.** Slow or abandoned connections no longer take the places of others, and a request sent right before a page closes still arrives. While there is room, an upload or a download may pause for up to an hour. A Python that starts slowly gets 30 minutes.
- **A waiting page during the start.** Opening ThinkOS while the Rust server starts shows a page that reloads by itself instead of a technical line.

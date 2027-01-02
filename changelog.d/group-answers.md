---
bump: minor
title: Assistants can answer in group chats with people (developers only for now)
---
## vi
### Thêm mới
- **Cho người phát triển: trợ lý trả lời được trong nhóm có người.** Nhân viên và chủ gọi trợ lý bằng @; câu trả lời chạy bằng model và hạn mức của người hỏi, chỉ đọc, và chỉ dùng kết nối mà mọi người trong nhóm đều được cấp. Nhân viên chưa có màn hình cho việc này.
### Cải thiện
- **Nhóm có người thì trợ lý không tự lên tiếng và không tự mở việc.** Trợ lý chỉ trả lời khi được gọi tên; việc chủ giao vẫn chạy như trước. Nhóm không có người không đổi gì.
### Sửa lỗi
- **Quyền "chỉ đọc" với Google Sheets và Search Console nay dùng được.** Trước đây các công cụ đọc của hai kết nối này chưa được ghi là đọc nên bị chặn.

## en
### Added
- **For developers: assistants can answer in a group chat with people.** Staff and the owner call one with @; the answer runs on the model and limit of whoever asks, only reads, and uses only connections everybody in the group was granted. There is no screen for staff yet.
### Improved
- **With people in a group, assistants no longer speak up or open jobs by themselves.** They answer only when called; jobs the owner gives run as before. Groups without people do not change.
### Fixed
- **A "read only" grant on Google Sheets and Search Console now works.** The read tools of these two connections were not marked as reads, so they were blocked.

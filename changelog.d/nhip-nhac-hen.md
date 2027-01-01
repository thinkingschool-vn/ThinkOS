---
bump: minor
title: Reminders and loops survive a restart and a damaged file
---
## vi
### Cải thiện
- **Nhắc hẹn và vòng lặp đúng giờ hơn.** Khi chạy bằng thinkos-server, giờ hẹn được xem mỗi 5 giây, không còn phải chờ các việc nền khác. Việc bị tắt giữa chừng được chạy lại, tối đa ba lần, rồi ThinkOS báo cho bạn.
### Sửa lỗi
- **Tệp nhắc hẹn hỏng không còn làm mất nhắc hẹn.** ThinkOS giữ lại bản hỏng và báo cho bạn một lần.
- **Nhắc hẹn đã huỷ hoặc tạm dừng trong lúc chờ tới lượt không chạy nữa.**
- **Vòng lặp không chạy lại liên tục khi bước kiểm chứng bị lỗi.** Lỗi đó tính là một lần hỏng.
- **Lịch lặp không còn chạy dồn khi đồng hồ lùi một giờ** ở nơi có giờ mùa hè.
- **Vòng lặp làm lại dưới tên cũ bắt đầu từ đầu**, không mang theo số lần hỏng của vòng lặp đã xoá.
- **Một nhắc hẹn ghi sai trong tệp không còn chặn các nhắc hẹn khác.**

## en
### Improved
- **Reminders and loops keep better time.** Under thinkos-server what is due is checked every 5 seconds and no longer waits for other background work. Work cut short by a stop runs again, at most three times, and then ThinkOS tells you.
### Fixed
- **A damaged reminder file no longer loses your reminders.** ThinkOS keeps the damaged copy and tells you once.
- **A reminder cancelled or paused while it waits for its turn no longer runs.**
- **A loop no longer starts again and again when its verification step breaks.** That counts as one failure.
- **Repeating schedules no longer pile up when the clocks go back one hour** in places with summer time.
- **A loop made again under an old name starts afresh**, without the failures of the deleted one.
- **One reminder written wrongly in the file no longer holds up the others.**

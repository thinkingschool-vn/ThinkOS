---
bump: patch
title: The GitHub sync keeps the edits of both machines
---
## vi
### Cải thiện
- **Đồng bộ nói rõ tệp nào chưa đọc được.** Trang Sao lưu nêu tên những tệp chưa vào bản sao lưu.
### Sửa lỗi
- **Hai máy cùng sửa một tệp thì giữ cả hai bản.** Kể cả khi bạn sửa đúng lúc đồng bộ đang chạy, khi tệp vừa được đổi tên, hoặc khi lần đồng bộ trước bị ngắt.
- **Tệp đã đổi tên không hiện lại dưới tên cũ.** Một vòng lặp đổi tên không còn thành hai vòng lặp cùng chạy.
- **Bản giữ lại của một vòng lặp không tự chạy.**
- **Bản sao trên máy bị hỏng do mất điện tự sửa**, không còn làm đồng bộ dừng mãi. Nếu phải tạo lại bản sao đó, vài tệp bạn vừa xoá vẫn là đã xoá, còn khi thiếu nhiều tệp thì ThinkOS lấy chúng về. Việc nền không bị dừng.
- **Một máy có tệp, máy kia có thư mục cùng tên** thì đồng bộ giữ cả hai, không còn báo lỗi mãi.
- **Tệp có tên rất dài được sao lưu lại bình thường.**

## en
### Improved
- **The sync names the files it could not read.** The backup page lists what is not in the backup.
### Fixed
- **When two machines edit the same file, both versions are kept.** Also when you edit while a sync runs, when the file was just renamed, or when the last sync was cut off.
- **A renamed file no longer comes back under its old name.** A renamed loop no longer turns into two loops that both run.
- **The copy kept of a loop does not run by itself.**
- **A local copy damaged by a power cut mends itself** instead of stopping the sync for good. If it has to be made again, a few files you just deleted stay deleted, and when many are missing ThinkOS brings them back. Background work goes on.
- **A file on one machine and a folder of the same name on another** are both kept, instead of an error at every sync.
- **Files with very long names are backed up again.**

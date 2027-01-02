---
bump: patch
title: A GitHub sync that is cut off no longer deletes files
---
## vi
### Sửa lỗi
- **Đồng bộ GitHub bị ngắt giữa chừng không còn làm mất tệp.** Trước đây nếu máy tắt, hết chỗ trống hoặc một bước chạy quá lâu đúng lúc đang nhận bản mới, lần đồng bộ sau tưởng các tệp chưa kịp chép là tệp bạn đã xoá, rồi xoá chúng trên mọi máy. Giờ ThinkOS nhớ máy đã nhận tới đâu, và lần sau tự làm lại phần dở.
- **Máy đang dở dang được sửa khi lên bản này.** Chỗ nào không biết chắc là bạn đã xoá thì ThinkOS giữ tệp lại, nên một tệp vừa xoá có thể hiện lại một lần.
- **Bật đồng bộ ảnh sau không còn xoá ảnh của máy khác.** Máy này tải các ảnh đó về.
- **Đồng bộ báo lỗi khi chưa ghi được thay đổi của bạn**, thay vì báo xong.

## en
### Fixed
- **A GitHub sync that is cut off no longer loses files.** If the computer went off, the disk was full or a step took too long while new files were coming in, the next sync took the files not copied yet for files you had deleted, and deleted them on every machine. ThinkOS now remembers how far this machine got and redoes the rest next time.
- **A machine left halfway is repaired with this version.** Where ThinkOS cannot be sure that you deleted a file, it keeps it, so a file you just deleted may come back once.
- **Turning on image sync later no longer deletes the images of other machines.** This machine downloads them.
- **A sync reports an error when your changes could not be saved for sending**, instead of saying it is done.

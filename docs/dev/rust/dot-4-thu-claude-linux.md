# Thử bộ nối `claude` trên Linux

Ngày: 2027-01-01. Đây là điều kiện bắt buộc trước Đợt 4 (Cổng 1, thử nghiệm 1.1).

**Kết quả: đạt, khi có thêm một "tiến trình canh".** Không có nó thì hủy cứng và server chết đột ngột đều để sót tiến trình.

## Cách thử

| Phần | Dùng gì |
|---|---|
| Máy | Container Debian 12, Rust 1.101, người dùng thường |
| `claude` | Bản Linux thật 2.1.358, gói `@anthropic-ai/claude-code-linux-x64` trên npm |
| Mô hình | Máy chủ giả trong container, trả lời theo kịch bản. **Không dùng tài khoản nào, 0 lượt thật** |
| Kịch bản | 8 kịch bản `live` của Đợt 1, giữ nguyên các mục kiểm |

## Kết quả

| Điều | Không có tiến trình canh | Có tiến trình canh |
|---|---|---|
| Ra chữ từng mẩu, gọi công cụ | Đạt | Đạt |
| Từ chối quyền, kể cả lúc bộ duyệt lỗi hoặc trễ | Đạt | Đạt |
| Nối lại phiên cũ, báo khi phiên không còn | Đạt | Đạt |
| Hủy mềm rồi nhắn tiếp trong cùng phiên | Đạt | Đạt |
| Hủy cứng | **Sót lệnh đang chạy** | Đạt |
| Server chết đột ngột | **Sót cả `claude` lẫn lệnh** | Đạt, dọn xong trong khoảng 0,3 giây |

- Bản có tiến trình canh: 3 lượt liền, 111 trên 111 mục kiểm đạt.
- 90 vòng dập thử (giết server, bảo dừng, `claude` tự thoát), với cây tiến trình cố tình tách phiên: sót 0.
- Toàn bộ 50 test của bộ nối cũng đạt trên Linux.

## Vì sao sót

Trên Windows, Job Object giữ được cả cây. Trên Linux, `claude` chạy mỗi lệnh Bash trong một phiên riêng, nên nhóm tiến trình không chứa lệnh đó.

## Cách xử lý

Server không gọi thẳng `claude` mà gọi qua một tiến trình canh nhỏ, chính là binary ThinkOS chạy với tham số khác. Nó:

1. Nhận mọi tiến trình mồ côi bên dưới (`PR_SET_CHILD_SUBREAPER`).
2. Kiểm tra server còn sống không, 4 lần mỗi giây.
3. Dọn cả cây khi được bảo dừng hoặc khi server chết.

Không cần quyền root, systemd hay cgroup, và mã vẫn không có `unsafe`.

## Phải nhớ khi dựng thật

- **Việc chạy nền hợp lệ phải sống tiếp** khi lượt kết thúc bình thường. `server/tien_trinh_nen.py` nhận theo dõi các tiến trình đó. Tiến trình canh chỉ được dọn khi bị bảo dừng hoặc server chết. Bản thử đang dọn cả khi `claude` thoát bình thường.
- Dùng `wait`, không dùng `waitpid(None)` của `rustix`: hàm sau chỉ chờ tiến trình cùng nhóm, lệnh đã bị hủy sẽ nằm lại dạng zombie.
- Ghim `claude` 2.1.358. Chạy lại bộ này mỗi khi nâng.

## Chưa thử

- Mô hình thật trên Linux: phần này chỉ thử giao thức và tiến trình.
- macOS: không có cơ chế nhận tiến trình mồ côi, nên cần cách khác.
- Linux ARM, Alpine (musl), và trường hợp chính tiến trình canh bị giết.

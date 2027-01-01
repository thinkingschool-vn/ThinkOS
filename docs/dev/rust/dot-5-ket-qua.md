# Đợt 5: kết quả việc nền, phạm vi gọn

Ngày: 2027-01-01. Đặc tả: [dot-5-dac-ta.md](dot-5-dac-ta.md). Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md).

## Kết luận: đủ điều kiện để xét Cổng 5, trong phạm vi gọn

| Yêu cầu của Cổng 5 | Kết quả |
|---|---|
| Không việc nào chạy hai lần khi hai máy chủ cùng bật, chung thư mục dữ liệu | Đạt. Máy chủ thứ hai chờ một phút rồi thoát |
| Khởi động lại không mất việc | Đạt với nhắc hẹn, vòng lặp, việc Kanban |
| Hai máy chủ khác thư mục dữ liệu, chung brain | Đạt khi cả hai cùng chạy. **Nếu một máy chết giữa chừng**, máy kia có thể chạy lại việc đang dở, kể cả lời gọi công cụ |

Không nằm trong cổng này: tin Telegram gửi lúc ThinkOS tắt vẫn bị bỏ qua, và lượt chat vẫn theo sổ lượt cũ.

## Đã làm

| Phần | Nội dung |
|---|---|
| Hai bản vá | Việc đi kèm một brain nằm chờ tới khi chủ bật. Báo lỗi tải tệp ở tám kênh chỉ còn mã lỗi |
| Khoá | Một máy chủ cho một thư mục dữ liệu. Chung brain thì chỉ một máy chạy nhắc hẹn và vòng lặp |
| Rust | Giữ nhịp 5 giây và sổ từng lần chạy. Việc bị cắt ngang chạy lại tối đa 3 lần rồi báo chủ |
| Python | Tách "chạy" và "báo kết quả". Khởi động lại chỉ báo nốt việc đã xong |
| Kanban | Việc đã xong mà chưa kịp báo thì báo sau khi khởi động lại. Việc bị cắt đúng lúc gọi công cụ thì hỏi chủ |
| Tệp hỏng | Tệp lịch hỏng được cất lại và báo một lần, không còn bị ghi đè thành rỗng |
| Script | Dừng và cập nhật chờ bản cũ tắt hẳn |

Một nhắc hẹn hẹn sau 4 giây được xử lý xong sau 5 giây khi Rust giữ nhịp, so với 29 giây khi Python giữ nhịp. Đây là một lần đo cho mỗi cấu hình.

## Test đã chạy

Windows, mã cuối:

| Bộ test | Kết quả |
|---|---|
| Việc nền, Kanban, khoá: qua Rust | 131 đạt, 1 bỏ qua |
| Việc nền, Kanban, khoá: Python một mình | 106 đạt, 26 bỏ qua (cần Rust hoặc là bài chạy dài) |
| Phần còn lại của bộ hợp đồng, qua Rust | 1.061 đạt, 2 bỏ qua, 1 lỗi đã biết |
| `cargo test` | 480 đạt, 0 hỏng |
| Giết máy chủ ngẫu nhiên trên mã cuối | 50 lượt, 0 hỏng. Các bản ghép trước: 180 lượt, 0 hỏng |
| Lỗi cố ý | Bộ test bắt được cả 15 |

GitHub Actions, bộ kiểm đầy đủ, hai lượt cuối:

| Nhóm | [53123128782](https://github.com/thinkingschool-vn/ThinkOS/actions/runs/53123128782) | [53125258523](https://github.com/thinkingschool-vn/ThinkOS/actions/runs/53125258523) (mã cuối) |
|---|---|---|
| Rust, gồm bộ hợp đồng trên Linux | Đạt | Đạt |
| Python đầy đủ, 8 nhóm | Đạt | Đạt |
| Python nhanh | **Hỏng 1 bài**, đã sửa | Đạt |
| Windows | Đạt | **Hỏng 1 bài**, xem dưới |
| JS | Đạt | Đạt |

- Bài hỏng ở "Python nhanh" so hai lời nhắc gửi AI, trong đó có danh sách vòng lặp thay đổi theo thời điểm.
- Bài hỏng ở Windows thuộc client HTTP của Đợt 4, không phải mã của đợt này: luồng gửi chạy trước luồng đọc nên mất câu trả lời đến tức thì. Đã tìm ra nguyên nhân và sửa ở PR 45.
- Chưa có lượt nào xanh trọn vẹn một lần với mọi bản sửa. Nên chạy lại bộ kiểm đầy đủ trên `main` sau khi gộp.

## Kiểm độc lập

- **Vòng 1, hai người:** ba lỗi mức cao, đã sửa. Vòng lặp tạo lại cùng tên không chạy; một bản ghi sai làm dừng mọi nhắc hẹn; máy đã tắt lịch vẫn giữ khoá.
- **Vòng 2, hai người:** hai lỗi mức cao, đã sửa. Việc nền bằng giọng nói bị báo lại sau khi khởi động lại (do chính bản sửa vòng 1); chạy bằng Python thường mà tắt giữa lúc đang làm thì việc bị ghi là hỏng.
- **Sau vòng 2:** cách tìm vòng lặp được sửa lại, để một brain vừa chép vào không tự chạy vòng lặp của nó. **Các bản sửa sau vòng 2 chưa có người thứ ba đọc.**

## Rủi ro còn lại

| Rủi ro | Mức |
|---|---|
| Lần cập nhật đầu tiên lên bản này: bản cũ chưa có khoá. Ai mở ThinkOS bằng tay nên tắt trước khi cập nhật | Vừa |
| Lệnh shell của một việc bị cắt ngang có thể chạy lại. Chỉ lời gọi công cụ qua ThinkOS được nhớ | Vừa, có từ trước |
| `JAVIS_STATE_DIR` chỉ khai trong `.env` thì một phần ThinkOS không thấy, dữ liệu bị chia hai thư mục | Vừa, có từ trước, chưa sửa |
| Giới hạn giữ kết nối của máy chủ Rust, còn từ Đợt 2 | Vừa |
| Xoá vòng lặp qua chat chỉ xoá tệp, trạng thái cũ còn lại | Nhẹ |
| Chung brain, cùng bật Kanban cho một brain ở cả hai máy thì việc đang chờ có thể chạy ở cả hai | Nhẹ |

## Chưa kiểm

- macOS, ổ mạng, Docker dùng chung ổ đĩa, một lượt cập nhật thật.
- `claude` và `codex` thật nhận tín hiệu tắt giữa chừng.
- Telegram, Zalo và tài khoản phụ nhận báo cáo thật.

## Việc và token

- 4 người khảo sát, 4 người dựng, 4 lượt kiểm độc lập, 3 người sửa. Khoảng 5,8 triệu token cho các agent. Chưa tính phiên này.
- Không có lượt AI thật nào trong đợt này.
- Một bài kiểm cũ có thể đã gọi chương trình `codex` thật để lấy danh sách mô hình. Đường này đã được chặn trong bộ chạy test.

## PR

PR 39 (hai bản vá) đã gộp. Còn lại theo thứ tự: 41 (Rust), 42 (script), 43 (Python), 44 (test và giới hạn thời gian CI). PR 40 (đặc tả và báo cáo này) và 45 (client HTTP) gộp lúc nào cũng được. PR 41 đến 44 cần trưởng kỹ thuật duyệt.

## Trước Đợt 6: cần quyết lại đích đến

Phương án ghi Đợt 6 là **gỡ Python và phát hành**. Số liệu hôm nay cho thấy chưa làm được:

| | Dòng mã |
|---|---|
| Python trong `server/` | 365.182, trong 740 tệp |
| Rust, không kể test | 22.229 |

Phần lớn đường dẫn của dashboard, việc soạn lượt chat, bộ nhớ, công cụ có sẵn, plugin, các kênh, Kanban và mọi lệnh ghi cơ sở dữ liệu vẫn ở Python.

| Lựa chọn | Được gì | Giá |
|---|---|---|
| **A. Phát hành mô hình lai** (đề xuất): Rust đứng trước, Python phía sau | Dùng được ngay những gì đã có: khoá, sổ việc nền, xét quyền lần hai, đọc nhanh hơn | Vẫn cần Python khi cài. RAM và thời gian khởi động không giảm |
| B. Viết lại tiếp cho tới khi gỡ được Python | Đúng mục tiêu ban đầu | Lớn hơn nhiều lần năm đợt vừa qua, và phải chuyển một lượt cả phần soạn lượt lẫn lưu chat |
| C. Dừng ở đây, giữ Python làm mặc định | Không thêm rủi ro | Phần Rust chỉ dùng khi bật tay |

Trưởng kỹ thuật cho đi tiếp sang Đợt 6 ngày 2027-01-01. Đợt 6 làm theo lựa chọn A: bộ cài Windows và Docker chạy Rust phía trước, bộ cập nhật và bộ canh biết máy chủ Rust, giới hạn kết nối trước khi ra Internet, hướng dẫn quay lui, và thử thật với nhà cung cấp AI.

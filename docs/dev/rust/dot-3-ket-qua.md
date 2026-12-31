# Đợt 3: kết quả phần đọc dữ liệu và brain

Ngày: 2026-12-31. Đặc tả: [dot-3-dac-ta.md](dot-3-dac-ta.md). Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md).

## Kết luận: đủ điều kiện để xét Cổng 3, phạm vi hẹp hơn phương án

Năm việc đọc đã chuyển sang Rust và trả lời giống Python từng byte trong mọi ca đã thử. Cả năm nhanh hơn Python, từ 1,1 đến 5,6 lần. **Điều kiện dừng về tốc độ không xảy ra.**

| Việc | Python | Rust | Nhanh hơn |
|---|---|---|---|
| Tìm trong nội dung ghi chú | 437 ms | 79 ms | 5,6 lần |
| Bản đồ ghi chú | 44,6 ms | 17,0 ms | 2,6 lần |
| Bản đồ ghi chú, lần đầu | 485 ms | 63 ms | 7,8 lần |
| Tìm ghi chú theo tên | 18,0 ms | 8,7 ms | 2,1 lần |
| Danh sách chat, 500 phiên | 26,2 ms | 14,7 ms | 1,8 lần |
| Tìm trong chat | 23,6 ms | 19,2 ms | 1,2 lần |
| Mở cả một chat 200 tin | 7,2 ms | 5,8 ms | 1,2 lần |
| Danh sách chat mặc định | 5,2 ms | 5,0 ms | 1,1 lần (ba lần đo: 1,06 đến 1,19) |

Mở chat với 30 tin cuối thì Rust chậm hơn (3,6 so với 3,1 ms). Phần này đã trả về Python: chỉ giao cho Rust khi xin cả hội thoại hoặc hơn 50 tin.

Số là trung vị, hai máy chủ chạy xen kẽ, dữ liệu mẫu 500 chat, 18.400 tin, 3.000 ghi chú. Tìm nội dung chỉ đo 8 lượt vì mỗi lượt Python mất gần nửa giây.

## Hẹp hơn phương án ở đâu

| Phần | Lý do để lại Python |
|---|---|
| Lưu chat và mọi lệnh ghi | Khoảng 210 chỗ ghi nằm trong lượt chat và việc nền. Hai bên cùng ghi một cơ sở dữ liệu là rủi ro mất dữ liệu |
| Bộ nhớ (`/memory/*`) | Lệnh đọc cũng ghi vào brain |
| Tìm wiki | Chỉ là công cụ trong lượt chat, thuộc Đợt 4 |
| `/files/mdindex` | Đáng chuyển (172 ms), nhưng cần đọc YAML giống hệt thư viện Python. Nên làm riêng |
| Các route đọc nhỏ | Python đã trả trong 1 đến 4 ms |

## Cách làm

- Python vẫn kiểm quyền và tham số, rồi trả một "phiếu việc". Rust đọc dữ liệu và trả lời.
- Python là bên ghi duy nhất. Rust chỉ mở `conversations.db`, chế độ chỉ đọc.
- Rust gặp điều không chắc (dữ liệu lạ, quá giờ, hết chỗ) thì Python làm lại như cũ.
- `THINKOS_RUST_READS=0` tắt hẳn phần này. Không có dữ liệu nào cần chuyển ngược.
- Cổng mặc định của Rust đổi sang 7787, theo PR 16.

## Test đã chạy

| Bộ test | Kết quả |
|---|---|
| Hợp đồng qua Rust, Windows | 571 đạt, 1 bỏ qua có lý do, 1 lỗi đã biết |
| So câu trả lời Rust với Python qua máy chủ thật | 13 test, hơn 1.700 câu trả lời, 0 khác |
| So `thinkos-brain` với hàm Python | 8,97 triệu ca mỗi lượt, 3 lượt với hạt giống khác nhau, 0 khác |
| So `thinkos-store` với hàm Python | 0 khác |
| `cargo test` | 278 đạt. `clippy`, `fmt` sạch |
| Tắt Rust giữa chừng rồi chạy Python một mình trên cùng dữ liệu | Đạt |
| Hợp đồng và so câu trả lời qua Rust, Linux | 584 đạt, 1 bỏ qua có lý do, 1 lỗi đã biết |
| Hai công cụ so sánh trên Linux | 8,97 triệu ca và 380 lần đọc trong lúc đang ghi, 0 khác |
| `cargo test` trên Windows trong CI | Xanh |
| Python đầy đủ (Linux) | 7/8 nhóm xanh. Nhóm 6 đỏ một tệp, `test_triage_fixes_2026_12_02.py`: so năm theo UTC với giờ Việt Nam nên chỉ sai trong đêm giao thừa. Nhóm này xanh ở lượt CI ngay trước |

## Kiểm độc lập

- **Vòng 1, ba người:** không có lỗi nặng. Lỗi vừa: việc bị kẹt giữ chỗ mãi, việc nhanh phải chờ việc chậm, thư mục liên kết trên Windows làm mọi lần tìm chậm hơn, hai công cụ so sánh bị hỏng, 9 chỗ test còn hở.
- **Vòng 2, hai người:** các bản sửa trên phần lớn đúng. Tìm thêm 1 lỗi nặng và 7 lỗi vừa. Lỗi nặng: khi máy chủ hết chỗ thì `/health` cũng bị từ chối, bộ canh có thể khởi động lại nhầm.
- **Sau vòng 2:** đã sửa lỗi nặng và phần lớn lỗi vừa. Đã chạy lại kịch bản dọn kết nối và kịch bản thư mục liên kết của người kiểm: kết quả đúng. **Chưa có người thứ ba đọc lại bản sửa cuối.**

**CI trên Linux bắt thêm một lỗi có từ Đợt 2 mà cả năm người kiểm không thấy.** Sau khi trả lỗi 500, Python đóng kết nối mà không báo. Rust đôi lúc gửi yêu cầu kế tiếp vào đúng kết nối đó, và người dùng nhận 502. Đã tái hiện (3 trong 1.500 lần) rồi sửa (0 trong 1.500 lần).

Cùng đợt này đã sửa các điểm phiên điều phối tìm ra khi soi PR 10 đến 12. Ba điểm không làm:

| Điểm | Lý do |
|---|---|
| Tự gửi lại khi không nối được Python | Lúc đó Python thường đang tắt. Người gọi nhận 503 và thử lại |
| Bộ canh chưa biết cổng của Rust | Làm khi bộ cài chuyển sang Rust |
| Test riêng cho việc bỏ `Content-Length` khi có `Transfer-Encoding` | Chưa làm. Test hiện có chỉ phủ gián tiếp |

## Số đo chung

| | Python một mình | Rust + Python |
|---|---|---|
| Khởi động (4 lần) | 3,10 s | 2,89 s |
| RAM lúc rảnh | 131,4 MB | 134,5 MB (riêng Rust 1,7 MB) |
| `/health` | 1,31 ms | 1,67 ms |
| `i18n/vi.json` | 5,02 ms | 0,57 ms |

RAM và thời gian khởi động vẫn chưa giảm, vì Python còn chạy đủ. Route chưa chuyển chậm thêm khoảng 0,2 đến 0,4 ms.

## Rủi ro còn lại

| Rủi ro | Mức |
|---|---|
| Yêu cầu gửi xong rồi ngắt ngay, không chờ trả lời, có thể không tới Python. Python một mình thì vẫn nhận. Có từ Đợt 2, chưa sửa | Vừa |
| Luật đọc nằm ở hai nơi. Sửa `sessions.py`, `graph_builder.py` hay `files_search` mà quên Rust thì hai bên lệch. Test so sánh trong CI bắt việc này | Vừa |
| Khi Rust chạy phía trước, nút Cập nhật từ chối và chỉ cách làm tay. Bộ cập nhật cần viết lại trước khi Rust thành mặc định | Vừa |
| Còn vài giới hạn về giữ kết nối, báo riêng cho trưởng kỹ thuật. Cần xử lý trước khi mở máy chủ Rust ra Internet | Vừa |
| Brain có thư mục liên kết hỏng trên Windows thì tìm kiếm quay về Python, chậm như cũ | Nhẹ |
| Script dừng phải nhận ra `thinkos-server.exe` khi bộ cài chuyển sang Rust | Nhẹ |

## Chưa kiểm

- Lượt chat thật với AI, trang Trình duyệt, máy khác trong mạng LAN, tunnel, macOS.
- Brain thật của người dùng: mọi số đo là trên dữ liệu mẫu.
- Windows khi cài đặt đường dẫn dài bị tắt.

## Việc và token

- 4 người khảo sát, 5 người dựng và nối, 3 người kiểm vòng 1, 2 người kiểm vòng 2.
- Khoảng 3,76 triệu token cho các agent: khảo sát 0,97, dựng 1,49, kiểm 1,29. Chưa tính phiên này.
- Không gọi `claude` thật lần nào.

## PR

Xếp chồng trên PR 15, gộp theo thứ tự: 17 (đặc tả), 18 (giới hạn và sửa lỗi máy chủ), 19 (phiếu việc phía Python), 20 (`thinkos-store`), 21 (`thinkos-brain`), 22 (Rust làm việc đọc), 23 (test so sánh), 24 (CI), rồi PR của báo cáo này.

PR 18, 19, 22, 24 cần trưởng kỹ thuật duyệt. Cả chồng PR trộn thử với `main` không xung đột. PR 18 đến 23 lớn hơn mức 400 dòng, phần nhiều là test.

## Trước Đợt 4

- **Thử bộ nối `claude` trên Linux.** Đây là điều kiện bắt buộc trước Đợt 4.
- Đợt 4 chạm `mcp_hub.py`: hồ sơ Codex tên "thinkos", lấy qua `mcp_hub.codex_profile_name()`.
- Quyết định khi nào chuyển quyền ghi `conversations.db` sang Rust. Chuyển một lần cả lượt chat thì an toàn hơn chuyển từng chỗ ghi.

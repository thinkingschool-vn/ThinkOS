# Đợt 6: kết quả bản phát hành cầu nối

Ngày: 2027-01-02. Đặc tả: [dot-6-dac-ta.md](dot-6-dac-ta.md). Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md).

## Kết luận: đủ điều kiện để xét Cổng 6, với Python vẫn là mặc định

Python không bị bỏ. Máy nào muốn chạy Rust ở phía trước thì đặt `THINKOS_SERVER=rust`. Chưa nên bật Rust cho mọi người: chưa ai thử trên macOS, trên VPS thật, hay với nhà cung cấp API thật.

## Đã làm

| Phần | Nội dung |
|---|---|
| Khởi chạy | Một nơi duy nhất quyết định chạy Python hay Rust. Thiếu Rust, hoặc Rust tự dừng hai lần ngay sau khi mở, thì chạy Python và ghi lý do |
| Cập nhật | Sao lưu dữ liệu trước, tự về bản cũ nếu bản mới không chạy, có lệnh quay lui bằng tay |
| Giới hạn kết nối | Hạn mức theo từng người dùng; trang chờ tự tải lại khi máy bận |
| Docker và VPS | Dựng Rust khi được yêu cầu; không dựng nếu thiếu bộ nhớ hoặc ổ đĩa |
| Phát hành | Quy trình dựng chương trình cho từng hệ điều hành, chạy bằng tay, chỉ tạo bản nháp |
| Đồng bộ GitHub | Làm thêm theo yêu cầu của chủ: giữ sửa đổi của cả hai máy, lần bị ngắt được làm tiếp |
| Brain được phép | Lần đầu việc tự chạy từ máy khác tới thì chờ chủ cho phép |

Một ý đã bỏ: Rust tự mở lại Python khi thấy Python không trả lời. Qua hai vòng kiểm nó dừng nhầm Python đang bận. Giờ Rust chỉ mở lại Python đã tắt, hoặc không khởi động xong trong 30 phút.

## Test đã chạy

| Bộ test | Windows | Linux (Docker, x64) |
|---|---|---|
| `cargo test` | 551 đạt | 553 đạt |
| Bộ hợp đồng, qua Rust | 1.200 đạt | 1.197 đạt |
| Bộ hợp đồng, Python một mình | 1.124 đạt | Chưa chạy riêng |
| Cập nhật thật trong thư mục tạm | 19 cảnh đạt | 19 cảnh đạt |
| Test Python | 703 tệp liên quan, không tệp nào hỏng riêng ở Đợt 6 | 1.667 tệp, 19 đỏ, xem dưới |

Số của Windows lấy trên mã trước ba bản sửa đồng bộ cuối; bộ hợp đồng qua Rust đã chạy lại sau khi ghép `main`. Số của Linux lấy trên bản ghép cuối.

19 tệp đỏ trên Linux: một tệp do Đợt 6 (câu chữ quá dài, đã sửa), một tệp chỉ đỏ khi máy bận, 17 tệp không do Đợt 6: phần lớn đỏ y như vậy trên `main`, vài tệp còn lại hỏng vì máy thử thiếu `node` hoặc lịch sử git.

Đồng bộ GitHub, mô hình nhiều máy của người kiểm độc lập, số lượt thử có chữ bị mất:

| Cảnh | Bản mới | `main` |
|---|---|---|
| Dùng bình thường | 0 trên 150 | 20 trên 480 |
| Một máy còn chạy bản cũ | 6 trên 480 | 20 trên 480 |
| Một máy còn bản cũ, sửa tệp đúng lúc đồng bộ | 37 trên 330 | 50 trên 330 |
| Bản cũ bị tắt ngang rồi cập nhật | 2 trên 150 | 8 trên 150 |

Các số này đo trước ba bản sửa cuối. Sau đó chạy lại 670 lượt với bản mới, không lượt nào mất chữ.

**CI đầy đủ trên GitHub: lượt [53192943575](https://github.com/thinkingschool-vn/ThinkOS/actions/runs/53192943575), mọi nhóm xanh, gồm cả ảnh Docker.** Mã là đầu chồng PR, commit `0bb93ab1`.

## Kiểm độc lập

Phần Rust qua bốn lượt đọc, phần cập nhật và cài đặt hai lượt, phần đồng bộ ba lượt. Nhiều lần bản sửa sau một vòng kiểm lại sinh lỗi mới, nên mỗi bản sửa lớn đều có người khác đọc lại. Ba bản sửa đồng bộ cuối và bản sửa Rust cuối chỉ được kiểm bằng test và các phép thử của người kiểm, chưa có người đọc lại.

## Rủi ro còn lại

| Rủi ro | Mức |
|---|---|
| Mất cả thư mục brain mà phần cài đặt còn, thì lần đồng bộ sau xoá các ghi chú đó trên mọi máy. Có từ trước Đợt 6. Lịch sử trên GitHub vẫn còn | Cao, hiếm |
| Chương trình Rust chưa ký số. Máy có chính sách chặn chương trình lạ sẽ chạy Python | Vừa |
| Bản cài systemd không tự mở lại khi Python kẹt mà chưa tắt. Hôm nay cũng vậy | Vừa |
| Một bản phát hành hỏng làm ThinkOS nghỉ khoảng 2 đến 3 phút trước khi tự quay lui | Nhẹ |
| Tệp bị chương trình khác giữ quá 10 phút lúc cập nhật thì máy chủ dừng, kèm hướng dẫn | Nhẹ |
| Docker chưa có bước sao lưu và lệnh quay lui | Nhẹ |
| `update.sh` chưa ghi lại bản trước, nên quay lui sau đó có thể nhảy qua một bản | Nhẹ |
| Tệp đã xoá có thể hiện lại một lần sau khi bản sao đồng bộ trên máy phải tạo lại | Nhẹ |

## Chưa kiểm

- macOS, VPS thật với systemd, Hostinger thật, arm64 chạy thật.
- Quy trình `rust-binaries.yml`: chỉ chạy được sau khi đã ở `main`.
- Tải chương trình Rust từ bản phát hành thật.
- Vòng chat bằng khoá API với nhà cung cấp thật.
- Kho GitHub thật, mất điện thật.

Không có lượt gọi `claude` thật nào trong đợt này.

## Việc và token

Từ vòng kiểm đầu tiên tới cuối đợt khoảng 6,5 triệu token. Chưa gồm phần khảo sát và bốn người dựng, em không còn số liệu của phần đó.

## PR

Gộp theo thứ tự 53, 54, 55, 56. PR tài liệu này gộp lúc nào cũng được.

| PR | Nội dung |
|---|---|
| [53](https://github.com/thinkingschool-vn/ThinkOS/pull/53) | Đồng bộ GitHub và brain được phép |
| [54](https://github.com/thinkingschool-vn/ThinkOS/pull/54) | Giới hạn kết nối của Rust |
| [55](https://github.com/thinkingschool-vn/ThinkOS/pull/55) | Khởi chạy, cập nhật, quay lui |
| [56](https://github.com/thinkingschool-vn/ThinkOS/pull/56) | VPS, Docker, quy trình dựng |

## Cần chủ quyết ở Cổng 6

1. Khi nào chuyển mặc định sang Rust. Đề nghị: sau khi chạy thử trên một VPS và một máy Mac ít nhất hai tuần.
2. Có mua chứng chỉ ký số cho Windows và macOS không.
3. Ai bấm công bố bản phát hành nháp đầu tiên.
4. Ai cho mượn máy Mac để thử.
5. Có làm bước dừng lại hỏi khi một lần đồng bộ sắp xoá quá nhiều tệp không. Đề nghị: có.

# Đợt 2: kết quả dựng vỏ Rust

Ngày: 2026-12-31. Đặc tả: [dot-2-dac-ta.md](dot-2-dac-ta.md). Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md).

## Kết luận: đủ điều kiện xét Cổng 2, chờ trưởng kỹ thuật duyệt

Cổng 0 không còn chặn: các PR của Đợt 0 và bản vá bảo mật (PR 7) đã gộp vào `main`.

| Điều kiện của Cổng 2 | Kết quả |
|---|---|
| Dashboard chạy đủ qua Rust | Đạt phần đã thử: 20 trang, chat (kết nối), terminal, tải tệp. Chưa thử lượt chat có AI |
| Rà bảo mật không còn lỗi nặng | Đạt sau hai vòng kiểm độc lập |
| Python chỉ nghe nội bộ, chỉ nhận yêu cầu có khóa chung | Đạt |
| Đường nội bộ không gọi được từ ngoài qua proxy | Đạt trong test. Chưa thử với tunnel hay proxy thật |
| Test hợp đồng qua Rust giống qua Python | Đạt trên Windows và Linux |

## Đã làm gì

```
người gọi -> thinkos-server (Rust) -> thinkos_bridge.py (kiểm khóa, trả lại địa chỉ thật) -> main.app
```

- **Proxy HTTP và WebSocket** cho mọi route chưa chuyển. Không gom luồng, không gửi lại yêu cầu.
- **Trông tiến trình Python:** mở, chờ sẵn sàng, chạy lại khi chết, tắt êm.
- **Ranh giới "máy này":** Rust báo đúng địa chỉ người gọi, không thêm hay bớt header chuyển tiếp. Các luật có sẵn của Python vẫn quyết định.
- **Đăng nhập, 2FA:** Rust kiểm mật khẩu và mã 6 số, Python đối chiếu rồi mới dùng. Python vẫn giữ phiên, khóa khi sai nhiều lần, nhật ký và mọi thao tác ghi.
- **Tệp tĩnh:** Rust tự trả 39 trên 298 tệp. JS và CSS vẫn do Python trả, vì Python nén gọn chúng.

**Phần của đăng nhập còn ở Python:** mã khôi phục, tài khoản khác chủ máy, tạo tài khoản, đổi mật khẩu, bật tắt 2FA, kiểm phiên của từng yêu cầu.

Cách cài và chạy mặc định **chưa đổi**: `setup.bat`, Docker và systemd vẫn mở Python thẳng.

## Test đã chạy

| Bộ test | Kết quả |
|---|---|
| Hợp đồng, Python một mình (Windows) | 570 đạt, 2 bỏ qua có lý do, 1 lỗi đã biết |
| Hợp đồng, qua Rust (Windows) | 571 đạt, 1 bỏ qua có lý do, 1 lỗi đã biết |
| Hợp đồng, qua Rust (Linux, CI của PR 13) | 571 đạt, 1 bỏ qua có lý do, 1 lỗi đã biết |
| So từng tệp tĩnh Rust với Python | 1.287 ca, 0 khác |
| `cargo test`, `clippy`, `fmt` (Windows và Linux) | Xanh |
| JavaScript | 533/533 |
| Python đầy đủ (Linux, CI chạy tay trên nhánh của PR 13) | 8/8 nhóm xanh |
| Python đầy đủ (Windows, máy có tải) | 1.525/1.625 tệp xanh. 97 trong 100 tệp đỏ đã đỏ từ trước Đợt 2. 2 tệp chạy lại một mình thì xanh. `test_github_private_partial_clone.py` quá hạn 600 giây, chưa chạy lại trên Windows |

Số test hợp đồng tăng từ 238 lên 573, chủ yếu là ranh giới "máy này" và 2FA.

**Đã cố ý làm hỏng để xem test có bắt không:** 11 lỗi ở proxy giả, 5 lỗi ở bản cuối. Test bắt đủ. Trên Windows chưa so từng dòng lỗi của 97 tệp đỏ cũ, vì đã có mốc Linux xanh.

## Kiểm độc lập

Người kiểm chỉ nhận đặc tả và diff.

- **Vòng 1:** 1 lỗi nặng, 5 lỗi vừa, còn lại nhẹ. Lỗi nặng: gửi form đăng nhập từng byte một làm Rust giữ khoảng 250 MB mỗi kết nối, không cần mật khẩu. Test của người dựng không bắt được.
- **Vòng 2:** lỗi nặng đã đóng (150 kết nối như vậy: tổng 16 MB). Tìm thêm 3 lỗi vừa, 3 lỗi nhẹ và 5 chỗ test còn hở.
- **Sau vòng 2:** đã sửa cả ba lỗi vừa. Chạy lại hai kịch bản tấn công của người kiểm: không còn tác dụng. Người kiểm **chưa đọc lại** bản sửa cuối này.

## Số đo

Ryzen 9 8945HX, 32 luồng, Windows 11, máy gần như rảnh (CPU 3,5%). Bốn lần khởi động mỗi bên, 300 yêu cầu mỗi đường, chạy xen kẽ.

| Trung vị | Python một mình | Rust + Python |
|---|---|---|
| Khởi động | 2,59 s | 2,98 s |
| RAM lúc rảnh (USS cả cây) | 133,5 MB | 134,9 MB (riêng Rust 1,5 MB) |
| `/health` | 1,22 ms | 1,36 ms |
| `/auth/status` | 1,51 ms | 1,63 ms |
| Tệp tĩnh Rust tự trả (`i18n/vi.json`) | 4,56 ms | 0,54 ms |
| Tệp tĩnh qua Python (`app.js`) | 1,62 ms | 1,90 ms |
| 16 kết nối, `i18n/vi.json` | 290 yêu cầu/s | 4.976 yêu cầu/s |

**Đợt này chưa giảm RAM hay thời gian khởi động**, vì Python vẫn chạy đủ. Qua Rust, mỗi yêu cầu chậm thêm khoảng 0,1 đến 0,3 ms. Số bốn lần khởi động còn ít, chênh lệch 0,4 s chỉ nên coi là gần đúng.

## Rủi ro còn lại

| Rủi ro | Mức |
|---|---|
| `server/updater.py` có đường dừng bất cứ tiến trình nào giữ cổng công khai, tức là dừng cả Rust. Phải sửa trước khi Rust thành mặc định | Vừa |
| Python chết đột ngột thì tiến trình cháu (CLI, MCP) có thể còn lại. systemd trên Linux tự dọn, Windows thì không | Nhẹ |
| Rust không đọc `.env`. Cầu nối báo khi `JAVIS_HOST`, `JAVIS_PORT` trong đó bị bỏ qua | Nhẹ |
| `settings.json` bị chương trình khác khóa thì tệp tĩnh trả chậm vài giây | Nhẹ |

## Chưa kiểm

- Lượt chat thật với AI, giọng nói, trang Trình duyệt.
- Cloudflare Tunnel, Caddy, HTTPS và máy khác trong mạng LAN. Test chỉ dùng `127.0.0.2` làm người gọi từ ngoài.
- macOS, và Docker chạy qua Rust.
- SSE và WebSocket mở nhiều giờ.

## Việc và token

- 5 agent dựng, 3 agent kiểm vòng 1, 2 agent kiểm vòng 2.
- Khoảng 2,33 triệu token cho các agent: dựng 1,44 triệu, kiểm 0,89 triệu. Chưa tính phiên điều phối.
- Không gọi `claude` thật lần nào.

## PR

Xếp chồng trên `main`, gộp theo thứ tự: 8 (đặc tả), 9 (test), 10 (cầu nối Python), 11 (cấu hình), 12 (máy chủ), 13 (CI), rồi PR của báo cáo này. PR 10, 11, 12 chạm đăng nhập và quyền, PR 13 chạm `.github/`. Bốn PR từ 9 tới 12 lớn hơn mức 400 dòng, phần nhiều là test.

## Đề xuất cho Đợt 3

- Chốt mỗi cơ sở dữ liệu ai được ghi, trước khi viết `thinkos-store` (điều kiện của Cổng 1).
- Route dữ liệu chuyển sang Rust cần biết người gọi là ai. Đề xuất hỏi Python qua cầu nối, không chép luật quyền sang Rust ở đợt này.
- Sửa `updater.py` trước khi đổi bản cài mặc định.

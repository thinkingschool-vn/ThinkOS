# Đợt 4: kết quả lõi chat

Ngày: 2027-01-01. Đặc tả: [dot-4-dac-ta.md](dot-4-dac-ta.md). Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md).

## Kết luận: đủ điều kiện để xét Cổng 4, phạm vi hẹp hơn phương án

Lượt chat dùng API key và phiên MCP đã chạy trong Rust, giống Python trong mọi ca đã so. **Người dùng sẽ không thấy chat nhanh hơn.** Phần được thêm là một lần xét quyền thứ hai ngay trước khi gửi lời gọi công cụ, và tiến trình con được giữ chặt hơn.

| Yêu cầu của Cổng 4 (qua `/ws` thật, AI và MCP giả) | Kết quả |
|---|---|
| Lượt có công cụ chạy từ đầu đến cuối | Đạt, cả dạng OpenAI và Anthropic |
| Mức chỉ đọc không gửi được gì | Đạt. Rust tự từ chối, kể cả khi bước kiểm của Python bị bỏ qua |
| Đóng trình duyệt giữa lượt, lượt vẫn xong và được lưu | Đạt, cả lúc AI đang trả chữ và lúc công cụ đang chạy |
| Bấm dừng thì không còn lời gọi nào được gửi | Đạt, cả MCP chạy trên máy và qua HTTP |

## Hẹp hơn phương án ở đâu

| Phần còn ở Python | Lý do |
|---|---|
| `/ws`, chuẩn bị lượt, công cụ có sẵn, plugin, sổ ghi, ghi `conversations.db` | Khoảng 10 mô-đun cùng phát tin qua `/ws`. Đề nghị chuyển trong Đợt 5 |
| OpenAI API, Muse, bot dùng gói ChatGPT, Grok, Antigravity | Đường gửi riêng, không dùng chung vòng lặp đã chuyển |
| `claude` và `codex` | Đã dựng nhưng **mặc định tắt**, mới thử với chương trình giả |

Tắt bằng `THINKOS_RUST_ENGINE=0`. Không có dữ liệu nào cần chuyển ngược. Khi không có máy chủ Rust, Python chạy như cũ.

## Tốc độ

AI giả trả lời ngay, đo ba lần xen kẽ, lấy trung vị của từng lần.

| | Python | Qua Rust |
|---|---|---|
| Chữ đầu tiên | 65 đến 85 ms | 62 đến 66 ms |
| Lượt 10 vòng công cụ | 121 đến 125 ms | 96 đến 100 ms |
| Tám câu trả lời dài cùng lúc | 736 đến 751 ms | 740 đến 766 ms |

Số đo lấy trước các bản sửa của vòng kiểm hai. Chạy lại: `tests/contract/bench_chat.py`.

## Test đã chạy

Trên Windows, chạy với mã cuối:

| Bộ test | Kết quả |
|---|---|
| `cargo test` | 435 đạt, 0 hỏng. `clippy`, `fmt` sạch ở từng nhánh |
| Hợp đồng qua Rust | 1.049 đạt, 2 bỏ qua có lý do, 1 lỗi đã biết |
| Chat, `claude` và `codex` giả, khi bật `process` | 42 đạt |
| So vòng engine Rust với Python | 1.010 lượt, 0 khác. Các lượt trước với hạt giống khác cũng 0 khác |
| 37 bản engine cố ý làm sai | Công cụ so bắt được cả 37 |
| Test Python của đường nối và tiến trình | 262 đạt |

### GitHub Actions, bộ kiểm đầy đủ (mốc chuẩn)

| | `main` (`533f7fa3`) | Nhánh cuối của Đợt 4 (`3ac13f34`) |
|---|---|---|
| Lượt chạy | 53058635132 | [53084963299](https://github.com/thinkingschool-vn/ThinkOS/actions/runs/53084963299) |
| Python đầy đủ, 8 nhóm | Đạt | Đạt |
| Rust (gồm bộ hợp đồng qua Rust, Linux) | Đạt | Đạt |
| Windows, Python mới nhất | Đạt | Đạt |
| JS, Python nhanh | Đạt | Đạt |

Không có tệp test Python nào đỏ thêm so với `main`. Sau lượt này chỉ sửa hai tệp công cụ test trong `tests/contract/` và thêm báo cáo.

### Một khác biệt đã biết trên Linux

Nó hiện ở hai bài kiểm, một cho dạng OpenAI và một cho dạng Anthropic: nhà cung cấp trả lời 413 ("yêu cầu quá lớn") khi yêu cầu 8 MB chưa gửi xong.

| | Python trên Linux | Rust trên Linux |
|---|---|---|
| Số lần gửi | 3 | 1 |
| Sự kiện báo cho người dùng | `error` | `limit_exceeded`, nói rõ chạm giới hạn nào |

Nguyên nhân: trên Linux, httpx bỏ cuộc khi không gửi tiếp được và không đọc câu trả lời đã có sẵn, nên Python gửi lại. Trên Windows hai bên giống nhau. Bộ so sánh vẫn bắt Rust phải gửi đúng một lần và phải nêu giới hạn.

### Tệp đỏ trong container trên máy dựng

Trước đó bộ Python đầy đủ chạy trong một container Linux trên máy dựng: 1.612 trên 1.630 tệp xanh, 18 đỏ. Container này thiếu Node và lịch sử git của kho.

- **Một tệp đỏ do đợt này:** `test_english_identifiers.py`, vì một tên biến tiếng Việt. Đã sửa.
- **17 tệp đỏ do môi trường container:** đỏ cả trên `main` trong container này, và xanh trên GitHub Actions ở cả `main` lẫn Đợt 4. Đó là `test_agent_tags`, `test_ai_accounts_review2`, `test_improvement_experiments`, `test_improvement_operation_calls`, `test_improvement_operation_telemetry`, `test_improvement_operations`, `test_improvement_view_schema`, `test_ollama_local`, `test_open_local`, `test_read_batch`, `test_reminder_links_mine`, `test_reset_auth`, `test_resonance_a5_code_r1`, `test_sdk_update`, `test_team_t4_perf`, `test_webhook_m2_review`, `test_zalo_cli`.

## Kiểm độc lập

- **Vòng 1, ba người:** không có lỗi chặn. Năm lỗi mức cao, đã sửa: lời gọi đang xếp hàng vẫn gửi sau khi dừng; một lời gọi bỏ dở chặn cả kết nối; công cụ HTTP bị cắt ở 60 giây; proxy khai trong `.env` bị bỏ qua, ở cả engine lẫn MCP; tham số công cụ lạ bị thay bằng rỗng.
- **Vòng 2, hai người:** một lỗi mức cao, đã sửa: cookie của máy chủ MCP bị bỏ mất. Các lỗi vừa đã sửa. Ba khác biệt nhỏ ghi trong đặc tả: bảng mã lạ trong luồng sự kiện, JSON sâu quá 128 tầng, lỗi HTTP luôn đọc theo UTF-8.
- **Chưa có người thứ ba đọc lại bản sửa sau vòng 2.**
- CI bắt thêm ba lỗi, đều ở test hoặc tên biến: một bài kiểm nằm nhầm PR, một điều kiện so sánh quá chặt, một tên biến tiếng Việt. Chạy lặp trên Linux bắt thêm hai lỗi của công cụ test. Tất cả đã sửa.
- Cùng đợt này, bộ kiểm "câu SQL chỉ đọc" của Python được làm chặt hơn và hai bên dùng chung một bộ dữ liệu mẫu.

## Sự cố trong lúc làm

Các agent chạy bộ test nhiều luồng, mỗi luồng chép cả kho kèm thư mục biên dịch, nên làm đầy ổ đĩa của máy dựng. Docker bị ngắt ổ dữ liệu và phải khởi động lại; dữ liệu trong đó tự khôi phục. Một số tệp tạm của phiên khác bị mất. `claude` và `codex` thật đã bị khởi chạy ngoài ý muốn, theo báo cáo thì không có lượt AI nào.

Từ nay: mỗi nhánh một thư mục biên dịch, không chạy `tests/run.py` nhiều luồng trên máy này, có bộ canh dung lượng. Nên sửa `tests/run.py` để bỏ qua `rust/target`.

## Rủi ro còn lại

| Rủi ro | Mức |
|---|---|
| Chưa thử với nhà cung cấp AI thật, máy chủ MCP thật, proxy công ty thật | Cao cho tới khi thử |
| Luật nằm ở hai nơi (vòng lặp, quyền). CI so hai bên, nhưng mỗi lần sửa phải sửa cả hai | Vừa |
| `claude` chậm thoát quá 5 giây thì cả việc nền của nó bị dừng, khác với hiện nay. Chỉ khi bật `process` | Vừa |
| Giới hạn giữ kết nối của máy chủ Rust, còn từ Đợt 2. Phải xong trước khi mở ra Internet | Vừa |
| Trên Windows, mỗi kết nối tới AI dùng thêm hai luồng | Nhẹ |
| Trên macOS, tiến trình con đã tách ra thì không tìm lại được | Nhẹ |

## Chưa kiểm

- macOS, máy ARM, bản Linux musl.
- `claude` và `codex` thật chạy qua Rust.
- Đăng nhập OAuth thật của máy chủ MCP.
- Lượt chạy nhiều giờ.

## Việc và token

- 4 người khảo sát, 4 người dựng, 1 người nối `claude` và `codex`, 2 người sửa, 5 lượt kiểm độc lập.
- Khoảng 8 triệu token cho các agent, ước tính từ báo cáo của từng người. Chưa tính phiên này.
- Không có lượt AI thật nào.

## PR

Xếp chồng từ `main`, gộp theo thứ tự: 27 (bộ kiểm SQL), 28 (đặc tả), 29 (kiểu dữ liệu), 30 (`thinkos-http`), 31 (`thinkos-engine`), 32 (`thinkos-process`), 33 (`thinkos-hub`), 34 (đường nối phía Rust), 35 (Python giao việc), 36 (`claude` và `codex`), 37 (test và CI), rồi PR của báo cáo này.

PR 27, 31, 33, 34, 35, 36, 37 cần trưởng kỹ thuật duyệt. PR 30 đến 37 lớn hơn mức 400 dòng; mỗi crate mới đi trọn một PR để PR nào cũng tự biên dịch được.

## Trước Đợt 5

- Thử `THINKOS_RUST_ENGINE=api,mcp,process` với `claude` thật: vài lượt ngắn, có bấm dừng và có việc nền.
- Thử một lượt thật với mỗi loại nhà cung cấp và một máy chủ MCP thật.
- Quyết định có chuyển `/ws` cùng các mô-đun phát tin trong Đợt 5 hay không.

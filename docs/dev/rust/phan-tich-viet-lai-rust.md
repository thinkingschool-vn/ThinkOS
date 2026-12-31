# Phân tích viết lại Javis OS bằng Rust

Ngày: 2026-12-31. Số liệu đo trên bản 0.816.1; mốc đóng băng chính thức là 0.817.0 (`5f6529ec`). Kế hoạch thực hiện: [ke-hoach-team-agent.md](ke-hoach-team-agent.md).

## 1. Kết luận

1. **Làm được, nhưng không nên dịch 1:1 toàn bộ.** Server có 359.601 dòng Python, còn khoảng 260 nghìn dòng sau khi trừ dòng trống, chú thích và docstring.
2. **Nên đóng băng một bản, chọn phạm vi gọn, thay dần từng phần.** Rust đứng trước, phần chưa chuyển vẫn do Python phục vụ. Dashboard giữ nguyên.
3. **Rust không chữa được chỗ chậm nhất.** Chờ chữ đầu tiên của lượt chat chủ yếu do tiến trình Claude Code, không phải do Python.
4. **Hai rủi ro phải thử trước:** điều khiển Claude Code từ Rust, và 31 plugin Python gắn chặt vào module nội bộ.

## 2. Hiện trạng đo được

| Hạng mục | Số đo |
|---|---|
| Server Python | 720 tệp, 359.601 dòng, 18.112 hàm (2.881 async) |
| `main.py` | 45.362 dòng, import 371 module nội bộ |
| Hàm dài nhất | `_chat_socket` 3.101 dòng, `_do_turn` 1.777 dòng |
| Bảng route (`route_table.json`) | 1.044 mục |
| WebSocket | 5: `/ws`, `/ws/voice-live`, `/ws/terminal`, `/ws/browser`, `/ws/graph` |
| SQLite | 334 lệnh `CREATE TABLE` trong mã, khoảng 3.600 lời gọi thực thi SQL |
| Biến môi trường `JAVIS_*` | 238 tên xuất hiện trong mã |
| Dashboard | khoảng 105 nghìn dòng JS, 17 nghìn dòng CSS, không có bước build |
| Test Python | 1.618 tệp `test_*.py` |

### Khối lượng theo nhóm

Nhóm được chia theo tên tệp nên chỉ mang tính ước lượng.

| Nhóm | Tệp | Dòng |
|---|---:|---:|
| Tự cải tiến (`improvement_*`, `resonance*`, chấm agent) | 173 | 55.923 |
| Team, việc nền, workflow, webhook | 63 | 46.589 |
| `main.py` | 1 | 45.362 |
| Chatbot, hòm thư, các kênh | 54 | 30.976 |
| Engine AI | 49 | 28.590 |
| MCP, plugin, gói mở rộng | 42 | 24.124 |
| Bộ nhớ, phiên, ngữ cảnh | 28 | 16.873 |
| Giọng nói | 21 | 12.318 |
| GitHub, cloud | 22 | 11.230 |
| Zalo | 18 | 9.309 |
| Còn lại (cấu hình, bảo mật, tiện ích...) | 240 | 70.532 |

### Mức độ dính nhau

- Nếu tính mọi import, **472 module nằm trong cùng một vòng phụ thuộc**.
- Nếu chỉ tính import ở đầu tệp thì còn 2 vòng nhỏ (5 module và 2 module). Phần còn lại được giấu bằng 2.268 import bên trong hàm.
- Crate Rust không cho phụ thuộc vòng, nên phải thiết kế lại ranh giới. Dịch từng tệp sẽ không biên dịch được.

## 3. Rust cải thiện được gì

| Vấn đề | Số đo | Rust giúp? |
|---|---|---|
| Chữ đầu tiên, Claude Code nguội / ấm | 12,2 / 5,6 giây (*) | Gần như không, thời gian nằm ở tiến trình `claude` |
| Mở dashboard trên mạng chậm | 12,2 giây (*) | Không, thời gian nằm ở JavaScript |
| Nạp `main.py` | 6,7 đến 7,7 giây | Có, rõ rệt |
| RAM ngay sau khi nạp | khoảng 121 MB | Có |
| RAM server đang chạy thật | 559 đến 793 MB (*) | Có khả năng, cần đo bản thử |
| `/graph`, `/conversations` | 896 ms, 416 ms (*) | Một phần. Nguyên nhân là quét lại đĩa, thêm cache bằng Python cũng cải thiện |
| Cài đặt | venv 421 MB | Có, gần một tệp chạy. Vẫn cần các CLI AI |

(*) Lấy từ `docs/dev/2026-11-ra-soat-toc-do.md`, bản 0.631.0. Các số khác đo ngày 2026-12-31 trên máy Windows này, chỉ nạp module, không khởi động server.

Lý do hợp lý để chuyển sang Rust là: dễ phân phối, ít RAM, khởi động nhanh, kiểu dữ liệu chặt và làm chủ mã nguồn. Nếu mục tiêu chính là chat nhanh hơn thì nên tối ưu hồ tiến trình ấm và JavaScript trước.

## 4. Rủi ro chính

### 4.1 Claude Code (cao)

- Engine hiện dùng `claude-agent-sdk` cho Python, có cả hook, duyệt quyền từng lần gọi và vài API nội bộ của SDK.
- Crate `claude-agent-sdk` 0.1.1 cập nhật lần cuối 2025-09-30. Repo `anthropics/claude-agent-sdk-rust` mà nó khai báo trả về 404. **Không nên dùng.**
- Bản Rust phải tự điều khiển binary `claude`, hoặc giữ một tiến trình Python nhỏ chỉ cho engine này.
- Không được đọc token đăng nhập để tự gọi API. `server/claude_auth.py` ghi rõ Anthropic cấm cách đó.

### 4.2 Plugin (cao)

- Có 31 plugin đi kèm. Nhiều plugin import thẳng module nội bộ như `turn_context`, `resonance`, `github_work`.
- Rust không nạp trực tiếp được chúng. Đề xuất: giữ một tiến trình Python chạy plugin, giao tiếp qua giao thức riêng. Plugin mới viết dưới dạng MCP server.
- Hợp đồng cần giữ nằm ở `tests/python/plugin_api_contract.json`.

### 4.3 Test không dùng lại được nhiều (cao)

- 1.538 trên 1.618 tệp test import thẳng module Python, 871 tệp có dấu hiệu đọc mã nguồn dạng văn bản.
- Khoảng 350 tệp gọi qua HTTP, trong đó khoảng 176 tệp không thấy dấu hiệu vá nội bộ. Đây là nhóm ứng viên để chuyển thành test hộp đen. Các số này đếm bằng mẫu văn bản nên là ước lượng.
- Cần bộ test hợp đồng chạy được trên cả hai server trước khi chuyển module đầu tiên.

### 4.4 Bản gốc thay đổi rất nhanh (cao)

- CHANGELOG có 1.994 phiên bản từ 2026-06-26, riêng tháng 12 có 329.
- Không thể vừa viết lại vừa bám kịp. Phải đóng băng, chỉ lấy về bản vá bảo mật có chọn lọc.

### 4.5 Dữ liệu người dùng (trung bình)

- Phải đọc đúng `settings.json`, khóa Fernet `.secret_key`, các tệp SQLite và brain markdown.
- Mỗi cơ sở dữ liệu chỉ có **một bên được ghi** tại một thời điểm, Rust hoặc Python.
- Luôn thử trên bản sao và có đường quay lại.

### 4.6 Kênh không chính thức (trung bình)

- Zalo cá nhân, Antigravity và Muse phụ thuộc giao thức hoặc CLI hay đổi. Nên để cuối hoặc giữ ngoài lõi.

## 5. Kiến trúc đề xuất

```
Dashboard hiện tại (giữ nguyên)
        |
  thinkos-server (Rust, axum)
        |-- route đã chuyển  -> crate Rust
        |-- route chưa chuyển -> proxy -> server Python 0.817.0
        |-- tiến trình Python nhỏ: plugin, Claude SDK (nếu cần)
        |-- CLI AI: claude, codex, grok, agy
```

| Crate | Trách nhiệm |
|---|---|
| `thinkos-types` | Sự kiện engine (`text`, `tool_call`, `tool_result`, `final`, `error`), kiểu API |
| `thinkos-config` | Cấu hình, mã hóa bí mật, đường dẫn dữ liệu |
| `thinkos-store` | SQLite, migration, FTS5 |
| `thinkos-brain` | Vault markdown, bộ nhớ, wiki, đồ thị, skill |
| `thinkos-engine` | Trait engine, engine API, engine CLI |
| `thinkos-hub` | MCP client/server, 3 mức quyền, nhật ký |
| `thinkos-jobs` | Kanban, vòng lặp, nhắc hẹn, workflow |
| `thinkos-channels` | Telegram, Zalo và các kênh khác |
| `thinkos-server` | HTTP, WebSocket, đăng nhập, proxy sang Python |

### Thư viện thay thế

Phiên bản tra trên crates.io ngày 2026-12-31.

| Python | Rust |
|---|---|
| FastAPI, uvicorn | `axum` 0.8, `tokio` 1 |
| httpx | `reqwest` 0.13 |
| websockets | `axum`, `tokio-tungstenite` 0.30 |
| sqlite3 | `rusqlite` 0.44 (bật FTS5) |
| MCP client/server tự viết | `rmcp` 3.17 (SDK trong tổ chức modelcontextprotocol) |
| cryptography (Fernet) | `fernet` 0.2, cần thử tương thích dữ liệu cũ |
| watchfiles | `notify` 9 |
| terminal PTY | `portable-pty` 0.9 |
| jsonschema | `jsonschema` 0.68 |
| pypdf | `pdf-extract` 0.12, cần so chất lượng |
| edge-tts, yt-dlp, gpsoauth | Chưa tìm bản thay, tạm giữ ở tiến trình Python |

## 6. Phạm vi đề xuất

**Bản đầu:** đăng nhập, cấu hình, brain và tệp, phiên chat, engine API, Claude Code, Codex, MCP Hub, skill, agent, nhắc hẹn, Telegram.

**Giai đoạn sau:** Kanban, workflow, team, chatbot khách hàng, Zalo OA, giọng nói, GitHub.

**Đề xuất bỏ:** nhóm tự cải tiến, khoảng 56 nghìn dòng (16% server). Cần rà các chỗ team và plugin đang gọi `resonance` trước khi bỏ.

## 7. Lộ trình

| Giai đoạn | Việc | Điều kiện hoàn thành |
|---|---|---|
| 0. Nền | Tạo git repo, đóng băng 0.817.0, cài Rust, viết test hợp đồng | Test hợp đồng xanh trên server Python |
| 1. Thử rủi ro | Rust gọi `claude`: stream, hủy, nối phiên, từ chối quyền. Đọc `settings.json` và SQLite cũ | Cả hai chạy đúng. Nếu Claude không đạt thì giữ tiến trình Python |
| 2. Vỏ Rust | axum, đăng nhập, tệp tĩnh, proxy HTTP và WebSocket | Dashboard chạy đủ qua Rust, không route nào hỏng |
| 3. Phần đọc | Brain, tệp, đồ thị, danh sách phiên | Kết quả khớp Python, có số đo nhanh hơn |
| 4. Lõi chat | Engine API, MCP Hub, quyền, `/ws`, sau đó engine CLI | Một lượt chat có công cụ chạy trọn trong Rust |
| 5. Việc nền và kênh | Nhắc hẹn, vòng lặp, Telegram, Kanban | Không việc nào chạy hai lần |
| 6. Gỡ Python | Chuyển hoặc bỏ phần còn lại | Chỉ còn tiến trình plugin, nếu vẫn cần |

Giai đoạn 1 là điểm quyết định: chưa đạt thì chưa nên đầu tư các giai đoạn sau.

Đăng nhập, quyền công cụ và chống CSRF phải được rà soát bảo mật riêng khi chuyển. Lớp proxy không được tạo đường vòng qua kiểm tra đăng nhập, và các route chỉ dành cho máy nội bộ như `/hub/mcp` không được tin nhầm mọi yêu cầu đi qua proxy.

## 8. Dùng REA trong việc này

- REA dành cho phần mềm đã đóng gói. Tài liệu của nó liệt kê binary, JavaScript, Electron, web, .NET, Android, firmware, **không liệt kê mã nguồn Python**. Phần server vì vậy được phân tích bằng AST Python.
- REA 7.2.0 đã đọc 193 tệp JavaScript của dashboard, không lỗi cú pháp, tìm được 478 đường dẫn API ứng viên, khớp 491 mục trong bảng route.
- Tìm chuỗi văn bản thô khớp 847 trên 1.020 mục có đường dẫn. Cả hai cách đều dựa vào phân tích tĩnh, nên route không khớp **không có nghĩa là không dùng**.
- REA hữu ích hơn khi cần tìm hiểu CLI đóng gói hoặc extension. Cần kiểm tra điều khoản của từng sản phẩm trước.

## 9. Chưa kiểm chứng

- Chưa chạy server, dashboard hay bộ test.
- Chưa thử Rust với binary `claude`; máy này chưa cài Rust.
- Chưa đo RAM hoặc tốc độ của bản Rust, nên chưa có con số cải thiện cụ thể.
- Giấy phép MIT cho phép viết lại, với điều kiện giữ thông báo bản quyền gốc.

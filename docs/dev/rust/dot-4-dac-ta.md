# Đợt 4: đặc tả lõi chat

Ngày: 2027-01-01. Nền: [ke-hoach-team-agent.md](ke-hoach-team-agent.md), [dot-4-thu-claude-linux.md](dot-4-thu-claude-linux.md).

## 1. Chia việc giữa hai bên

```
Trình duyệt -> Rust (cổng ngoài) -> Python: /ws, prompt, lịch sử, quyền, ghi dữ liệu
                                      |  đường nối nội bộ (mục 3), hai chiều
                                      v
                                    Rust: gọi nhà cung cấp AI, vòng lặp công cụ, giữ phiên MCP,
                                          xét quyền lần cuối, giữ tiến trình claude và codex
```

| Việc | Ai làm trong Đợt 4 | Lý do |
|---|---|---|
| Gọi API nhà cung cấp, đọc stream, vòng lặp công cụ | Rust | Mục 4 |
| Phiên MCP (stdio, HTTP), xét quyền trước khi gửi | Rust | Mục 5 |
| Tiến trình `claude`, `codex` | Rust | Mục 6 |
| Công cụ dựng sẵn, plugin, sổ chống gửi trùng, nhật ký, OAuth | Python | Sống trong bộ nhớ của server Python, 17 plugin cần nó |
| Chuẩn bị lượt, ghi `conversations.db` | Python | Một bên ghi. Chuyển một lần cùng `/ws` |
| `/ws` | Python, Rust chuyển tiếp như hiện nay | Khoảng 10 mô-đun phát tin qua socket này (team, hộp thư, Telegram). Chúng thuộc Đợt 5 |

Hệ quả phải nói rõ ở Cổng 4: "một lượt chat có công cụ chạy trọn trong Rust" đúng cho vòng lặp và các kết nối MCP. Nó **chưa** đúng cho việc chuẩn bị lượt, công cụ dựng sẵn và `/ws`.

Chưa chuyển trong đợt này: OpenAI qua Responses API, Muse, gói ChatGPT của bot (ba đường này dùng lớp chuyển đổi có trạng thái ở Python), Grok, Antigravity.

## 2. Nguyên tắc

1. **Không chắc thì để Python làm**, nhưng chỉ TRƯỚC khi lượt bắt đầu. Sau khi Rust nhận việc thì không chạy lại ở Python: công cụ có thể đã gửi tin.
2. Không thử lại một lời gọi công cụ sau khi đã gửi đi.
3. Mất đường nối nghĩa là dừng: Rust hủy yêu cầu đang chạy, không gọi thêm công cụ.
4. Thiếu thông tin quyền thì từ chối. Python hiện coi mức lạ là "toàn quyền"; Rust không làm theo.
5. Khóa API chỉ đi qua đường nối loopback có khóa. Không ghi vào log, kể cả trong lỗi.
6. Cùng đầu vào thì cùng đầu ra với Python: sự kiện, yêu cầu gửi nhà cung cấp, chữ báo lỗi.

## 3. Đường nối

Rust mở thêm một cổng TCP ngẫu nhiên trên `127.0.0.1` và báo cho Python trong dòng `Hello` (thêm trường `line_port`). Mỗi lượt engine hoặc mỗi phiên MCP là **một kết nối**. Mỗi khung là một dòng JSON UTF-8, kết thúc bằng `\n`, tối đa 64 MiB.

Python gửi dòng đầu, trong vòng 5 giây:

```json
{"v":1,"key":"<khóa của lần chạy>","open":"engine","job":{}}
```

`open` là `engine`, `mcp` hoặc `process`. Rust so khóa theo thời gian cố định, rồi trả `{"type":"ready"}` hoặc `{"type":"refused","why":"..."}`. Sai khóa thì đóng, không trả lời. Chỉ khi chưa nhận `ready`, Python mới được tự làm. Kiểu dữ liệu: `rust/crates/thinkos-types/src/line.rs`, cách đọc khung: `frame.rs`.

**Đóng.** Đóng kết nối là hủy. Với `engine`, việc bị bỏ ngay. Với `mcp` và `process`, Rust dọn xong cả cây tiến trình (tối đa 12 giây) rồi mới đóng socket, nên Python đóng chiều gửi của mình và chờ tới hết dữ liệu thì biết không còn tiến trình nào.

**Chỗ cho kết nối.** Tối đa 512 kết nối đã trình khóa. Kết nối chưa trình khóa đếm riêng, tối đa 64, cái chờ lâu nhất bị đóng khi có cái mới. Trên Windows cổng được giữ độc quyền. Python quên cổng ngay khi stdin đóng, vì lúc đó cổng có thể thuộc về chương trình khác.

**Số.** Số trong JSON giữ nguyên từng chữ số ở cả hai chiều (`serde_json` bật `arbitrary_precision`). Trường số trong kiểu có `tag` hoặc `flatten` phải đọc qua `thinkos_types::exact::plain`.

Python thay surrogate lẻ bằng U+FFFD trước khi gửi. Rust đọc `\ud8xx` lẻ trong JSON của nhà cung cấp cũng thành U+FFFD, không bỏ cả mẩu.

### Mạng: `net`

Mỗi việc `engine` và mỗi phiên MCP kiểu HTTP mang `net`: cách httpx trong Python sẽ đi tới đúng địa chỉ của việc đó.

```json
{"proxy":{"scheme":"http","host":"proxy.local","port":3128,"auth":["tên","mật khẩu"]},"ca_file":"..."}
```

- Chỉ Python quyết định (`net_for` trong `thinkos_line.py`): hỏi chính mã của httpx đang cài, nên `.env`, `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY`, proxy của Windows và macOS, `SSL_CERT_FILE`, `SSL_CERT_DIR` có tác dụng như trước. Ngoại lệ đã được xét xong: `proxy` là `null` nếu địa chỉ này đi thẳng.
- Rust không đọc biến môi trường hay cấu hình hệ thống cho việc này. Proxy nhận `http`, `https`, `socks5` (proxy tự tra tên máy).
- Chứng chỉ: `ca_file`, hoặc `ca_dir` (thư mục kiểu OpenSSL). Không đặt gì thì Python gửi tệp của certifi. Không đọc được chứng chỉ thì `http://` vẫn chạy. Mục hỏng trong `ca_dir` được bỏ qua.
- Theo luật của OpenSSL: chứng chỉ được tin phải tự ký và còn hạn; chứng chỉ trung gian trong danh sách chỉ giúp nối chuỗi, không đủ để tin. Máy chủ đưa ra chính chứng chỉ CA được tin thì chứng chỉ đó phải dùng được cho máy chủ (`trusted.rs`).
- httpx khác bản, hoặc cấu hình mà httpx từ chối: Python tự làm việc đó.
- Mật khẩu proxy không vào log. Mã chung: `rust/crates/thinkos-http`.

## 4. Engine API

Chỗ cắt nằm TRONG `_cc_tool_loop` (sau phần cổng lịch, ngay trước `for _vong in range`) và trong `anthropic_chat_with_mcp` (trước vòng lặp). Nhờ vậy mọi nơi gọi (dashboard, Telegram, bot, việc nền) đều đi qua, và phần đọc lịch, ép gọi công cụ, chọn tham số suy nghĩ vẫn ở Python.

Chỉ giao cho Rust khi `transport is None` và `openai_switch is None`.

Việc (`job`): xem `EngineJob`. Python tính sẵn URL, header, trường thêm, số vòng, ngân sách; Rust không đọc `settings.json` cho việc này.

| Khung Rust gửi | Python làm |
|---|---|
| `event` | `yield` nguyên văn |
| `call` {id, name, args} | `args` là chữ JSON đúng như nhà cung cấp viết; Python đọc bằng `json.loads`, hỏng thì `{}`. Chạy `_schedule_tool_allowed`. Được phép thì `yield tool_call` rồi gọi công cụ trong ngữ cảnh của lượt. Trả `result` {id, text}, `text` đã qua nén và cắt (không gồm phần thay kết quả trùng) |
| `steer` | Trả `steer` {text} từ `INBOX.take_note_current()` |
| `note` {what, ...} | Ghi nhớ ở Python: `limit`, `fast`, `no_stream`, `binding_off`; `request` là số đo cho `TEAM_REQUEST_OBSERVER`; `saving` {kind, tool, raw_chars, sent_chars} là phần tiết kiệm nhờ thay kết quả trùng, cho trang Mức dùng |
| `end` | Hết lượt |

Rust làm, theo đúng thứ tự của Python: cắt kết quả cũ, thay kết quả trùng bằng tham chiếu, dựng yêu cầu, gửi, gộp stream, cộng token, gọi công cụ lần lượt, phanh lặp, nhắc sắp hết vòng, chèn tin của chủ, báo lỗi. Mất kết nối giữa chừng mà chưa có `end`: Python báo một lỗi, không có `tam_thoi`.

**JSON chỉ Python đọc được** (NaN, Infinity, `1e400`, số nguyên ngoài 64 bit, hàng trăm tầng lồng nhau) không làm mất mẩu stream hay tham số: Rust giữ nguyên chữ của phần đó và trả lại trong lịch sử đúng như Python (`pyjson.rs`). Số nguyên ngoài 64 bit có sẵn trong việc cũng tới nhà cung cấp đúng từng chữ số.

**Giới hạn.** Một dòng của stream, một câu trả lời trọn vẹn, và tổng những gì gom từ một stream: mỗi thứ tối đa 64 MiB. Quá thì báo lỗi `ResponseTooLarge`, không gửi lại. Python không có giới hạn này.

**Thời gian** như httpx: 15 giây để nối (và 15 giây nữa cho TLS), 180 giây để gửi hết yêu cầu, rồi 180 giây cho mỗi lần chờ câu trả lời. Nhà cung cấp trả lời khi yêu cầu chưa gửi xong (413 cho yêu cầu quá dài) thì dùng câu trả lời đó, không gửi lại. Trên Windows việc này cần hai luồng riêng cho mỗi kết nối (`eager.rs`).

`thu_lai_khi_tam_thoi` vẫn bọc ngoài ở Python, không đổi.

## 5. MCP và quyền

Chỗ cắt là lớp phiên trong `mcp_client.py` (`McpStdioSession`, `McpHttpSession`). `SessionPool` giữ nguyên ở Python: giới hạn, dấu "đang bận", OAuth, thử lại. Mỗi phiên là một kết nối `open: "mcp"`; đóng kết nối là đóng phiên và dọn cả cây tiến trình.

Một kết nối là **một phiên MCP chạy nhiều yêu cầu cùng lúc**. Python gửi `{"id", "ask", "timeout_ms", ...}`, `id` tăng từ 1; câu trả lời mang cùng `id` và về theo thứ tự bất kỳ.

| | stdio | HTTP |
|---|---|---|
| Nhiều yêu cầu | Ghi ra ngay, ghép câu trả lời theo `id`. Python vẫn giữ khóa của `McpStdioSession`: mỗi lúc một lời gọi | Chạy song song, chung một `Mcp-Session-Id`, bắt tay một lần |
| `timeout_ms` | Cả yêu cầu | Khoảng im lặng dài nhất của máy chủ (60 giây, như httpx), thêm 10 giây để kết nối. Cả yêu cầu tối đa 1 giờ |
| `{"id", "ask": "cancel"}` | Chưa ghi thì không bao giờ ghi. Đã ghi thì để yên, câu trả lời muộn bị bỏ qua | Chưa gửi thì không gửi. Đang chạy thì ngắt |

Yêu cầu đã hủy không có câu trả lời. Python gửi `cancel` mỗi khi người gọi bỏ đi.

- Tiến trình stdio tự thoát: Rust gửi một khung `id: 0` với `failed` và lý do. Phiên đó coi như chết; yêu cầu sau đó nhận `ConnectionError`, `sent: false`.
- Máy chủ stdio trả lỗi cho `initialize`: phiên vẫn dùng được, như Python. Máy chủ HTTP thì không.
- JSON sâu quá 128 tầng: tham số thì từ chối riêng lời gọi đó (`ValueError`, `sent: false`); câu trả lời của máy chủ thì báo lỗi ngay (`sent: true`). Chỗ này khác Python, vốn đọc được sâu hơn.
- Câu trả lời có số nguyên dài quá 4.300 chữ số: Python không đọc được, nên Rust báo lỗi riêng lời gọi đó, không gửi số ấy qua đường nối. `ValueError` không đóng phiên: các lời gọi khác chạy tiếp.
- Tham số có khóa `$serde_json::private::Number`: Python từ chối, lời gọi chưa được gửi đi. serde_json sẽ đọc nó thành một con số, khác với thứ chủ đã duyệt.
- `id` trong câu trả lời so theo giá trị số: `1.0` là `1`.
- Cookie của máy chủ HTTP được giữ trong suốt phiên, như httpx. Phiên mới thì bắt đầu lại.
- Luồng sự kiện được đọc theo `charset` mà máy chủ khai. Khác Python: `iso-8859-1` được hiểu như trình duyệt (windows-1252), bảng mã không tương thích ASCII (UTF-16) thì đọc như UTF-8, và trang lỗi HTTP luôn đọc là UTF-8.

Mỗi lời gọi công cụ mang `gate` {rule, perm, mode, account}. Rust tự phân loại và xét lại ngay trước khi gửi, bằng bản chuyển của `mcp_catalog.classify` và `allowed`:

- `gate` thiếu trường, hoặc mức quyền lạ: từ chối riêng lời gọi đó, phiên vẫn chạy.
- `gate` là `null`: chỉ dành cho đường không qua hub (nút Kiểm tra, kênh Zalo). Python phải ghi rõ `"gate": null`; thiếu khóa `gate` là lỗi.
- Lời gọi đã được chủ duyệt ở chế độ `gated` mang `"approved": true`.
- Chế độ `write` của Python (một lệnh ghi chủ vừa xác nhận) được gửi sang là `full`.

Khi máy chủ MCP báo `notifications/tools/list_changed`, câu trả lời kế tiếp mang `"tools_changed": true`. Thiếu nó thì Python chỉ thấy danh sách công cụ mới sau tối đa 10 phút.

Transport `internal` và kết nối Zalo cá nhân (một socket mỗi tài khoản) ở lại Python.

## 6. `claude` và `codex`

Kết nối `open: "process"`. Python dựng sẵn lệnh, môi trường và thư mục; Rust chạy tiến trình, bơm stdin, stdout, stderr và giữ cả cây. Bộ hook, quyền và ánh xạ sự kiện của Claude vẫn do SDK ở Python xử lý trong đợt này, qua một `Transport` riêng.

| Kết thúc | Việc nền mà lượt để lại |
|---|---|
| Tiến trình tự thoát, hoặc Python đóng stdin | Giữ lại. `tien_trinh_nen.py` nhận theo dõi |
| Python yêu cầu dừng, mất kết nối, Rust chết | Dọn cả cây |

Tiến trình vừa tự thoát thì Rust thả ngay phần việc nền và gửi khung `left` {code}; lệnh dừng đến sau đó không đụng được tới phần ấy nữa. Khung `exited` vẫn là khung cuối, sau khi đọc hết đầu ra (chờ tối đa 2 giây nếu việc nền còn giữ ống). Python có mã thoát từ khung `left`, không phải chờ đầu ra.

Python tự chạy chương trình khi nó là tệp `.cmd` hoặc `.bat` và có tham số chứa xuống dòng: Rust từ chối lời gọi đó, `subprocess` thì cắt tham số tại chỗ xuống dòng.

Trên Unix đi qua tiến trình canh. Trên Windows dùng Job Object nhưng phải thả cây khi kết thúc bình thường.

Phía Python: `server/rust_process.py` giữ một tiến trình trên một kết nối; `server/claude_rust_process.py` đặt nó dưới Transport sẵn có của SDK, nên lệnh, môi trường và lỗi vẫn do SDK dựng. Codex (`exec` và `app-server`) gọi `rust_process.popen` thay `subprocess.Popen`. `pid` trên Unix là tiến trình canh. Khi bị dừng trên Unix, engine nhận SIGTERM và có 2 giây trước khi bị giết, vì nó có thể đang ghi tệp đăng nhập.

## 7. Công tắc

`THINKOS_RUST_ENGINE`: danh sách trong `api,mcp,process`, hoặc `0` để tắt hết. Mặc định `api,mcp`. `process` tắt cho tới khi thử với `claude` thật: Python chỉ giao khi biến này gọi đúng tên `process`, nên bình thường không có lệnh hay biến môi trường nào của `claude`, `codex` đi qua đường nối và SDK không bị đổi.

Biến này có tác dụng ở cả hai nơi: máy chủ Rust đọc khi khởi động, Python đọc lại trước mỗi việc. Nhờ vậy ghi trong `.env` cũng tắt được một phần; bật một phần mà Rust đang tắt thì không.

Python chạy một mình (`python main.py`) không có đường nối nên giữ nguyên như cũ.

## 8. Cách kiểm

| Kiểm | Cách |
|---|---|
| Engine | Nhà cung cấp giả phát cùng kịch bản cho Python và cho Rust. So sự kiện, từng yêu cầu gửi đi, từng lời gọi công cụ |
| Quyền | So `classify` và `allowed` trên mọi công cụ trong catalog nhân mọi mức quyền và chế độ, cộng tên sinh ngẫu nhiên. Chỗ cố ý khác (mức lạ) liệt kê riêng |
| Phiên MCP | `tests/contract/mcp_sessions.py` chạy cùng kịch bản trên phiên của Python và của Rust: dừng, dừng hai lượt, gọi song song, số lớn, im lặng lâu, đóng giữa lời gọi, tiến trình tự thoát |
| Cổng 4 | Qua `/ws` thật với nhà cung cấp giả và MCP giả: lượt có công cụ; mức chỉ đọc không gửi được gì; đóng trình duyệt giữa lượt thì lượt vẫn chạy xong và lưu lại; bấm dừng thì không có thêm lời gọi nào |
| Tiến trình | 8 kịch bản `live` và bài dập thử, trên Windows và Linux |
| Tốc độ | Thời gian tới chữ đầu và chi phí mỗi vòng công cụ, so với Python |

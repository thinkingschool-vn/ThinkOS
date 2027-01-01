# Đợt 2: đặc tả vỏ Rust

Ngày: 2026-12-31. Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md), mục 1 (quyết định), mục 5 (Đợt 2).

```
trình duyệt, tunnel, công cụ trên máy
        |  JAVIS_HOST:JAVIS_PORT (cổng công khai)
  thinkos-server (Rust)
        |-- /static/* phục vụ được y như Python  -> đọc thẳng dashboard/
        |-- POST /auth/login                     -> kiểm mật khẩu + mã 2FA, gửi kèm kết quả kiểm
        |-- mọi thứ khác (HTTP, WebSocket)       -> chuyển nguyên vẹn
        v  127.0.0.1:<cổng ngẫu nhiên>, mỗi yêu cầu kèm khóa dùng chung
  server/thinkos_bridge.py  -> trả lại đúng địa chỉ người gọi -> main.app (không đổi)
```

## 1. Nguyên tắc

1. **Python vẫn là nơi quyết định quyền.** Rust không tự cho ai qua. Rust chỉ nói thật ai đang gọi, để các hàm sẵn có (`_direct_local_request`, `_on_this_machine`, `_network_request`, `_local_tool_call`, `BotShield`, `WebSocketGuard`) quyết định y như khi không có Rust.
2. **Chỉ Python ghi** `settings.json`, phiên đăng nhập và nhật ký bảo mật.
3. **Không chắc thì chuyển cho Python.** Mọi đường tắt của Rust (tệp tĩnh, kiểm mật khẩu) đều có đường lui là Python tự làm.
4. Rust **không thêm, không sửa, không bỏ** header chuyển tiếp (`X-Forwarded-*`, `Forwarded`, `Via`...). Thêm một cái là công cụ trên máy bị coi là người ngoài; bỏ một cái là người ngoài được coi là máy nội bộ.

## 2. Hợp đồng giữa Rust và Python

### 2.1 Khởi động

- Rust mở cổng công khai trước, trên mọi địa chỉ mà tên máy chỉ tới (`localhost` là cả `127.0.0.1` lẫn `::1`). Một địa chỉ bận thì thoát mã 1, chưa chạy Python.
- Rust chạy `<python> <gốc>/server/thinkos_bridge.py`, nối stdin và stdout, stderr dùng chung. Môi trường giữ nguyên, trừ `JAVIS_HOST` và `JAVIS_PORT` đặt theo **địa chỉ công khai của Rust** (để `require_login()` và các công cụ gọi `127.0.0.1:JAVIS_PORT` vẫn đúng). Khóa không bao giờ nằm trong môi trường hay dòng lệnh.
- Rust ghi một dòng vào stdin: `{"v":1,"key":"<64 ký tự hex>"}`. Khóa 32 byte ngẫu nhiên từ hệ điều hành, mới cho mỗi lần chạy Python.
- Python mở socket ở `127.0.0.1` cổng 0, in `THINKOS-BRIDGE {"v":1,"port":<cổng>}` **trước khi** nạp `main`. Khi server nhận yêu cầu được thì in `THINKOS-BRIDGE {"v":1,"ready":true,"state_dir":"<đường dẫn>"}`. Mọi dòng stdout khác Rust chép lại ra stdout của mình.
- stdin đóng (Rust thoát hay chết) thì Python tắt êm. Tiến trình con của Python không được thừa kế ống stdin này.
- Trước khi sẵn sàng, Rust trả 503 kèm `Retry-After: 1`.
- Python không sẵn sàng sau 30 phút (từ Đợt 6, trước đó là 5): Rust giết nó và coi như một lần chết.
- Python thoát bất ngờ: Rust chạy lại với khóa mới, chờ tăng dần 1, 2, 4, 8 giây. Quá 5 lần trong 5 phút thì Rust thoát mã 1 để trình giám sát xử lý.
- Từ lúc Rust bảo Python dừng, hoặc thấy nó đã chết, Rust không gửi gì tới cổng đó nữa. Python tự dừng (nhận tín hiệu từ nơi khác) thì có 15 giây, quá hạn tự thoát để Rust mở lại. Python giữ cổng tới khi tiến trình thoát hẳn, để chương trình khác không chiếm được mà nhận khóa và cookie.
- Rust được bảo dừng: ngừng nhận, đóng stdin, chờ tối đa 10 giây rồi mới giết tiến trình Python mà nó đã mở.

### 2.2 Header trên mỗi yêu cầu Rust gửi Python

| Header | Nội dung |
|---|---|
| `x-thinkos-key` | Khóa dùng chung |
| `x-thinkos-peer` | Địa chỉ thật của socket nối tới Rust, dạng `ip` rồi dấu cách rồi `cổng`, ví dụ `203.0.113.7 51234`, `::1 51234` |
| `x-thinkos-sign-in` | Chỉ ở `POST /auth/login`: kết quả kiểm, xem 2.4 |

- Rust **xóa mọi header bắt đầu bằng `x-thinkos-`** của người gọi, HTTP lẫn WebSocket, trước khi gắn của mình.
- Header khác, `Host`, đường dẫn và query giữ nguyên từng byte. Chỉ bỏ header theo chặng (`Connection` và những tên nó liệt kê, `Keep-Alive`, `Proxy-Connection`, `TE`, `Trailer`, `Transfer-Encoding`, `Upgrade`), trừ `Connection`/`Upgrade` của WebSocket. `Connection` không được dùng để bỏ `Host`, `Cookie`, `Authorization`, `Content-Length`, `Origin`, `Sec-Fetch-*` hay header chuyển tiếp: gặp trường hợp này trả 400.

### 2.3 Phía Python (`server/thinkos_bridge.py`)

Thứ tự: uvicorn (`proxy_headers=False`) -> lớp kiểm khóa -> `ProxyHeadersMiddleware` của uvicorn (`FORWARDED_ALLOW_IPS`, mặc định `127.0.0.1`) -> `main.app`.

- Thiếu khóa, sai khóa, hoặc `x-thinkos-key`/`x-thinkos-peer` lặp hay sai dạng: HTTP 403, WebSocket đóng trước khi nhận. Mọi đường, kể cả `/health`. So khóa bằng `secrets.compare_digest`.
- Đúng khóa: `scope["client"]` thành địa chỉ thật, xóa các header `x-thinkos-*` khỏi `scope`, đặt kết quả kiểm vào `scope["thinkos.sign_in"]`.
- uvicorn đặt `timeout_keep_alive` 75 giây. Rust bỏ kết nối rảnh sau 60 giây, để không gửi vào kết nối vừa bị đóng.
- Chạy `thinkos_bridge.py` không có khóa trên stdin thì thoát với lỗi rõ, không bao giờ chạy hở.
- `python server/main.py` và `uvicorn main:app` vẫn chạy như cũ (đường quay lại).
- Chạy sau Rust thì nút cập nhật trong app từ chối (trừ Docker), vì `updater.py` dừng và mở tiến trình giữ cổng công khai, tức là Rust chứ không phải Python.

### 2.4 Kết quả kiểm đăng nhập

Rust đọc `settings.json`, giải mã khóa 2FA, kiểm, rồi chuyển **nguyên** yêu cầu sang Python kèm một dòng JSON:

```json
{"v":1,"auth":"<sha256>","password_sha256":"<sha256>","code_sha256":"<sha256>",
 "password_ok":true,"totp_step":59000000}
```

- `auth` = SHA-256 của các dòng nối bằng `\n`: `password_hash`, `salt`, `1`/`0` (2FA bật), khóa 2FA đã giải mã (rỗng nếu không giải được), rồi mỗi mã khôi phục một dòng `hash:salt`.
- `password_sha256`, `code_sha256` = SHA-256 của đúng chuỗi trong form (thiếu `code` thì chuỗi rỗng).
- `totp_step`: bước TOTP khớp và lớn hơn `last_step`. Chỉ tính khi `password_ok`.
- Mã khôi phục luôn để Python kiểm. Rust không biết tên đăng nhập có đúng không, nên băm thêm sau khi mật khẩu đúng là để lộ điều đó qua thời gian trả lời. Vì vậy Rust luôn băm đúng hai lần.
- Python chỉ dùng kết quả khi nó là **đúng** và **cả ba** giá trị SHA-256 khớp với thứ chính nó đọc được. Còn lại thì tự kiểm như cũ. Bước TOTP phải gần giờ hiện tại, lớn hơn `last_step` hiện tại, và do Python tiêu.
- Khóa sau nhiều lần sai, nhật ký, phiên, cookie, câu báo lỗi, tài khoản khác chủ: vẫn là mã Python cũ.
- Rust không gửi kết quả khi: cả form chưa tới trong 5 giây, đang có 32 form khác được đọc, trong 60 giây qua người gọi đó có một lượt mà Python không đếm (câu trả lời khác 200 và 401, hoặc họ ngắt trước khi có câu trả lời), mã dài quá 64 ký tự, hết chỗ kiểm (tối đa 2 việc cùng lúc), form lạ, trường lặp, thân quá 64 KiB, `settings.json` hỏng, kiểu dữ liệu lạ, `code` có ký tự ngoài ASCII.
- Đổi mật khẩu, bật/tắt 2FA, tạo tài khoản: chuyển thẳng sang Python, vì cả thao tác là ghi.

### 2.5 Tệp tĩnh

Rust chỉ tự trả `GET`/`HEAD /static/<đường dẫn>` khi mọi điều sau đúng, còn lại chuyển Python:

- Tệp thường nằm trong `dashboard/`, đường dẫn không có `%`, `\`, `..`, đoạn rỗng hay ký tự điều khiển, không đi qua liên kết ra ngoài.
- Không phải `.js`/`.css` mà Python nén gọn, không phải gói gộp, không phải ảnh gói giao diện có thể thay.
- Phần mở rộng nằm trong bảng kiểu cố định; không có `Range`, `If-Range`.
- Không có dấu hiệu bot theo `bot_shield`; Host đúng dạng; Host là IP hay `localhost`, hoặc máy đã đặt mật khẩu.

Kết quả (mã, thân, `content-type`, `etag`, `last-modified`, `cache-control`, `x-robots-tag`, `vary`, 304, nén gzip) phải giống Python.

## 3. Proxy

- Luồng hai chiều, không gom: SSE về từng mẩu, tải lên không nằm hết trong RAM. Giữ `Content-Length` (Python từ chối tải lên không có nó).
- Người gọi ngắt thì kết nối sang Python cũng ngắt ngay.
- WebSocket: chuyển lời bắt tay, chỉ khi Python trả 101 mới nối hai đầu và chép byte. Không đọc khung. Lời từ chối của Python trả nguyên cho người gọi. Chỉ `Upgrade: websocket` với `GET` được nâng cấp.
- Không yêu cầu nào đã tới Python được gửi lại, kể cả `GET`.
- Python không trả lời được: 502. Không đặt hạn cho câu trả lời (workflow chạy lâu). Nối tới Python quá 5 giây là lỗi.
- Tối đa 1.024 yêu cầu cùng lúc sang Python, 128 cho một địa chỉ công khai (IPv6 tính theo /64). Địa chỉ nội bộ chỉ chịu mức chung, vì có thể là tunnel hay proxy của nhiều người. Hết chỗ: 503 kèm `Retry-After: 1`.
- Người gọi ngừng gửi thân quá 120 giây, gửi nhỏ giọt dưới 256 byte mỗi giây quá lâu, hoặc thân hỏng: 400. Kết nối sang Python bị bỏ dở thì đóng bằng reset khi biết Python đã nhận nó, để không giữ cổng của máy (giới hạn và cách đóng hiện nay: [dot-6-dac-ta.md](dot-6-dac-ta.md), mục 5).
- Mở mọi địa chỉ (`0.0.0.0`, `::`) thì phải mở được cả loopback ở cổng đó, để không có chương trình khác đứng ở `127.0.0.1`.
- Có hạn đọc header 30 giây để kết nối treo không giữ chỗ.
- `GET /health` có 16 chỗ để dành: chỗ thường hết thì vẫn hỏi được máy chủ còn sống không, để bộ canh không khởi động lại nhầm.
- `GET /healthz` do Rust trả, không cần Python: `status` là Rust còn sống, `ready` là Python đã sẵn sàng.
- Nhật ký không ghi query, cookie, khóa hay thân.

## 4. Crate

| Crate | Có gì |
|---|---|
| `thinkos-types` | Lời chào, header, kết quả kiểm: kiểu và tên, không đọc ghi |
| `thinkos-config` | Biến môi trường và cờ dòng lệnh, đọc `settings.json`, giải mã Fernet, PBKDF2, TOTP, `judge()` |
| `thinkos-server` | Lắng nghe, chạy Python, proxy, tệp tĩnh |

Cờ: `--host`, `--port`, `--python`, `--app-root`. Biến: `THINKOS_HOST`, `THINKOS_PORT` (rồi `JAVIS_*`), `THINKOS_PYTHON`, `THINKOS_APP_ROOT`. Cờ thắng biến. Không có `--app-root` thì tìm `server/thinkos_bridge.py` từ thư mục hiện tại rồi từ chỗ tệp chạy đi ngược lên. Không có `--python` thì `.venv` trong gốc, rồi báo lỗi.

## 5. Nghiệm thu

1. `tests/contract` qua Rust ra kết quả giống qua Python. `known_issue` không tính là khác.
2. Test ranh giới mới xanh trên **cả hai**: người gọi từ `127.0.0.2` (không phải máy nội bộ theo luật của Python) và người gọi có header chuyển tiếp không vào được `/hub/mcp`, `/hub/inbox-copy`, `/reminders`, `/reminders/cancel`, `/reminders/update`, `/telegram/send-file`, `/zalo/push`; giả header `x-thinkos-*` không đổi được gì; gọi thẳng cổng Python bị 403.
3. Dashboard chạy qua Rust trong trình duyệt thật.
4. Rà bảo mật độc lập không còn lỗi nặng.
5. Có số RAM, khởi động, độ trễ của Python một mình và Rust cộng Python.

## 6. Không làm trong đợt này

- Không đổi cách cài và chạy mặc định (`setup.bat`, Docker, systemd vẫn mở Python thẳng).
- Không TLS, không HTTP/2, không tự đọc tệp `.env` ở Rust. Python vẫn đọc cho phần của nó, và báo khi `JAVIS_HOST`, `JAVIS_PORT` trong đó bị bỏ qua. Host công khai trong `.env` thì vẫn bắt đăng nhập.
- Không chuyển route nghiệp vụ nào.
- Không diệt tiến trình cháu (CLI, MCP) khi Python chết đột ngột. Trên Linux chạy bằng systemd thì cgroup lo phần này.

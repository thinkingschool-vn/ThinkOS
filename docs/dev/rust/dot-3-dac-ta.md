# Đợt 3: đặc tả phần đọc dữ liệu và brain

Ngày: 2026-12-31. Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md). Vỏ Rust: [dot-2-dac-ta.md](dot-2-dac-ta.md).

```
trình duyệt -> Rust --(yêu cầu gốc + "tôi làm được việc này")--> Python: kiểm quyền, tham số, brain
                Rust <-- phiếu việc (đường dẫn, tham số đã chuẩn hóa) --- hoặc câu trả lời đầy đủ như cũ
                Rust đọc SQLite / đi thư mục, dựng JSON -> trình duyệt
```

## 1. Quyết định

1. **Python là bên ghi duy nhất của mọi cơ sở dữ liệu** tới hết Đợt 3. Rust chỉ mở `conversations.db` để đọc. Lý do: khoảng 210 chỗ ghi nằm trong lượt chat và việc nền còn chạy ở Python, nhiều chỗ ghi chung một giao dịch.
2. **Python là bên quyết định quyền.** Rust không chép luật quyền, luật brain hay luật đường dẫn.
3. **Chỉ chuyển route mà Rust nhanh hơn rõ.** Hỏi Python đã tốn 1,2 đến 1,9 ms, nên route Python trả trong 2 đến 3 ms thì để nguyên.

### Bảng bên ghi

| Cơ sở dữ liệu | Bên ghi | Rust |
|---|---|---|
| `conversations.db` | Python | Chỉ đọc |
| Mọi SQLite khác trong thư mục trạng thái (`kanban`, `team`, `customer_conversations`, `workflow_runs`, `resonance`, các chỉ mục `*_recall.db`, `memory_index.db`...) | Python | Không mở |
| `cache/graph/*.json` | Python | Không dùng. Rust giữ bộ nhớ đệm trong RAM |
| Tệp trong brain | Python, CLI AI, người dùng | Chỉ đọc |

Quay lại Python: chạy `python server/main.py` như cũ. Không có dữ liệu nào do Rust tạo ra để mất.

## 2. Phạm vi

Mốc Python đo trên máy này: 500 phiên, 18.400 tin, 3.000 ghi chú, trung vị.

| Việc (`kind`) | Route | Python |
|---|---|---|
| `sessions.list` | `GET /sessions` | 4,7 ms; 500 phiên: 23 ms |
| `sessions.search` | `GET /sessions/search` | 31 ms |
| `sessions.get` | `GET /sessions/{id}` | 9,2 ms (200 tin) |
| `files.search` | `GET /files/search` | tên: 182 ms; nội dung: khoảng 1.500 ms |
| `graph` | `GET /graph` | 39 ms; lần đầu 382 ms |

**Để lại Python trong đợt này:**

| Route | Lý do |
|---|---|
| `/sessions/{id}/messages`, `/pins`, `/files/list`, `/files/read`, `/files/raw`, `/graph/counts` | Python trả trong 1,2 đến 3,6 ms, chuyển không nhanh hơn |
| `/files/mdindex` | 172 ms, đáng chuyển, nhưng cần đọc YAML giống PyYAML 1.1. Làm riêng |
| `/memory/*` | Lệnh đọc cũng ghi vào brain (sửa thư mục, tạo `MEMORY.md`) |
| Tìm wiki | Không có route, chỉ là công cụ trong lượt chat. Đợt 4 |
| `/ws/graph` và mọi `POST` | Dính sự kiện, khóa trong tiến trình, `settings.json` |

## 3. Phiếu việc

- Rust thêm `x-thinkos-can: <kind>` vào yêu cầu `GET` có đường dẫn khớp đúng bảng trên. Mọi header khác như Đợt 2. Lớp kiểm khóa đặt nó vào `scope["thinkos.can"]`.
- Route của Python, **sau** mọi lớp bảo vệ và sau khi đã chuẩn hóa tham số, trả phiếu thay vì tự làm: mã 200, `content-type: application/x-thinkos-plan`, header `x-thinkos-plan: <kind>`, thân JSON theo `thinkos-types::plan`.
- Mọi trường hợp khác Python trả lời đầy đủ như cũ: lỗi quyền, sai tham số, không có phiên, câu hỏi rỗng, hay bất cứ điều gì nó không chắc. Rust chuyển nguyên câu trả lời đó.
- Rust chỉ nhận phiếu khi nó đã xin đúng `kind` đó, mã 200 và cả hai header khớp. Header `x-thinkos-*` không bao giờ đi tới người gọi. Người gọi không thể xin phiếu: header của họ bị xóa từ Đợt 2.
- Câu trả lời của Rust giữ header của Python (`set-cookie`, `x-robots-tag`, `server-timing`...), trừ những header mô tả thân.
- Rust làm phiếu mà lỗi (DB khóa, thiếu cột, tệp hỏng): ghi nhật ký, gửi lại yêu cầu **không có** `x-thinkos-can` để Python tự làm. Chỉ là `GET` nên làm lại được.
- `sessions.get` chỉ thành phiếu khi xin cả hội thoại hoặc hơn 50 tin: với vài tin cuối, đo thấy đi vòng qua phiếu chậm hơn Python tự đọc.
- `THINKOS_RUST_READS=0` tắt hẳn: Rust không xin phiếu nữa.
- Mỗi loại việc có chỗ chạy riêng, để việc vài mili giây không phải chờ việc vài giây: chat 2 đến 8 chỗ; tìm trong chat, bản đồ, tìm theo tên, tìm trong nội dung mỗi loại 2 chỗ. Chờ chỗ tối đa 0,3 đến 2 giây, hết thì Python làm.
- Một việc chạy quá 20 giây thì Python trả lời thay. Người gọi bỏ đi hoặc quá giờ thì việc tìm kiếm dừng lại. Việc kẹt hẳn (ổ mạng chết) trả lại chỗ khi hết giờ; chừng nào nó chưa xong thì thư mục đó để cho Python.
- Thư mục mà Rust không đọc được giống hệt Python, hoặc thư mục hay cơ sở dữ liệu đã quá giờ, được để cho Python trong 10 phút, riêng từng loại việc.
- `POST /batch` chạy trong Python, không đi qua đây: kết quả phải giống nhau.

## 4. `thinkos-store`

- `rusqlite` bundled có FTS5. Mở chỉ đọc (`SQLITE_OPEN_READ_ONLY`, `query_only`, chờ khóa 5 giây). Không tạo tệp, không đổi `journal_mode`, không migration, không giữ giao dịch mở giữa hai yêu cầu.
- Kết nối gắn với một lần chạy Python: Python dừng thì đóng hết.
- Câu lệnh, thứ tự cột, thứ tự hàng, luật ghim, chưa đọc, `loc_brain`, làm sạch câu FTS5 và đường lui LIKE: giống `server/sessions.py`. Cột của `sessions` đọc động vì thứ tự tùy lịch sử nâng cấp.

## 5. `thinkos-brain`

- `files.search`: cùng luật khớp, thứ tự và giới hạn như `files_search`. Đọc tệp song song nhưng kết quả phải đúng như đi tuần tự.
- `graph`: cùng luật như `graph_builder.py`. Đọc song song, nhớ theo (mtime ns, size) trong RAM, có trần. ETag đổi khi và chỉ khi kết quả có thể đổi; giá trị không cần giống Python.
- Không bao giờ đi ra ngoài `root` trong phiếu theo cách mà Python không đi.

## 6. JSON

Giống từng byte sau khi giải nén: thứ tự khóa, số thực kiểu Python (`1.0`, `1e+16`), không thoát ký tự Unicode, bản gọn. Nén gzip khi Python nén.

## 7. Nghiệm thu

1. Test hợp đồng qua Rust vẫn giống qua Python.
2. Bộ so sánh mới: cùng dữ liệu, cùng yêu cầu, so thân và header giữa Python và Rust, trên brain mẫu và dữ liệu sinh ra có ca khó.
3. Mọi `kind` nhanh hơn Python ở trung vị, đo bằng cùng công cụ, cùng máy. `kind` nào không nhanh hơn thì trả về Python.
4. Thử quay lại: chạy Rust, ghi dữ liệu, tắt, mở Python một mình, không mất gì; `PRAGMA integrity_check` đạt.
5. Kiểm độc lập không còn lỗi nặng.

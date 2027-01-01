# Đợt 5: đặc tả việc nền, phạm vi gọn

Ngày: 2027-01-01. Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md). Trưởng kỹ thuật chọn phạm vi gọn ngày 2027-01-01.

## 1. Phạm vi

**Cổng 5:** không việc nào chạy hai lần khi Rust và Python cùng bật; khởi động lại không mất việc. Trong đợt này "việc" là nhắc hẹn, vòng lặp và việc Kanban.

| Phần | Ở đâu sau đợt này |
|---|---|
| Khoá một tiến trình cho một thư mục dữ liệu | Python |
| Nhịp đồng hồ của nhắc hẹn và vòng lặp, sổ ghi từng lần chạy, chạy lại sau khi bị cắt | Rust, crate `thinkos-jobs` |
| Luật "khi nào tới hạn", chạy lượt AI, ghi `reminders.json`, `loop-state.json` | Python, một nơi duy nhất |
| Kanban, workflow, team | Python. Chỉ thêm khoá và bản sửa |
| Telegram, các kênh, `/ws`, các đồng hồ khác | Python, không đổi |

Kanban, Telegram và `/ws` không chuyển vì phần chạy thật (soạn lượt, bộ nhớ, công cụ, lưu chat) còn ở Python. Chuyển riêng chúng chỉ thêm lớp trung gian.

**Chưa nằm trong Cổng 5:** tin Telegram gửi lúc ThinkOS tắt vẫn bị bỏ qua như hiện nay, và lượt chat đang chạy vẫn theo sổ lượt cũ.

## 2. Khoá

`STATE_DIR/server.lock` là khoá của hệ điều hành (`msvcrt.locking`, `fcntl.flock`), tự nhả khi tiến trình chết. Tiến trình Python chạy máy chủ giữ nó suốt đời, lấy **trước** mọi việc khởi động.

| Tình huống | Hành vi |
|---|---|
| Lấy được | Chạy bình thường |
| Tiến trình khác đang giữ | Chờ tối đa 60 giây (bản cũ có thể đang tắt), rồi thoát với một dòng nói rõ |
| Hệ tệp không hỗ trợ khoá | Cảnh báo, chạy tiếp như hiện nay |
| Import `main` từ test hay công cụ | Không khoá |

Khoá thứ hai, `BRAINS_DIR/.thinkos-background.lock`, dành cho hai bản có thư mục dữ liệu khác nhau nhưng chung brain. Không lấy được thì bản này vẫn chạy, nhưng `schedules_run_here()` trả sai và Kanban không tự chạy; thử lấy lại mỗi 30 giây.

Tệp khoá không chứa gì ngoài số tiến trình. Nó không được xoá khi thoát.

## 3. Kết nối `clock`

Dùng đường nối của Đợt 4, loại mới `"open":"clock"`, một kết nối cho mỗi lần chạy Python. Python mở nó sau khi có khoá và app đã khởi động xong. Khi kết nối đang mở, nhịp 30 giây của Python **không** tự chạy nhắc hẹn và vòng lặp nữa. Mất kết nối nghĩa là máy chủ Rust đã chết: Python không tự chạy tiếp mà chờ tắt.

| Chiều | Khung | Nghĩa |
|---|---|---|
| Rust → Python | `ask_due {id}` | Mỗi 5 giây, không gửi khi câu trước chưa được trả lời |
| Python → Rust | `due {id, items}` | Các lần chạy tới hạn: `{kind, brain, item, slot, lane}` |
| Rust → Python | `fire {key, kind, brain, item, slot, attempt}` | Chạy. Chỉ gửi sau khi đã ghi sổ |
| Python → Rust | `refused {key, why}` | Không chạy: đã huỷ, đã tạm dừng, đã sửa, đang chạy tay |
| Python → Rust | `outcome {key, outcome}` | Đã chạy xong, **trước** khi báo cáo và ghi tệp. Tối đa 256 KiB |
| Rust → Python | `kept {key}` | Đã ghi kết quả vào sổ. Lúc này Python mới báo cáo và ghi tệp |
| Python → Rust | `settled {key}` | Đã báo cáo và ghi tệp |
| Rust → Python | `finish {key, ..., outcome}` | Sau khi khởi động lại: có kết quả nhưng chưa `settled`. Python báo cáo và ghi tệp, không chạy lại |
| Rust → Python | `give_up {key, ..., attempts}` | Bị cắt quá số lần. Python báo chủ và chuyển sang lần kế |

`kind`: `reminder`, `loop`. `brain` là đường dẫn gốc đã chuẩn hoá. `slot` là chữ: nhắc hẹn dùng `retry_of` hoặc `due_at`, cộng số lần thử lại; vòng lặp dùng `last_run`. `key` = băm của bốn trường.

`lane`: `notify` chạy song song tối đa 6; `task`, `script`, `loop` mỗi loại một việc một lúc, như hiện nay.

## 4. Sổ

`STATE_DIR/firings.sqlite3`, chỉ Rust ghi, WAL. Một bảng `firings`: `key` (khoá chính), `kind`, `brain`, `item`, `slot`, `state`, `attempts`, `outcome`, `created_at`, `updated_at`.

```
(chưa có) ──fire──▶ running ──outcome──▶ finished ──settled──▶ settled
                       │
             refused ──┴──▶ xoá dòng
```

- Ghi `running` và tăng `attempts` **trước** khi gửi `fire`.
- Dòng `running` của lần chạy Python trước là lần bị cắt ngang. Còn tới hạn thì chạy lại, tối đa **3** lần cho một `slot`, sau đó `give_up`.
- Dòng `settled` mà Python vẫn báo tới hạn: gửi `finish` một lần nữa, không chạy lại.
- Giữ 30 ngày.
- Không đọc được sổ: máy chủ vẫn chạy, kết nối `clock` bị từ chối, Python tự giữ nhịp như khi không có Rust.

## 5. Phía Python

- `due`, `fire`, `finish`, `give_up` là bốn hàm của nhắc hẹn và của vòng lặp. `_fire` tách thành **chạy** (trả `outcome`, JSON) và **kết** (báo cáo, ghi tệp). Kết chạy hai lần cho cùng `outcome` thì cho cùng kết quả: báo cáo dùng khoá chống trùng sẵn có, và tệp chỉ đổi khi `slot` còn đúng.
- `fire` đọc lại bản ghi ngay trước khi chạy và sau khi chờ khoá.
- Lượt của vòng lặp mang `job` cho `once_ledger` như nhắc hẹn, để lần chạy lại không gửi lại thứ đã gửi.
- "Chạy ngay" vẫn đi đường cũ và giữ chỗ trong cùng danh sách đang chạy.
- Chạy không có Rust (`python main.py`, hoặc tắt `jobs`): nhịp cũ, dùng chung hai nửa chạy và kết.

Sửa cùng lúc, vì chúng làm mất hoặc lặp việc:

| Lỗi | Sau khi sửa |
|---|---|
| `reminders.json` hỏng được đọc thành rỗng rồi bị ghi đè | Cất bản hỏng cạnh đó, không ghi đè, báo chủ một lần |
| `loop-state.json` hỏng làm mọi vòng lặp tới hạn cùng lúc | Như trên, và các vòng lặp của brain đó chờ một chu kỳ |
| Bước kiểm chứng của vòng lặp lỗi thì trạng thái không được ghi, nên chạy lại liên tục | Tính là một lần hỏng |
| Nhắc hẹn huỷ trong lúc xếp hàng vẫn chạy | Không chạy |
| Giờ mùa hè lùi lại làm cron trả về giờ đã qua | Luôn lớn hơn bây giờ |

## 6. Công tắc

`THINKOS_RUST_ENGINE` thêm phần `jobs`. Mặc định `api,mcp,jobs`.

Quay lui: đặt `THINKOS_RUST_ENGINE=api,mcp` hoặc chạy Python một mình. `reminders.json` và `loop-state.json` không đổi dạng. Bỏ sổ thì chỉ mất thông tin về lần đang dở.

## 7. Không đổi

Việc bị cắt ngang được chạy lại. Việc quá hạn khi máy tắt chạy một lần khi bật lại. Quyền mặc định vẫn là đầy đủ. Giờ yên lặng, số lần mỗi ngày, thử lại khi mất mạng giữ nguyên.

## 8. Cách kiểm

| Kiểm | Cách |
|---|---|
| Khoá | Hai máy chủ thật chung thư mục dữ liệu; chung brain khác thư mục dữ liệu; bản cũ bị giết rồi bản mới lên |
| Không chạy hai lần | Giết cứng Python, rồi Rust, ở từng bước của mục 3, nhiều lượt. Đếm số lượt AI giả, số báo cáo, số lời gọi công cụ giả |
| Không mất việc | Cùng kịch bản: mọi việc tới hạn đều có kết quả hoặc một báo cáo `give_up` |
| Giống Python | Cùng bộ nhắc hẹn và vòng lặp, cùng đồng hồ giả, chạy có và không có Rust: cùng báo cáo, cùng nội dung tệp |
| Đúng giờ | Độ trễ từ lúc tới hạn tới lúc chạy, khi máy rảnh và khi một bước khác của nhịp cũ đang bận |

## 9. Thử `claude` thật sau Đợt 4

Ngày 2027-01-01, năm lượt ngắn với mô hình Haiku, `claude` 2.1.358 trên Windows do máy chủ Rust mở (phần `process`, mặc định vẫn tắt). Cài đặt, hook và MCP của người dùng không được nạp.

| Lượt | Kết quả |
|---|---|
| Chữ | Đạt |
| Có công cụ | Đạt |
| Nối lại phiên cũ, có xin quyền | Đạt |
| Bấm dừng giữa chừng | Đạt, không sót tiến trình |
| Giết máy chủ Rust khi đang trả lời | `claude` tắt theo sau 0,1 giây |

Cách thử dùng thẳng Claude Agent SDK, không qua `/ws`. Chưa thử với AI thật: vòng chat bằng khoá API, `codex`, Linux, việc nền sống tiếp sau khi lượt kết thúc.

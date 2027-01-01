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
| Hệ tệp trả lời là không hỗ trợ khoá | Cảnh báo, chạy tiếp như hiện nay |
| Thư mục không thể chứa tệp khoá: chỉ đọc mà chưa có tệp, hoặc một thư mục mang tên đó | Như trên. Không ai giữ được khoá ở đó |
| Không mở được tệp khoá vì lý do khác: lỗi đĩa, hết số tệp được mở, ổ mạng chưa tới | Thử lại trong 60 giây đó, rồi thoát với một dòng nói rõ |
| Import `main` từ test hay công cụ | Không khoá |

Thoát vì khoá dùng mã 75. Máy chủ Rust thấy mã đó thì không mở Python lại: nó thoát theo với cùng mã và một dòng.

Khoá thứ hai, `BRAINS_DIR/.thinkos-background.lock`, dành cho hai bản có thư mục dữ liệu khác nhau nhưng chung brain. Nó chỉ bảo vệ những gì nằm trong brain: nhắc hẹn, vòng lặp, và lời nhắc của mục "Của tôi" (thói quen, lịch hẹn, danh sách buổi sáng).

| Tình huống | Hành vi |
|---|---|
| Lịch đang bật trên máy này | Lấy khoá. Không được thì `schedules_run_here()` trả sai, trang Việc nói lý do, thử lại mỗi 30 giây |
| Chủ tắt lịch trên máy này | Nhả khoá khi việc đang chạy đã xong, chậm nhất 30 giây sau đó, để máy kia chạy. Bật lại thì lấy lại |
| Không mở được tệp khoá | Chờ và thử lại. Chỉ câu trả lời "không hỗ trợ" của hệ điều hành mới cho chạy không khoá |
| Đã từng thấy bản khác giữ khoá | Lỗi nào sau đó cũng là "chờ", không bao giờ thành "không hỗ trợ" |

**Hai thư mục dữ liệu là hai sổ riêng.** Máy chủ này tắt giữa một lần chạy thì máy chủ kia chạy lại lần đó từ đầu, kể cả các lời gọi công cụ đã gọi: sổ ghi và sổ "làm đúng một lần" của máy chủ cũ không theo sang. Khi máy chủ cũ trở lại, nó không kết lần chạy ấy nữa nếu bên kia đã làm xong. Cần tránh hẳn điều này thì chỉ dùng một máy chủ.

### Bộ não nào được tự chạy việc

Mỗi máy chủ giữ một danh sách riêng trong thư mục dữ liệu của nó: `STATE_DIR/accepted_brains.json`. Việc tự khởi động (nhắc hẹn mọi kiểu, vòng lặp, việc Kanban, lời nhắc của mục "Của tôi", dọn tệp cũ) chỉ chạy ở các bộ não có trong danh sách. Một chỗ duy nhất quyết định: `server/accepted_brains.py`.

```
{"version": 1, "seeded": true, "brains": ["Shop"], "outside": ["/duong/dan"], "told": [], "synced": ["Shop"]}
```

`brains` là tên thư mục trong `BRAINS_DIR`, nên dời `BRAINS_DIR` không mất gì. `outside` là bộ não nằm nơi khác, ghi bằng đường dẫn. `told` là các bộ não đang chờ mà chuông đã báo. `synced` là các bộ não mà đồng bộ GitHub đã từng mang việc tự chạy vào. `seeded` luôn là `true`, chỉ để bản cũ đọc được.

| Vào danh sách | Ra khỏi danh sách |
|---|---|
| Lần đầu chạy bản này trên thư mục dữ liệu đã từng dùng (cập nhật): mọi bộ não đang có, trừ các trường hợp nói dưới đây | Xoá bộ não trong app, trên máy này hoặc qua đồng bộ GitHub |
| App tạo bộ não (kể cả bộ não mặc định, bộ não riêng của tài khoản) hoặc nhập từ tệp .zip. Không thành thì danh sách giữ như trước đó | Lần đầu tiên đồng bộ GitHub mang việc tự chạy từ máy khác vào bộ não đó |
| Chủ bấm **Cho phép tự chạy** trên trang Việc: `POST /brains/allow-background` | |

Không có gì khác thêm vào được: mở trang, xem danh sách, tạo việc, bật, tắt, chạy ngay, đặt làm mặc định, tệp nằm trong bộ não hay trong `BRAINS_DIR`. Đổi tên trong app chỉ đổi tên hiển thị, nên danh sách giữ nguyên.

- Bộ não đang chờ: mọi việc vẫn xem, sửa, lưu và "Chạy ngay" được. Trang Việc có một dòng kèm nút cho từng bộ não có việc tự chạy. Câu trả lời của các đường tạo và bật việc có thêm `waits`. Chuông báo một lần khi có việc tới giờ.
- Cài mới thì danh sách bắt đầu trống, kể cả khi `BRAINS_DIR` đã có sẵn bộ não chép từ nơi khác. Dấu hiệu "đã từng dùng" là một trong ba tệp `kanban.sqlite3`, `conversations.db`, `loop_config.json`.
- Hai máy chủ chung bộ não: mỗi máy chỉ chạy những gì được cho phép trên chính nó, cả khi vừa nhận khoá của máy kia.
- Cập nhật và vòng lặp: bản trước chỉ chạy vòng lặp ở bộ não đã ghi trong `loop_config.json`. Bộ não chưa được ghi ở đó, có vòng lặp đang bật và không có việc nào khác từng tự chạy thì nằm chờ. Nếu nó còn việc khác từng tự chạy thì cả bộ não được nhận, và chuông báo một lần tên các vòng lặp từ nay bắt đầu chạy.
- Cập nhật khi `BRAINS_DIR` còn trống (ổ đĩa chưa kịp gắn): danh sách nhận ngay tên các bộ não mà thư mục dữ liệu đã biết, tức là có ghi trong `loop_config.json`, có bảng việc, hoặc có trong bản sao của đồng bộ GitHub. Khi ổ đĩa gắn vào thì chúng chạy tiếp. Không có lần nhận thứ hai: bộ não nào khác xuất hiện sau đó, do chép tay hay do đồng bộ, đều chờ chủ bấm nút. Bộ não chỉ có nhắc hẹn hoặc việc của mục "Của tôi" mà thư mục dữ liệu chưa biết cũng chờ.
- Đồng bộ GitHub: lần đầu tiên một lần đồng bộ mang vào bộ não đang được phép một việc tự chạy chưa có ở đây (vòng lặp đang bật, nhắc hẹn đang chờ, việc còn mở trên bảng hoặc trong mục "Của tôi"), bộ não đó chờ chủ cho phép lại, dù nó đang có việc gì khác. Chuông báo ngay, trang Việc có dòng kèm nút. Sau đó tên nằm trong `synced` và các lần đồng bộ sau không đụng tới nữa.
- So với lúc đồng bộ bắt đầu, theo nội dung của việc. Tải việc của chính máy này lên không tính. Giờ hẹn thay đổi không tính. Vòng lặp được sửa ở máy khác thì tính.
- Bộ não đang chờ mà đồng bộ mang việc vào cũng được ghi vào `synced`, nên chủ chỉ phải cho phép một lần. App tạo hoặc nhập bộ não mới cùng tên, hoặc xoá bộ não, thì tên ra khỏi `synced`.
- Tên được gỡ trước khi tệp được chép vào. Không ghi được danh sách thì lần đồng bộ đó dừng lại và lần sau xét lại từ đầu.
- Máy đã đồng bộ từ trước khi cập nhật: các bộ não được nhận mà có trong bản sao của đồng bộ GitHub (`brains-backup`) được ghi vào `synced` ngay, nên việc đang chạy không bị dừng. Danh sách của bản chưa có `synced` cũng được bổ sung như vậy ở lần khởi động đầu, các bộ não trong đó giữ nguyên. Nếu nó có `seeded` là `false` thì lần nhận đang chờ được coi là đã xong.
- Danh sách mất mà thư mục dữ liệu này từng có nó (tệp dấu `accepted_brains.made`): coi như trống, chuông báo một lần, không nhận lại tự động. Mất cả hai tệp thì không phân biệt được với một lần cập nhật bị ngắt giữa chừng, nên được coi là cập nhật.
- Danh sách hỏng: coi như trống, bản hỏng được cất cạnh đó, chuông báo một lần. Chưa đọc được: coi như trống, thử lại mỗi 30 giây, không ghi đè. Không ghi được: một dòng nhật ký, nút bấm trả lời lỗi, bộ não mới tạo thì chờ. Việc xoá bộ não, lần nhận khi cập nhật và dấu "đã báo" có hiệu lực ngay trong lần chạy này và được ghi lại mỗi 30 giây cho tới khi thành.
- Danh sách nhận bộ não theo tên thư mục, không theo nội dung. Chữ hoa chữ thường (trên Windows) và cách ghép dấu không làm thành tên khác. Ai xoá một thư mục bằng tay rồi chép thư mục khác vào đúng tên đó thì bộ não mới vẫn được coi là bộ não cũ.

Nút bật tắt trên trang Việc luôn hiện, ở cả hai máy. Tắt lịch cũng tắt lời nhắc của mục "Của tôi" trên máy đó.

Việc Kanban và việc nhóm nằm trong thư mục dữ liệu của từng máy chủ, đã có `server.lock`, nên không chờ khoá này. Mỗi máy chủ chạy bảng việc của mình.

Tệp khoá không chứa gì ngoài số tiến trình. Nó không được xoá khi thoát.

`update.sh` và `bin/javis-stop.sh` dừng máy chủ cũ bằng `bin/stop-lib.sh`: báo dừng, chờ tối đa 15 giây, rồi ép dừng. Máy chủ cũ còn được tìm bằng số trong `server.lock`, vì nó đóng cổng trước khi dừng hẳn. Chỉ tiến trình chạy từ đúng thư mục này mới bị dừng.

Lần cập nhật đầu tiên lên bản có khoá vẫn chạy bằng kịch bản cũ, và máy chủ cũ không giữ khoá. Ai tự bật ThinkOS bằng tay nên dừng nó trước lần cập nhật đó.

## 3. Kết nối `clock`

Dùng đường nối của Đợt 4, loại mới `"open":"clock"`, mỗi lúc một kết nối. Python mở nó sau khi có khoá và app đã khởi động xong. Khi kết nối đang mở, nhịp 30 giây của Python **không** tự chạy nhắc hẹn và vòng lặp nữa.

**Khi kết nối đóng mà Python còn sống**, Python mở lại sau 5 giây. Việc đang chạy vẫn chạy tiếp, lời báo của nó chờ kết nối mới. Lời mở đầu kể các `key` Python còn đang làm: `{"running":[...]}`. Rust coi những việc đó là đang chạy, chỉ các dòng `running` còn lại mới là bị cắt ngang. Kết nối mới thay kết nối đã đóng; hai kết nối cùng lúc thì cái sau bị từ chối.

Python tự giữ nhịp trở lại khi Rust trả lời `off`, hoặc sau 12 lần thử không có kết nối nào sống quá một phút. Lần mở đầu tiên bị từ chối thì Python giữ nhịp ngay. Khi Python đang tắt thì không mở lại và không tự giữ nhịp.

| Chiều | Khung | Nghĩa |
|---|---|---|
| Rust → Python | `ask_due {id}` | Mỗi 5 giây, không gửi khi câu trước chưa được trả lời |
| Python → Rust | `due {id, items}` | Các lần chạy tới hạn: `{kind, brain, item, slot, lane}` |
| Rust → Python | `fire {key, kind, brain, item, slot, attempt}` | Chạy. Chỉ gửi sau khi đã ghi sổ |
| Python → Rust | `refused {key, why}` | Không chạy: đã huỷ, đã tạm dừng, đã sửa, đang chạy tay. Sau `kept`, `finish` hoặc `give_up`: chưa ghi được, hoặc lịch đang không chạy ở máy chủ này, sổ giữ nguyên kết quả. Cả hai trường hợp: 30 giây sau mới báo tới hạn lại |
| Python → Rust | `outcome {key, outcome}` | Đã chạy xong, **trước** khi báo cáo và ghi tệp. Tối đa 256 KiB |
| Rust → Python | `kept {key}` | Đã ghi kết quả vào sổ. Lúc này Python mới báo cáo và ghi tệp |
| Python → Rust | `settled {key}` | Đã báo cáo và ghi tệp |
| Rust → Python | `finish {key, ..., outcome}` | Sau khi khởi động lại: có kết quả nhưng chưa `settled`. Python báo cáo và ghi tệp, không chạy lại. Python bỏ qua kết quả này khi việc đã bị xoá, hoặc tệp đã có kết quả của một lần chạy sau và lịch đã sang lần khác. `outcome` là `null` khi sổ đã bỏ nội dung: Python không báo gì, chỉ chuyển sang lần kế |
| Rust → Python | `give_up {key, ..., attempts}` | Bị cắt quá số lần. Python báo chủ và chuyển sang lần kế |

`kind`: `reminder`, `loop`. `brain` là đường dẫn gốc đã chuẩn hoá. `slot` là chữ. `key` = băm của bốn trường.

- Nhắc hẹn: `retry_of` hoặc `due_at`, cộng số lần thử lại, cộng `renewed` nếu có. `renewed` là số đếm nhỏ trong bản ghi, chỉ tăng khi chủ cho chạy tiếp sau tạm dừng, hoặc sửa giờ hay nội dung. Nhờ nó lần chạy sau luôn là lần mới, kể cả khi giờ hẹn trùng một lần đã chạy.
- Vòng lặp: `last_run`, cộng `born`. `born` là mã ngẫu nhiên ghi vào `loop-state.json` khi vòng lặp chưa có trạng thái mà tới hạn. Xoá vòng lặp là xoá trạng thái, nên vòng lặp làm lại dưới tên cũ bắt đầu từ đầu. Khoá chống trùng của báo cáo và `job` của `once_ledger` cũng dùng `slot` này.

Mỗi bản ghi được đọc riêng: mã số thành chữ, thiếu giờ thì coi là đã tới hạn. Bản ghi không đọc được thì bỏ qua với một dòng nhật ký, các bản ghi khác vẫn chạy.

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
- Dòng `settled` mà Python vẫn báo tới hạn: trở về `finished` và gửi `finish` một lần nữa, không chạy lại.
- Dòng `settled` không còn được báo tới hạn: bỏ nội dung kết quả, vì có thể là chuyện riêng. Chỉ giữ việc nó đã chạy. Xoá nhắc hẹn hay vòng lặp không cần làm gì thêm với sổ.
- Giữ 30 ngày.
- Không đọc được sổ: máy chủ vẫn chạy, kết nối `clock` bị từ chối, Python tự giữ nhịp như khi không có Rust.

## 5. Phía Python

- `due`, `fire`, `finish`, `give_up` là bốn hàm của nhắc hẹn và của vòng lặp. `_fire` tách thành **chạy** (trả `outcome`, JSON) và **kết** (báo cáo, ghi tệp). Kết chạy hai lần cho cùng `outcome` thì cho cùng kết quả: báo cáo dùng khoá chống trùng sẵn có, và tệp chỉ đổi khi `slot` còn đúng.
- `fire` đọc lại bản ghi ngay trước khi chạy và sau khi chờ khoá.
- Đọc và ghi tệp của các bước này ở luồng phụ, để chat không đứng. Chỉ một lớp thử lại khi Windows đang giữ tệp (`replace_file.py`).
- Không ghi được tệp là lỗi: lần chạy chưa `settled`, nghỉ 30 giây rồi làm lại phần kết.
- Khi máy chủ đang tắt, kết quả hỏng hoặc dở dang không được tính. Lần chạy đó làm lại sau khi bật. "Đang tắt" tính từ lúc tín hiệu dừng tới, có hay không có Rust, vì tín hiệu đó có thể tắt luôn AI. Áp dụng cho nhắc hẹn, vòng lặp và Kanban. Bước kiểm chứng của vòng lặp hay bước nghiệm thu của việc Kanban bị cắt ngang cũng là bị cắt ngang, không phải là đạt. Lần "Chạy ngay" bị cắt như vậy thì không tự chạy lại, lịch của việc giữ nguyên. Việc do chủ bấm dừng vẫn là đã dừng.
- Kết quả cũ không ghi đè kết quả của lần chạy sau.
- Lượt của vòng lặp mang `job` cho `once_ledger` như nhắc hẹn, để lần chạy lại không gửi lại thứ đã gửi.
- Việc đang chạy thì không dời sang brain khác được, cả nhắc hẹn lẫn vòng lặp. Xoá hay dời vòng lặp không thành thì trạng thái của nó giữ nguyên và chủ nhận được lý do.
- Tệp nhắc hẹn chưa đọc hay ghi được thì mọi đường `/reminders` trả `{"ok": false, "error": ...}`, trang Việc hiện dòng đó.
- "Chạy ngay" vẫn đi đường cũ và giữ chỗ trong cùng danh sách đang chạy.
- Chạy không có Rust (`python main.py`, hoặc tắt `jobs`): nhịp cũ, dùng chung hai nửa chạy và kết.

Kanban vẫn ở Python, với hai luật thêm:

- Việc đã xong mang dấu "chưa báo" tới khi báo xong. Chỉ việc do một lần chạy Kanban làm mới có dấu này: việc nền của cuộc gọi tự báo vào khung chat của nó. Máy chủ tắt ở giữa thì lần chạy sau báo lại, khoá chống trùng giữ cho chuông không kêu hai lần. Riêng tin gộp cho các việc kẹt không có khoá đó: máy tắt đúng lúc vừa gửi thì tin có thể tới hai lần.
- Máy chủ đang tắt, hoặc máy chủ Rust chết, làm lượt AI lỗi: việc về hàng đợi, không tính lượt thử, không thành "bị chặn".

Công cụ đang được gọi lúc máy chủ chết thì không ai biết lời gọi đã tới chưa. Việc Kanban đó dừng lại hỏi chủ, không tự gọi lại.

Sửa cùng lúc, vì chúng làm mất hoặc lặp việc:

| Lỗi | Sau khi sửa |
|---|---|
| `reminders.json` hỏng được đọc thành rỗng rồi bị ghi đè | Cất bản hỏng cạnh đó, không ghi đè, báo chủ một lần. Chỉ tính là hỏng khi sau hai giây tệp không đổi và vẫn hỏng, vì có thể đang được ghi dở; trước đó brain ấy chưa có gì tới hạn |
| `loop-state.json` hỏng làm mọi vòng lặp tới hạn cùng lúc | Như trên, và các vòng lặp của brain đó chờ một chu kỳ |
| Bước kiểm chứng của vòng lặp lỗi thì trạng thái không được ghi, nên chạy lại liên tục | Tính là một lần hỏng |
| Nhắc hẹn huỷ trong lúc xếp hàng vẫn chạy | Không chạy |
| Giờ mùa hè lùi lại làm cron trả về giờ đã qua | Luôn lớn hơn bây giờ |

## 6. Công tắc

`THINKOS_RUST_ENGINE` thêm phần `jobs`. Mặc định `api,mcp,jobs`.

Quay lui: đặt `THINKOS_RUST_ENGINE=api,mcp` hoặc chạy Python một mình. `reminders.json` và `loop-state.json` chỉ thêm `renewed` và `born`, bản cũ bỏ qua hai trường này. Bỏ sổ thì chỉ mất thông tin về lần đang dở.

## 7. Không đổi

Việc bị cắt ngang được chạy lại. Việc quá hạn khi máy tắt chạy một lần khi bật lại. Quyền mặc định vẫn là đầy đủ. Giờ yên lặng, số lần mỗi ngày, thử lại khi mất mạng giữ nguyên.

## 8. Cách kiểm

| Kiểm | Cách |
|---|---|
| Khoá | Hai máy chủ thật chung thư mục dữ liệu; chung brain khác thư mục dữ liệu, cả vòng lặp mà máy chủ thứ hai chưa biết và một lần chạy đã có kết quả nhưng chưa báo; bản cũ bị giết rồi bản mới lên |
| Không chạy hai lần | Giết cứng Python, rồi Rust, ở từng bước của mục 3, nhiều lượt. Đếm số lượt AI giả, số báo cáo, số lời gọi công cụ giả |
| Việc Kanban | Một việc có lời gọi công cụ: cắt ở từng bước (chuẩn bị, bắt đầu, công cụ, trả lời, kiểm, báo cáo), giết cả hai hoặc một bên; hai máy chủ cùng lúc |
| Bộ não chép tay | `tests/contract/background_accepted.py`: chép vào, mở trang, bật tắt, khởi động lại, bấm nút; cập nhật; cài mới; xoá rồi chép lại; hai máy chủ |
| Cắt ngẫu nhiên | Mỗi lần chạy test có 8 lần cắt ở thời điểm ngẫu nhiên, hạt giống cố định. Chạy dài bằng dòng lệnh |
| Không mất việc | Cùng kịch bản: mọi việc tới hạn đều có kết quả hoặc một báo cáo `give_up` |
| Kết nối đóng, tệp viết tay, tệp ghi dở, tạm dừng giữa chừng, tắt nhẹ nhàng, AI hỏng đúng lúc máy chủ đang tắt, vòng lặp làm lại tên cũ | `tests/contract/background_turns.py`, chạy có và không có Rust |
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

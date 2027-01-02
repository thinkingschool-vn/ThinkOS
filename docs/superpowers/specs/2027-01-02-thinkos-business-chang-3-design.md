# ThinkOS Business, chặng 3: trang hoạt động của các team

Ngày 2027-01-02. Nối tiếp [chặng 1](2027-01-01-thinkos-business-chang-1-design.md) (người, team, quyền, hạn mức) và [chặng 2](2027-01-02-thinkos-business-chang-2-design.md) (nhóm chat), đều đã xong.

## 1. Mục đích

Chủ và quản lý nhìn một trang là biết: team nào đang dùng AI, tốn bao nhiêu, ai đang kẹt và cần giúp gì.

**Xong khi:** chủ thấy mọi team, quản lý thấy đúng team mình phụ trách; số trên trang khớp với nhật ký; mỗi dòng "Cần chú ý" dẫn tới chỗ xử lý; và không câu chat, tên việc hay dữ liệu kết nối nào lộ cho quản lý qua trang này.

## 2. Phạm vi

**Làm:** tab Hoạt động ở trang Nhân viên; số liệu 7 và 30 ngày so với kỳ liền trước; danh sách cần chú ý; chi tiết một team và một người; báo cho nhân viên biết ai thấy gì; tài liệu hai thứ tiếng.

**Chưa làm:**
- Tóm tắt công việc do AI viết.
- Xếp hạng, chấm điểm người. Dùng nhiều AI không có nghĩa là làm tốt hơn.
- Theo dõi giờ làm, lúc đăng nhập, thời gian mở trang.
- Gửi báo cáo định kỳ qua chuông, email hay Telegram. Xuất ra tệp.
- Số liệu của chính chủ máy, chatbot và việc nền của chủ. Trang Mức dùng đã có.

**Không được để xảy ra:**
- Quản lý thấy người, nhóm chat hay tên kết nối ngoài các team mình phụ trách.
- Nội dung (chữ trong chat, tên việc nền, tham số hay kết quả gọi kết nối, chữ báo lỗi) đi vào câu trả lời của trang.
- Người mới mang số liệu của người cũ trùng mã tài khoản.
- Máy không bật ThinkOS Business đổi hành vi.

## 3. Các cách đã cân nhắc

| Cách | Đánh đổi | Kết luận |
|---|---|---|
| 1. Tab số liệu trong trang Nhân viên | Dùng lại nhật ký và trang đã có, không tốn tiền AI. Không cho biết nội dung công việc | **Chọn** |
| 2. Như 1, thêm tóm tắt hằng tuần do AI viết | Phải đọc chat của nhân viên, tốn tiền mỗi tuần. Thêm sau được | Để sau |
| 3. Trang điều hành riêng có biểu đồ | Trùng nhiều với trang Nhân viên, làm lâu hơn | Loại |

## 4. Nền đã có trong lõi

| Việc | Chỗ có sẵn |
|---|---|
| Mức dùng AI theo người và ngày | `ctx.usage_for`, từ `usage-events.jsonl` |
| Ai gọi kết nối nào | `ctx.connection_audit`, từ `mcp_audit.jsonl` |
| Lượt AI thuộc nhóm chat nào | `who.group` trong mỗi dòng dùng AI (chặng 2) |
| Việc nền của một người | Kho việc, nhắc hẹn và vòng lặp; cần một phép đếm gộp mới (mục 9) |
| Ai quản lý team nào | `rules.Caller`, `grants.manages` của plugin |
| Chủ xem chat một người, người đó được báo | `/view-as` |

## 5. Ai thấy gì

| | Chủ | Quản lý | Thành viên |
|---|---|---|---|
| Mở tab Hoạt động | Mọi team, và người chưa vào team nào | Team mình phụ trách | Không |
| Số liệu của một người | Có | Người trong team mình, từ ngày họ vào team | Không |
| Tên nhóm chat và số tin | Nhóm của mọi team, và nhóm của chủ có người | Nhóm quản lý được theo luật chặng 2, hỏi lại mỗi lần | Không |
| Lần dùng gần nhất | Ngày và giờ | Chỉ ngày | Không |
| Tên kết nối đã dùng | Mọi kết nối | Kết nối team mình được cấp. Ngoài ra chỉ ghi "Có dùng kết nối khác", không kèm số | Không |
| Việc nền | Số việc theo trạng thái | Số việc theo trạng thái | Không |
| Nút Xem chat | Có, như hiện nay | Không | Không |

Người ở nhiều team: quản lý của mỗi team thấy tổng số lượt và chi phí của họ, có dòng "Tính cả việc ngoài team này". Chặng 1 đã cho quản lý thấy chi tiêu hôm nay của cả người như vậy.

Quyền được hỏi lại ở mỗi lần gọi. Hai team trùng mã ngẫu nhiên thì cả hai không có số, như luật chặng 2. Người vừa thôi quản lý nhận câu từ chối như ở các route khác của trang Nhân viên.

**Báo cho nhân viên:** câu cố định: "Chủ và quản lý team của bạn thấy bạn dùng AI và kết nối nào, bao nhiêu, và lần dùng gần nhất, kể cả việc cho team khác. Quản lý không thấy nội dung chat riêng." Trang nhận lời mời hiện câu này khi lời mời do ThinkOS Business tạo; lời mời của nhà cấp quyền khác không đổi. Người đã có tài khoản nhận một thông báo ở chuông khi plugin khởi động lần đầu sau khi cập nhật.

Việc đã báo ghi theo từng người và từng lần lập tài khoản. Chưa báo được cho ai thì số của riêng người đó bị ẩn, trang ghi "Chưa báo được cho 1 người", và lần sau gửi lại.

## 6. Các con số và cách tính

- **Lượt AI:** một lần ThinkOS chạy AI cho người đó, dù bên trong gọi model nhiều lần. Một câu hỏi là một lượt; một việc nền nhiều bước có thể là vài lượt. Từ bản này mọi dòng nhật ký mang mã lượt; dòng cũ không có mã thì mỗi dòng là một lượt.
- **Chi phí:** tiền của khóa API, ước tính từ bảng giá. Lượt chạy bằng gói cá nhân là 0 và được ghi riêng ("12 lượt bằng gói"). Lượt của model chưa có giá cũng ghi riêng, không coi là miễn phí.
- **Người có dùng:** có ít nhất một lượt AI hoặc đã viết một tin trong nhóm chat trong kỳ.
- **Tin trong nhóm:** tin do nhân viên viết. Không đếm tin của chủ, trợ lý và hệ thống. Lượt AI của chủ trong nhóm cũng không đếm.
- **So kỳ trước:** cùng số ngày liền trước. Kỳ trước bằng 0, hoặc nhật ký bắt đầu sau đầu kỳ trước, thì không ghi phần trăm.
- **Số của team** là tổng của người **đang** ở team. Số của một người tính mọi việc họ làm, nên người ở hai team được cộng ở cả hai. Trang ghi rõ điều này; dòng tổng của chủ đếm mỗi người một lần.
- **Người đã nghỉ:** một dòng gộp chỉ chủ thấy, gồm mọi mã không còn tài khoản, và các dòng cũ hơn lúc lập tài khoản khi một mã được dùng lại.
- **Ngày vào team và ngày nhận lời mời** được ghi từ bản này. Người có sẵn lấy ngày lập tài khoản.
- **Kết nối:** số lần đọc, số lần ghi, và số lần không thành. Lần không thành không tính vào đọc hay ghi, và không phân biệt bị chặn với lỗi, vì nhật ký không ghi chắc.
- Ngày tính theo múi giờ của máy, như hạn mức.

Nhật ký kết nối chỉ giữ từ 5 đến 10 MB gần nhất. Khi phần cũ đã bị xoay vòng và phần còn lại không phủ hết kỳ đang xem, trang ghi "Kết nối: chỉ có từ ngày ...". Nhật ký nào không đọc được thì phần đó ghi "Chưa đọc được", không hiện số 0.

## 7. Cần chú ý

Luật cố định, không dùng AI. Mỗi dòng có một nút dẫn tới chỗ xử lý. Tối đa 10 dòng, việc nặng trước, còn lại gộp thành "và n việc nữa".

| Luật | Nút |
|---|---|
| Hôm nay đã hết hạn mức, hoặc chạm hạn mức từ 3 ngày trở lên trong kỳ (theo hạn mức hiện tại). Bỏ qua người có hạn mức 0 | Xem hạn mức (quản lý: Xem người này) |
| Có việc trên bảng bị lỗi hoặc đang chờ trả lời, hoặc vòng lặp tự dừng vì lỗi. Chờ hạn mức và việc vừa chuyển giao không tính | Xem người này |
| Một kết nối không thành từ 5 lần trở lên và quá nửa số lần gọi trong kỳ. Quản lý chỉ thấy với kết nối team mình được cấp | Xem người này |
| Lập tài khoản quá 3 ngày mà chưa vào lần nào, kể cả khi link đã hết hạn | Tạo link mới, nếu người xem được phép |
| Đã vào từ 7 ngày trước mà chưa dùng lần nào, hoặc 14 ngày không dùng, dù đang xem kỳ nào. Viết trong nhóm chat cũng là dùng | Xem người này |

Người đang bị khóa không hiện ở đây. Ngưỡng là hằng số trong mã, chưa cho chỉnh.

## 8. Giao diện

Tab thứ ba của trang Nhân viên, giữa Team và Cài đặt. Quản lý cũng thấy.

```
Nhân viên     [ Người ] [ Team ] [ Hoạt động ] [ Cài đặt ]
                                          [ 7 ngày | 30 ngày ]
Cần chú ý
  Hà chạm hạn mức 3 ngày trong kỳ            [Xem hạn mức]
  Bình chưa nhận lời mời từ 28/12            [Tạo link mới]

Team            Người có dùng   Lượt AI        Chi phí
Kinh doanh      4/5             312  +18%      6,40 USD  +12%
Nội dung        3/3             120   -5%      1,90 USD   -8%
Chưa vào team   0/1               0            0
Tổng            7/9             398            7,70 USD

Kinh doanh                                              [Đóng]
  ▂▅▇▃▁▁▆  lượt AI mỗi ngày
  Người        Lượt AI   Chi phí   Kết nối   Việc nền    Gần nhất
  An           140       3,10      24        2 đang chạy  hôm nay
  Hà            96       2,20       0        1 lỗi        hôm qua
  Nhóm chat    Nội dung tuần: 84 tin, 21 lượt AI, hôm nay
  Kết nối      Bán hàng: 20 lần đọc, 4 lần ghi, 1 lần không thành
```

- Bấm một team thì mở chi tiết; bấm một người thì tới trang của người đó ở tab Người, nơi có thêm mục Hoạt động của riêng họ.
- Không tô đỏ xanh cho tăng giảm: nhiều hơn không phải là tốt hơn.
- Dưới 860 điểm ảnh: mỗi team và mỗi người là một thẻ, không kéo ngang.
- Cột ngày vẽ bằng CSS, có bảng số cho trình đọc màn hình. Không thêm thư viện.
- Trống: "Chưa ai dùng AI trong 7 ngày qua". Đang tải và lỗi có trạng thái riêng, tải lại được.

## 9. Kỹ thuật

- **Lõi, chỉ thêm, không đổi nghĩa cũ.** Chỉ dành cho plugin đi kèm, khai trong hợp đồng plugin:
  - `usage_for` nhận thêm mốc bắt đầu theo từng tài khoản; trả thêm số lượt, số lượt theo nhóm và ngày sớm nhất của nhật ký. Nhật ký ghi mã lượt cho mọi lượt có người, không chỉ lượt đã ghi tài khoản AI.
  - `connection_counts`: số gộp theo người và kết nối, ngày sớm nhất khi nhật ký đã xoay vòng, và cờ đọc được hay không.
  - `group_activity`: theo mã team, và riêng cho nhóm của chủ có người; số tin, người viết theo ngày, lần cuối.
  - `background_counts`: một lượt quét cho mọi người, chỉ trả số việc theo trạng thái và lý do chờ.
- **Plugin:** `activity.py` gộp số và chọn phần người xem được thấy; `GET api/activity?days=7|30` và `GET api/activity-team?id=&days=`, khai trong `MANAGER_PATHS`. Giá trị khác là 400. Team không thuộc quyền trả lời như team không có.
- **Tốc độ:** đọc nhật ký ngoài vòng lặp sự kiện, một lần cho mọi người, giữ trong bộ nhớ 60 giây. Chỉ giữ số gộp; quyền xem không bao giờ giữ lại. 50 người và 200.000 dòng dùng AI: câu đầu dưới 3 giây, câu sau dưới 0,2 giây trên máy phát triển.
- **Kho của plugin** thêm cho mỗi người: đã báo chưa, ngày nhận lời mời, ngày vào từng team. Bản cũ đọc được và giữ lại các mục này.

## 10. Kiểm thử

- Số khớp với một nhật ký dựng sẵn: nhiều lần gọi một lượt, dòng lặp, dòng cũ không mã, ranh giới ngày và múi giờ, kỳ trước thiếu ngày.
- Quản lý dò bằng cách so số: trừ tổng cho số của nhóm, xem lại nhiều lần trong ngày, đổi team của một người. Trang chỉ cho biết điều mục 5 đã nói.
- Quyền: quản lý hai team, người ở hai team, vừa thôi quản lý, tài khoản khóa, thành viên, chưa đăng nhập. Dò chuỗi bí mật trong mọi câu trả lời: chữ chat, tên việc, tham số, tên kết nối ngoài quyền, tên nhóm team khác.
- Dùng lại mã tài khoản: người mới bằng 0.
- Nhật ký mất, hỏng, rất lớn. Plugin tắt.
- Chỉ báo nhân viên một lần; gửi hỏng thì lần sau gửi tiếp người còn thiếu.
- Trình duyệt: chủ và quản lý, 375 và 1440 điểm ảnh, sáng và tối, hai thứ tiếng, chỉ dùng bàn phím.

## 11. Chia việc

Hai PR, mỗi PR có rà độc lập và chạy cả bộ test trước khi gộp:

1. **Số liệu:** phần thêm của lõi, `activity.py`, hai route, quyền, báo nhân viên.
2. **Màn hình:** tab Hoạt động, mục ở trang từng người, tài liệu, thử trên trình duyệt.

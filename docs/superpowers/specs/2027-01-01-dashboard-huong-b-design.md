# Dashboard hướng B: xếp lại theo việc của người dùng

Ngày: 2027-01-01. Trạng thái: đã duyệt 2027-01-01.
Bản mẫu đã duyệt: [dashboard-huong-b.html](../../design/dashboard-huong-b.html). Tài liệu này và bản mẫu khác nhau ở đâu thì theo tài liệu này (mục 9 liệt kê).

## 1. Mục đích

Người mở ThinkOS phải thấy ngay việc nào cần mình, và đoán được thứ mình tìm nằm ở đâu. Hiện nay menu có 22 trang xếp theo kiến trúc phần mềm, mở app ra là đồ thị nơ-ron hoặc khung chat trống, một lỗi kết nối AI hiện ở nhiều chỗ cùng lúc, và mỗi trang dùng một kiểu tab, bề rộng, cỡ chữ riêng.

Người dùng chính: nhân sự Thinking School không rành kỹ thuật. Đây là giả định, chưa được xác nhận riêng. Chủ máy vẫn làm được mọi việc kỹ thuật, nhưng chúng nằm sâu hơn một bậc.

### Mục tiêu

1. Menu có 7 mục. Mọi trang hiện có tới được trong tối đa 2 lần bấm trên máy tính, 3 lần trên điện thoại.
2. Trang Hôm nay cho thấy việc cần quyết, lịch trong ngày, việc đang chạy, việc vừa xong, và quyết được ngay tại chỗ.
3. Mỗi nguyên nhân lỗi chỉ có một cảnh báo thường trực trên màn hình.
4. Các trang dùng chung một bộ tab, nút, dòng danh sách, khối trống, cỡ chữ.

### Không làm

- Không đổi framework, không viết lại dashboard (quyết định 4 trong `docs/dev/rust/ke-hoach-team-agent.md`).
- Không đổi route đang có, kho dữ liệu hay phân quyền. Thêm đúng **một** route chỉ đọc cho Hôm nay (mục 5).
- Không đổi id trang, tên plugin, khoá `javis_*` hay `window.Javis*`.
- Không đổi nội dung trang khách hàng thấy (trang chia sẻ, chatbot).

### Điều sẽ làm hướng này thất bại

- Người dùng cũ mất một trang hay một nút.
- Link cũ, lệnh giọng nói, plugin hoặc tài khoản thành viên bị hỏng.
- Hôm nay báo "không có việc nào" trong khi dữ liệu chưa tải được.

## 2. Các hướng đã xét

| Hướng | Đánh đổi | Kết quả |
|---|---|---|
| A. Dọn đồng bộ, giữ menu | Ít rủi ro, nhưng vẫn khó tìm và không có tổng quan | Không chọn |
| **B. Xếp lại theo việc, giữ nền JavaScript** | Sửa đúng chỗ khó dùng, chia nhỏ được; phải sửa test và người cũ phải làm quen lại | **Đã chọn 2027-01-01** |
| C. Viết lại bằng framework khác | Mã sạch hơn; khoảng 105 nghìn dòng JS phải làm lại, trái quyết định 4 | Không chọn |

## 3. Cấu trúc mới

Mỗi mục menu là một nhóm. Mỗi trang cũ là một tab trong nhóm và **giữ nguyên id**.

| Mục | Tab theo thứ tự (id trang) |
|---|---|
| Hôm nay | `today` (trang mới, không có tab) |
| Trò chuyện | `chat` (không có tab) |
| Công việc | `tasks`, với ba chế độ: Việc của AI, Việc của tôi, Lặp lại |
| Khách hàng | `conversations`, giữ bốn tab sẵn có: Hội thoại, Bot, Kênh bot, Thống kê |
| Đội AI | Cộng sự (`workspace`), Team (`teams`), Quy trình (`workspace`, chế độ quy trình), Kỹ năng (`skills`), Công cụ (`plugins`) |
| Tri thức | Tệp tin (`files`), Nơ-ron (`home`), Tự học (`learn`), Chia sẻ (`share`) |
| Cài đặt | Chung (`settings`), AI (`models`), Ứng dụng (`mcp`), Kênh admin (`channels`), Store (`packs`), Tài khoản (`account`), Nâng cao |

- **Chung** giữ các tab con sẵn có của trang `settings`: Chung, Giọng nói, Linh vật, Mức dùng, Cập nhật.
- **Nâng cao** là danh sách dẫn tới `webhooks`, `logins`, `terminal`, `browser`, `resources`. Mở một trang trong đó thì tab Nâng cao vẫn sáng và có link quay lại danh sách.
- `chatbots`, `usage`, `pet`, `logs`, `coding` vẫn là trang ẩn, mở được bằng link và lời nói như hiện nay.
- Bấm một mục menu thì mở tab dùng gần nhất của nhóm trên máy đó; lần đầu thì mở tab thứ nhất.

### Tương thích

| Thứ đang có | Cách giữ |
|---|---|
| Link `#p=<id>`, `#open=`, `#cs=`, `#task=` | Id không đổi. Mở link thì nhóm và tab đúng cùng sáng |
| Lệnh giọng nói mở trang | Giữ `PAGES` và `ALIASES`, thêm `today` ở cả ba nơi: `server/ui_targets.py`, `dashboard/ui-actions.js`, `RAIL_ITEMS` |
| Lệnh giọng nói mở nhóm (`viec`, `bo_nao`, `nang_luc`, `ket_noi`, `he_thong`) | Giữ nguyên 5 id ở server. Dashboard đổi sang mục mới theo bảng dưới, và mở mục đó thay vì bung nhóm |
| Mục menu của plugin (`menu.group`) | Giữ hợp đồng 5 nhóm của `plugin_menu.py`. Plugin thành tab cuối của mục tương ứng; riêng `viec` thì plugin đứng thành mục menu riêng ngay dưới Khách hàng, vì Công việc không có tab trang |
| Mục khoá (`locked_slots.py`) | Khi có thì thành tab có ổ khoá trong Cài đặt, `staff` đứng sau Chung. Hiện ThinkOS không vẽ mục khoá nào, nên test dùng dữ liệu giả |
| Tài khoản thành viên | Vẫn theo `MEMBER_PAGES` và `MEMBER_OPTIONAL`. Nhóm chỉ còn một trang thì mở thẳng, không vẽ hàng tab. Nhóm rỗng thì ẩn. Chưa có Hôm nay cho thành viên ở đợt này; họ vẫn vào Trò chuyện |
| Thứ tự menu riêng (`menu_order`, chỉ thành viên có) | Thứ tự đã lưu áp cho tab trong từng nhóm và cho mục plugin. Bảy mục chính giữ thứ tự cố định |
| Chấm chưa đọc (`rail-unread.js`) | Chấm ở mục menu khi có tab nào trong nhóm chưa đọc, và ở chính tab đó |

Đổi nhóm cũ sang mục mới: `viec` thành Công việc, `bo_nao` thành Tri thức, `nang_luc` thành Đội AI, `ket_noi` và `he_thong` thành Cài đặt.

## 4. Khung màn hình

**Máy tính (từ 861px).** Menu trái rộng 232px, thu gọn được còn icon như hiện nay. Từ trên xuống: logo, chọn brain, ô "Tìm hoặc đi tới" (Ctrl K), 6 mục, rồi Cài đặt và tên người dùng ở đáy. Bỏ thanh trên cùng (`.hud-top`).

**Điện thoại (tới 860px).** Đầu trang: chọn brain, tìm, ảnh người dùng. Thanh dưới: Hôm nay, Trò chuyện, Công việc, Khách hàng, Thêm. "Thêm" chứa Đội AI, Tri thức, Cài đặt và mục của plugin. Thanh dưới ẩn khi bàn phím mở. Thành viên chỉ thấy những mục họ được mở. Ngăn kéo menu cũ bỏ.

**Chỗ mới của những thứ trên thanh cũ:**

| Đang ở thanh trên | Chỗ mới |
|---|---|
| Chọn brain | Đầu menu trái; đầu trang trên điện thoại |
| Chuông Thông báo | Menu ở tên người dùng, kèm số chưa đọc; ảnh người dùng có chấm khi còn thông báo chưa đọc |
| Bật tắt tiếng hiệu ứng, sáng tối, ngôn ngữ, cài app | Menu ở tên người dùng |
| Dải việc nền và lịch sắp tới | Phần Đang chạy và Lịch hôm nay. Ở trang khác, lịch sắp tới và thông báo mới hiện thành thông báo nổi, tự ẩn |
| Nhãn đỏ "Chưa kết nối Model AI" | Dải cảnh báo ở mục 6 |

Nút đọc câu trả lời thành tiếng vẫn nằm ở ô nhập chat như hiện nay. Số phiên bản và tên đơn vị chuyển vào Cài đặt, tab con Cập nhật.

**Ctrl K.** Gõ có dấu hay không dấu đều tìm được. Tìm theo tên trang mới, tên cũ và các bí danh mà lệnh giọng nói đang hiểu. Chỉ đi tới trang, chưa tìm nội dung. Không hiện trang mà tài khoản không được mở.

**Tiêu đề.** Mỗi nhóm có một dòng tên nhóm cùng nút chính, dưới là hàng tab. Trò chuyện và Hôm nay không có dòng này. Luật cấm tiêu đề trang ngày 2026-12-14 được thay riêng cho dòng tên nhóm: nó cho biết các tab thuộc đâu, vì menu không còn hiện tên từng trang. Thân trang vẫn không được nhắc lại tên tab. Phần tiêu đề riêng trong Nhiệm vụ, Chatbot và Công cụ bỏ đi khi trang đó vào khung mới. Cập nhật `docs/quy-uoc-dev.md`, `docs/dev/design-style.md` và `tests/js/test_no_page_heading.js` trong cùng PR.

**Linh vật.** Chỉ bản cài mới tắt sẵn: lúc hoàn tất cài đặt lần đầu, máy chủ lưu lựa chọn "tắt". Giá trị mặc định trong `pet.js` không đổi, nên máy đang dùng không mất linh vật, kể cả khi chưa từng chỉnh.

**Nơ-ron.** Trang `home` hiện không đi qua `renderPage` như các trang khác. Đưa nó vào hàng tab của Tri thức là một việc riêng trong bước 3.

## 5. Trang Hôm nay

Phạm vi là brain đang chọn. Bố cục máy tính: cột chính có Cần bạn rồi Vừa xong; cột phải có Lịch hôm nay rồi Đang chạy. Điện thoại xếp một cột: Cần bạn, Lịch hôm nay, Đang chạy, Vừa xong.

| Phần | Nguồn đang có | Nội dung |
|---|---|---|
| Câu đầu trang | tính từ dưới | "N việc đang chờ bạn", hoặc "Không có việc nào chờ bạn" |
| Ô giao việc | khung chat hiện có | Gửi thì mở cuộc trò chuyện mới với đúng nội dung đó. Không tự tạo việc Kanban |
| Cần bạn | route mới `GET /attention` | Mọi thứ chờ người dùng, xem dưới. Chờ lâu nhất đứng đầu |
| Lịch hôm nay | `/my-tasks`, `/my-tasks/calendar`, `/viec/all` | Việc có giờ trong ngày, xếp theo giờ, có vạch giờ hiện tại. Việc của tôi không có giờ nằm cuối. Việc lặp nhiều lần trong ngày chỉ hiện lần kế tiếp |
| Đang chạy | `/kanban`, `/viec/all` | Tên việc, người làm, chạy từ lúc nào. Chỉ vẽ tiến độ theo bước khi dữ liệu có số bước thật |
| Vừa xong | `/kanban`, `/reminders` (lịch sử), `/loops/log` | 5 việc mới nhất trong 24 giờ, có "Xem tất cả". Nhật ký việc lặp chỉ có giờ dạng chữ, phải đổi ra giờ thật trước khi lọc |

### Route `GET /attention?brain=`

Chỉ đọc, chỉ chủ máy. Cần route này vì việc chờ người dùng đang nằm rải rác: bảng Kanban, việc của team, quy trình chờ duyệt, mục tiêu tự động đang dừng, việc lặp bị tự tắt và sự cố. Hôm nay phải gọi riêng từng cộng sự mới gom đủ; thiếu nguồn nào thì trang sẽ nói "không có việc nào" trong khi vẫn có việc chờ.

- Gom mọi việc nhóm `needs_you` mà `server/agent_jobs.py` đang tính, việc Kanban đang chờ nhưng không thuộc cộng sự nào, việc lặp tự tắt không thuộc cộng sự nào, và sự cố `needs_you`. Một việc chỉ xuất hiện một lần.
- Mỗi mục có: mã, nguồn, tiêu đề, người làm, chờ từ lúc nào, khối `ask` như tab Công việc của cộng sự đang nhận, và chỗ mở.
- Trả kèm danh sách nguồn không đọc được, để giao diện phân biệt "trống" với "lỗi".
- Viết ở Python, không ghi gì. Ghi route vào danh sách route và test hợp đồng để phần Rust chuyển tiếp đúng.

**Một con số duy nhất.** "Cần bạn" là số mục của `/attention`, đã gồm sự cố. Con số này hiện ở câu đầu trang Hôm nay, ở mục Hôm nay trên menu và ở chip Cần bạn của Công việc. Chip Lỗi chỉ đếm lần chạy hỏng không cần người dùng làm gì, nên không việc nào bị đếm hai lần. Mục Công việc trên menu không mang số hay chấm. Con số làm mới mỗi phút và khi có sự kiện thay đổi; tab trình duyệt đang ẩn thì không hỏi.

**Các phần còn lại dùng chung bộ gom của `dashboard/tasks.js`.** Tách phần đó thành module cho cả Công việc và Hôm nay. Hiện nó biến mọi lỗi tải thành danh sách rỗng, nên khi tách phải thêm trạng thái lỗi cho từng nguồn.

**Thẻ Cần bạn** giữ nội dung và hành động của `agent-jobs.js`: trả lời, duyệt, yêu cầu sửa, dùng kết quả, cấp quyền, thử lại. Phần vẽ thẻ và phần gọi hành động (`askHtml`, `askDo`) đang nằm kín trong tab Công việc của cộng sự, cần tách ra thành module dùng chung trước. Loại chưa có hành động tại chỗ (quy trình, team, mục tiêu) thì nút chính là mở đúng nơi để quyết. Hành động gọi thẳng route, không gửi tin cho AI. Quyết ở đâu thì các màn khác cập nhật qua sự kiện `javis:agent-jobs-changed`. Trên cả trang chỉ thẻ đầu tiên dùng nút xanh đặc.

**Thẻ sự cố** có hai nút: nút chính mở đúng trang để sửa (ví dụ kết nối hết hạn thì mở Ứng dụng), và "Đã xử lý" để đóng sự cố. Loại sự cố chưa biết sửa ở đâu thì nút chính là "Xem chi tiết". Không có nút nào hứa tự sửa.

**Không có Hoàn tác cho việc duyệt, cấp quyền hay gửi.** Các việc này chạy ngay và có thể đã gửi ra ngoài. Nút bị khoá trong lúc gửi, xong thì thẻ đổi thành một dòng kết quả. Hoàn tác chỉ dùng cho việc đảo được, ví dụ đánh dấu xong việc của tôi.

### Trạng thái

| Trạng thái | Hiện gì |
|---|---|
| Đang tải | Khung chờ đúng bố cục. Câu đầu trang chưa nói con số nào |
| Một nguồn lỗi | Các phần khác vẫn hiện. Phần lỗi ghi "Chưa tải được" kèm nút Thử lại. Câu đầu trang không được nói "Không có việc nào" khi nguồn của Cần bạn lỗi |
| Chưa nối lịch | Lịch vẫn hiện việc trong ThinkOS, thêm một dòng mời nối lịch |
| Người mới | Ba bước: Kết nối AI, Nối lịch và email, Giao việc đầu tiên. Chỉ hiện cho brain chưa từng dùng: chưa có cuộc trò chuyện nào (kể cả với cộng sự, quy trình, team) và chưa có việc nào. Mất kết nối AI không làm hiện ba bước ở brain đã dùng, dải cảnh báo ở đầu trang lo việc đó (đổi ngày 2027-01-02). Bước đã xong có dấu tích |
| AI tự vận hành đang tắt mà có việc đang xếp hàng | Một dòng báo trong Cần bạn kèm nút Bật |

**Làm mới:** khi mở trang, khi quay lại tab trình duyệt, khi có sự kiện thay đổi, và theo nhịp mà trang Nhiệm vụ đang dùng. Làm mới không được làm mất chữ đang gõ hay vị trí cuộn.

**Mở app vào đâu:** lần mở mới thì vào Hôm nay. Tải lại trang thì ở nguyên trang đang xem. Có link sâu thì theo link.

## 6. Cảnh báo

Ba mức, mỗi nguyên nhân chỉ dùng một mức:

1. **Dải trên đầu nội dung**, mọi trang, chỉ chủ máy thấy: khi model mà khung chat sẽ chạy đang mất kết nối. Nguồn là `/connect/health` mà `engineBanner` đang dùng. Có một câu và một nút Kết nối lại, không đóng được, tự mất khi hết lỗi. Khi dải này hiện thì thông báo nổi cùng nguyên nhân không hiện nữa; bản ghi trong Thông báo vẫn còn.
2. **Cần bạn**: lỗi của một việc hay một kết nối cụ thể.
3. **Thông báo**: tin để biết, không cần làm gì.

Giới hạn đã biết: tín hiệu này chỉ biết Claude, Codex và Grok. Khoá API sai thì vẫn báo lỗi ngay trong lượt chat như hiện nay, không có dải.

Bỏ chấm xanh cạnh tên model, vì không có nguồn nào xác nhận model đó đang chạy được. Chỉ hiện chấm đỏ kèm chữ "Chưa nối AI" khi tín hiệu trên báo mất kết nối.

## 7. Thành phần dùng chung

Đặt trong một tệp CSS riêng, màu lấy từ biến của `style.css`.

| Thành phần | Quy định |
|---|---|
| Cỡ chữ | 13, 14, 16, 20, 28, 36px. Trên điện thoại cỡ 36 xuống 28 |
| Tab trang | Gạch chân. Một kiểu duy nhất; điện thoại cuộn ngang, tab đang mở luôn trong tầm nhìn |
| Chọn một trong 2 tới 4 chế độ | Nút ghép |
| Lọc | Chip kèm số |
| Nút | Chính, thường, chữ, nguy hiểm. Cao 40px, điện thoại 44px |
| Dòng danh sách, khối trống, khối lỗi, khung chờ, thông báo nổi, bảng chi tiết | Một mẫu cho mỗi loại, theo bản mẫu |
| Bề rộng | Nội dung đọc tối đa 820px, trang tổng quan 1180px, danh sách và khung nhiều cột dùng hết chỗ. Căn trái |
| Bo góc | 4px cho nút và ô nhập, 8px cho thẻ |

Mỗi trang chuyển sang bộ này khi tới lượt ở mục 8. Thêm một test đếm số cỡ chữ và kiểu bo góc trong CSS: con số chỉ được giảm. Mốc ban đầu là 43 cỡ chữ và 40 kiểu bo góc.

## 8. Thứ tự làm

Mỗi dòng là một hoặc vài PR vào `main`, chờ trưởng kỹ thuật gộp. Sau mỗi PR app vẫn dùng được trọn vẹn.

| # | Việc | Xong khi |
|---|---|---|
| 1 | Bộ thành phần chung, test đếm | Chưa đổi màn nào, test xanh |
| 2 | Tách bộ gom dữ liệu khỏi `tasks.js`, tách thẻ và hành động khỏi `agent-jobs.js`, thêm route `/attention` | Trang Nhiệm vụ và tab Công việc của cộng sự chạy y như cũ; route có test cho từng nguồn |
| 3 | Khung mới: menu, tab nhóm, thanh dưới điện thoại, Ctrl K, menu người dùng, dải cảnh báo | Mọi trang mở được trong khung mới; mọi dòng ở bảng Tương thích có test |
| 4 | Trang Hôm nay, trang mở đầu mới | Đủ các trạng thái ở mục 5 |
| 5 | Công việc, Trò chuyện | Khớp bản mẫu |
| 6 | Khách hàng, rồi Đội AI, Tri thức, Cài đặt | Mỗi nhóm có bản mẫu HTML được duyệt trước khi viết mã |

Ở bước 3 menu có 6 mục, chưa có Hôm nay, để không dẫn tới trang trống. Con số Cần bạn xuất hiện từ bước 4.

Nhánh Rust `ghep/dot-6` có sửa `tasks.js` và `tasks.css`. Gộp nhánh đó trước bước 2, hoặc báo cho người giữ nhánh biết trước khi tách tệp.

### Trang Công việc

Cột danh mục bên trái được thay bằng hàng chip: Tất cả, Cần bạn, Lỗi, Đang chạy, Sắp tới, Đã xong. Những thứ khác đang có ở cột đó vẫn giữ: lọc theo cộng sự, Quá hạn và theo ngày thành nút Lọc; Nhật ký và Thống kê nằm trong menu "...". Nhãn "Trợ lý" đổi thành "Cộng sự". Công tắc AI tự vận hành ở đầu trang; khi tắt có một dòng nói việc đã giao sẽ nằm chờ. Chọn một việc thì chi tiết mở bên phải, trên điện thoại là tấm kéo từ dưới lên. Việc của tôi giữ mọi tính năng đang có (sao, thói quen, dự án, chuỗi ngày).

### Trang Trò chuyện

Giữ nguyên hành vi của khung chat. Chỉ đổi khung ngoài, cột lịch sử và kiểu thẻ. Thay đổi ở khung chat phải áp cho cả Team, Cộng sự và Hội thoại theo luật đồng bộ trong `docs/quy-uoc-dev.md`.

## 9. Khác với bản mẫu

- Bản mẫu có Hoàn tác sau khi duyệt. Bản thật không có (mục 5).
- Bản mẫu chưa có chỗ cho bật tắt tiếng hiệu ứng. Nó vào menu người dùng, không vào khung chat.
- Bản mẫu vẽ tiến độ "Bước 3 trên 4" cho mọi việc. Bản thật chỉ vẽ khi có số bước thật.
- Bản mẫu có chấm xanh cạnh "Claude" và nút "Đăng nhập lại" trên thẻ sự cố. Bản thật bỏ chấm xanh, và nút mở đúng trang để sửa.
- Bản mẫu đếm việc lỗi cần người dùng ở chip Lỗi. Bản thật đếm ở chip Cần bạn.
- Bản mẫu đặt năm trang kỹ thuật trong một tab. Bản thật có danh sách dẫn tới từng trang.

## 10. Kiểm tra

- Test cho từng dòng của bảng Tương thích, chạy với cả chủ máy và thành viên.
- Test cho bộ gom dữ liệu: cùng dữ liệu vào thì số ở Hôm nay, menu và Công việc bằng nhau; một nguồn lỗi không thành "không có việc".
- Test cũ chỉ sửa khi nó kiểm đúng thứ thiết kế này cố ý đổi, và PR phải ghi rõ vì sao. Không xoá hay `skip` test để qua CI.
- Ảnh chụp 390, 1024, 1440px, sáng và tối, với dữ liệu trống và dữ liệu dày (ít nhất 50 việc, 200 cuộc trò chuyện mẫu).
- Tương phản chữ từ 4,5:1, vùng bấm điện thoại từ 44px, dùng được bằng bàn phím, không cuộn ngang.
- Chữ mới có cả tiếng Việt và tiếng Anh qua `t()`.
- Không thêm thư viện. Mã của Hôm nay nạp theo trang như các trang khác (`nap-cham.js`).

## 11. Để người làm tự quyết

Tên tệp và cách chia module, kiểu chuyển động, bố cục khung chờ, câu chữ nhỏ trên màn hình (theo mục 7 của `design-style.md`), cách nhớ tab gần nhất.

# 40 - Nhóm chat cho người và trợ lý

***Tiếng Việt** · [English](en/40-group-chat.md)*

Nhóm chat là chỗ cả đội nhắn cho nhau và gọi trợ lý AI ngay tại đó. Ai cũng thấy câu hỏi lẫn câu trả lời, không phải chép từ chat riêng sang.

Bạn cần bật [ThinkOS Business](39-thinkos-business.md) và mời người vào trước. Máy chỉ có một mình bạn thì trang Team vẫn như cũ.

| Ai | Mở ở đâu |
|---|---|
| **Chủ máy** | **Đội AI > Team**. Chọn đúng bộ não của nhóm ở góc trên. Trang này gọi trợ lý là "cộng sự" |
| **Quản lý, Thành viên** | Mục **Nhóm** trong menu. Mục này hiện khi họ ở trong một nhóm, hoặc được lập nhóm |

## 1. Lập nhóm

**Quản lý** lập nhóm cho team mình phụ trách:

1. Mở **Nhóm**, bấm **Lập nhóm**, đặt tên.
2. Chọn team và bộ não. Trợ lý trong nhóm chỉ đọc bộ não này, và lập rồi thì không đổi được.
3. Chọn người trong team và trợ lý, rồi bấm **Lập nhóm**. Không chọn trợ lý nào cũng được.

Người được thêm nhận một thông báo. Chủ máy cũng nhận thông báo khi có quản lý lập nhóm. Về sau quản lý bấm nút thông tin ở đầu nhóm để đổi tên, thêm bớt người và trợ lý, hoặc lưu trữ nhóm.

**Chủ máy** thêm người vào bất kỳ team nào trên trang Team:

1. Mở team, chọn tab **Thông tin**, tới mục **Người trong nhóm**.
2. Bấm **Thêm người** và chọn. Danh sách chỉ có người đã được cấp bộ não của nhóm. Trống thì cấp bộ não cho họ ở **Cài đặt > Nhân viên**. Nhóm do quản lý lập thì chỉ nhận người của team đó.
3. Đọc những gì sẽ dừng (xem mục 6) rồi bấm **Thêm vào nhóm**.

Hai người trùng tên thì ThinkOS ghi thêm mã của họ để phân biệt. Mã này cũng là mã đăng nhập.

## 2. Gọi trợ lý

Gõ **@** và chọn một trợ lý trong danh sách, rồi viết câu hỏi. Trong nhóm có người, trợ lý chỉ trả lời khi được gọi tên. Gõ @ cũng gọi được người: họ nhận thông báo ở chuông, trừ khi đã tắt thông báo của nhóm.

- Một tin gọi tối đa 3 trợ lý.
- Trong lúc chờ, mọi người thấy ai đang trả lời ai. Câu trả lời hiện trọn một lần, không chạy chữ dần.
- Câu trả lời dùng model và hạn mức của **người hỏi**. Chủ máy hỏi thì dùng model của chủ máy.
- Người hỏi và chủ máy bấm **Dừng** được.
- Câu lỗi hay bị ngắt thì chỉ người hỏi có nút **Thử lại**, vì lần thử lại tính vào hạn mức của họ. Khởi động lại ThinkOS thì câu đang trả lời bị ngắt và không tự chạy lại.

## 3. Ai đọc được gì

- Người trong nhóm đọc mọi tin **từ lúc họ vào nhóm**, không đọc được tin trước đó.
- **Chủ máy đọc được mọi nhóm.**
- Trợ lý đọc tối đa 30 tin gần nhất, và chỉ từ lúc người mới nhất vào nhóm. Nên **thêm một người thì trợ lý không còn nhớ các tin trước đó** trong nhóm.
- Trợ lý chỉ tra được một kết nối khi **mọi người đang ở trong nhóm** đều được cấp kết nối đó. Một người chưa được cấp thì trợ lý nói không làm được ở đây và mời hỏi ở chat riêng. ThinkOS không nói ai đang thiếu quyền.
- Có câu trả lời hiện là **"Câu trả lời này không dành cho bạn"**. Câu đó dùng dữ liệu hoặc tin cũ từ lúc bạn không có mặt, ví dụ lúc tài khoản bạn đang bị khóa.
- Việc nhiều bước mà chủ máy giao cho trợ lý chạy bằng quyền của chủ máy, và **ai trong nhóm cũng đọc được kết quả**. Việc đó không đọc lời của người khác trong nhóm. Muốn dùng ý của họ, chủ máy viết lại bằng lời của mình.

## 4. Vì sao trợ lý trong nhóm làm được ít hơn chat riêng

Trợ lý đọc tin của cả nhóm, và cả nhóm đọc câu trả lời. Nếu nó được ghi hay gửi, một người có thể viết một câu để nó làm việc bằng quyền của người khác. Vì vậy trong nhóm nó chỉ **đọc**. Những thứ sau không dùng được ở đây, hãy dùng chat riêng:

- Ghi hay sửa tệp, gửi tin, tạo đơn, đặt nhắc hẹn, chạy quy trình, giao việc nền.
- Dòng lệnh, trình duyệt, tìm web và mở trang web, hộp thư khách, công cụ của plugin.
- Công cụ nào cần một địa chỉ web.
- Kết nối Botcake và Composio, MCP hay API bạn tự thêm, và kết nối tạo từ khóa riêng của chủ máy.
- Hỏi danh sách kết nối, và đọc tiếp phần còn lại của một kết quả quá dài.
- Đọc tài liệu đính kèm của nhóm. Người ngoài chủ máy cũng chưa gửi được tệp hay ảnh trong nhóm.
- Trí nhớ và bài học riêng của trợ lý.

Google Sheets và Search Console thì **đọc được** trong nhóm.

Hai điều về model và bộ não:

- **Grok** chỉ trả lời bằng chữ trong nhóm, không tra được dữ liệu. **Antigravity** cũng vậy và chỉ dùng được khi chủ máy hỏi.
- Nhóm ở một bộ não con thì cần trợ lý của chính bộ não đó. Trợ lý lấy từ bộ não chính không trả lời ở đây.

## 5. Các giới hạn

| Giới hạn | Mức |
|---|---|
| Câu trả lời chạy cùng lúc cho một người | 2, tính cả chat riêng. Câu sau xếp hàng. Với chủ máy chỉ tính câu hỏi trong nhóm |
| Câu đang chờ trong một nhóm | 10 |
| Trợ lý được gọi trong một tin | 3 |
| Thời gian cho một câu trả lời | 15 phút |
| Nhóm do quản lý lập | 50 người và 10 trợ lý một nhóm, 20 nhóm đang mở một team |

Câu quá 15 phút, hết hạn mức hay bị dừng giữa chừng thì phần đang viết bị bỏ, nhưng **tiền đã dùng vẫn tính** vào hạn mức của người hỏi.

## 6. Khi người đầu tiên vào một nhóm của chủ máy

Trước khi thêm, hộp hiện ra liệt kê đúng những gì sẽ đổi:

- Cộng sự thôi tự trả lời, chỉ trả lời khi được gọi tên.
- Mục tiêu phòng ban tạm dừng và không mở việc mới.
- Câu trả lời đang viết hoặc đang chờ bị bỏ. Bấm **Thử lại** nếu vẫn cần.
- Việc đã giao vẫn chạy tới xong, và kết quả hiện trong nhóm cho mọi người đọc.

Bớt người cuối cùng ra thì nhóm trở lại như trước. Riêng mục tiêu phòng ban vẫn tạm dừng, bạn tự bật lại ở tab **Team**.

## 7. Rời nhóm, rời team, xóa team

- **Bớt khỏi nhóm, khóa hay cho nghỉ:** người đó không vào được nhóm nữa và câu trả lời họ đang chờ dừng lại. Tin cũ của họ vẫn còn.
- **Rời team:** không vào được các nhóm của team đó nữa. Trang đang mở của họ có thể còn hiện tin cũ cho tới lần bấm kế tiếp, nhưng không nhận tin mới.
- **Xóa team:** chỉ chủ máy còn vào được nhóm của team. Mở nhóm, chọn tab **Thông tin**, rồi **Lưu trữ nhóm** hoặc **Gỡ khỏi team**. Gỡ rồi thì nhóm là của chủ máy và không gắn lại được. Ai còn trong danh sách và mở được bộ não của nhóm sẽ **vào lại được, kể cả người đã rời team**. Không muốn vậy thì bớt họ ra trước.
- **Không tìm thấy team:** dòng này cũng hiện khi ThinkOS chưa kiểm tra được, ví dụ lúc ThinkOS Business đang tắt. Khi đó không có trang Nhân viên: bật lại ở **Đội AI > Công cụ** trước, rồi mở **Cài đặt > Nhân viên**. Team còn ở đó thì không cần làm gì.
- **Lưu trữ nhóm:** mọi người đọc lại được nhưng không nhắn thêm. Câu đang trả lời dừng ngay. Chỉ chủ máy mở lại được.

**Nếu bạn quay lại một bản ThinkOS cũ hơn:** bản cũ không biết nhóm thuộc team nào. Khi đó ai còn trong danh sách của nhóm và mở được bộ não là vào được, kể cả người đã rời team. Hãy bớt họ khỏi nhóm trước khi quay lại.

## Khi có gì không ổn

| Bạn thấy | Làm gì |
|---|---|
| Trợ lý im lặng | Gõ @ và chọn tên trong danh sách |
| Trợ lý nói không xem được dữ liệu | Hỏi ở chat riêng, hoặc nhờ chủ máy cấp kết nối đó cho mọi người trong nhóm |
| "Nhóm đang có nhiều câu hỏi chờ trả lời" | Đợi một lát rồi gửi lại |
| Chủ máy không thấy nhóm trên trang Team | Chọn bộ não của nhóm ở góc trên |
| Quản lý không thấy nút Lập nhóm | Team cần có một bộ não mà chính quản lý mở được |
| Không có ai để thêm | Cấp bộ não của nhóm cho họ. Nhóm của một team thì họ phải ở trong team đó |

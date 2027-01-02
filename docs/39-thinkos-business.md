# 39 - ThinkOS Business: nhiều người dùng chung một ThinkOS

***Tiếng Việt** · [English](en/39-thinkos-business.md)*

ThinkOS Business cho bạn mời người khác vào dùng chung ThinkOS của mình. Mỗi người có tài khoản riêng, chỉ thấy và chỉ dùng được những gì bạn cấp, và có một hạn mức chi tiêu mỗi ngày.

Đây là một công cụ đi kèm ThinkOS và **tắt sẵn**. Không bật thì ThinkOS chạy như trước, không có gì thay đổi.

| Vai trò | Làm được gì |
|---|---|
| **Chủ máy** | Mọi thứ. Chỉ có một người: người đã cài ThinkOS |
| **Quản lý** | Dùng như Thành viên. Thêm việc mời Thành viên vào team mình phụ trách, khóa và mở khóa họ |
| **Thành viên** | Dùng những gì được cấp |

## Trước khi bắt đầu

- **Bạn cần có mật khẩu.** Chưa đặt thì trang Nhân viên sẽ nhắc và dẫn bạn tới Cài đặt.
- **Người ở máy khác cần một địa chỉ để vào.** Mở ThinkOS bằng `localhost` hay `127.0.0.1` thì link mời chỉ chạy trên chính máy đó, và trang sẽ báo cho bạn biết. Hãy làm theo [Thương hiệu và tên miền riêng](15-thuong-hieu-ten-mien.md) để có tên miền và HTTPS, mở ThinkOS bằng tên miền đó rồi mới tạo link mời.

## 1. Bật lên

1. Mở **Đội AI > Công cụ**, chọn **Đang tắt**, bấm vào **ThinkOS Business**.
2. Gạt công tắc sang bật.
3. **Cài đặt** có thêm tab **Nhân viên**, ngay sau tab Chung. Chỉ Chủ máy và Quản lý thấy tab này.

## 2. Chọn bộ não công ty

Lần đầu mở **Nhân viên**, bạn chọn bộ não mà mọi người được mời đều đọc được. Nên chọn **Tạo bộ não mới, rỗng**, đặt tên rồi bấm **Bắt đầu**. Dùng một bộ não đang có cũng được, nhưng khi đó mọi người đọc được hết ghi chú và trí nhớ trong đó.

Chưa chọn bộ não công ty thì chưa mời được ai. Muốn đổi về sau: tab **Cài đặt**.

## 3. Chuẩn bị AI cho mọi người dùng

Người bạn mời chưa dùng được AI nào cho tới khi bạn cấp. Cách nên dùng là một khóa API:

1. Ở **Cài đặt > AI**, chọn một nhà cung cấp, đặt tên cho khóa và dán khóa vào. Người khác chỉ thấy cái tên, không thấy khóa.
2. Mở thẻ của nhà cung cấp đó và **bấm vào ô model một lần** để ThinkOS tải danh sách model. Nếu không, lúc cấp quyền bạn chỉ thấy vài model có sẵn.

## 4. Tạo team và cấp quyền

Cấp quyền cho team thì ai trong team cũng có. Quyền của một người là gộp của quyền riêng và quyền mọi team của họ. Trang của từng người ghi rõ mỗi quyền đến từ đâu.

1. Mở tab **Team**, bấm **Tạo team**, đặt tên.
2. Bấm **Sửa quyền và hạn mức**, chọn rồi bấm **Lưu**.

| Phần | Chọn gì |
|---|---|
| Bộ não | Không, **Xem** hoặc **Sửa** |
| Kết nối | **Chỉ đọc**, **Ghi nháp** hoặc **Toàn quyền**, cho từng kết nối |
| Tài khoản AI và model | Tài khoản nào được dùng, với mọi model hay chỉ model đã chọn |
| Việc nền | Không, nhắc hẹn, hoặc nhắc hẹn và vòng lặp |
| Kênh chat riêng | Telegram, Zalo |
| Hạn mức | Theo mức chung, một số USD mỗi ngày, hoặc không giới hạn |

Không có quyền kiểu "cấm". Muốn bỏ một quyền thì gỡ ở chỗ đã cấp. Thay đổi có hiệu lực từ câu hỏi kế tiếp của người đó.

## 5. Mời người

1. Tab **Người**, bấm **Mời người**. Gõ tên, chọn vai trò và team. Mã đăng nhập được gợi ý từ tên và về sau không đổi được.
2. Bấm **Tạo lời mời**, rồi **Chép** link và gửi cho đúng người đó. Link chỉ hiện một lần và dùng được trong 7 ngày. Ai mở link trước là người đặt mật khẩu.
3. Người đó mở link, đặt mật khẩu và bấm **Vào ThinkOS**. Ngay trên nút đặt mật khẩu có ghi rằng chủ máy xem được chat và bộ não riêng của họ, và chủ cùng quản lý thấy gì về việc họ dùng AI.

Mất link hay link hết hạn thì bấm **Tạo link mới** ở trang của người đó. Người đã từng vào mà quên mật khẩu thì bạn bấm **Đặt lại mật khẩu**.

Mỗi người có một **bộ não riêng**, nằm trong bộ não công ty. Họ đọc và ghi được, bạn cũng mở được, người khác thì không. Trong danh sách bộ não, họ chỉ thấy bộ não này, bộ não công ty và những bộ não bạn cấp.

Giao diện của người được mời bắt đầu bằng ngôn ngữ của người mời. Họ đổi được ở cuối menu.

## 6. Hạn mức chi tiêu

Hạn mức tính theo người, bằng USD mỗi ngày, mở lại lúc 0 giờ theo giờ của máy. Số nào áp dụng thì theo thứ tự: hạn mức riêng của người đó, rồi hạn mức cao nhất trong các team của họ, rồi **hạn mức chung** ở tab Cài đặt. Hạn mức chung ban đầu là 1 USD.

Khi gần hết, người đó nhận một thông báo ở chuông. Khi hết:

- Câu đang trả lời dừng trước bước kế tiếp, giữ phần đã viết và nói rõ lý do. Câu hỏi mới bị từ chối.
- Nhắc hẹn cần AI thì chờ, rồi tự chạy khi có hạn mức. Trang Nhiệm vụ của họ ghi rõ vì sao đang chờ.
- Muốn cho dùng tiếp ngay thì nâng hạn mức của người đó.

Những điều cần biết về con số này:

- **Chỉ tính tiền của khóa API.** Gói cá nhân và model chạy ngay trên máy tính là 0, nên hạn mức không chặn.
- **Đây là số ước tính** từ bảng giá trong ThinkOS, không phải hóa đơn. Nhà cung cấp không báo đã dùng bao nhiêu thì ThinkOS tự ước lượng.
- **Có thể vượt một chút:** bằng tiền của một lần gọi model cho mỗi câu đang trả lời.
- **Model chưa có giá** thì người có hạn mức không dùng được. Lúc cấp quyền, các model này có dòng "Chưa có giá".
- **Claude Code chạy bằng khóa API** thì người có hạn mức không dùng được. Hãy thêm khóa đó vào thẻ Anthropic (API) rồi cấp thẻ này cho họ.
- **Grok hoặc Codex chạy bằng khóa đặt ở ngoài ThinkOS** (biến môi trường của máy chủ) bị tính là 0. Đừng dùng cách đó nếu bạn cần hạn mức.

## 7. Gói cá nhân (Claude, ChatGPT, Grok)

**Nên dùng:** mỗi người đăng nhập gói của chính mình. Họ mở **Cài đặt > AI**, chọn thẻ, bấm **Thêm tài khoản** rồi **Lấy link đăng nhập**. Gói đó chỉ họ dùng. Máy chạy ThinkOS phải cài sẵn chương trình của nhà cung cấp đó. Nếu đúng lúc đó bạn cũng bắt đầu đăng nhập trên cùng thẻ, lượt đăng nhập của họ bị hủy và họ làm lại sau.

**Chia sẻ gói của bạn cho người khác:** làm được ở phần quyền, nhưng phải tích ô "Tôi hiểu và vẫn chia sẻ". Nhiều người dùng chung một gói cá nhân nằm ngoài cách dùng thông thường của nhà cung cấp, và **tài khoản có thể bị khóa**.

**Antigravity** không dùng cho nhân viên được, vì máy chỉ giữ một đăng nhập Google.

Cấp model bằng tên dòng của Claude, ví dụ `opus`, là cấp bản mới nhất của dòng đó. Bản mới ra có thể đắt hơn.

Trên **Cài đặt > AI** của bạn, mỗi tài khoản có một nhãn cho biết ai dùng được: **Chỉ bạn dùng**, **3 người dùng được**, hay **Của** ai.

## 8. Việc của Quản lý

Muốn một người làm Quản lý thì chọn vai trò đó lúc mời rồi chọn team họ phụ trách. Người đã có sẵn thì đổi vai trò ở trang của họ, rồi chọn họ ở trang của team.

Quản lý mở **Nhân viên** và chỉ thấy team mình phụ trách. Họ:

- mời Thành viên vào team đó, tới khi team có 30 người. Mỗi lần như vậy chuông của bạn báo một tin;
- lấy link mới cho người chưa từng vào. Người đó có quyền hay hạn mức riêng, hoặc còn ở một team do người khác phụ trách, thì chỉ bạn lấy link mới được;
- khóa và mở khóa Thành viên, nếu mọi team của người đó đều do họ phụ trách. Người do bạn khóa thì chỉ bạn mở được.

Quản lý xem được quyền và hạn mức nhưng không sửa được, không tạo thêm Quản lý và không xóa ai. Họ thấy số liệu của team mình ở tab **Hoạt động**, xem mục 9.

Quản lý cũng lập được **nhóm chat** cho team của mình, để mọi người nhắn nhau và gọi trợ lý trong cùng một chỗ. Xem [Nhóm chat cho người và trợ lý](40-nhom-chat.md).

## 9. Xem hoạt động của các team

Tab **Hoạt động** của trang Nhân viên cho biết mỗi team dùng AI bao nhiêu và ai đang cần giúp. Chọn 7 hoặc 30 ngày. Bấm một team để xem từng người, nhóm chat và kết nối; bấm một người để tới trang của họ, nơi có cùng các số đó ở mục **Mức dùng AI**.

Trang này chỉ có con số, tên và ngày; riêng bạn còn thấy giờ của lần dùng gần nhất. Không có câu chat, tên việc hay dữ liệu lấy qua kết nối. Dùng nhiều AI không có nghĩa là làm tốt hơn, nên trang không xếp hạng ai.

| Con số | Nghĩa là gì |
|---|---|
| **Người có dùng** | Có ít nhất một lượt AI, hoặc một tin trong nhóm chat, trên tổng số người của team |
| **Lượt AI** | Một lần AI làm việc cho người đó. Một câu hỏi là một lượt, dù bên trong AI làm nhiều bước. Một việc nền có thể là vài lượt |
| **Chi phí ước tính** | Tiền khóa API, tính theo bảng giá như hạn mức. Lượt bằng gói cá nhân là 0 và được ghi riêng. Lượt của model chưa có giá cũng ghi riêng và chưa cộng vào |
| **Phần trăm** | So với cùng số ngày ngay trước đó. Không hiện khi trước đó không có gì, quá ít để so (dưới 5 lượt hay 0,01 USD), nhật ký chưa đủ dài, hoặc quản lý không được thấy một phần của thời gian đó. "Hơn 10 lần" nghĩa là số lúc này lớn hơn 10 lần số trước đó |
| **Kết nối** | Số lần AI gọi tới kết nối, kể cả lần không thành. Danh sách bên dưới chia ra lần đọc, lần ghi và lần không thành |
| **Việc nền** | Việc và vòng lặp của lúc này, không theo kỳ: đang chạy, đang chờ, lỗi, chờ trả lời, vòng lặp tự dừng vì lỗi |
| **Gần nhất** | Lần cuối dùng AI hay viết trong nhóm chat. "Không có trong 60 ngày qua" nghĩa là lần cuối, nếu có, đã lâu hơn thế |

**Ai thấy gì**

- **Bạn** thấy mọi team, người chưa vào team nào, và một dòng gộp cho những người đã nghỉ. Lần gần nhất có cả giờ, trừ khi đó là một tin trong nhóm chat.
- **Quản lý** chỉ thấy team mình phụ trách, và chỉ thấy ngày, không thấy giờ. Người chuyển vào team sau khi đã có tài khoản thì quản lý thấy số của họ từ ngày hôm sau. Kết nối mà team không được cấp thì chỉ hiện "Có dùng kết nối khác", không có tên và số.
- **Thành viên** không mở được trang này.

Người ở nhiều team được tính đủ ở mỗi team, kể cả việc họ làm cho team khác. Dòng **Tổng** của bạn chỉ tính mỗi người một lần.

**Cần chú ý** liệt kê tối đa 10 việc, việc nặng trước. Nút ở mỗi dòng dẫn tới chỗ xử lý:

- hôm nay đã hết hạn mức, hoặc chạm hạn mức từ 3 ngày trở lên trong kỳ. Các ngày cũ cũng được so với hạn mức hiện tại;
- có việc nền bị lỗi hay chờ trả lời, hoặc vòng lặp tự dừng vì lỗi;
- một kết nối không thành từ 5 lần trở lên và quá nửa số lần gọi;
- được mời quá 3 ngày mà chưa vào;
- đã vào từ 7 ngày trước mà chưa dùng lần nào, hoặc 14 ngày không dùng.

Người đang bị khóa không nằm trong danh sách này.

**Những giới hạn cần biết**

- Số của hôm nay còn thay đổi trong ngày, và có thể chậm khoảng một phút.
- Nhật ký kết nối chỉ giữ phần mới nhất, khoảng 5 đến 10 MB. Khi nó không đủ dài cho kỳ đang xem, trang ghi "Kết nối: chỉ có từ ngày ...". Ở máy mới cài, đó là ngày có lần gọi kết nối đầu tiên. Không có nhật ký thì trang cũng nói rõ.
- "Chưa đọc được" nghĩa là nhật ký đó đang lỗi, không phải là 0.
- Việc của chính bạn, chatbot và việc nền của bạn không nằm ở đây.
- **Người đã nghỉ** không nằm trong số của team. Chỉ bạn thấy lượt AI và chi phí của họ, gộp chung một dòng. Tin và lượt AI của họ trong nhóm chat vẫn nằm trong số của nhóm khi bạn xem, quản lý thì không thấy.

**Nhân viên được báo trước.** Trang nhận lời mời ghi rõ chủ và quản lý thấy gì. Người đã có tài khoản từ trước nhận một thông báo ở chuông. Chưa báo được cho ai thì số của người đó chưa hiện, và ThinkOS tự báo lại. Người bị khóa trước khi được báo thì số cũng chưa hiện, tới khi được mở khóa và báo. Dưới bảng ghi rõ có bao nhiêu người như vậy.

## 10. Xem chat của một người

Ở trang của người đó, bấm **Xem chat**. Bạn chỉ xem, không sửa. Người đó nhận được thông báo ở chuông, tối đa một lần mỗi giờ.

## 11. Khóa và mở khóa

Bấm **Khóa**: người đó bị đăng xuất ngay ở mọi máy, câu đang trả lời dừng lại, dữ liệu giữ nguyên. Khi cố đăng nhập, họ thấy "Sai tài khoản hoặc mật khẩu", nên hãy báo trước cho họ.

Bấm **Mở khóa** là họ đăng nhập lại được. Người chưa vào lần nào thì cần một link mời mới. Việc nền đã bị tạm dừng trong lúc khóa thì người đó tự bật lại.

## 12. Cho một người nghỉ

Chỉ Chủ máy làm được, và **xóa rồi không lấy lại được**.

1. Bấm **Cho nghỉ**. Hộp hiện ra liệt kê những gì sẽ chuyển về bạn và những gì ở lại máy.
2. Gõ tên người đó để xác nhận rồi bấm **Cho nghỉ**.
3. ThinkOS khóa họ, chuyển việc về bạn, gỡ các tài khoản AI họ đã đăng nhập, rồi xóa tài khoản. Nếu có bước chưa xong, ThinkOS dừng lại, nói rõ còn gì, và bạn bấm **Làm tiếp**.

Nhắc hẹn và vòng lặp chuyển về bạn ở trạng thái tắt, vẫn nằm trong bộ não cũ. Muốn bật lại: chọn bộ não đó ở góc trên, mở **Nhiệm vụ > Lặp lại**, gạt công tắc. Bộ não riêng của người đó ở lại máy và chỉ bạn mở được.

## 13. Tắt ThinkOS Business

Ở **Đội AI > Công cụ**, gạt công tắc sang tắt. ThinkOS hỏi lại và nói rõ bao nhiêu tài khoản sẽ không đăng nhập được. Tắt thì mọi người ngoài bạn dừng. Tài khoản, quyền, chat và bộ não của họ vẫn còn: bật lại là họ đăng nhập và chat tiếp được.

**Nhắc hẹn và vòng lặp thì khác:** cái nào tới giờ trong lúc đang tắt sẽ bị tạm dừng. Bật lại rồi, từng người phải tự mở trang Nhiệm vụ và gạt công tắc cho chúng chạy lại.

Ngay sau khi khởi động lại máy chủ, hộp hỏi này có thể không hiện.

## Nên biết trước khi cấp quyền

- **Cấp một bộ não là cấp cả ghi chú và trí nhớ trong đó**, kể cả khi chỉ cho Xem. Ghi chú riêng của bạn nên để ở bộ não không cấp cho ai.
- **Bạn xem được chat và bộ não riêng của mọi người.** Họ được cho biết điều này khi nhận lời mời.
- **Bạn cũng đọc được mọi nhóm chat.** Bảng thông tin của từng nhóm nói rõ điều này.
- **Kết nối để Toàn quyền** nghĩa là AI của người đó gửi tin, tạo đơn hay đổi dữ liệu thật qua kết nối đó.

## Chưa có ở bản này

- Chia sẻ agent, workflow và skill cho người khác.
- Nhân viên tự chạy workflow.

## Khi có gì không ổn

| Bạn thấy | Làm gì |
|---|---|
| Nhân viên thấy "Bạn chưa được cấp model AI này" | Cấp cho họ hoặc team của họ một tài khoản AI và ít nhất một model |
| Nhân viên thấy "Bạn đã dùng hết hạn mức hôm nay" | Nâng hạn mức của họ, hoặc đợi tới 0 giờ |
| Thiếu model cần cấp | Ở **Cài đặt > AI**, mở thẻ đó và bấm vào ô model, rồi quay lại trang quyền |
| Người ở máy khác không mở được link mời | Mở ThinkOS bằng tên miền rồi tạo link mới |
| Nhân viên thấy "ThinkOS đang tạm dừng cho tài khoản của bạn", "Tài khoản này đang tạm dừng" hoặc "Tài khoản này hiện không chat được" | ThinkOS Business đang tắt, hoặc tài khoản của họ bị khóa. Nếu đang tắt, bật lại ở Đội AI > Công cụ. Trang đang mở của họ tự chạy tiếp sau tối đa một phút |
| Trang Nhân viên báo tệp nhân viên và quyền bị hỏng | Không ai ngoài bạn vào được cho tới khi sửa xong. Khôi phục tệp `.business_people.json` từ một bản lưu nằm cạnh nó, rồi bấm **Thử lại** |

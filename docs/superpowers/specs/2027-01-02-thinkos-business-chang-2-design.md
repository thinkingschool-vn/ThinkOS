# ThinkOS Business, chặng 2: nhóm chat cho người và AI

Ngày 2027-01-02. Nối tiếp [chặng 1](2027-01-01-thinkos-business-chang-1-design.md) (người, team, quyền, hạn mức), đã xong.

## 1. Mục đích

Một đội làm việc chung trong một khung chat: người nói với người, và gọi trợ lý AI ngay tại đó. Ai cũng thấy câu hỏi lẫn câu trả lời, không phải chép từ chat riêng sang.

**Xong khi:** chủ hoặc quản lý lập được nhóm; người trong nhóm nhắn nhau và gọi `@trợ lý`; trợ lý trả lời trong nhóm bằng quyền, model và hạn mức của người hỏi; không ai đọc được qua nhóm thứ mình không được cấp; và lời của nhân viên không bao giờ lái được một lượt chạy bằng quyền của chủ.

## 2. Phạm vi

**Làm:** trang Nhóm cho nhân viên; chỗ thêm người vào nhóm trên trang Team của chủ; AI trả lời khi được gọi tên; quản lý lập và sửa nhóm của team mình; tài liệu hai thứ tiếng.

**Chưa làm:**
- Nhân viên giao việc nhiều bước cho AI (giữ cho chủ như hiện nay).
- Gửi tệp hay ảnh từ nhân viên trong nhóm. AI trong nhóm có người cũng chưa đọc tài liệu đính kèm của nhóm.
- AI tự lên tiếng khi không ai gọi.
- AI ghi tệp, gửi tin hay làm gì ra ngoài từ nhóm có người.
- Nhóm qua Telegram hay Zalo, thả cảm xúc, sửa và thu hồi tin của nhân viên.

**Không được để xảy ra:**
- Một người đọc được qua nhóm dữ liệu kết nối mà họ không được cấp.
- Lời của nhân viên, hay câu trả lời AI viết theo lời đó, vào được lời nhắc của một lượt chạy bằng quyền chủ.
- AI chạy mà không tính vào hạn mức của người hỏi.
- Nhóm chưa có người (chỉ chủ và trợ lý) đổi hành vi. Máy không bật ThinkOS Business chạy y như trước.

## 3. Các cách đã cân nhắc

| Cách | Đánh đổi | Kết luận |
|---|---|---|
| 1. Mở nhóm hiện có, AI chỉ trả lời | Dùng lại kho tin, tin chưa đọc, thông báo và khung chat an toàn của nhân viên | **Chọn** |
| 2. Như 1, thêm nhân viên giao việc nhiều bước | Phải đổi bộ chạy việc nhóm để từng bước chạy bằng quyền người giao: lớn và rủi ro hơn nhiều. Làm sau được, không phải bỏ gì | Để sau |
| 3. Khung chat mới riêng trong plugin | Hai loại nhóm khác nhau trong một sản phẩm, làm lại thứ đã có | Loại |

## 4. Nền đã có trong lõi

| Việc | Chỗ có sẵn |
|---|---|
| Nhóm gồm chủ và trợ lý, việc nhiều bước | `team_store.py`, `team_runner.py`, `team_api.py`, `dashboard/teams.js` |
| Người trong nhóm: bảng `team_people`, kiểm ở mỗi lần gọi và mỗi gói gửi đi | `team_people.py` (`may_enter`, `clean_message`) |
| Nhân viên đọc, gửi, đánh dấu đã đọc, tắt thông báo | các route `/me/teams...` |
| Chat riêng của nhân viên: chỉ công cụ của hub, đúng quyền, model và hạn mức của họ | `main._member_answer`, `member_chat.py`, `account_spend.py` |
| Trợ lý trả lời nhân viên trong chat riêng, khi họ được dùng trợ lý đó | `main._member_partner`, `account_agents.persona_block` |

**Còn thiếu:** không màn hình nào dùng các route trên; AI không đọc và không trả lời tin nhân viên; quản lý chưa lập được nhóm. Khung chat riêng của nhân viên không dùng nguyên cho nhóm được: nó xin mức đầy đủ, đọc lịch sử từ phiên riêng, và hub chưa nhận lượt của chủ ở đó (xem mục 7).

## 5. Ai làm được gì

| Việc | Chủ | Quản lý | Thành viên |
|---|---|---|---|
| Lập nhóm | Mọi nhóm | Cho team mình quản lý | Không |
| Thêm, bớt người | Ai cũng được, miễn đã được cấp bộ não của nhóm | Người trong team đó | Không |
| Thêm, bớt trợ lý | Mọi trợ lý của bộ não | Trợ lý mà chính họ được dùng | Không |
| Đổi tên, lưu trữ nhóm | Mọi nhóm | Nhóm của team mình | Không |
| Đọc, nhắn, gọi trợ lý | Mọi nhóm | Nhóm họ ở trong | Nhóm họ ở trong |
| Giao việc nhiều bước, đổi cài đặt chạy việc | Có | Không | Không |

- Mỗi nhóm thuộc một bộ não, không đổi được sau khi lập. Người không còn quyền trên bộ não đó tự động không vào được nhóm.
- **Nhóm do quản lý lập gắn với một team.** Ai đang quản lý team đó thì sửa được nhóm; thôi quản lý là hết quyền ngay. Bộ não phải là bộ não của team hoặc bộ não công ty. Rời team thì không vào được nhóm nữa, và chủ cũng không thêm được người ngoài team vào nhóm đó.
- **Xóa team:** chỉ chủ còn vào được nhóm của team đó, để lưu trữ hoặc gỡ gắn team (thành nhóm của chủ). Nhóm gắn với đúng team lúc lập; một team mới trùng tên hay trùng mã không nhận lại nhóm cũ.
- Quản lý lập nhóm thì tự ở trong nhóm.
- Nhóm không có trợ lý nào vẫn lập được, để người nói với người.
- Chủ thấy mọi nhóm. Trang thông tin nhóm ghi rõ "Chủ máy đọc được nhóm này".
- Khóa hoặc cho nghỉ: mất quyền vào nhóm ngay, lượt AI họ đang gọi hay đang chờ dừng lại. Bớt người khỏi nhóm hay khỏi team cũng vậy. Tin cũ của họ ở lại với tên họ.

Lõi hỏi plugin bằng một loại câu hỏi mới về nhóm (được quản lý nhóm của team này trên bộ não này không, người này còn thuộc team của nhóm không). Plugin cũng đưa danh sách cho hộp chọn của quản lý: team của họ, người trong team, bộ não dùng được. Lõi vẫn kiểm lại từng mục khi lưu. Không có plugin, plugin lỗi hay câu trả lời lạ đều là "không". Nhóm do chủ lập không gắn team nên không hỏi phần thuộc team.

## 6. Khi nào AI trả lời

"Nhóm có người" là nhóm còn ít nhất một nhân viên trong danh sách, kể cả người đang bị khóa hay tạm mất quyền bộ não. Trong nhóm đó:

- AI chỉ trả lời khi tin có `@trợ lý`. Tin của chủ không gọi ai thì AI im lặng. Người điều phối tự nhận tin, bộ chọn người trả lời, bộ phán xử, tin tự phát và tin bài học của trợ lý đều tắt.
- Một tin gọi tối đa 3 trợ lý. Người hỏi phải được dùng trợ lý đó; không thì họ đọc một câu nói rõ, và tin vẫn được gửi.
- Câu trả lời nối vào tin hỏi, mọi người trong nhóm đều thấy.
- Khi đang chờ, mọi người thấy "Viết bài đang trả lời An". Người hỏi và chủ dừng được.
- Mỗi người có tối đa 2 lượt AI chạy cùng lúc, tính chung chat riêng và mọi nhóm. Lượt thêm thì xếp hàng; một nhóm tối đa 10 lượt chờ, quá thì báo đợi rồi gửi lại.
- Lượt lỗi, hết hạn mức hay bị dừng: lý do chỉ người hỏi và chủ đọc được, người khác thấy "Chưa trả lời được". Người hỏi bấm **Thử lại** được.
- Khởi động lại máy chủ thì lượt dở thành "bị gián đoạn" kèm Thử lại. Không tự chạy lại, để không tốn tiền hai lần.

Nhóm chỉ có chủ và trợ lý giữ nguyên mọi cách chạy hiện nay. Chủ bớt người cuối cùng ra thì nhóm trở lại như vậy.

## 7. AI chạy bằng quyền nào

Mọi lượt trả lời trong nhóm có người, **kể cả khi chủ hỏi**, đi qua cùng một khung: khung an toàn của chat riêng nhân viên, siết thêm. Lượt mang một dấu "lượt của nhóm" mà hub kiểm khi liệt kê công cụ và ở mỗi lần gọi, với mọi người hỏi. Chủ hỏi thì lượt vẫn là của chủ, không giả làm tài khoản nhân viên, nhưng chịu đúng các luật này.

| Thứ | Luật |
|---|---|
| Tài khoản AI, model, hạn mức | Của người hỏi, kiểm trước lượt và giữa các vòng như chat riêng. Chủ hỏi thì dùng model của chủ |
| Bộ não | Chỉ bộ não của nhóm, chỉ đọc, theo luật thư mục riêng tư của nhân viên. Nhóm dùng bộ não con thì không đọc sang bộ não mẹ |
| Kết nối | Chỉ đọc, và chỉ kết nối mà **mọi người đang ở trong nhóm** đều được cấp. Chỉ công cụ mà danh mục ghi rõ là đọc; công cụ chưa khai báo coi như ghi |
| Công cụ bị loại hẳn | Dòng lệnh, trình duyệt, tải trang và tìm web, gọi HTTP tự do, mọi công cụ plugin, hộp thư khách, workflow, việc nền, nhắc hẹn. Công cụ riêng của chương trình AI (như đọc tệp của Grok) cũng tắt, kể cả khi đã cấp ở chat riêng |
| Chương trình AI không giữ được vào khung này | Trả lời chỉ bằng chữ, không công cụ, và trang nói rõ. Hiện là Grok |
| Trợ lý | Tên, vai trò và lời dặn. Không kèm trí nhớ hay bài học riêng của trợ lý |

- **Vì sao kết nối phải là phần chung:** câu trả lời ai trong nhóm cũng đọc. Kiểm lại ở mỗi lần gọi công cụ, nên thêm người hay thu quyền giữa lượt có tác dụng ngay. Trước khi đăng câu trả lời thì kiểm lần nữa: nếu có người mới vào không được cấp một kết nối đã dùng, câu trả lời bị bỏ và người hỏi đọc được lý do.
- **Người tạm vắng quyền:** người bị khóa hay mất quyền bộ não không tính vào phần chung. Vì vậy mỗi câu trả lời có dùng kết nối nhớ ai đang ở nhóm lúc đó; người khác về sau chỉ thấy "Câu trả lời này không dành cho bạn".
- **Vì sao chỉ đọc:** AI đọc tin của cả nhóm. Nếu nó được ghi hay gửi, một người có thể viết một câu để lượt của người khác làm việc bằng quyền của người kia.
- Khi thiếu quyền vì một trong hai luật này, AI nói rõ là trong nhóm không làm được và mời hỏi ở chat riêng. Không nêu ai đang thiếu quyền.

**AI đọc gì của cuộc trò chuyện:** tối đa 30 tin gần nhất, chỉ tính **từ lúc người mới nhất vào nhóm**, dưới dạng trích dẫn có tên người viết, kèm lời dặn rằng đó là dữ liệu chứ không phải lệnh. Luật này giống nhau cho mọi người hỏi, để chuyện cũ không bị kể lại cho người mới. Đổi lại, thêm người thì AI không còn thấy các tin trước đó. Chỉ câu hỏi hiện tại là yêu cầu. Dòng hệ thống được làm sạch như khi người đọc.

**Ngăn lời của nhân viên tới lượt của chủ:** câu trả lời sinh ra trong khung này được lưu bằng một **loại tác giả mới và một vai mới**, không chỉ thêm dấu vào tin. Nhờ vậy các chỗ dựng lời nhắc đang lọc theo loại tác giả tự bỏ qua nó, và bản cũ sau khi hạ cấp cũng bỏ qua. Ngoài ra phải sửa các chỗ không lọc theo cách đó: đếm và đọc tin "không có người", tin được ghim thành quyết định, thả cảm xúc và phản hồi thành bài học, dữ liệu vào của từng bước việc, gợi ý câu tiếp theo trên trang của chủ. Người làm phải liệt kê mọi chỗ đọc tin nhóm trong kế hoạch PR 1.

Câu trả lời này không ghim được thành quyết định và không trích được vào việc giao cho AI. **Giới hạn chấp nhận:** nếu chủ tự chép chữ đó vào việc mình giao thì nó thành lời của chủ.

## 8. Việc của chủ trong nhóm có người

- Chủ vẫn giao việc nhiều bước như hiện nay. Việc đó chạy bằng quyền chủ, không đọc lời nhân viên, và kết quả đăng vào nhóm cho mọi người đọc.
- Vì vậy hộp thêm người nói rõ: "Người này đọc được mọi tin từ bây giờ, kể cả kết quả việc bạn giao cho AI trong nhóm. AI sẽ chỉ trả lời khi được gọi tên." Ô giao việc trong nhóm có người cũng nhắc: "Mọi người trong nhóm đọc được kết quả."
- **Khi người đầu tiên vào một nhóm đang chạy việc:** việc chủ đã giao thì chạy tiếp tới xong. Ủy quyền tự tìm việc của nhóm tạm dừng, không mở việc mới. Câu trả lời đang chờ bị bỏ, bấm Thử lại thì chạy theo khung mới. Hộp thêm người liệt kê những gì sẽ dừng. Bớt người cuối cùng ra thì chủ tự bật lại ủy quyền.
- Chủ gọi được tên nhân viên bằng `@`, và người đó được báo.

## 9. Giao diện

**Nhân viên: mục "Nhóm" trong menu,** hiện khi họ ở trong ít nhất một nhóm hoặc được lập nhóm. Có số tin chưa đọc.

```
Nhóm                 | Nội dung                 [Thông tin]
-------------------- | --------------------------------------
Nội dung          2  | An        Bài tuần này chốt chủ đề gì?
  Hà: Mình nghĩ...   | Hà        Mình nghĩ là tư duy phản biện
Kinh doanh           | An        @Viết bài gợi ý 3 tiêu đề
  Bạn: Đã gửi        | Viết bài  (trả lời An) 1. ... 2. ... 3. ...
                     |
[+ Lập nhóm]         | [ Nhắn cho nhóm, gõ @ để gọi      Gửi ]
```

- Gõ `@` hiện danh sách có hai phần: người và trợ lý. Trợ lý họ chưa được dùng không hiện.
- Tin mới tới ngay, không phải tải lại. Mất kết nối rồi nối lại thì lấy đủ tin thiếu. Gửi lỗi thì chữ ở lại và có Gửi lại, không gửi đôi.
- Trên điện thoại: danh sách nhóm trước, mở một nhóm thì chiếm cả màn hình, có nút quay lại.
- Thông tin nhóm: người, trợ lý, tắt thông báo. Quản lý của nhóm có thêm đổi tên, thêm bớt người và trợ lý, lưu trữ.

**Chủ: trang Team hiện có** thêm khối "Người trong nhóm" ở tab Thông tin: xem, thêm, bớt. Danh sách chọn chỉ gồm người đã được cấp bộ não của nhóm; khi trống thì nói vì sao và dẫn tới trang Nhân viên. Nhóm do quản lý lập hiện tên team và người lập. Khối này chỉ hiện khi máy có tài khoản nhân viên.

Chữ giao diện dùng "nhóm" cho chat và "team" cho đơn vị người ở trang Nhân viên. Trang Team của chủ giữ tên cũ.

## 10. Thông báo

- Được gọi tên: vào chuông, như đã có. Tắt thông báo nhóm thì không báo.
- Trợ lý trả lời xong: không vào chuông, chỉ tăng số chưa đọc.
- Được thêm vào nhóm: một thông báo thường, ghi tên nhóm và ai thêm.
- Quản lý lập nhóm: chủ nhận một thông báo thường.

## 11. Dữ liệu và lỗi

- Nhóm có thêm: team gắn kèm (trống với nhóm của chủ). Lượt trả lời có thêm: người hỏi. Tin có thêm: loại tác giả mới cho câu trả lời trong nhóm có người, và danh sách người có mặt khi câu trả lời dùng kết nối. Chỉ thêm cột hoặc khóa mới, bản cũ đọc được kho sau khi nâng cấp rồi hạ xuống.
- Lượt trong nhóm ghi vào số liệu dùng AI dưới tên người hỏi, kèm nhóm, để chặng 3 dùng.
- Người không vào được nhóm nhận câu trả lời giống hệt nhóm không tồn tại.
- Mọi trường hợp không chắc (không đọc được danh sách người, quyền, hạn mức) thì lượt không chạy.
- Giới hạn: 50 người và 10 trợ lý một nhóm do quản lý lập; 20 nhóm đang mở một team.

## 12. Kiểm thử

Viết test trước cho từng luật ở mục 5 tới 8, và ít nhất các ca này:

1. Hà không có quyền kết nối bán hàng; An có. An hỏi doanh thu trong nhóm: AI không gọi được công cụ đó. Hà rời nhóm: gọi được.
2. Hà viết trong nhóm một câu ra lệnh gửi tin; An gọi trợ lý: không công cụ ghi hay gửi nào có trong lượt.
3. Hà nhờ trợ lý viết một câu ra lệnh; chủ giao việc nhiều bước: lời nhắc của việc không chứa tin Hà lẫn câu trả lời đó. Tương tự với tóm tắt, học và nhớ lại.
4. Hết hạn mức giữa lượt; khóa người hỏi giữa lượt; bớt người giữa lượt.
5. Hai người gọi cùng trợ lý cùng lúc; gửi trùng; khởi động lại khi đang chạy.
6. Quản lý thử lập nhóm cho team khác, thêm người ngoài team, thêm trợ lý mình không được dùng (với bộ quyền giả, vì plugin hiện cho dùng mọi trợ lý của bộ não đã cấp), sửa nhóm của chủ.
7. Nhóm chỉ có chủ và trợ lý: bộ test nhóm hiện có xanh nguyên.
8. Chủ hỏi trong nhóm có người, với từng loại chương trình AI: công cụ thấy được không rộng hơn nhân viên.
9. Thêm người giữa lúc AI đã đọc xong dữ liệu mà chưa đăng: câu trả lời bị bỏ.
10. Người bị khóa rồi mở lại: không đọc được câu trả lời dùng kết nối trong lúc vắng.
11. Xóa team rồi lập team cùng tên: nhóm cũ không mở ra cho team mới.
12. Thêm người vào nhóm đang có ủy quyền, việc đang chạy và câu trả lời đang chờ.

Cuối chặng đi trọn luồng trên trình duyệt với chủ, quản lý và hai nhân viên, ở 375 và 1440 điểm ảnh, sáng và tối, với nhà cung cấp AI giả.

## 13. Chia việc

| PR | Nội dung |
|---|---|
| 1 | Lõi: dấu chặn lời nhân viên, khung trả lời chỉ đọc theo phần chung, hàng chờ và hạn mức |
| 2 | Lõi và plugin: câu hỏi quyền về nhóm, route cho quản lý, thông báo |
| 3 | Trang Nhóm của nhân viên, khối người trên trang Team, tài liệu, thử trọn luồng |

Mỗi PR chạy được riêng, không mở gì cho nhân viên trước PR 3: trước đó chưa có màn hình nào gọi tới. PR 1 phải xong phần dấu chặn trước khi AI trả lời nhân viên lần đầu.

## 14. Để người làm tự quyết

Tên route, tên cột và tệp; cách đánh dấu tin miễn thỏa mục 7; cách hiện trạng thái chờ; câu chữ chi tiết; cách tách tệp giao diện. Không mở rộng `dashboard/teams.js` quá phần cần cho khối người, vì tệp đã rất lớn.

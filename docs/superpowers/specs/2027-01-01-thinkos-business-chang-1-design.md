# ThinkOS Business, chặng 1: Người và quyền

Ngày: 2027-01-01. Trạng thái: **đã duyệt 2027-01-01**. Nền: `origin/main` `a7697e34`.

## 1. Mục đích

Một chủ cài ThinkOS, mời cả đội vào dùng chung. Mỗi người có tài khoản riêng và chỉ thấy, chỉ dùng được những gì được cấp.

ThinkOS Business gồm bốn chặng, mỗi chặng có đặc tả riêng:

| Chặng | Nội dung |
|---|---|
| **1 (tài liệu này)** | Người, team, vai trò, cấp quyền, dùng chung tài khoản AI, chặn chi tiêu |
| 2 | Nhóm chat người và AI: AI trả lời nhân viên bằng quyền của người hỏi |
| 3 | Trang theo dõi hoạt động cho chủ và quản lý |
| 4 | Chia sẻ agent, workflow, skill, MCP giữa người và team |

**Chặng 1 xong khi:** chủ mời được một Thành viên bằng link; người đó đăng nhập, chat được trên đúng bộ não và kết nối được cấp; không chạm được thứ khác; và bị dừng khi chạm trần chi tiêu.

## 2. Phạm vi

**Làm:** plugin `thinkos-business`; trang Nhân viên; mời, khóa, bàn giao, xóa; team; cấp quyền theo team và theo người; trần chi tiêu thật trong lõi.

**Chưa làm:** nhân viên chạy workflow (chặng 4, vì mỗi bước hiện chạy bằng quyền của chủ), AI trả lời nhân viên trong nhóm chat, trang thống kê, chia sẻ agent hay skill, nhiều máy chủ nối nhau, tính phí, đăng nhập bằng Google, giao hộp thư khách cho nhân viên.

**Không được để xảy ra:**
- Nhân viên đọc được khóa API, token, mật khẩu, hay chat riêng của người khác.
- Quản lý tự nâng quyền mình hoặc cấp thứ team mình không có.
- Lỗi của plugin làm quyền mở ra. Mọi trường hợp không chắc đều là "không".
- Máy chỉ có một người dùng bị đổi hành vi.

## 3. Các cách đã cân nhắc

| Cách | Đánh đổi | Kết luận |
|---|---|---|
| A. Plugin đi kèm, lõi chỉ sửa chỗ thiếu | Dùng lại chỗ cắm và test có sẵn, tắt được, ít đụng phần Rust | **Chọn** (trưởng kỹ thuật chốt 2027-01-01) |
| B. Viết vai trò và quyền thẳng vào `server/` | Tự do hơn, nhưng làm lại phần đã có và dễ xung đột với PR đang mở | Loại |
| C. Mỗi người một máy, đồng bộ với nhau | Riêng tư hơn, nhưng phải xây đồng bộ và khó giữ khóa API chung | Loại |

Làm trên bản Python. Gói Javis Business của dự án gốc là sản phẩm trả phí, không nằm trong repo: không dùng, không đọc, không chép mã của gói đó. Chỉ dựa trên phần lõi MIT trong repo này.

## 4. Nền đã có trong lõi

| Việc | Chỗ có sẵn |
|---|---|
| Tài khoản, mật khẩu, khóa | `server/accounts.py`, `ctx.accounts()` |
| Link mời dùng một lần, hạn 7 ngày | `server/invites.py`, `ctx.create_invite()` |
| Hỏi quyền, mặc định từ chối | `server/access.py`, `ctx.register_permission_provider()` |
| Ai được dùng tài khoản AI nào | `server/ai_accounts.py`, `ctx.ai_accounts()`, `ctx.on_ai_account()` |
| Bộ não riêng của từng người | `ctx.own_sub_brains()` |
| Bàn giao khi nghỉ | `ctx.owned_items()`, `ctx.hand_over()` |
| Chi phí theo người | `ctx.usage_for()`, `usage-events.jsonl` |
| Chủ xem chat của một người: có ghi nhật ký và báo cho người đó | `server/view_as.py`, trang `/view-as` |
| Giao diện của tài khoản không phải chủ | các route `/me/...`, `dashboard/member-*.js` |

**Còn thiếu trong lõi, chặng 1 phải sửa:**

| Thiếu | Hệ quả nếu không sửa |
|---|---|
| `access.spend_state` chưa nơi nào gọi | Trần chi tiêu không chặn gì |
| Vòng gọi công cụ của engine API chỉ báo `usage` một lần, lúc hết lượt | Một lượt nhiều vòng vượt trần xa; bấm Dừng giữa chừng thì không ghi chi phí |
| Model mặc định của máy luôn chạy được cho mọi tài khoản (`member_models.py`) | Danh sách model được cấp không có tác dụng với model mặc định |
| Việc nền bị giữ thì chuyển sang tạm dừng hẳn | Chạm trần một ngày là việc lặp tắt luôn |
| `secret_guard` chưa biết tệp quyền của plugin | Engine có shell của chủ sửa được tệp quyền |

## 5. Người, vai trò và team

| Vai trò | Được làm |
|---|---|
| **Chủ** | Mọi thứ. Chỉ một người, là tài khoản chủ sẵn có |
| **Quản lý** | Dùng như Thành viên. Thêm việc với team mình phụ trách: mời Thành viên mới vào team, khóa và mở khóa Thành viên |
| **Thành viên** | Dùng những gì được cấp |

- Một người thuộc không, một hay nhiều team. Một team có không, một hay nhiều Quản lý.
- Quản lý **không** sửa được quyền của team hay của người, không đặt trần, không tạo Quản lý, không khóa Quản lý khác, không xóa ai.
- Quản lý chỉ khóa được Thành viên khi **mọi** team của người đó đều do mình phụ trách. Ngược lại phải nhờ Chủ. Người do Chủ khóa thì chỉ Chủ mở; người đang được cho nghỉ thì Quản lý không làm gì được với họ.
- Quản lý lấy lại link mời được cho người **chưa từng** đặt mật khẩu, kể cả sau khi link hết hạn hay sau khi khóa rồi mở.
- Người đã từng vào thì chỉ Chủ đặt lại mật khẩu, vì cầm link đó là vào được chat riêng. Quản lý thấy dòng "Nhờ chủ máy". Plugin ghi dấu `joined` ngay khi thấy tài khoản có mật khẩu, không bao giờ gỡ dấu đó, và chưa rõ thì coi là đã vào. Lõi không tự phân biệt được hai trường hợp này.
- Người làm bán thời gian hay làm ngoài cũng là Thành viên, không có vai trò riêng.

## 6. Cấp quyền

Chủ cấp cho **team** hoặc cho **từng người**. Quyền của một người là **hợp** của quyền riêng và quyền mọi team của họ; thứ có bậc thì lấy bậc cao nhất. Không có quyền "cấm": muốn bỏ thì gỡ ở nơi đã cấp. Trang của từng người ghi rõ mỗi quyền đến từ đâu.

| Cấp | Giá trị | Mặc định |
|---|---|---|
| Bộ não | xem / sửa | Không có |
| Kết nối (MCP) | `readonly` / `safe` / `full` | Không có |
| Tài khoản AI của chủ | được dùng hay không, theo từng tài khoản | Không có |
| Model | mọi model của tài khoản AI được cấp, hoặc danh sách chọn | Mọi model |
| Agent có sẵn trong bộ não được mở | dùng | Có, cho bộ não đã cấp |
| Việc nền | không / nhắc hẹn / nhắc hẹn và vòng lặp | Không |
| Kênh chat Telegram, Zalo riêng | có / không | Không |

**Cấp một bộ não là cấp cả trí nhớ của nó.** Người được xem đọc được ghi chú, wiki, `memory/MEMORY.md` và `memory/facts`. Lõi chỉ giấu nhật ký chat thô, hộp thư và nhật ký chạy. Hộp cấp bộ não nói rõ điều này.

**Bộ não công ty.** Lần đầu bật plugin, Chủ tạo một bộ não mới, rỗng (đề xuất sẵn), hoặc chọn một bộ não có sẵn. Mọi người được mời đều xem được bộ não này. Chưa chọn thì chưa mời được ai. Nhờ vậy ghi chú cá nhân của Chủ không lộ ra chỉ vì mời người.

**Bộ não riêng.** Mỗi người có một cái khi được mời, là bộ não con của bộ não công ty (lõi bắt buộc có bộ não mẹ và cho đọc bộ não mẹ). Người đó đọc và ghi; Chủ cũng mở được; không ai khác.

**Danh sách model là giới hạn cứng.** Mọi lượt của nhân viên, kể cả khi tự chuyển sang thẻ dự phòng, chỉ chạy trên model được cấp. Model mặc định của máy không nằm trong danh sách thì dùng model được cấp đầu tiên theo thứ tự thẻ ở trang Models. Không có model nào thì từ chối lượt và nói cần nhờ Chủ. Chỉ áp khi nhà cấp quyền yêu cầu giới hạn này, để nhà cấp quyền khác giữ hành vi cũ.

### Trả lời câu hỏi của lõi

Nhà cấp quyền nhận `question` và chỉ trả `True` (hoặc số, với `spend`) khi chắc chắn. Loại khai trong `kinds`: `background`, `spend`, `agent`, `ai_account` và loại mới `model_limit` (mục 4).

| `need` / `kind` | Trả lời |
|---|---|
| `need: "admin"` | Không |
| `need: "plugin"` | Chỉ các đường của chính plugin này. Trang quản lý: chỉ Quản lý. Tệp `ai.js` và route tài khoản AI của chính người hỏi: mọi người có hồ sơ |
| `need: "member"`, `route` và `socket` | Có, với tài khoản có hồ sơ trong plugin. Lõi vẫn hỏi tiếp từng bộ não, kết nối, chat |
| `brain` | Có quyền xem hoặc sửa, hoặc là bộ não công ty |
| `brain_write` | Có quyền sửa |
| `connection` | Mức được cấp lớn hơn hoặc bằng `level` |
| `model` | Được dùng ít nhất một tài khoản AI của thẻ đó, và model nằm trong danh sách |
| `ai_account` `use` | Không, với Antigravity. Thẻ khác: người giữ là chính người hỏi, hoặc tài khoản được cấp **và** đúng `added_at` |
| `ai_account` `add` | Có, với Claude, ChatGPT, Grok; không, với Antigravity và thẻ khóa API |
| `agent` `use` | Mở được bộ não đó; với `what: "workflow"` là không. `edit`, `delete`, `share`: không ở chặng 1, trừ bộ não riêng do lõi tự quyết |
| `background` | Mức được cấp lớn hơn hoặc bằng `level` |
| `channel` | Theo ô kênh chat |
| `model_limit` | Có |
| `spend` | Trần của người đó, tính bằng USD mỗi ngày |
| `engine` và mọi thứ còn lại | Không |

Không khai `inbox`, `share`, `channel_account`, `brain_admin`: lõi tự trả "không".

## 7. Dùng chung tài khoản AI

**Khóa API:** cấp cho team hay người như mọi quyền khác. Khóa nằm ở lõi. Người dùng chỉ thấy tên đã đặt, không thấy khóa.

**Gói cá nhân (Claude, ChatGPT, Grok):**
- Mặc định **không** chia sẻ. Đường nên dùng là mỗi người đăng nhập gói của mình ở trang Models; gói đó chỉ người đó dùng.
- Chủ vẫn bật chia sẻ được cho từng tài khoản. Trước khi bật có một hộp xác nhận: nhiều người dùng chung một gói cá nhân nằm ngoài cách dùng thông thường của nhà cung cấp và tài khoản có thể bị khóa.
- Ghi lại ai bật và lúc nào.

**Antigravity:** chưa dùng cho nhân viên. Máy chỉ giữ một đăng nhập Google, và lõi ghi rõ tài khoản này không chia sẻ. Máy đang để Antigravity làm model chính thì nhân viên cần được cấp thẻ khác.

Đăng nhập mới dưới một mã cũ (`added_at` khác) không thừa hưởng quyền đã cấp.

**Chỗ bật:** trang Nhân viên là nơi cấp chính. Trang Models hiện ai đang dùng từng tài khoản và dẫn sang đó, qua tệp `ai.js` theo khuôn `window.JBAI` của `dashboard/ai-share-slot.js`. Nhân viên đăng nhập gói của mình ở trang Models của họ.

## 8. Trần chi tiêu

Trần đặt theo người, bằng USD mỗi ngày, theo múi giờ của máy. Thứ tự: trần riêng của người, rồi trần cao nhất trong các team, rồi trần chung của máy. Trần chung mặc định **1 USD mỗi ngày**. Chủ chọn được "không giới hạn" ở cả ba nơi, và "không giới hạn" được coi là cao nhất.

**Sửa trong lõi**, module mới `server/account_spend.py`:

1. Tổng đã tiêu hôm nay lấy từ `usage-events.jsonl` theo `who.user`, giữ trong bộ nhớ và cộng dồn ở `usage_store.record`. Khởi động lại thì dựng lại từ tệp. Không đọc lại cả tệp ở mỗi lượt.
2. Hỏi trước mỗi lượt của tài khoản, ở cả ba đường: chat dashboard (`_member_message`, trước khi lưu tin), kênh (`_member_channel_turn`) và việc nền.
3. Engine API bằng Python: sau mỗi vòng gọi model, ghi ngay chi phí của vòng đó và hỏi lại. Chạm trần thì dừng trước vòng kế, giữ phần chữ đã có, báo lý do. Nhờ ghi từng vòng, lượt bị bấm Dừng, bị khóa hay lỗi vẫn tính các vòng đã xong. Tổng của một lượt không đổi so với hôm nay và không đếm hai lần. Lượt của Chủ giữ nguyên.
4. Lượt của người **có** trần chạy engine API bằng Python, kể cả khi máy bật phần Rust tương ứng. Mã Rust không đổi ở chặng này.
5. Một vòng đã gửi đi thì nhà cung cấp vẫn tính tiền, nên có thể vượt trần bằng phí một vòng cho mỗi lượt đang chạy. Vòng bị ngắt giữa chừng có thể không có số để ghi.
6. Model tính tiền mà không có giá trong `usage_pricing.json`: từ chối với người có trần, nói rõ model nào. Người không giới hạn thì chạy.
7. Gói cá nhân và model chạy tại máy tính là 0 USD, nên trần không chặn. Giao diện ghi rõ điều này.
8. Việc nền chạm trần: việc trên bảng chờ rồi tự chạy lại khi có hạn mức. Việc lặp và nhắc hẹn lặp bỏ qua lần đó, vẫn bật, chạy lại ở lịch kế tiếp còn hạn mức. Nhắc hẹn một lần có dùng AI thì chờ và chạy khi có hạn mức. Nhắc hẹn chỉ có chữ vẫn gửi. Không lần nào tính là lỗi, không việc nào chuyển sang Chủ. Một việc trên bảng hay nhắc hẹn một lần bị dừng giữa chừng vì hạn mức đủ ba lần thì dừng hẳn và hỏi người đặt việc một lần, để việc lớn hơn hạn mức một ngày không ăn hết tiền của mỗi ngày mà không bao giờ xong.

Người dùng được báo một lần mỗi ngày khi tới 80%. Khi chạm trần, người đó thấy: "Bạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng." Số tiền là ước tính từ bảng giá, không phải hóa đơn.

Chưa cài nhà cấp quyền, hoặc nhà cấp quyền không khai `spend`: lõi không chặn gì thêm, đúng như `access.FALLBACKS`.

## 9. Trang Nhân viên

Lần đầu mở là bước chọn bộ não công ty (mục 6). Mở từ menu Hệ thống, mục khai `unlocks: staff`. Chỉ Chủ và Quản lý thấy.

```
Nhân viên                                        [+ Mời người]
[ Người ]  [ Team ]  [ Cài đặt ]

Lan Anh      Quản lý      Kinh doanh     0,42 / 2 USD   Hoạt động
Minh         Thành viên   Kinh doanh     0,00 / 1 USD   Chờ nhận lời mời
Hà           Thành viên   Nội dung       1,00 / 1 USD   Hết hạn mức
```

- **Mời người:** tên, mã đăng nhập, vai trò, team. Tạo xong hiện link một lần kèm nút Chép. Link ghép từ địa chỉ trang đang mở; đang mở bằng `localhost` thì cảnh báo người ở máy khác không vào được.
- **Trang một người:** thông tin, team, quyền và nguồn của từng quyền, trần, nút Khóa, Đặt lại mật khẩu, Xem chat (chỉ Chủ, dùng `/view-as`), Cho nghỉ.
- **Trang một team:** thành viên, Quản lý, quyền của team, trần của team.
- **Cài đặt:** trần chung, bộ não công ty.
- Quản lý chỉ thấy team mình phụ trách, xem được quyền nhưng không sửa.
- Chủ chưa đặt mật khẩu thì trang chỉ hiện hướng dẫn đặt mật khẩu, vì lõi không cho tạo tài khoản khi đó.
- Trang nhận lời mời của lõi (`dashboard/set-password.js`) thêm một dòng: chủ máy có thể xem chat và bộ não riêng của bạn; khi chủ xem chat, bạn được báo, tối đa một lần mỗi giờ.

Giao diện theo màu và phông ThinkOS đang có, chạy được trên điện thoại, đủ sáng và tối, có tiếng Việt và tiếng Anh.

## 10. Khóa và cho nghỉ

- **Khóa:** phiên đăng nhập kết thúc, lượt đang chạy dừng, dữ liệu giữ nguyên. Mở khóa là dùng lại được.
- Khóa cũng hủy link mời. Mở khóa người chưa vào thì phải lấy link mới. Việc nền đã bị tạm dừng vì khóa không tự chạy lại; người đó tự bật.
- **Cho nghỉ** (chỉ Chủ), theo thứ tự:
  1. Khóa, rồi cho Chủ xem người đó đang giữ gì (`owned_items`).
  2. Chuyển mọi thứ về **Chủ** bằng `hand_over`. Việc lặp tắt, nhắc hẹn tạm dừng, việc trên bảng chờ Chủ đọc. Chuyển thẳng cho đồng nghiệp để chặng sau.
  3. Gỡ tài khoản AI người đó đã đăng nhập.
  4. Xóa tài khoản và hồ sơ quyền. Bộ não riêng ở lại máy, chỉ Chủ mở được.
- `hand_over` không ném lỗi khi chỉ chuyển được một phần, nên phải đọc `errors`, `skipped` và `pending`. Còn sót thì dừng trước bước 3, tài khoản vẫn khóa, báo rõ thứ còn sót, bấm lại thì làm tiếp.

## 11. Dữ liệu và lỗi

Một tệp `.business_people.json` trong `ctx.data_dir`, ngoài bộ não, được thêm vào `secret_guard` cùng các bản lưu để engine không đọc hay sửa được. Ghi nguyên tử, có khóa, có `version`.

```json
{
  "version": 1,
  "default_spend_usd": 1.0,
  "company_brain": "Cong-ty",
  "people": {
    "lan-anh": {"since": 1798765432.1, "joined": true, "role": "manager", "teams": ["kinh-doanh"], "grants": {}, "spend_usd": 2.0}
  },
  "teams": {
    "kinh-doanh": {"name": "Kinh doanh", "managers": ["lan-anh"], "spend_usd": null, "grants": {
      "brains": {"Shop": "view"},
      "connections": {"<id>": "readonly"},
      "ai_accounts": [{"provider": "openrouter", "account": "main", "added_at": 1798765000.5}],
      "models": {"openrouter": ["<model>"]},
      "background": "reminder",
      "channels": ["telegram"]
    }}
  }
}
```

- `spend_usd`: số là trần; `null` là theo bậc sau; `"unlimited"` là không giới hạn.
- `since` lấy từ hồ sơ tài khoản trong lõi. Khác nhau thì coi như người lạ: mã dùng lại không thừa hưởng quyền cũ.
- Tệp hỏng: không ai ngoài Chủ vào được, không ghi đè, trang Nhân viên báo lỗi. Ghi lại từng bản trước khi sửa, giữ 5 bản.
- Xóa bộ não công ty: không mời được ai cho tới khi Chủ chọn bộ não khác.
- Xóa bộ não, kết nối hay tài khoản AI thì quyền trỏ tới nó mất theo.
- Đổi quyền có hiệu lực ở câu hỏi kế tiếp. Mỗi thay đổi ghi một dòng vào nhật ký bảo mật: ai đổi, của ai, đổi gì. Không ghi khóa hay link.
- Tắt plugin: mọi tài khoản ngoài Chủ dừng, không mất gì. Nút Tắt và Gỡ ở trang Plugins hiện gọi thẳng, không hỏi: thêm một hộp xác nhận cho plugin đang giữ quyền của tài khoản khác.

Plugin đi kèm app, `enabled: false` sẵn. Chủ bật ở trang Plugins. Mã nguồn MIT như ThinkOS.

## 12. Kiểm thử

Viết test trước. Mỗi luật có cả ca được và ca bị từ chối.

1. **Bảng quyền:** mọi dòng ở mục 6, cho Chủ, Quản lý, Thành viên, tài khoản khóa, tài khoản lạ.
2. **Hợp quyền:** hai team khác mức, gỡ một team, mã dùng lại. Model mặc định ngoài danh sách, thẻ dự phòng ngoài danh sách.
3. **Leo thang:** Quản lý gọi thẳng từng route chỉ dành cho Chủ; Quản lý với team khác; Quản lý xin link cho người đã đặt lại mật khẩu; Thành viên mở trang Nhân viên.
4. **Chi tiêu:** dưới, 80%, chạm, dừng giữa hai vòng, bấm Dừng sau vài vòng vẫn tính tiền, tổng không đếm hai lần, qua nửa đêm, khởi động lại, model không giá, cả ba đường chạy, cả ba loại việc nền.
5. **Hỏng:** `.business_people.json` hỏng hoặc không đọc được, plugin ném lỗi.
6. **Một người dùng:** plugin tắt thì bộ test cũ không đổi.
7. **Trên trình duyệt:** chủ mời, người mới nhận link, chat, chạm trần, bị khóa. Ở 375px và 1440px.

Route mới của plugin nằm dưới `/ext/thinkos-business/`. Mã và test mới dùng tên tiếng Anh. Trước khi mở PR: `python tests/run.py <từ khóa>` cho phần sửa, cả bộ chạy trên CI. Phần quyền và chi tiêu qua một lượt rà bảo mật độc lập và cần trưởng kỹ thuật duyệt.

## 13. Chia việc

| PR | Nội dung |
|---|---|
| 1 | Lõi: ghi chi phí từng vòng ở engine Python, `account_spend.py`, ba chỗ hỏi |
| 2 | Lõi: giới hạn model cứng, việc nền chờ hạn mức, `secret_guard`, hộp xác nhận khi tắt plugin |
| 3 | Plugin: dữ liệu, hợp quyền, nhà cấp quyền |
| 4 | Plugin: route quản lý, mời, khóa, cho nghỉ, tài khoản AI |
| 5 | Trang Nhân viên, `ai.js`, dòng báo ở trang nhận lời mời, tài liệu, thử trên trình duyệt |

PR 1 và 2 không đổi gì với máy chưa bật plugin. PR nào quá lớn thì tách nhỏ.

## 14. Để người làm tự quyết

Cách chia tệp trong plugin, tên route, cách vẽ giao diện trong khuôn ThinkOS, và cách giữ tổng chi tiêu trong bộ nhớ, miễn đúng mục 8.

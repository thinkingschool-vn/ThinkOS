# ThinkOS: phương án team agent viết lại bằng Rust

Ngày: 2026-12-31. Trạng thái: đã duyệt Đợt 0; Cổng 1 đã duyệt đi tiếp có điều kiện (mục 9). Số liệu nền: [phan-tich-viet-lai-rust.md](phan-tich-viet-lai-rust.md).

```
Đợt 0        Đợt 1           Đợt 2         Đợt 3          Đợt 4         Đợt 5            Đợt 6
Dọn nền  ->  Thử rủi ro  ->  Vỏ Rust   ->  Dữ liệu,   ->  Lõi chat  ->  Việc nền,    ->  Gỡ Python,
+ đổi TKS    (đi hay dừng)   + proxy       brain          + MCP Hub     kênh, bot        phát hành
```

Mỗi đợt kết thúc bằng một cổng. Chưa qua cổng thì team agent không mở đợt sau.

## 1. Quyết định đã chốt

| # | Quyết định | Lý do |
|---|---|---|
| 1 | Đóng băng ở `5f6529ec` (0.817.0), nhánh `chore/dong-bang-0.817.0`, tag cùng tên | Commit gốc mới nhất lúc thực hiện. Giữ trọn lịch sử để lấy lại bản vá bảo mật khi cần |
| 2 | Không nhập tính năng mới từ bản gốc. Chỉ xét bản vá bảo mật, mỗi bản một PR | Riêng tháng 12 bản gốc ra hơn 300 phiên bản |
| 3 | Rust đứng trước, Python phục vụ phần chưa chuyển, thay dần | Luôn có bản chạy được và có đường quay lại |
| 4 | Giữ dashboard JavaScript, không viết lại giao diện | Khoảng 105 nghìn dòng đang chạy, viết lại không giúp mục tiêu Rust |
| 5 | Không chuyển nhóm tự cải tiến (`improvement_*`, `resonance*`) | Khoảng 56 nghìn dòng. Chỉ 11 tệp server ngoài nhóm có import tới, chưa tính plugin |
| 6 | Chỉ tách ra tiến trình riêng 5 plugin dùng được ngay và plugin người dùng tự cài. 26 plugin còn lại ở server Python, chuyển từng cái khi Rust sở hữu dữ liệu của nó. Plugin mới là MCP server | Đợt 1 đo: 17 plugin cần cầu nối, nhiều cái sai mà không báo lỗi; 9 plugin không chạy được ngoài server |
| 7 | Không đọc token đăng nhập của Claude, chỉ chạy binary `claude` | Giữ nguyên ràng buộc ghi trong `server/claude_auth.py` |
| 8 | Chỉ Python ghi `settings.json`. Rust đọc và gửi yêu cầu ghi sang Python | Đợt 1 đo: hai bên cùng ghi thì mất thay đổi |
| 9 | Plugin gác cổng hỏng nhiều lần thì khóa mọi công cụ tới khi chủ máy bật lại hoặc tắt plugin đó | An toàn hơn, chấp nhận một plugin hỏng có thể làm dừng app |

## 2. Đổi tên và giao diện sang TKS

### Tên gọi

| Lớp | Cách làm |
|---|---|
| Người dùng nhìn thấy: tiêu đề, menu, thông báo, bộ cài, tài liệu, prompt | Đổi hết sang **ThinkOS**. Lần đầu giới thiệu ghi "ThinkOS, sản phẩm của Thinking School" |
| Mã Rust mới | Dùng `thinkos` và `THINKOS_*` ngay từ đầu |
| Mã Python sắp thay: `javis_*`, `JAVIS_*`, `window.Javis`, khóa localStorage | **Chưa đổi.** Đổi bây giờ dễ hỏng plugin, cấu hình và dữ liệu mà mã này rồi cũng bỏ |
| Tương thích | Rust đọc `THINKOS_*` trước, sau đó `JAVIS_*`. Nhận tên công cụ cũ. Đọc được thư mục `Javis/` trong brain cũ |
| Bản quyền | Giữ `LICENSE` MIT và ghi rõ ThinkOS phát triển từ Javis OS. Không dùng tên hay logo Javis làm thương hiệu |

Không tìm và thay hàng loạt: chữ "Javis" xuất hiện hơn 6.800 lần chỉ riêng trong server, dashboard, system và cli, lẫn giữa chữ hiển thị và mã.

### Giao diện

| Hạng mục | Hiện tại | ThinkOS |
|---|---|---|
| Màu nhấn | Cam `#ff7a3c`, tím `#8b5cf6` | Xanh `#0041FF`, nền tối dùng `#5C85FF` |
| Nền | Mặc định tối, có mặt kính và quầng sáng | Mặc định sáng `#FFFFFF`/`#F3F5FA`, tối `#0B0D14`. Bỏ gradient và quầng sáng |
| Chữ | Be Vietnam Pro | Giữ nguyên, phông đã nằm sẵn trong dự án |
| Logo, icon | Ngôi sao Javis | Logo và icon TKS gốc trong bộ `tks-brand`, không vẽ lại |
| Bo góc, bóng | Nhiều kiểu | 4px cho nút, 8px cho thẻ. Bóng chỉ dùng cho menu và hộp thoại |
| Màn đăng nhập, màn chờ | Cảnh minh họa Javis | Nền `#0013A0`, logo trắng |

Làm ở lớp biến màu trong `dashboard/style.css` trước, sau đó dọn các màu gõ cứng (khoảng 27 chỗ màu cam ở 6 tệp).

## 3. Phạm vi chức năng

| Nhóm | Quyết định | Đợt |
|---|---|---|
| Đăng nhập, 2FA, cấu hình, mã hóa bí mật | Viết lại | 2 |
| Brain, tệp, wiki, đồ thị, phiên chat, tìm kiếm | Viết lại | 3 |
| Engine API, Claude Code, Codex, MCP Hub, skill, agent | Viết lại | 4 |
| Nhắc hẹn, vòng lặp, Kanban, workflow, Telegram | Viết lại | 5 |
| Team, chatbot khách hàng, Zalo OA, webhook, GitHub | Viết lại, xếp theo mức dùng thật | 5 |
| Giọng nói, Grok, Antigravity | Giữ Python tới khi lõi ổn định | Sau 6 |
| Zalo cá nhân, Muse (dùng cookie) | Mặc định tắt, chưa chuyển | Xét sau |
| Tự cải tiến, kho gói trả phí, đếm lượt cài | Bỏ | 0 và 6 |

## 4. Đội agent

Một điều phối và tối đa 8 agent mỗi đợt. Tối đa **4 agent biên dịch Rust cùng lúc** vì máy có 32 luồng CPU nhưng chỉ 31 GB RAM.

| Vai | Số lượng | Loại agent | Việc |
|---|---:|---|---|
| Điều phối | 1 | Phiên chính | Chia việc, giữ thứ tự, tổng hợp, báo anh Việt |
| Kiến trúc | 1 | `architect` | Ranh giới crate, kiểu dữ liệu chung, hợp đồng API |
| Khảo sát | 1-2 | `code-explorer` | Đọc Python, ghi hành vi thật và trường hợp biên thành đặc tả |
| Dựng Rust | 2-4 | `tdd-guide` | Viết test trước, viết crate |
| Giao diện TKS | 1 | `general-purpose` + skill `tks-brand` | Tên gọi, màu, logo |
| Kiểm mã | 1 | `rust-reviewer` | Đọc mọi PR Rust, không sửa mã |
| Bảo mật | 1 | `security-reviewer` | Đăng nhập, quyền, proxy, bí mật, chạy lệnh |
| Kiểm tương đương | 1 | `e2e-runner` | So Python với Rust, thử dashboard thật |

### Luật làm việc

1. Mỗi việc là một issue, một nhánh, một worktree, một PR. Mục tiêu dưới 400 dòng thay đổi.
2. Mỗi crate chỉ một agent được sửa tại một thời điểm. `thinkos-types` và `Cargo.toml` gốc chỉ do vai kiến trúc sửa.
3. Người dựng không tự kiểm mã mình. Agent kiểm chỉ nhận đặc tả và diff, không nhận lời giải thích của người dựng.
4. Agent không tự gộp PR và không đẩy thẳng `main`.
5. PR chạm đăng nhập, quyền, bí mật, gọi AI, `.github/` hoặc phát hành phải có anh Việt duyệt.
6. Sau 3 vòng sửa vẫn sai đặc tả thì dừng, quay lại vai kiến trúc.
7. Không dùng dữ liệu khách thật. Test chạy trên brain mẫu và thư mục dữ liệu tạm.
8. Không bỏ, nới hoặc `skip` test để qua cổng.

### Vòng đời một việc

```
Khảo sát -> Đặc tả + mẫu kết quả từ Python -> Test đỏ -> Mã Rust -> Test xanh
         -> Kiểm mã + bảo mật (độc lập) -> So với Python -> PR -> Anh Việt gộp
```

## 5. Kế hoạch từng đợt

### Đợt 0: dọn nền và đổi TKS

| Mã | Việc | Phụ thuộc |
|---|---|---|
| 0.1 | Tắt gửi đếm lượt cài, tự cập nhật từ `git.javisos.com`, cửa hàng gói và đường dẫn mua hàng | - |
| 0.2 | Gỡ workflow phát hành của bản gốc, thay `CODEOWNERS`, thêm CI cho ThinkOS và quét khóa bí mật | - |
| 0.3 | Đổi màu, logo, icon, màn đăng nhập | 0.1 |
| 0.4 | Đổi tên hiển thị, prompt, README, ghi nguồn MIT | 0.1 |
| 0.5 | Khung workspace Rust, `fmt`, `clippy`, test trong CI | 0.2 |
| 0.6 | Bộ test hợp đồng: HTTP, WebSocket, SQLite, plugin | - |

**Cổng 0:** không còn kết nối tự động nào tới `javisos.com`; bộ test Python đạt hoặc có danh sách lỗi đã giải thích; test hợp đồng xanh trên Python; anh Việt duyệt giao diện.

0.1 là việc **bắt buộc trước khi cho ai cài thử**. Nếu không, bản cài có thể tự kéo Javis về đè lên ThinkOS.

### Đợt 1: thử rủi ro

| Mã | Thử | Đạt khi |
|---|---|---|
| 1.1 | Rust điều khiển `claude` | Stream chữ, gọi công cụ, từ chối quyền, hủy, nối phiên cũ đều chạy |
| 1.2 | Rust đọc dữ liệu cũ | Giải mã được `settings.json`, mở bản sao SQLite, tìm FTS5 ra cùng kết quả |
| 1.3 | Tiến trình plugin Python | 3 plugin đại diện chạy qua giao thức mới |
| 1.4 | Đo mốc | Có số RAM, thời gian khởi động và độ trễ của Python lẫn khung Rust |

**Cổng 1 là điểm đi hay dừng.** Nếu 1.1 không đạt thì giữ một tiến trình Python nhỏ cho Claude, phần còn lại vẫn đi tiếp. Nếu 1.2 không đạt thì phải có công cụ chuyển dữ liệu trước Đợt 3.

### Đợt 2: vỏ Rust

Crate `thinkos-types`, `thinkos-config`, `thinkos-server`: đăng nhập, 2FA, tệp tĩnh, proxy HTTP và WebSocket.

Theo quyết định 8, mọi thao tác lưu của đăng nhập, 2FA và cấu hình vẫn gọi sang Python trong đợt này.

**Cổng 2:** dashboard chạy đủ qua Rust; rà soát bảo mật không còn lỗi nặng; Python chỉ nghe nội bộ và chỉ nhận yêu cầu có khóa dùng chung với Rust; các đường chỉ dành cho máy nội bộ như `/hub/mcp` không gọi được từ ngoài qua proxy.

### Đợt 3: dữ liệu và brain

Crate `thinkos-store`, `thinkos-brain`: phiên chat, tìm kiếm, tệp, bộ nhớ, wiki, đồ thị.

**Cổng 3:** kết quả khớp Python trên brain mẫu; mỗi cơ sở dữ liệu chỉ có một bên ghi; quay lại Python không mất dữ liệu.

### Đợt 4: lõi chat

**Trước khi bắt đầu:** chạy lại thử nghiệm 1.1 trên Linux. Ghim khoảng phiên bản `claude` đã thử và thử lại mỗi khi nâng.

Crate `thinkos-engine`, `thinkos-hub`: engine API trước, MCP Hub và 3 mức quyền, sau đó Claude Code và Codex, cuối cùng là `/ws`.

**Cổng 4:** một lượt chat có công cụ chạy trọn trong Rust; mức chỉ đọc không gửi, xóa hay sửa được gì; đóng trình duyệt không làm mất lượt đang chạy.

### Đợt 5: việc nền và kênh

Crate `thinkos-jobs`, `thinkos-channels`: nhắc hẹn, vòng lặp, Kanban, workflow, Telegram, rồi các nhóm còn lại.

**Cổng 5:** không việc nào chạy hai lần khi Rust và Python cùng bật; khởi động lại không mất việc.

### Đợt 6: gỡ Python và phát hành

Bỏ mã đã thay, làm bộ cài Windows và Docker, viết hướng dẫn chuyển dữ liệu và quay lui.

**Cổng 6:** cài mới và nâng từ bản cũ đều chạy; đã thử quay lui; đủ chữ ký phát hành theo quy trình TKS.

## 6. Cách chạy team

| Đợt | Agent chạy song song | Hình thức |
|---|---|---|
| 0 | 5: dọn kết nối, CI và khung Rust, giao diện, test hợp đồng, kiểm mã | Workflow |
| 1 | 5: bốn thử nghiệm, một bảo mật | Workflow, mã thử bỏ đi |
| 2-5 | 6-8 mỗi đợt | Workflow, chia theo crate |
| 6 | 4 | Workflow |

- Khảo sát dùng model nhẹ, dựng mã dùng model vừa, kiến trúc và bảo mật dùng model mạnh.
- Cuối mỗi đợt có báo cáo: việc xong, test, số đo, rủi ro, lượng token đã dùng.
- Chưa đưa ra thời gian và chi phí. Sẽ ước lượng sau Đợt 0 và Đợt 1, khi có số thật.

## 7. Khi nào dừng

- Cổng 1 không đạt cả 1.1 lẫn 1.2.
- Sau Đợt 3, các route đã chuyển sang Rust không nhanh hơn Python khi đo trên cùng máy, cùng brain mẫu. (Trưởng kỹ thuật sửa ngày 2026-12-31. Tiêu chí cũ là khởi động và RAM, nhưng Python còn chạy đủ phía sau tới Đợt 6 nên hai số đó chưa thể giảm. Vẫn đo và ghi lại ở mỗi đợt.)
- Hai đợt liên tiếp phát sinh lỗi mất dữ liệu.

## 8. Cần anh Việt quyết

| # | Việc | Đề xuất |
|---|---|---|
| 1 | Repo công khai hay riêng tư | **Đã chốt 2027-01-01: giữ công khai.** Đây là ngoại lệ so với quy trình TKS (yêu cầu kho riêng tư). Luật đi kèm: `docs/quy-uoc-dev.md`, mục "ThinkOS" |
| 2 | Tạo `main` từ bản đóng băng, đặt làm nhánh mặc định, bật bảo vệ | Tắt Actions trước, tạo `main`, gộp 0.2, rồi bật lại |
| 3 | Cài Rust trên máy này | Đồng ý, dùng bộ cài rustup chính thức. Công cụ biên dịch C++ của Microsoft đã có |
| 4 | Ai là chủ sản phẩm (CSP) | Anh Việt là trưởng kỹ thuật (TKT). Quy trình yêu cầu CSP là người khác |

## 9. Cổng 1: đi tiếp, có điều kiện (anh Việt duyệt 2026-12-31)

Rust điều khiển được `claude` trên Windows và dùng được SQLite cũ. Báo cáo đầy đủ là `docs/dev/rust/dot-1-ket-qua.md` trên nhánh `claude/thinkos-dot-1-6ae727`.

| Điều kiện | Hạn | Trạng thái |
|---|---|---|
| Chốt bên ghi `settings.json` | Trước Đợt 2 | Đã chốt, quyết định 8 |
| Mỗi cơ sở dữ liệu chỉ một bên ghi | Trước Đợt 3 | Đã chốt: Python ghi, tới hết Đợt 3 (`dot-3-dac-ta.md`, mục 1) |
| Chạy lại 1.1 trên Linux | Trước Đợt 4 | Đạt, có thêm tiến trình canh (`dot-4-thu-claude-linux.md`) |
| Sửa quyết định 6 về plugin | Ngay | Đã sửa |

Đợt 2 chỉ bắt đầu khi Cổng 0 cũng đạt.

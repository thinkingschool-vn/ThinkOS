# Đợt 6: đặc tả bản phát hành cầu nối

Ngày: 2027-01-01. Phương án: [ke-hoach-team-agent.md](ke-hoach-team-agent.md). Lý do không gỡ Python: [dot-5-ket-qua.md](dot-5-ket-qua.md), mục cuối.

## 1. Phạm vi

Mô hình lai: `thinkos-server` (Rust) đứng trước, Python phía sau. Đợt này là **bản cầu nối**: mọi bản cài biết chạy, dừng, cập nhật và quay lui với Rust, nhưng **mặc định vẫn là Python**. Ai muốn dùng Rust thì bật trên máy của mình.

Vì sao chưa bật cho mọi người: lần cập nhật đầu tiên do bộ cập nhật **cũ** trên máy người dùng thực hiện. Nó không biết Rust, và khi bản mới hỏng thì nó không dừng được Rust để quay lui. Sau bản cầu nối, bộ cập nhật mới đã có mặt ở mọi máy và việc đổi mặc định chỉ còn là một dòng.

**Cổng 6 (thay câu "gỡ Python"):** cài mới, nâng từ bản trước và quay lui đều chạy, cả khi dùng Python lẫn khi bật Rust; máy thiếu hoặc bị chặn chương trình Rust vẫn khởi động được; đủ chữ ký phát hành.

| Nền tảng | Trong đợt này |
|---|---|
| Windows x64 | Bật được Rust |
| Docker, Linux x64 và arm64 | Bật được Rust, chương trình dựng ngay trong ảnh |
| VPS không dùng Docker (systemd) | Bật được Rust sau khi chạy lại `install.sh` |
| macOS | Script hiểu Rust. Chưa thử trên máy thật nên chưa khuyên bật |

## 2. Trình khởi chạy

`server/launch.py` là nơi duy nhất quyết định chạy gì. Mọi đường khởi động gọi nó: `start-javis.vbs`, `server/open_app.py` (biểu tượng trên Windows), `setup.bat`, `install.ps1`, `bin/javis-start.sh`, `bin/javis-autostart.sh`, `install.sh`, `update.sh`, `updater.py`, `Dockerfile`, các tệp compose.

1. Đọc `.env` bằng đúng thư viện mà `main.py` dùng. Biến của tiến trình thắng `.env`.
2. `THINKOS_SERVER=rust` (không phân biệt hoa thường, ở mọi nơi) thì thử Rust. Để trống hoặc `python` thì chạy Python như hôm nay, cùng dòng lệnh.
3. Tìm chương trình Rust theo mục 3, chạy thử `--help` (tối đa 10 giây). Không có, không chạy được, hoặc sai bản: ghi một dòng lý do và chạy Python.
4. Chạy Rust với `--host --port --app-root --python` rõ ràng, và các biến `THINKOS_RUST_*` lấy từ `.env`. Thư mục làm việc là `server/`. Tên lạ trong `THINKOS_RUST_ENGINE` được bỏ qua và ghi vào log, vì Rust không khởi động với tên nó không biết. Không còn tên nào thì Python làm hết.
5. Xoá tệp `stopped-on-purpose` mà script dừng để lại, ở cả `server/` lẫn thư mục trong `.env`, để bộ canh làm việc lại.

Tệp compose cũ tự gọi `uvicorn` nên không đi qua trình khởi chạy. Container đó chạy Python và ghi một dòng lý do nếu `THINKOS_SERVER=rust`.

Trên Linux và macOS, trình khởi chạy tự thay mình bằng Python. Với Rust, và trên Windows với cả hai, nó chờ tiến trình con, chuyển tín hiệu dừng và thoát cùng mã.

Rust tự dừng trong vòng một phút sau khi mở thì được mở lại một lần. Lần thứ hai cũng vậy thì trình khởi chạy chạy Python. Không tính là tự dừng: có người yêu cầu dừng, mã 0, và mã 75 (máy chủ khác đang dùng thư mục dữ liệu). Rust đã chạy quá một phút thì không bao giờ bị thay bằng Python. Máy bật Rust mà chạy Python thì lý do nằm trong log và trong khung phiên bản trên dashboard (`THINKOS_RUST_OFF`).

## 3. Chương trình Rust

| Việc | Cách |
|---|---|
| Tên | `rust-bin/<mã bản>/thinkos-server[.exe]` trong thư mục cài, git bỏ qua |
| Mã bản | 12 chữ đầu của SHA-256 trên mã nguồn Rust, xem dưới. Chương trình in nó bằng `--version` |
| Danh sách | `rust/prebuilt.json` trong git: mã bản, địa chỉ tải, SHA-256 cho từng nền tảng |
| Tải | Chỉ khi máy bật Rust. Tải vào tệp tạm, kiểm SHA-256, rồi mới đổi tên. Hỏng ở bước nào cũng không chặn việc khởi động |
| Dựng tại chỗ | Có `rust/target/release/thinkos-server` đúng mã bản thì dùng. `install.sh` và `update.sh` dựng khi máy bật Rust và chưa có bản tải. Bản cài trên Linux và macOS không dùng Docker, đã từng dựng, thì sau khi bấm Cập nhật tự dựng lại ở nền và dùng từ lần mở sau. Mã không biên dịch được thì chờ `update.sh`. Chưa dựng được vì thiếu chỗ trống hoặc không tải được bộ biên dịch, thư viện thì thử lại ở lần mở sau. Trước khi biên dịch, script hỏi mạng một thư viện; không có mạng thì nó bỏ cuộc trong vài phút, nói rõ và nhả khoá. Đang dựng mà bị máy ngắt (hết bộ nhớ, hết ổ đĩa) thì lần mở sau cũng thử lại, nhưng cách lần trước ít nhất một giờ |
| Đúng mã nguồn | cargo xem ngày của tệp để biết phần nào còn dùng được, mà ngày của tệp không đáng tin sau `git archive`, sau một lần hợp nhất hay khi đồng hồ bị lùi. Vì vậy mỗi lần dựng đều xoá mọi phần của ThinkOS trong `rust/target/release` và biên dịch lại; chỉ giữ thư viện ngoài, vì cargo nhận ra chúng theo phiên bản. Mã bản của mã nguồn được tính trước và sau khi dựng. Hai lần khác nhau, hoặc chương trình báo mã khác, thì bỏ chương trình đó |
| Hai lượt dựng cùng lúc | Chỉ một lượt chạy, nhờ khoá `rust/target/thinkos-build.lock`. `install.sh` và `update.sh` chờ lượt kia xong; lượt dựng ở nền thì thôi |
| Chỗ trống để dựng | Còn ít nhất 1000 MB bộ nhớ (gồm swap) và 2000 MB ổ đĩa, thiếu thì không dựng và nói rõ. Mỗi 700 MB cho một trình biên dịch, không quá số nhân. Chạy ở mức ưu tiên thấp nhất. Ảnh Docker theo cùng quy tắc |
| Nhiều bản cùng lúc | Giữ bản hiện tại và bản trước. Nhờ vậy quay lui không cần tải và không phải ghi đè tệp đang chạy |

Cách tính mã bản, giống nhau ở Python và ở `build.rs`: lấy `rust/.cargo/config.toml`, `rust/Cargo.toml`, `rust/Cargo.lock`, `rust/rust-toolchain.toml`, `rust/crates/*/Cargo.toml`, `rust/crates/*/build.rs` và mọi tệp trong `rust/crates/*/src`; xếp theo đường dẫn tính từ `rust/`, dùng dấu `/`, theo thứ tự byte; với mỗi tệp đưa vào băm đường dẫn, byte 0, nội dung (đổi CRLF thành LF), byte 0. `--version` in một dòng: `thinkos-server <mã bản>`.

Chương trình Windows gói sẵn thư viện C để chạy được trên máy sạch. Chưa ký số: máy có chính sách chặn chương trình lạ sẽ chạy Python.

Một quy trình GitHub Actions bấm tay (`workflow_dispatch`) dựng cho Windows x64, Linux x64, Linux arm64, macOS hai loại, tính SHA-256 và tải lên một bản phát hành **nháp**. Người có quyền bấm công bố. Quy trình không tự chạy theo commit và không tự công bố. Nó chỉ dựng commit đã nằm trên `main`, và mỗi mã bản chỉ có một bản phát hành: đã có thì nó dừng, muốn dựng lại thì xoá bản nháp cũ trước.

## 4. Dừng, canh và cập nhật

- Script dừng nhận ra `thinkos-server` và `thinkos_bridge.py` trong đúng thư mục cài. Dừng Rust trước, vì Rust sẽ mở lại Python.
- Script mở hỏi "đang chạy chưa" bằng `/healthz` rồi tới `/health`. Bộ canh vẫn dùng `/health`.
- `update.sh` lấy mã mới về, dựng chương trình Rust từ một bản sao của mã đó trong `rust-bin/next`, rồi mới thay mã trong thư mục cài. Máy chủ cũ chạy với đúng tệp của nó trong lúc dựng.
- Rust đưa số tiến trình của mình cho Python qua `THINKOS_FRONT_PID`.

Nút Cập nhật chạy được khi Rust đứng trước (hiện bị từ chối):

1. Sao lưu: các tệp JSON và cơ sở dữ liệu trong thư mục dữ liệu, cùng `reminders.json` và `loop-state.json` của từng brain, vào `backup/<bản cũ>-<giờ>/`. Giữ 3 bản. Brain nằm ngoài `BRAINS_DIR` lấy theo `accepted_brains.json`, chép vào `brains/outside/`. Tệp của plugin (`plugin-data`), bộ nhớ đệm và log không chép được thì bỏ qua và nêu tên trong kết quả. Tệp khác không chép được thì dừng cập nhật và nói rõ. Khi đó chủ máy được chọn cập nhật không sao lưu: bấm Cập nhật lần nữa rồi đồng ý, hoặc `updater.py --no-backup`.
2. Dừng máy chủ, chờ cổng và `server.lock` cùng trống.
3. Cập nhật mã, thư viện Python, và chương trình Rust nếu máy bật Rust. Chưa có chương trình cho bản này thì kết quả nói rõ và chỉ cách lấy.
4. Khởi động. Thành công khi `/health` trả lời **và** tiến trình mới báo đúng phiên bản mới.
5. Hỏng: dừng **trước**, rồi mới đưa mã về bản cũ và khởi động lại. Không đụng vào dữ liệu.

Hợp nhất mã dở dang, ví dụ vì một chương trình khác đang mở một tệp: đưa các tệp về trọn bản cũ, không được thì trọn bản mới, rồi mở máy chủ. Tệp mới do lần hợp nhất dở để lại được xoá khi giống hệt bản phát hành, tệp khác đổi tên thành `.before-update`. Sửa đổi riêng của chủ máy được áp lại. Thử trong 10 phút mà tệp vẫn bị giữ thì không mở máy chủ trên mã lẫn lộn: trạng thái ghi tệp nào bị giữ, sửa đổi nằm ở `git stash` nào và lệnh để đi tiếp. Dấu của lần dở (`merging`, `stash` trong `update_state.json`) chỉ xoá khi mã đã trọn vẹn.

Quay lui bằng tay: `python server/updater.py --rollback` đưa về bản trước đã chạy tốt, và cũng sửa mã lẫn lộn khi HEAD đã là bản cũ. Địa chỉ và cổng lấy từ `.env` và biến môi trường. Bộ cập nhật tự ghi bản trước (`kept_sha`) mỗi khi bắt đầu, dù được gọi từ nút Cập nhật hay gõ trong cửa sổ lệnh, nên sau một bản hỏng bị hoàn tác vẫn quay về được bản trước nữa. `update.sh` không ghi. Cổng ghi trong `update_state.json` chỉ dùng khi hai nơi đó không có.

`systemd` và `launchd` giữ tệp cấu hình ngoài thư mục mã, nên cập nhật không sửa được. Máy cũ tiếp tục chạy Python cho tới khi chạy lại `install.sh`.

## 5. Trước khi ra Internet

Các giới hạn giữ kết nối của `thinkos-server` được xử lý trong đợt này: kết nối đã bỏ, người đọc quá chậm, khách đi chung một proxy, yêu cầu gửi xong rồi ngắt, tổng số kết nối, số tệp mở, kích thước phần đầu yêu cầu. Chi tiết nằm trong bộ test, không mô tả ở đây.

Rust dùng cùng định nghĩa "proxy tin được" với Python (`FORWARDED_ALLOW_IPS` và dải của Cloudflare). Python không lên được nhiều lần liên tiếp thì Rust thoát với mã lỗi thay vì thử mãi.

| Việc | Hành vi |
|---|---|
| Khách bỏ đi giữa chừng | Python biết ngay như khi không có Rust. Kết nối chưa mang yêu cầu nào thì giữ lại cho yêu cầu sau. Kết nối đã mang yêu cầu thì giữ, có giới hạn, tới khi biết chắc Python đã nhận, rồi đóng kiểu ngắt ngang để trả cổng ngay. Trong lúc giữ, nó vẫn chiếm chỗ của khách đó, nên một khách không chặn được người khác. Giữ tới giới hạn chung thì yêu cầu mới chờ, lâu nhất 5 giây. Trang bị từ chối vì bận hiện trang chờ tự tải lại |
| Python còn chạy nhưng bận, quá tải hoặc im lặng | Rust không bao giờ tắt nó. Chờ kết nối quá 5 giây thì trả 503. Bộ canh bên ngoài hỏi `/health` và quyết định (Windows, Docker, Mac; bản systemd chưa có) |
| Python đã kết thúc | Mở lại. Không gì của một yêu cầu đi tới cổng cũ; yêu cầu đang chờ nhận 503 ngay |
| Python khởi động lâu | Chờ 30 phút, mỗi phút ghi một dòng. Chỉ sau đó mới tắt và mở lại |
| Địa chỉ gần (máy này, mạng riêng, 100.64/10) | Mỗi địa chỉ có giới hạn riêng, bằng ba phần tư số chỗ: đủ cho một văn phòng đi chung một cổng mạng, vẫn còn chỗ cho người khác |
| IPv6 | Tính theo /64, và cao hơn theo /48: nhiều nhất một nửa số kết nối và yêu cầu |
| Kiểm tra sức khoẻ | Máy này có chỗ riêng. Máy gần có chỗ khác, mỗi kết nối một câu hỏi. `/healthz` trả lời xong thì đóng kết nối |
| Khách gửi hoặc nhận chậm | Còn hơn một nửa số chỗ thì được dừng tới một giờ. Khi cần chỗ thì theo giới hạn chặt, ai chậm lâu nhất nhường trước. Một khách đã dùng nửa giới hạn của riêng mình cũng vậy, và chỉ người chậm trong nhóm đó phải nhường |
| WebSocket | Chỗ riêng, không chung với yêu cầu: 1024 cho một khách |

Số cụ thể nằm ở bảng trong [rust/README.md](../../../rust/README.md).

## 6. Thư mục dữ liệu khai trong `.env`

`JAVIS_STATE_DIR` chỉ khai trong `.env` hiện làm dữ liệu nằm ở hai nơi.

| Tình trạng | Hành vi mới |
|---|---|
| Thư mục mặc định chưa có dữ liệu | Dùng thư mục trong `.env` cho tất cả |
| Đã có dữ liệu ở cả hai nơi | Giữ nguyên như hôm nay, ghi cảnh báo nêu tên hai thư mục. Không tự chuyển gì |

Bộ cập nhật của bản trước Đợt 6 truyền cả biến đọc từ `.env` cho máy chủ mới. Bản ghi cập nhật đang dở trong `server/update_state.json` cho biết điều đó, nên trường hợp "ở cả hai nơi" vẫn được giữ nguyên.

## 7. Cách kiểm

| Kiểm | Cách |
|---|---|
| Trình khởi chạy | Thiếu chương trình, sai băm, không chạy được, sai bản, `.env` có dấu nháy và chú thích |
| Dừng và mở trên Windows | Bản sao trong thư mục tạm, cổng ngẫu nhiên, cả hai kiểu chạy. Không đụng bản cài thật, khoá Run hay tác vụ hẹn giờ |
| Cập nhật và quay lui | Kho git giả trong thư mục tạm: từ bản trước Đợt 6 lên, từ Đợt 6 lên bản sau, bản mới hỏng, quay lui bằng tay. Dữ liệu trước và sau giống nhau |
| Docker | `tools/image_smoke.py --build`: dựng ảnh x64, chạy cả hai kiểu, dừng trong thời hạn, giữ dữ liệu qua lần thay ảnh |
| Giới hạn | Test socket thô, trên Windows và Linux |
| Quy trình dựng chương trình | Chạy thử, kiểm băm, mở trên máy CI sạch |

## 8. Không làm trong đợt này

Đổi mặc định sang Rust, ký số, nút quay lui trên dashboard, tự sửa tệp `systemd` và `launchd`, xoá mã Python đã có bản Rust (vẫn cần để quay lui).

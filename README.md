# ThinkOS

**Đội ngũ AI làm việc cùng bạn, chạy trên máy hoặc máy chủ của bạn.** Một sản phẩm của [Thinking School](https://thinkingschool.vn).

*[English](README.en.md)*

ThinkOS là trợ lý AI tự làm việc, không gắn với một nhà cung cấp nào. Bạn chọn mô hình (Claude, ChatGPT, Gemini, Grok, Ollama và các API khác), còn trí nhớ, kỹ năng và công cụ nằm ở phía bạn. Đổi mô hình thì những gì đã tích luỹ vẫn còn nguyên.

## Làm được gì

- **Trò chuyện và giọng nói** trên web, Telegram, Zalo và các kênh khác.
- **Bộ não thứ hai:** ghi chú, trí nhớ và wiki là file markdown trong thư mục của bạn, mở được bằng Obsidian.
- **Việc nền:** giao việc, nhắc hẹn, vòng lặp, quy trình nhiều bước và đội cộng sự AI.
- **Kết nối dữ liệu thật** (lịch, email, bán hàng, quảng cáo) qua MCP, với ba mức quyền.

## Cài đặt

Cần Git. Script tự cài Python, Node và các CLI còn thiếu.

| Máy | Lệnh |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (trong thư mục mã nguồn) |

Mở http://localhost:7787, tạo tài khoản rồi kết nối mô hình ở trang **Models**. Cài thêm một CLI khi ThinkOS đang chạy thì khởi động lại ThinkOS.

Trên Windows, lần sau bấm đúp `ThinkOS.bat` để mở; `javis-autostart.bat` bật tự chạy cùng máy.

Các cách cài khác: [QUICKSTART.md](QUICKSTART.md). Biến môi trường: [docs/16-cau-hinh-env.md](docs/16-cau-hinh-env.md).

## Tài liệu

- [Hướng dẫn từng chức năng](docs/README.md) ([English](docs/en/README.md))
- [Kiến trúc](ARCHITECTURE.md) · [Bảo mật](SECURITY.md) · [Quyền riêng tư](PRIVACY.md) · [Code signing policy](docs/code-signing-policy.md)
- [Quy ước phát triển](docs/quy-uoc-dev.md)

Các đặc tả và nhật ký cũ trong `docs/dev/`, `docs/superpowers/` vẫn dùng tên Javis OS của dự án gốc. Tên lệnh, biến môi trường và công cụ (`javis`, `JAVIS_*`, `javis_*`) được giữ nguyên để tương thích.

## Nguồn gốc và giấy phép

ThinkOS được phát triển từ [Javis OS](https://git.javisos.com/javis-os) của Nguyễn Minh Quý, phát hành theo giấy phép MIT. Xem [LICENSE](LICENSE) và [NOTICE](NOTICE).

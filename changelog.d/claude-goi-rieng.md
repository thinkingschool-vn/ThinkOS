---
bump: patch
title: Extra Claude accounts run on their own plan when the server has an API key
---
## vi
### Sửa lỗi
- **Tài khoản Claude thêm ở trang Models nay chạy bằng gói của chính nó.** Trước đây, nếu máy chủ có đặt API key của Anthropic, mọi tài khoản Claude đều trả tiền theo key đó dù đã đăng nhập gói riêng. Nay chỉ tài khoản đầu tiên dùng key của máy chủ, và phần mức dùng ghi đúng bên nào trả.

## en
### Fixed
- **Claude accounts added on the Models page now run on their own plan.** With an Anthropic API key set on the server, every Claude account was billed to that key, even after signing in with its own plan. Now only the first account uses the server's key, and the usage numbers say correctly which one paid.

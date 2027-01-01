---
bump: patch
title: Claude Code on an API key shows its cost
---
## vi
### Sửa lỗi
- **Claude Code chạy bằng API key nay có số tiền trong phần mức dùng của từng người.** Trước đây các câu trả lời này luôn hiện 0 như khi chạy bằng gói, dù mỗi lượt đều trả tiền theo API key. Chạy bằng gói thì vẫn là 0.
- **Người có hạn mức chi tiêu không dùng Claude Code khi nó chạy bằng API key.** ThinkOS chuyển sang model khác họ được cấp, hoặc nói rõ lý do nếu không còn model nào.
- **Hai model nay có giá trong số liệu mức dùng:** gpt-6.2-sol và gpt-oss-120b của Groq.

## en
### Fixed
- **Claude Code on an API key now shows a cost in each person's usage numbers.** These answers always showed 0, as on a plan, although every turn was paid through the API key. On a plan it is still 0.
- **People with a spending limit cannot use Claude Code while it runs on an API key.** ThinkOS moves to another model they were given, or says why when there is none.
- **Two models now have a price in the usage numbers:** gpt-6.2-sol and Groq's gpt-oss-120b.

"""Khối `on:` của CI: đủ cửa vào, không cửa nào lặng lẽ biến mất, và không commit nào bị kiểm hai lần.

- `pull_request`: cửa duy nhất của mọi PR. Bỏ dòng này là PR merge mà không ai kiểm.
- Không nghe `push`: nhánh đang có PR sẽ bị kiểm hai lần cho cùng một commit, mà repo riêng tư trả tiền theo phút máy.
- `workflow_dispatch`: lối duy nhất chạy trọn bộ test Python, và để chạy lại một commit cũ mà không phải đẩy commit rác.

Test này KHÔNG parse YAML bằng thư viện ngoài, chỉ đọc thô khối `on:` - đủ để bắt việc xoá nhầm.
"""
import re  # noqa: E402
from _paths import ROOT  # noqa: E402,F401

CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

fails = []


def check(name: str, condition: bool) -> None:
    print(("PASS: " if condition else "FAIL: ") + name)
    if not condition:
        fails.append(name)


# Cắt đúng khối `on:` (từ dòng `on:` tới `permissions:`) rồi bỏ hết dòng chú thích. Soi nguyên file
# thì một chữ nằm trong comment cũng làm test xanh oan - đúng kiểu canary vô dụng.
_khoi = CI.split("\non:", 1)[1].split("\npermissions:", 1)[0]
ON = "\n".join(d for d in _khoi.splitlines() if not d.strip().startswith("#"))

check("pull_request còn nguyên (cửa duy nhất của mọi PR)",
      re.search(r"^\s*pull_request:\s*$", ON, re.M) is not None)
check("pull_request không lọc file (lọc là check bắt buộc không bao giờ báo về và PR kẹt)",
      re.search(r"^  pull_request:[ ]*\n    \S", ON, re.M) is None)
check("workflow_dispatch còn nguyên (lối chạy trọn bộ test)",
      re.search(r"^\s*workflow_dispatch:\s*$", ON, re.M) is not None)
# CANARY chính của test này: một nhánh vừa nghe `push` vừa có PR là chạy hai lần cho cùng một commit.
check("CANARY: chỉ có đúng hai cửa trên, không push, không lịch",
      re.findall(r"^  (\w+):", ON, re.M) == ["pull_request", "workflow_dispatch"])
# Lý do nằm ở chú thích ngay cạnh khối `on:`. Mất chú thích thì người sau rất dễ thêm `push` lại.
check("lý do vì sao KHÔNG nghe push được ghi ngay trong file",
      "Không nghe `push`" in CI and "hai lần" in CI)

if fails:
    raise SystemExit(f"\nFAIL - test_ci_trigger: {len(fails)} lỗi")
print("\nOK - test_ci_trigger: tất cả pass")

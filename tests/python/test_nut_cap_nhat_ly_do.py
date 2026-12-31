"""Vì sao máy này không có nút "Cập nhật ngay" - phải nói ra được, không được im.

Chạy:  python tests/python/test_nut_cap_nhat_ly_do.py

/version có thử hỏi GitHub xem bản mới nhất là gì; hỏi trượt thì nó tự nuốt lỗi vào trường
`error`, nên test này chạy được cả khi không có mạng - chỉ chậm hơn vài giây.

Chủ repo báo (2026-08-12): "một số máy VPS không có nút update, anh không hiểu vì sao".

Điều tra ra: KHÔNG có lỗi nào cả. Watchtower - thứ nhận lệnh từ nút bấm - nằm trong
`profiles: ["update"]` của docker-compose.yml, nên `docker compose up -d` quen tay không bật
nó. Máy nào từng chạy `--profile update` thì có nút, máy nào không thì không. Đúng thiết kế.

Nhưng app gộp hai lý do rất khác nhau vào MỘT câu chung chung ("cập nhật bằng Redeploy"),
nên người dùng không có cách nào tự biết máy mình thiếu gì:

  - watchtower_off: token có mà không nối được tới container.
  - no_token:      không có cả token.

Gộp lại là cướp mất thông tin duy nhất người dùng cần. Nên thứ file này canh không phải là
"có tự cập nhật được không" mà là "có NÓI RA ĐÚNG lý do không".

CẬP NHẬT 0.55.56 - chủ repo báo lại (2026-09-08): "một số cài đặt hostinger mới không tự động
cập nhật, bị thiếu watchtower". Nói ra đúng lý do là cần, nhưng chưa đủ: mặc định đúng còn
quan trọng hơn một câu giải thích hay. Nay Watchtower ĐI KÈM SẴN trong cả hai file compose,
nên mục 4 dưới đây canh chiều NGƯỢC LẠI với bản trước - đó là chủ ý, không phải test bị lỏng.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os, sys, asyncio, tempfile, re, io
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-nutcapnhat-")

_fails = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)

os.environ["THINKOS_UPDATE_REPO"] = "acme/thinkos"   # a configured release channel (none is configured by default)
import main  # noqa: E402

# ============================================================
# 1. Mã lý do phân biệt được hai trường hợp
# ============================================================
check("có hàm trả mã lý do", callable(getattr(main, "_watchtower_ly_do", None)))

_token_cu = os.environ.get("WATCHTOWER_TOKEN")

# Không có token = stack Hostinger, nơi CỐ TÌNH không kèm Watchtower.
os.environ.pop("WATCHTOWER_TOKEN", None)
check("CANARY: không có token -> no_token (Hostinger, không bật được)",
      asyncio.run(main._watchtower_ly_do()) == "no_token")

# Có token nhưng không nối được tới container: đây là VPS chạy `docker compose up -d` mà quên
# `--profile update`. Trong test không có host "watchtower" nên nối là trượt - đúng tình huống.
os.environ["WATCHTOWER_TOKEN"] = "javis-update"
check("CANARY: có token mà không nối được -> watchtower_off (bật được bằng 1 lệnh)",
      asyncio.run(main._watchtower_ly_do()) == "watchtower_off")

# Hàm bool cũ vẫn phải đúng: /update còn dùng nó, và test_update.py còn vá đè lên nó.
check("hàm bool cũ còn dùng được", asyncio.run(main._watchtower_reachable()) is False)

if _token_cu is None:
    os.environ.pop("WATCHTOWER_TOKEN", None)
else:
    os.environ["WATCHTOWER_TOKEN"] = _token_cu

# ============================================================
# 2. /version phải ĐEM mã lý do ra cho UI
# ============================================================
# Không có trường này thì frontend không có gì để phân biệt, và mọi việc ở trên thành vô ích.
_mode_cu = main._deploy_mode
_lydo_cu = main._watchtower_ly_do

async def _lydo_off():
    return "watchtower_off"

async def _lydo_ok():
    return ""

main._deploy_mode = lambda: "docker"
_r0 = asyncio.run(main.version_info())
check("image tự dựng từ mã nguồn -> nói đúng là tự dựng, không nút", _r0.get("self_update_off") == "self_built"
      and _r0.get("can_self_update") is False)
os.environ["JAVIS_IMAGE_SOURCE"] = "registry.example.com/thinkos"   # image kéo từ kho riêng của người vận hành
main._watchtower_ly_do = _lydo_off
_r = asyncio.run(main.version_info())
check("/version có trường self_update_off", "self_update_off" in _r)
check("CANARY: docker không watchtower -> báo đúng mã", _r.get("self_update_off") == "watchtower_off")
check("docker không watchtower -> can_self_update False", _r.get("can_self_update") is False)

main._watchtower_ly_do = _lydo_ok
_r2 = asyncio.run(main.version_info())
check("docker CÓ watchtower -> tự cập nhật được", _r2.get("can_self_update") is True)
check("tự cập nhật được thì không kèm lý do", _r2.get("self_update_off") == "")

# native/windows luôn tự cập nhật được và KHÔNG được đi dò watchtower (tốn 4 giây timeout cho
# một thứ không liên quan - máy Windows làm gì có compose network nào).
async def _no_goi():
    raise AssertionError("native/windows KHÔNG được dò watchtower")

main._deploy_mode = lambda: "native"
main._watchtower_ly_do = _no_goi
_r3 = asyncio.run(main.version_info())
check("native luôn tự cập nhật được", _r3.get("can_self_update") is True)
check("CANARY: native KHÔNG đi dò watchtower", _r3.get("self_update_off") == "")

main._deploy_mode = _mode_cu
main._watchtower_ly_do = _lydo_cu

# ============================================================
# 3. Dashboard phải nói ra LỆNH BẬT, không chỉ nói "thiếu Watchtower"
# ============================================================
# Biết mình thiếu gì mà không biết gõ gì thì vẫn tắc. Lệnh này là toàn bộ giá trị của bản vá.
# 2026-12-13: the Settings, Mascot, Usage and Updates pages moved from console.js to console-settings.js (lazy group
# "settings"); what this test pins about them is read from both files together.
CON = io.open(os.path.join(ROOT, "dashboard", "console.js"), encoding="utf-8").read() + "\n" + io.open(
    os.path.join(ROOT, "dashboard", "console-settings.js"), encoding="utf-8").read()
check("dashboard đọc mã lý do từ server", "self_update_off" in CON)
check("CANARY: nhánh watchtower_off chỉ ra ĐÚNG lệnh bật",
      "docker compose --profile update up -d" in CON)
check("nhánh no_token nói Hostinger dùng Redeploy",
      re.search(r'no_token[\s\S]{0,600}Redeploy', CON) is not None)
# Chủ repo gõ đúng lệnh rồi vẫn lãnh "no configuration file provided: not found" - đứng sai thư
# mục, vì tên thư mục tuỳ lúc clone (javis hay javis-os). Bảo người ta "chạy ở thư mục chứa file
# compose" là đúng nhưng vô dụng khi họ KHÔNG BIẾT nó nằm đâu. Docker biết, nên phải hỏi nó.
check("CANARY: có cách TÌM thư mục compose, không chỉ bảo 'đúng thư mục'",
      "com.docker.compose.project.working_dir" in CON)
check("gọi tên đúng câu báo lỗi để người dùng nhận ra mình",
      "no configuration file provided" in CON)
# Server cũ chưa trả mã lý do (app mới, server chưa update): không được vỡ, giữ câu cũ.
check("thiếu mã lý do vẫn có câu dự phòng",
      re.search(r'docker compose up -d --pull always', CON) is not None)

# ============================================================
# 4. ThinkOS: compose dựng image từ mã nguồn, không kéo và không có Watchtower
# ============================================================
for _f in ("docker-compose.yml", "docker-compose.hostinger.yml"):
    _t = io.open(os.path.join(ROOT, _f), encoding="utf-8").read()
    check(f"{_f}: không còn service watchtower", re.search(r"^\s{2}watchtower:", _t, re.M) is None)
    check(f"{_f}: dựng image tại chỗ", re.search(r"^    build:", _t, re.M) is not None)

# Tài liệu phải ghi cùng một lệnh - lệch nhau là người dùng gõ theo tài liệu rồi vẫn không có nút.
# Lệnh `--profile update` nay là ĐƯỜNG LUI cho stack cũ, không còn là câu trả lời chính, nhưng
# vẫn phải có mặt: người đang chạy compose cũ mà không được chỉ lệnh nào thì vẫn tắc như cũ.
for f in ("docs/01-bat-dau-thiet-lap.md", "docs/17-khac-phuc-su-co.md"):
    t = io.open(os.path.join(ROOT, f), encoding="utf-8").read()
    check(f"{f} ghi đúng lệnh bật Watchtower cho stack cũ",
          "docker compose --profile update up -d" in t)
    check(f"{f} nói cách TỰ cập nhật khỏi bấm nút", "JAVIS_AUTO_UPDATE" in t)

# DEPLOY.md đã viết lại cho ThinkOS: dựng từ mã nguồn, cập nhật theo kênh tự đặt, không có Watchtower.
_dp = io.open(os.path.join(ROOT, "DEPLOY.md"), encoding="utf-8").read()
check("DEPLOY.md chỉ cách đặt kênh cập nhật, không nhắc Watchtower",
      "THINKOS_UPDATE_REPO=" in _dp and "watchtower" not in _dp.lower())

_sc = io.open(os.path.join(ROOT, "docs", "17-khac-phuc-su-co.md"), encoding="utf-8").read()
check("tài liệu sự cố có bảng phân biệt ba kiểu 'not found'",
      all(k in _sc for k in ("no configuration file provided",
                             "docker: command not found",
                             "is not a docker command")))

print("")
if _fails:
    print("THẤT BẠI " + str(len(_fails)) + ": " + ", ".join(_fails))
    sys.exit(1)
print("OK - test_nut_cap_nhat_ly_do: tất cả pass")

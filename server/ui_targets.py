"""Tên trang và nhóm trên thanh bên, cùng cách đổi LỜI NÓI thành id máy hiểu.

Vì sao tách thành module riêng: chỗ cần tra tên trang có HAI đường, và trước đây chỉ một đường
có bảng bí danh.
  - Bộ não chính gọi tool `javis_ui` (system/plugins/javis-ui/plugin.py) - đường này vẫn tra.
  - Bộ não GIỌNG NÓI tự phát dòng `JAVIS_UI: open_page ...` rồi main.py gọi thẳng dashboard
    (đường tắt của Voice V2). Đường này trước đây đẩy nguyên chữ model viết ra, nên hễ model
    nói "công cụ" hay "kỹ năng" thay vì id tiếng Anh là dashboard trả "trang không tồn tại".

Thanh bên đã Việt hoá (Trợ lý, Kỹ năng, Quy trình, Công cụ), nên bí danh ở đây phải phủ ĐÚNG
những chữ người dùng nhìn thấy và đọc lên - thấy "Công cụ" mà nói "mở trang công cụ" thì phải
tới trang plugins.
"""
from __future__ import annotations

import json
import logging
import unicodedata
from pathlib import Path

log = logging.getLogger(__name__)

# Trang hợp lệ = RAIL_ITEMS trong dashboard/console.js và PAGES trong dashboard/ui-actions.js.
# Thêm trang mới thì thêm ở cả ba chỗ.
PAGES = (
    "today", "home", "chat", "settings", "workspace", "teams", "skills", "chatbots", "conversations", "files",
    "terminal", "coding", "browser", "tasks", "webhooks", "learn", "models", "resources", "channels", "mcp", "plugins",
    "packs", "logs", "account", "usage", "logins", "pet", "share",
)

# Words people say or type for a page -> page id. The table is dashboard/page-aliases.json, which the dashboard's page
# finder (go-to.js) fetches too, so there is one table. Keys are written without accents, as khong_dau leaves them, and
# every Vietnamese label on the menu has to be in it. Old names stay when a page is renamed, so a command people are
# used to keeps working. Things to know before editing it:
#   - "hoi thoai" alone is the Chat page; the customer inbox needs "khach" or "hop thu".
#   - "code" alone stays Terminal, its meaning since 0.32; the Coding page has its own words.
#   - "nhom" is not in it (see _EXACT_PAGE).
ALIAS_FILE = Path(__file__).resolve().parent.parent / "dashboard" / "page-aliases.json"


def load_aliases(path: Path) -> dict[str, str]:
    """The table in `path`, without entries that lead to no page. A missing or broken file gives an empty table and a
    warning: the server starts, voice commands open pages by their id only and the page finder by their names."""
    try:
        table = json.loads(path.read_text("utf-8"))
        if not isinstance(table, dict):
            raise ValueError("not a table")
    except (OSError, ValueError) as exc:
        log.warning("page aliases unavailable (%s): %s", path, exc)
        return {}
    return {word: page for word, page in table.items() if page in PAGES}


ALIASES = load_aliases(ALIAS_FILE)

# Bí danh chỉ khớp khi CẢ CÂU (sau khi bỏ "mở", "trang"...) đúng bằng nó, không khớp cụm con. "nhom" khớp cụm con thì cướp
# mọi câu nói về nhóm thanh bên ("nhóm việc" -> Việc, "nhóm code" -> Code), làm hỏng lệnh nói quen tay (review 0.140.0).
_EXACT_PAGE = {"nhom": "teams"}

# The five groups of voice commands. dashboard/nav-map.js (LEGACY_GROUP) opens the menu section of each, on the tab
# used last there, so the page changes. Same list as GROUPS in dashboard/ui-actions.js.
GROUPS = ("viec", "bo_nao", "nang_luc", "ket_noi", "he_thong")
# The section a person sees for each group (vi.json nav.section.*), for what the model is told and says back.
GROUP_SECTIONS = {"viec": "Công việc", "bo_nao": "Tri thức", "nang_luc": "Đội AI", "ket_noi": "Cài đặt", "he_thong": "Cài đặt"}

GROUP_ALIASES = {
    # Nhóm "Trợ lý" đã bỏ ở 0.58.0 (gộp vào Bộ não); giữ bí danh cũ trỏ sang Bộ não để
    # câu lệnh bằng lời quen tay không chết.
    "tro ly": "bo_nao", "assistant": "bo_nao",
    "bo nao": "bo_nao", "second brain": "bo_nao", "brain": "bo_nao",
    # The "Code" group left the menu in 0.347.0 and its words opened Capabilities, where Terminal was. Terminal is now
    # under Settings, Advanced; the model is told to open that page itself (open_page terminal). This old pair only
    # keeps "nhom code" from failing.
    "code": "nang_luc", "lap trinh": "nang_luc",
    "nang luc": "nang_luc", "kha nang": "nang_luc", "capability": "nang_luc",
    "viec": "viec", "cong viec": "viec", "lam viec": "viec", "work": "viec", "task": "viec",
    "ket noi": "ket_noi", "connect": "ket_noi", "ket noi va model": "ket_noi",
    "he thong": "he_thong", "system": "he_thong", "cai dat chung": "he_thong",
    # The section names the menu shows. "Cài đặt" stands for both ket_noi and he_thong, which open the same section.
    "doi ai": "nang_luc", "tri thuc": "bo_nao", "cai dat": "he_thong",
}

# Tiền tố người nói hay kèm theo. Lột LẶP LẠI: "mở trang kỹ năng" có hai lớp, lột một lớp thì
# còn "trang ky nang" và bí danh hai chữ không bao giờ khớp (lỗi cũ trước 0.57.6).
_TIEN_TO_TRANG = ("trang ", "page ", "mo ", "open ", "muc ", "tab ", "cho xem ", "xem ", "vao ")
_TIEN_TO_NHOM = ("nhom ", "group ", "muc ", "phan ", "mo ", "open ", "bung ", "cho xem ", "xem ")


def khong_dau(s: str) -> str:
    s = str(s or "").strip().lower().replace("đ", "d")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in s)
    return " ".join(s.split())


def _lot_tien_to(t: str, tien_to) -> str:
    doi = True
    while doi:
        doi = False
        for tt in tien_to:
            if t.startswith(tt):
                t = t[len(tt):].strip()
                doi = True
    return t


def _tra(t: str, bang: dict, hop_le) -> str:
    """Tra cả cụm trước, rồi tới các cụm con dài nhất ("trang viec kanban" -> "kanban")."""
    if t in hop_le:
        return t
    if t in bang:
        return bang[t]
    tu = t.split()
    for n in range(len(tu) - 1, 0, -1):          # cụm dài trước, cụm ngắn sau
        for i in range(len(tu) - n + 1):
            cum = " ".join(tu[i:i + n])
            if cum in hop_le:
                return cum
            if cum in bang:
                return bang[cum]
    return ""


def resolve_page(target: str) -> str:
    """Trả id trang hợp lệ hoặc chuỗi rỗng."""
    t = _lot_tien_to(khong_dau(target), _TIEN_TO_TRANG)
    if t in _EXACT_PAGE:
        return _EXACT_PAGE[t]
    return _tra(t, ALIASES, PAGES)


def resolve_group(target: str) -> str:
    """Trả id nhóm thanh bên hợp lệ hoặc chuỗi rỗng."""
    t = _lot_tien_to(khong_dau(target), _TIEN_TO_NHOM)
    if t.replace(" ", "_") in GROUPS:
        return t.replace(" ", "_")
    return _tra(t, GROUP_ALIASES, GROUPS)


# ---------------------------------------------------------------- cuộn
# "cuộn xuống" phải cuộn THỨ NGƯỜI TA ĐANG NHÌN. Trước 0.58.5 lệnh này luôn cuộn khung chat, nên
# đứng ở trang Tự học hay Việc định kỳ mà bảo "cuộn xuống dưới" thì danh sách đứng im còn khung
# chat bên cạnh nhảy (BUG-001). Nay target mang theo PHẠM VI:
#   top | bottom              - tự chọn: trang nội dung đang mở thì cuộn trang, không thì cuộn chat
#   page_top | page_bottom    - ép cuộn phần nội dung của trang đang mở
#   chat_top | chat_bottom    - ép cuộn khung hội thoại
SCROLL_TARGETS = ("top", "bottom", "page_top", "page_bottom", "chat_top", "chat_bottom")

_HUONG_LEN = {"top", "len", "dau", "tren", "up", "cung"}
_HUONG_XUONG = {"bottom", "xuong", "cuoi", "duoi", "down", "het"}
# Token được phép xuất hiện kèm, để "scroll left" vẫn bị chặn thay vì lặng lẽ thành "bottom".
_TU_CHAT = {"chat", "hoi", "thoai", "tro", "chuyen", "tin", "nhan"}
_TU_TRANG = {"page", "trang", "noi", "dung", "man", "hinh", "danh", "sach", "bang", "cua", "so",
             "pane", "khung", "list"}
_TU_THUA = {"cuon", "scroll", "keo", "cai", "nay", "do", "dang", "xem", "giup", "ho", "minh", "em",
            "anh", "chi", "ban", "di", "ve", "toi", "o", "cho", "phan", "muc", "luon", "chut", "ti",
            "mot", "chuc", "mai", "tiep", "them", "nua", "va", "roi"}
# Cụm nói lên PHẠM VI. Tra theo cụm (không theo token rời) vì "khung chat" và "khung nội dung"
# chung chữ "khung" - tách token là đoán sai ngay.
_CUM_CHAT = ("chat", "hoi thoai", "tro chuyen", "tin nhan", "cuoc noi chuyen")
_CUM_TRANG = ("trang", "page", "noi dung", "man hinh", "danh sach", "cua so", "pane", "bang", "list")


def scroll_hop_le(target: str) -> bool:
    """Chỉ nhận chữ NÓI VỀ CUỘN. Token lạ (left, right, 50%) bị chặn ngay ở server."""
    t = khong_dau(target)
    if not t:
        return False
    biet = _HUONG_LEN | _HUONG_XUONG | _TU_CHAT | _TU_TRANG | _TU_THUA
    return all(w in biet for w in t.split())


def resolve_scroll(target: str) -> str:
    """Trả một trong SCROLL_TARGETS, hoặc rỗng nếu câu không phải lệnh cuộn."""
    t = khong_dau(target)
    if not scroll_hop_le(t):
        return ""
    tu = set(t.split())
    huong = "top" if (tu & _HUONG_LEN) and not (tu & _HUONG_XUONG) else "bottom"
    if any(c in t for c in _CUM_CHAT):
        return "chat_" + huong
    if any(c in t for c in _CUM_TRANG):
        return "page_" + huong
    return huong


def normalize_target(action: str, target: str) -> str:
    """Đưa target về đúng thứ dashboard nhận (ui-actions.js chỉ chấp nhận id chuẩn)."""
    t = str(target or "").strip()
    if action == "open_page":
        return resolve_page(t)
    if action == "open_file":
        return t.replace("\\", "/").lstrip("./")
    if action == "scroll":
        return resolve_scroll(t)
    if action == "open_group":
        return resolve_group(t)
    if action == "sidebar":
        return "close" if khong_dau(t) in ("close", "dong", "thu", "thu gon", "gap") else "open"
    return t

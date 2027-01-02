"""A refused action: a short code for the page and a sentence for the person, in Vietnamese and English."""
import localefmt

# code -> (HTTP status, Vietnamese, English)
CODES = {
    "forbidden": (403, "Bạn không có quyền làm việc này. Hãy nhờ chủ máy.",
                  "You may not do this. Ask the owner."),
    "bad_body": (400, "Yêu cầu không đọc được.", "The request could not be read."),
    "unknown_field": (400, "Yêu cầu có mục không hiểu được: {field}.",
                      "The request has a field that is not known: {field}."),
    "bad_value": (400, "Yêu cầu có giá trị không hợp lệ ở mục {field}.",
                  "The request has a value that is not valid at {field}."),
    "no_rev": (400, "Yêu cầu thiếu số bản đang xem.", "The request does not say which version the page saw."),
    "stale": (409, "Có người vừa đổi dữ liệu này. Hãy tải lại trang rồi làm lại.",
              "Somebody just changed this. Load the page again and repeat it."),
    "store_broken": (503, "Không đọc được tệp nhân viên và quyền, nên chưa ai ngoài chủ máy vào được. Tệp vẫn còn "
                          "nguyên, cùng các bản lưu cạnh nó.",
                     "The file of staff and rights cannot be read, so nobody but the owner gets in. The file is "
                     "untouched, with its saved copies next to it."),
    "not_saved": (503, "Chưa lưu được. Kiểm tra ổ đĩa còn chỗ không rồi thử lại.",
                  "It could not be saved. Check that the disk has room and try again."),
    "failed": (500, "Có lỗi nên chưa làm được. Hãy thử lại.", "Something went wrong and it was not done. Try again."),
    "owner_needs_password": (409, "Chủ máy cần đặt mật khẩu trước khi mời người khác.",
                             "The owner has to set a password before inviting anybody."),
    "no_company_brain": (409, "Hãy chọn bộ não công ty trước khi mời người.",
                         "Choose the company brain before inviting people."),
    "unknown_brain": (400, "Không dùng được bộ não này: {name}. Hãy chọn một bộ não chính đang có, không phải bộ não "
                           "riêng của ai.",
                      "This brain cannot be used: {name}. Choose a main brain that exists and is nobody's own."),
    "bad_id": (400, "Mã đăng nhập chỉ gồm chữ thường không dấu, số, gạch nối, tối đa 40 ký tự.",
               "A sign-in name has lowercase letters without accents, digits and hyphens, at most 40."),
    "taken": (409, "Mã đăng nhập này đã có người dùng.", "This sign-in name is taken."),
    "team_full": (409, "Team đã đủ 30 người. Nhờ chủ máy thêm.",
                  "The team has 30 people already. Ask the owner to add more."),
    "bad_name": (400, "Tên phải có từ 1 đến 60 ký tự, trên một dòng.", "A name has 1 to 60 characters on one line."),
    "bad_role": (400, "Vai trò phải là quản lý hoặc thành viên.", "A role is manager or member."),
    "unknown_person": (404, "Không có người này.", "There is no such person."),
    "unknown_team": (400, "Không có team này.", "There is no such team."),
    "not_a_manager": (400, "Người phụ trách team phải có vai trò quản lý: {name}.",
                      "Who runs a team must have the role manager: {name}."),
    "joined": (409, "Người này đã từng vào. Chủ máy dùng Đặt lại mật khẩu.",
               "This person already came in. The owner can reset the password."),
    "locked": (409, "Tài khoản đang khóa. Mở khóa trước khi lấy link.",
               "This account is locked. Unlock it before making a link."),
    "busy": (409, "Máy đang làm xong một việc khác của trang này. Thử lại sau ít phút.",
             "Another action of this page is still being done. Try again in a few minutes."),
    "leaving": (409, "Người này đang được cho nghỉ. Đợi xong rồi thử lại.",
                "This person is being let go right now. Wait until that is done."),
    "still_running": (409, "Đã khóa tài khoản. Còn việc đang chạy, việc đó tự chuyển cho bạn khi dừng. Bấm lại sau vài phút.",
                      "The account is locked. A job is still running and moves to you when it stops. Press again in a few "
                      "minutes."),
    "work_left": (409, "Đã khóa tài khoản, nhưng còn việc chưa chuyển được cho bạn. Xem phần còn lại rồi bấm lại.",
                  "The account is locked, but some work could not be moved to you. Look at what is left and press again."),
    "not_finished": (409, "Người này không vào được nữa, nhưng chưa xóa xong. Bấm lại để làm tiếp.",
                     "This person cannot get in any more, but not everything is removed yet. Press again to go on."),
    "bad_grants": (400, "Quyền không hợp lệ ở mục {field}.", "The rights are not valid at {field}."),
    "unknown_connection": (400, "Kết nối này không còn hoặc không cấp được: {name}.",
                           "This connection is gone or cannot be given: {name}."),
    "unknown_ai_account": (400, "Tài khoản AI này không còn hoặc không cấp được: {name}.",
                           "This AI account is gone or cannot be given: {name}."),
    "not_your_sign_in": (404, "Không có tài khoản AI này trong số tài khoản bạn tự đăng nhập.",
                         "This is not one of the AI accounts you signed in yourself."),
    "models_without_account": (400, "Chọn model của thẻ {name} thì phải cấp một tài khoản AI của thẻ đó ở cùng chỗ.",
                               "To choose models of {name}, give an AI account of it in the same place."),
    "plan_needs_confirm": (400, "Nhiều người dùng chung một gói cá nhân nằm ngoài cách dùng thông thường của nhà cung "
                                "cấp và tài khoản có thể bị khóa. Cần xác nhận trước khi chia sẻ.",
                           "Several people on one personal plan is outside the provider's ordinary use, and the account "
                           "may be locked. Confirm before sharing it."),
    "bad_limit": (400, "Hạn mức là một số từ 0 đến 10000 USD, hoặc không giới hạn.",
                  "A limit is a number from 0 to 10000 USD, or no limit."),
}


def lock_hint() -> str:
    """For a manager whose lock stands although it could not be noted that it was theirs."""
    return localefmt.chu("Đã khóa, nhưng chưa ghi lại được là bạn khóa. Chỉ chủ máy mở khóa được cho người này.",
                         "Locked, but it could not be noted that you did it. Only the owner can unlock this person.")


class Refused(Exception):
    """`extra` goes into the answer. `words` fill the sentence."""

    def __init__(self, code: str, status: int = 0, extra: dict = None, **words):
        super().__init__(code)
        default, self._vi, self._en = CODES[code]
        self.code, self.status, self.extra, self._words = code, status or default, extra or {}, words

    def answer(self) -> dict:
        words = {key: str(value)[:80] for key, value in self._words.items()}
        return {"ok": False, "code": self.code, "error": localefmt.chu(self._vi, self._en, **words), **self.extra}

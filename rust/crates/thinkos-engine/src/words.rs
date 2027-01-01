//! Every sentence of the engine for people, in Vietnamese and English, and the notes for the model.

use serde_json::{Value, json};

use crate::guard::Guard;

const MOST_ROUNDS_OF_OWNER: u32 = 2000;
const WARN_ROUNDS_LEFT: u32 = 10;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Lang {
    Vi,
    En,
}

impl Lang {
    /// A third language reads English, as `lang_registry.chon_ban_dich` has it.
    pub fn of(code: &str) -> Self {
        if code == "vi" { Self::Vi } else { Self::En }
    }

    pub fn pick<T>(self, vi: T, en: T) -> T {
        match self {
            Self::Vi => vi,
            Self::En => en,
        }
    }
}

pub fn error(content: String) -> Value {
    json!({"type": "error", "content": content})
}

pub fn failed_label(lang: Lang, label: &str) -> String {
    lang.pick(format!("{label} lỗi"), format!("{label} error"))
}

pub fn retried(lang: Lang, times: u32) -> String {
    lang.pick(format!(" (đã thử lại {times} lần)"), format!(" (retried {times} times)"))
        + lang.pick(
            " - kết nối tới nhà cung cấp bị cắt giữa chừng. Thường do mạng chập chờn, VPN, hoặc phần mềm \
             diệt virus/tường lửa trên máy chặn kết nối. Gửi lại tin là được; lặp lại nhiều lần thì kiểm \
             tra mạng và tạm tắt quét HTTPS của phần mềm diệt virus.",
            " - the connection to the provider was cut mid-request. Usually a flaky network, a VPN, or an \
             antivirus/firewall on this machine dropping the connection. Send the message again; if it keeps \
             happening, check the network and turn off the antivirus HTTPS scanning.",
        )
}

fn pseudo_tool(name: &str, content: String) -> Value {
    json!({"type": "tool_call", "name": name, "content": content})
}

pub fn thinking_off(lang: Lang, label: &str) -> Value {
    let content = lang.pick(
        format!(
            "⚙ {label} không nhận chế độ suy nghĩ cho cuộc trò chuyện này, trả lời ở chế độ thường..."
        ),
        format!(
            "⚙ {label} refused thinking mode for this conversation, answering in normal mode..."
        ),
    );
    pseudo_tool("javis_thinking_off", content)
}

pub fn no_tools(lang: Lang) -> Value {
    let content = lang.pick(
        "⚙ Model vấp cú pháp gọi công cụ, trả lời không dùng công cụ...",
        "⚙ The model fumbled the tool-call syntax, answering without tools...",
    );
    pseudo_tool("javis_no_tools", content.into())
}

pub fn wait_quota(lang: Lang, seconds: f64) -> Value {
    let content = lang.pick(
        format!("⚙ Hạn mức phút này đã đầy, chờ {seconds:.0}s rồi thử lại..."),
        format!("⚙ This minute's rate limit is full, waiting {seconds:.0}s before retrying..."),
    );
    pseudo_tool("javis_wait_quota", content)
}

pub const MUST_CALL_TOOL: &str = "Yêu cầu này cần dữ liệu đang chạy. BẮT BUỘC gọi tool được cung cấp ngay bây giờ; \
     không trả lời từ memory, không tự nhận là không có tool.";

pub fn skipped_required_tool(lang: Lang, label: &str, model: &str) -> Value {
    error(lang.pick(
        format!(
            "{label} model '{model}' đã bỏ qua tool bắt buộc nên ThinkOS không dùng câu trả lời \
             có nguy cơ bịa dữ liệu. Hãy chọn model có hỗ trợ tool/function calling."
        ),
        format!(
            "{label} model '{model}' skipped a required tool, so ThinkOS did not use an answer \
             that risks made-up data. Pick a model that supports tool/function calling."
        ),
    ))
}

pub fn thought_without_answer(lang: Lang, label: &str) -> Value {
    error(lang.pick(
        format!(
            "{label} suy nghĩ hết lượt mà chưa viết ra câu trả lời. Hạ mức suy nghĩ của model này hoặc chia \
             việc nhỏ hơn rồi thử lại."
        ),
        format!(
            "{label} spent the whole turn thinking and never wrote an answer. Lower this model's thinking \
             level or split the task into smaller steps, then try again."
        ),
    ))
}

pub fn empty_answer(lang: Lang, label: &str) -> Value {
    error(lang.pick(
        format!("{label} trả về rỗng."),
        format!("{label} returned nothing."),
    ))
}

pub fn empty_answer_try_another(lang: Lang, label: &str) -> Value {
    error(lang.pick(
        format!("{label} trả về rỗng. Thử model khác trong Models."),
        format!("{label} returned nothing. Try another model in Models."),
    ))
}

pub fn not_json(lang: Lang, label: &str) -> Value {
    error(lang.pick(
        format!("{label} trả về không phải JSON."),
        format!("{label} did not return JSON."),
    ))
}

/// The guard stopped the turn. The owner's chat shows the text; a customer bot reads `notice` and sends nothing.
pub fn stuck_loop(lang: Lang, guard: &Guard, rounds: u32) -> Value {
    let content = lang.pick(
        "\n\n⚠ Model cứ gọi lại cùng tool với cùng tham số mà không tiến triển (kẹt vòng lặp) \
         nên ThinkOS dừng lượt này để không đốt token vô ích. Câu trả lời ở trên có thể còn dở - \
         nhắn \"làm tiếp\", nói rõ hơn yêu cầu, hoặc đổi model ở trang Models.",
        "\n\n⚠ The model kept calling the same tool with the same arguments without making progress \
         (stuck in a loop), so ThinkOS stopped this turn to avoid burning tokens. The answer above may \
         be incomplete - reply \"continue\", state the request more clearly, or switch model on the Models page.",
    );
    let detail = format!("{}, round {rounds}", guard.describe());
    json!({"type": "text", "content": content, "notice": "loop_stuck", "detail": detail})
}

pub fn rounds_used(lang: Lang, rounds: u32, owner_turn: bool) -> Value {
    let content = if owner_turn {
        lang.pick(
            format!(
                "\n\n⚠ Đã chạy hết {rounds} vòng gọi tool cho lượt này nên phải dừng, câu trả lời ở \
                 trên có thể còn dở. Cách xử lý: nhắn \"làm tiếp\" để ThinkOS chạy nốt phần còn lại, \
                 hoặc nâng trần bằng biến môi trường JAVIS_MAX_TOOL_ROUNDS_CODING (tối đa \
                 {MOST_ROUNDS_OF_OWNER}, đặt 0 là không giới hạn) rồi khởi động lại ThinkOS."
            ),
            format!(
                "\n\n⚠ All {rounds} tool-call rounds for this turn were used, so it had to stop; the answer \
                 above may be incomplete. To fix: reply \"continue\" so ThinkOS finishes the rest, or \
                 raise the limit with the environment variable JAVIS_MAX_TOOL_ROUNDS_CODING (up to \
                 {MOST_ROUNDS_OF_OWNER}, 0 means no limit) and restart ThinkOS."
            ),
        )
    } else {
        lang.pick(
            format!(
                "\n\n⚠ Đã chạy hết {rounds} vòng gọi tool cho lượt này nên phải dừng, câu trả lời ở \
                 trên có thể còn dở. Cách xử lý: chia nhỏ yêu cầu thành từng bước, hoặc nâng trần \
                 bằng biến môi trường JAVIS_MAX_TOOL_ROUNDS (tối đa 120) rồi khởi động lại ThinkOS."
            ),
            format!(
                "\n\n⚠ All {rounds} tool-call rounds for this turn were used, so it had to stop; the answer \
                 above may be incomplete. To fix: split the request into steps, or raise the limit \
                 with the environment variable JAVIS_MAX_TOOL_ROUNDS (up to 120) and restart ThinkOS."
            ),
        )
    };
    json!({"type": "text", "content": content, "notice": "tool_rounds_used"})
}

/// Joined to the last tool result when only a few rounds are left, so that the turn ends with a summary.
pub fn rounds_left(round: u32, rounds: u32) -> String {
    if rounds <= WARN_ROUNDS_LEFT * 2 || rounds - round - 1 != WARN_ROUNDS_LEFT {
        return String::new();
    }
    format!(
        "\n\n⚠ [ThinkOS] Lượt này chỉ còn {WARN_ROUNDS_LEFT} vòng gọi tool. Chốt việc: làm nốt bước \
         quan trọng nhất, rồi trả lời người dùng bằng bản tóm tắt đã làm gì, còn gì dở, và bước \
         tiếp theo nên là gì."
    )
}

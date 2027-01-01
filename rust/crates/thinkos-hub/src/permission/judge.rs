use serde_json::{Map, Value};
use thinkos_types::line::Gate;

use super::{
    Class,
    classify::class_of,
    rule::{CallRule, Connector},
};

/// How much a connection may do, least first.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Perm {
    Readonly,
    Safe,
    Full,
}

impl Perm {
    /// `None` for a level this version does not know. Python takes it for `full`.
    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "readonly" => Some(Self::Readonly),
            "safe" => Some(Self::Safe),
            "full" => Some(Self::Full),
            _ => None,
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Self::Readonly => "readonly",
            Self::Safe => "safe",
            Self::Full => "full",
        }
    }
}

/// How a turn runs.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Suggest,
    Auto,
    Full,
    /// A step of a team: whatever is not a read needs the yes of a person.
    Gated,
}

impl Mode {
    /// `None` for a mode this version does not know. Python takes it for `full`.
    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "suggest" => Some(Self::Suggest),
            "auto" => Some(Self::Auto),
            "full" => Some(Self::Full),
            "gated" => Some(Self::Gated),
            _ => None,
        }
    }

    fn cap(self) -> Perm {
        match self {
            Self::Suggest => Perm::Readonly,
            Self::Auto | Self::Gated => Perm::Safe,
            Self::Full => Perm::Full,
        }
    }
}

const NOT_KNOWN: &str = "bị chặn: ThinkOS không xác định được quyền của lời gọi này";
/// The sentence of `NO_GATE_NOTE` in `team_gate.py`.
const NOT_APPROVED: &str = "Hành động ra ngoài của nhóm cần chủ nhóm duyệt, mà lời gọi này không gắn với bước nào đang \
    mở nên ThinkOS không ghi được yêu cầu. Chưa có gì được thực hiện.";
const NAMES_SHOWN: usize = 8;

/// The lower of two levels.
pub fn stricter(perm: Perm, other: Perm) -> Perm {
    perm.min(other)
}

/// What is left of the level of a connection in this mode.
pub fn effective_perm(perm: Perm, mode: Mode) -> Perm {
    stricter(perm, mode.cap())
}

/// `allowed` of `mcp_catalog.py`, with the same sentence when it refuses. A connector entry of a wrong shape refuses
/// everything.
pub fn allowed(
    connector: &Value,
    perm: Perm,
    mode: Mode,
    tool: &str,
    args: Option<&Value>,
    unknown: Class,
) -> Result<(), String> {
    let connector =
        Connector::read(connector).map_err(|_| unclear(tool, "khai báo kết nối sai"))?;
    let class = class_of(connector, tool, args, unknown);
    decide(connector, (perm, mode), tool, args, class)
}

fn decide(
    connector: Connector<'_>,
    (perm, mode): (Perm, Mode),
    tool: &str,
    args: Option<&Value>,
    class: Class,
) -> Result<(), String> {
    let level = effective_perm(perm, mode);
    let limit = match level {
        Perm::Full => return Ok(()),
        Perm::Safe => Class::Write,
        Perm::Readonly => Class::Read,
    };
    if class <= limit {
        return Ok(());
    }
    let what = match class {
        Class::Danger => "NGUY HIỂM (tiền/đơn/gửi tin)",
        Class::Read | Class::Write => "ghi",
    };
    let why = match mode {
        Mode::Suggest | Mode::Auto => "loop/chạy nền đang ở chế độ giới hạn",
        Mode::Full | Mode::Gated => "kết nối đang đặt mức quyền hạn chế",
    };
    let rule = connector.call_rule(&tool.to_lowercase());
    if let (Some(rule), Some(args)) = (rule, args.filter(|args| args.is_object())) {
        let names = rule.names_above(args, limit);
        if !names.is_empty() {
            return Err(refuse_actions(rule, &names, tool, what, why, level));
        }
    }
    let level = level.name();
    Err(format!(
        "Tool '{tool}' bị chặn: thao tác {what} trong khi {why} (mức hiệu lực: {level}). Nâng quyền ở trang Ứng dụng \
         nếu thật sự cần."
    ))
}

/// Names what was refused inside a gateway tool: the model would take the whole gateway for broken otherwise.
fn refuse_actions(
    rule: CallRule<'_>,
    names: &[String],
    tool: &str,
    what: &str,
    why: &str,
    level: Perm,
) -> String {
    let still = match (level, rule.has_items()) {
        (Perm::Readonly, true) => "Lệnh đọc (LIST, GET, FETCH, SEARCH...) vẫn chạy được ở mức này",
        (Perm::Readonly, false) => "Lệnh đọc vẫn chạy được ở mức này",
        _ => "Lệnh đọc và lệnh ghi thường vẫn chạy được ở mức này",
    };
    let names = names[..names.len().min(NAMES_SHOWN)].join(", ");
    let level = level.name();
    format!(
        "Lệnh {names} qua '{tool}' bị chặn: thao tác {what} trong khi {why} (mức hiệu lực: {level}). {still}. Muốn \
         sửa/gửi/xoá thì bảo người dùng nâng quyền ở trang Ứng dụng."
    )
}

/// The last check before a call is sent. `Err` holds the sentence for the model, without the `ERROR: ` in front.
pub fn judge(gate: &Gate, tool: &str, args: &Value) -> Result<(), String> {
    let perm = Perm::parse(&gate.perm).ok_or_else(|| unclear(tool, "mức quyền lạ"))?;
    let mode = Mode::parse(&gate.mode).ok_or_else(|| unclear(tool, "chế độ chạy lạ"))?;
    let connector =
        Connector::read(&gate.rule).map_err(|_| unclear(tool, "khai báo kết nối sai"))?;
    let none = Value::Object(Map::new());
    let args = match args {
        Value::Null => &none,
        Value::Object(_) => args,
        _ => return Err(unclear(tool, "tham số không phải một đối tượng")),
    };
    let unknown = if gate.account {
        Class::Write
    } else {
        Class::Read
    };
    let class = class_of(connector, tool, Some(args), unknown);
    if mode != Mode::Gated || class == Class::Read {
        return decide(connector, (perm, mode), tool, Some(args), class);
    }
    decide(connector, (perm, Mode::Full), tool, Some(args), class)?;
    if gate.approved {
        return Ok(());
    }
    Err(NOT_APPROVED.to_owned())
}

fn unclear(tool: &str, why: &str) -> String {
    format!("Tool '{tool}' {NOT_KNOWN} ({why}).")
}

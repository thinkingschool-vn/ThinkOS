use serde_json::Value;

use super::{rule::Connector, sql::is_read_only_sql};

/// What a call does, lightest first.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Class {
    Read,
    Write,
    Danger,
}

impl Class {
    pub fn name(self) -> &'static str {
        match self {
            Self::Read => "read",
            Self::Write => "write",
            Self::Danger => "danger",
        }
    }
}

/// Parts of a tool name that suggest a write. The same list as `WRITE_HINTS` in `mcp_catalog.py`; the fixture test
/// fails when the two differ.
#[doc(hidden)]
pub const WRITE_HINTS: &[&str] = &[
    "create",
    "update",
    "delete",
    "add",
    "remove",
    "edit",
    "send",
    "set",
    "cancel",
    "refund",
    "pay",
    "post",
    "write",
    "upsert",
    "order",
    "purchase",
    "transaction",
    "reply",
    "accept",
    "invite",
    "join",
    "approve",
    "deploy",
    "publish",
    "upload",
    "execute",
    "submit",
    "launch",
    "react",
    "block",
    "kick",
    "forward",
    "share",
    "trash",
    "transfer",
    "move",
    "archive",
    "assign",
    "withdraw",
    "revoke",
    "grant",
    "rename",
    "insert",
    "patch",
    "replace",
    "merge",
    "subscribe",
    "enable",
    "disable",
    "notify",
    "restore",
    "import",
    "apply",
    "migrat",
    "reset",
    "rebase",
    "pause",
    "rollback",
    "drop",
    "truncate",
    "purge",
    "wipe",
];

/// The class of one call. `args` is `None` while tools are only listed: then the lightest class a call can have.
/// `unknown` is the class of a tool that nothing declares and whose name suggests no write. A connector entry of a
/// wrong shape makes everything [`Class::Danger`].
pub fn classify(connector: &Value, tool: &str, args: Option<&Value>, unknown: Class) -> Class {
    match Connector::read(connector) {
        Ok(connector) => class_of(connector, tool, args, unknown),
        Err(_) => Class::Danger,
    }
}

pub(crate) fn class_of(
    connector: Connector<'_>,
    tool: &str,
    args: Option<&Value>,
    unknown: Class,
) -> Class {
    let tool = tool.to_lowercase();
    let args = args.filter(|args| args.is_object());
    if connector.declares("read", &tool) {
        return Class::Read;
    }
    if connector.is_sql_read_tool(&tool) {
        return args.map_or(Class::Read, class_of_query);
    }
    if let Some(rule) = connector.call_rule(&tool) {
        return args.map_or_else(|| rule.floor(), |args| rule.class_of(args));
    }
    let action_argument = connector.action_argument();
    let action = action_argument
        .and_then(|name| args?.get(name))
        .filter(|action| !action.is_null());
    if let Some(action) = action {
        return match (
            connector.action_reads(action),
            connector.declares("danger", &tool),
        ) {
            (true, _) => Class::Read,
            (false, true) => Class::Danger,
            (false, false) => Class::Write,
        };
    }
    if connector.declares("danger", &tool) {
        return Class::Danger;
    }
    if connector.declares("write", &tool) {
        return Class::Write;
    }
    if action_argument.is_some() && args.is_none() {
        return Class::Read;
    }
    if WRITE_HINTS.iter().any(|hint| tool.contains(hint)) {
        return Class::Write;
    }
    unknown
}

fn class_of_query(args: &Value) -> Class {
    let query = args.get("query").or_else(|| args.get("sql"));
    match query.and_then(Value::as_str) {
        Some(query) if is_read_only_sql(query) => Class::Read,
        _ => Class::Write,
    }
}

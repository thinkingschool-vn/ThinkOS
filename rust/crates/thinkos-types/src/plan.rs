//! Work that Python hands to the Rust server after it has checked the caller. See `docs/dev/rust/dot-3-dac-ta.md`, section 3.

use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};

use serde::{Deserialize, Serialize};

use crate::exact::plain;

/// Sent with a request: this server can do the work of this kind.
pub const CAN_HEADER: &str = "x-thinkos-can";
/// On the answer that is a [`Plan`] and not for the caller.
pub const PLAN_HEADER: &str = "x-thinkos-plan";
pub const PLAN_CONTENT_TYPE: &str = "application/x-thinkos-plan";

/// The parameters are already checked and normalised by Python. Paths are absolute.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind")]
pub enum Plan {
    #[serde(deserialize_with = "plain")]
    #[serde(rename = "sessions.list")]
    SessionsList(SessionsList),
    #[serde(deserialize_with = "plain")]
    #[serde(rename = "sessions.search")]
    SessionsSearch(SessionsSearch),
    #[serde(deserialize_with = "plain")]
    #[serde(rename = "sessions.get")]
    SessionsGet(SessionsGet),
    #[serde(deserialize_with = "plain")]
    #[serde(rename = "files.search")]
    FilesSearch(FilesSearch),
    #[serde(deserialize_with = "plain")]
    #[serde(rename = "graph")]
    Graph(Graph),
}

/// Arguments of `SessionStore.list_sessions` and `count_archived`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SessionsList {
    pub db: String,
    pub limit: i64,
    /// Every spelling of the brain; `None` for all brains.
    pub brain: Option<Vec<String>>,
    pub project: Option<String>,
    pub channel: Option<String>,
    pub also_channels: Vec<String>,
    pub archived_only: bool,
    pub unread_first: bool,
}

/// Arguments of `SessionStore.search`. The query is not blank.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SessionsSearch {
    pub db: String,
    pub query: String,
    pub limit: i64,
    pub brain: Option<Vec<String>>,
    pub channel: Option<String>,
    pub also_channels: Vec<String>,
}

/// One chat that exists. `limit` 0 or less asks for all of it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SessionsGet {
    pub db: String,
    pub session_id: String,
    pub limit: i64,
    pub tools: bool,
    /// `brain_ui` and `brain_name` of the answer; `None` leaves both out.
    pub brain_ui: Option<String>,
    pub brain_name: Option<String>,
    /// Shown with the reactions of the assistant of this chat.
    pub agent_name: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FilesSearch {
    /// The folder that is searched.
    pub root: String,
    /// Paths in the answer are relative to this folder.
    pub ceiling: String,
    /// Not blank, without white space around it.
    pub q: String,
    pub limit: usize,
    pub mode: SearchMode,
    pub include_dirs: bool,
    pub only_dirs: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum SearchMode {
    Name,
    Content,
    All,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Graph {
    pub roots: Vec<String>,
    pub orphans: bool,
    pub max_files: usize,
    pub max_nodes: usize,
}

/// Tells work in progress that nobody waits for it any more. The clones are one signal.
#[derive(Debug, Clone, Default)]
pub struct Cancel(Arc<AtomicBool>);

impl Cancel {
    pub fn cancel(&self) {
        self.0.store(true, Ordering::Relaxed);
    }

    pub fn is_cancelled(&self) -> bool {
        self.0.load(Ordering::Relaxed)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_plan_from_python_parses_by_its_kind() {
        let plan: Plan = serde_json::from_str(
            r#"{"kind":"files.search","root":"/b","ceiling":"/b","q":"x","limit":50,"mode":"all","include_dirs":false,"only_dirs":false}"#,
        )
        .unwrap();
        assert!(matches!(
            plan,
            Plan::FilesSearch(FilesSearch {
                mode: SearchMode::All,
                ..
            })
        ));
    }

    #[test]
    fn an_unknown_kind_is_refused() {
        assert!(serde_json::from_str::<Plan>(r#"{"kind":"files.write"}"#).is_err());
    }
}

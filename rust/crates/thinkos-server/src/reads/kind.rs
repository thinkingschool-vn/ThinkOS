use hyper::{Method, header::HeaderValue, http::request};
use thinkos_types::plan::Plan;

/// Routes of `server/main.py` that look like `/sessions/{id}`, and the segments that mean a folder.
const NOT_SESSION_IDS: [&str; 6] = [".", "..", "new", "pin-order", "search", "unread-summary"];

/// The work this server can do in place of Python.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Kind {
    SessionsList,
    SessionsSearch,
    SessionsGet,
    FilesSearch,
    Graph,
}

impl Kind {
    /// What a plan may be asked for with `request`. Exact paths only: any other spelling is for Python to understand.
    pub fn of(request: &request::Parts) -> Option<Self> {
        if request.method != Method::GET {
            return None;
        }
        match request.uri.path() {
            "/sessions" => Some(Self::SessionsList),
            "/sessions/search" => Some(Self::SessionsSearch),
            "/files/search" => Some(Self::FilesSearch),
            "/graph" => Some(Self::Graph),
            path => path
                .strip_prefix("/sessions/")
                .is_some_and(is_session_id)
                .then_some(Self::SessionsGet),
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Self::SessionsList => "sessions.list",
            Self::SessionsSearch => "sessions.search",
            Self::SessionsGet => "sessions.get",
            Self::FilesSearch => "files.search",
            Self::Graph => "graph",
        }
    }

    pub fn header(self) -> HeaderValue {
        HeaderValue::from_static(self.name())
    }

    pub fn fits(self, plan: &Plan) -> bool {
        self == match plan {
            Plan::SessionsList(_) => Self::SessionsList,
            Plan::SessionsSearch(_) => Self::SessionsSearch,
            Plan::SessionsGet(_) => Self::SessionsGet,
            Plan::FilesSearch(_) => Self::FilesSearch,
            Plan::Graph(_) => Self::Graph,
        }
    }
}

/// One plain segment. Anything encoded could turn into another route once Python decodes it.
fn is_session_id(segment: &str) -> bool {
    !segment.is_empty()
        && !NOT_SESSION_IDS.contains(&segment)
        && segment
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || b"-_.:".contains(&byte))
}

#[cfg(test)]
mod tests {
    use super::*;
    use hyper::Request;
    use serde_json::Value;

    fn kind(method: &str, target: &str) -> Option<Kind> {
        let request = Request::builder().method(method).uri(target);
        Kind::of(&request.body(()).unwrap().into_parts().0)
    }

    #[test]
    fn the_exact_paths_have_a_kind() {
        for (target, expected) in [
            ("/sessions", "sessions.list"),
            ("/sessions?limit=5", "sessions.list"),
            ("/sessions/search?q=a", "sessions.search"),
            ("/sessions/0123abc?tools=1", "sessions.get"),
            ("/files/search?q=a", "files.search"),
            ("/graph?source=all", "graph"),
        ] {
            assert_eq!(kind("GET", target).unwrap().name(), expected, "{target}");
        }
    }

    #[test]
    fn nothing_else_has_one() {
        for target in [
            "/",
            "/sessions/",
            "//sessions",
            "/sessions/a/",
            "/sessions/a/messages",
            "/sessions/a%2Fmessages",
            "/sessions/se%61rch",
            "/sessions/..",
            "/session",
            "/me/sessions",
            "/me/sessions/a",
            "/Sessions",
            "/files/search/",
            "/files/%73earch",
            "/files/list",
            "/graph/",
            "/graph/counts",
        ] {
            assert_eq!(kind("GET", target), None, "{target}");
        }
        for method in ["HEAD", "POST", "OPTIONS", "DELETE"] {
            assert_eq!(kind(method, "/sessions"), None, "{method}");
        }
    }

    /// The table is what `tests/python` holds the routes of `server/main.py` to.
    #[test]
    fn no_fixed_route_is_taken_for_a_session() {
        let table = include_str!("../../../../../tests/python/route_table.json");
        let table: Value = serde_json::from_str(table).unwrap();
        let mut paths = Vec::new();
        collect_paths(&table, &mut paths);
        let fixed: Vec<_> = paths
            .iter()
            .filter_map(|path| path.strip_prefix("/sessions/"))
            .filter(|rest| !rest.contains(['/', '{']))
            .collect();
        assert!(fixed.contains(&"search"));
        for name in fixed {
            assert!(!is_session_id(name), "{name}");
        }
        for path in ["/sessions", "/sessions/search", "/files/search", "/graph"] {
            assert!(paths.iter().any(|known| known == path), "{path}");
        }
    }

    fn collect_paths(value: &Value, paths: &mut Vec<String>) {
        match value {
            Value::Array(items) => items.iter().for_each(|item| collect_paths(item, paths)),
            Value::Object(fields) => {
                if let Some(Value::String(path)) = fields.get("path") {
                    paths.push(path.clone());
                }
                fields.values().for_each(|item| collect_paths(item, paths));
            }
            _ => {}
        }
    }
}

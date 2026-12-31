//! Which requests are plain enough to answer without Python.

use std::{net::IpAddr, net::Ipv6Addr, sync::LazyLock};

use hyper::{
    HeaderMap, Method,
    header::{self, HeaderName},
    http::request::Parts,
};

use super::{FOREVER, PREFIX, validators::Conditions};

/// User-Agent substrings of `server/bot_shield.py`, one per line. `tests/python/test_rust_static_lists.py` compares them.
static BOT_TOKENS: LazyLock<Vec<&str>> =
    LazyLock::new(|| include_str!("bot_tokens.txt").lines().collect());

/// Files a pack can replace with its own (`server/brand_look.py`). Same test.
static BRAND_NAMES: LazyLock<Vec<&str>> =
    LazyLock::new(|| include_str!("brand_names.txt").lines().collect());

/// Headers that lead to an answer this module does not know: parts of files, sockets, CORS, bots, a request body.
const NOT_HERE: [HeaderName; 7] = [
    header::RANGE,
    header::IF_RANGE,
    header::ORIGIN,
    header::UPGRADE,
    header::TRANSFER_ENCODING,
    header::CONTENT_LENGTH,
    HeaderName::from_static("signature-agent"),
];

#[derive(Clone, Copy)]
pub(super) struct FileKind {
    pub content_type: &'static str,
    /// Starlette's gzip middleware leaves types that are packed already.
    pub compressible: bool,
}

/// The type Python gives an extension. Missing on purpose, because the answer depends on the machine:
/// - `.js`, `.css`: Python minifies them; editors also change the type of `.js` in the Windows registry.
/// - `.woff2`: unknown to Python 3.12, so only `/etc/mime.types` or the registry name it.
/// - `.mp3`: media players write their own type into the Windows registry.
fn file_kind(name: &str) -> Option<FileKind> {
    let (stem, extension) = name.rsplit_once('.')?;
    let (content_type, compressible) = match extension {
        "html" => ("text/html; charset=utf-8", true),
        "txt" => ("text/plain; charset=utf-8", true),
        "json" => ("application/json", true),
        "svg" => ("image/svg+xml", true),
        "png" => ("image/png", false),
        "jpg" => ("image/jpeg", false),
        "webp" => ("image/webp", false),
        _ => return None,
    };
    (!stem.is_empty()).then_some(FileKind {
        content_type,
        compressible,
    })
}

pub(super) struct StaticRequest {
    /// Below `dashboard/`, with `/` between plain names.
    pub path: String,
    pub kind: FileKind,
    pub is_head: bool,
    pub takes_gzip: bool,
    pub conditions: Conditions,
    /// The answer is only right on a server with a password: the Host is a name.
    pub needs_password: bool,
    has_version: bool,
}

impl StaticRequest {
    pub fn from_parts(parts: &Parts) -> Option<Self> {
        let is_head = parts.method == Method::HEAD;
        if !is_head && parts.method != Method::GET {
            return None;
        }
        // "GET http://host/static/..." is for proxies.
        if parts.uri.authority().is_some() {
            return None;
        }
        let path = parts.uri.path().strip_prefix(PREFIX)?;
        if !path.split('/').all(is_plain_name) || BRAND_NAMES.contains(&path) {
            return None;
        }
        let headers = &parts.headers;
        if NOT_HERE.iter().any(|name| headers.contains_key(name)) || is_bot(headers) {
            return None;
        }
        Some(Self {
            path: path.to_owned(),
            kind: file_kind(path)?,
            is_head,
            takes_gzip: takes_gzip(headers),
            needs_password: !is_local_or_address(sole_host(headers)?),
            conditions: Conditions::from_headers(headers)?,
            has_version: has_version(parts.uri.query())?,
        })
    }

    /// `_static_cache_headers` of `server/main.py`, for the files served here.
    pub fn cache_control(&self) -> Option<&'static str> {
        if self.path.starts_with("i18n/") && self.path.ends_with(".json") {
            return Some("no-cache");
        }
        self.has_version.then_some(FOREVER)
    }
}

/// A name that means the same file on every system. ASCII letters, digits, `.`, `-` and `_` only, so no escapes, drives,
/// Windows streams or short names; no hidden files, `.` or `..`; no trailing dot, which Windows drops; no device names.
fn is_plain_name(name: &str) -> bool {
    !name.is_empty()
        && !name.starts_with('.')
        && !name.ends_with('.')
        && name
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'.' | b'-' | b'_'))
        && !is_device_name(name)
}

/// `CON`, `NUL.json`, `com1.txt`: Windows opens a device whatever the folder and extension.
fn is_device_name(name: &str) -> bool {
    let stem = name.split('.').next().unwrap_or(name).to_ascii_lowercase();
    matches!(stem.as_str(), "con" | "prn" | "aux" | "nul")
        || stem
            .strip_prefix("com")
            .or_else(|| stem.strip_prefix("lpt"))
            .is_some_and(|port| port.len() == 1 && port.as_bytes()[0].is_ascii_digit())
}

/// Whether the query gives `v` a value, the last one winning as in Python. `None` for a query with escapes.
fn has_version(query: Option<&str>) -> Option<bool> {
    let query = query.unwrap_or_default();
    let is_plain =
        |byte: u8| byte.is_ascii_alphanumeric() || matches!(byte, b'.' | b'-' | b'_' | b'=' | b'&');
    if !query.bytes().all(is_plain) {
        return None;
    }
    let version = query
        .split('&')
        .map(|pair| pair.split_once('=').unwrap_or((pair, "")))
        .rfind(|(name, _)| *name == "v");
    Some(version.is_some_and(|(_, value)| !value.is_empty()))
}

/// Python looks for the letters "gzip" in the first header and ignores `q=0`.
fn takes_gzip(headers: &HeaderMap) -> bool {
    headers
        .get(header::ACCEPT_ENCODING)
        .is_some_and(|value| value.as_bytes().windows(4).any(|part| part == b"gzip"))
}

fn is_bot(headers: &HeaderMap) -> bool {
    headers.get_all(header::USER_AGENT).iter().any(|value| {
        let agent = String::from_utf8_lossy(value.as_bytes()).to_ascii_lowercase();
        BOT_TOKENS.iter().any(|token| agent.contains(token))
    })
}

/// The name in the one well-formed `Host`. Without a password it must be an address or `localhost`: any other name may be
/// a web page that points its own name at this machine.
fn sole_host(headers: &HeaderMap) -> Option<&str> {
    let mut hosts = headers.get_all(header::HOST).iter();
    let (Some(host), None) = (hosts.next(), hosts.next()) else {
        return None;
    };
    host.to_str().ok().and_then(host_name)
}

/// The host without its port, or `None` when it is not `name`, `name:port`, `[ipv6]` or `[ipv6]:port`.
fn host_name(host: &str) -> Option<&str> {
    let (name, port) = if let Some(rest) = host.strip_prefix('[') {
        let (address, port) = rest.split_once(']')?;
        address.parse::<Ipv6Addr>().ok()?;
        (address, port)
    } else {
        let end = host.find(':').unwrap_or(host.len());
        let (name, port) = host.split_at(end);
        let is_name_byte =
            |byte: u8| byte.is_ascii_alphanumeric() || matches!(byte, b'.' | b'-' | b'_');
        if name.is_empty() || !name.bytes().all(is_name_byte) {
            return None;
        }
        (name, port)
    };
    let is_port = |digits: &str| digits.parse::<u16>().is_ok() && !digits.starts_with('+');
    (port.is_empty() || port.strip_prefix(':').is_some_and(is_port)).then_some(name)
}

fn is_local_or_address(name: &str) -> bool {
    name.eq_ignore_ascii_case("localhost") || name.parse::<IpAddr>().is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_lists_are_not_empty() {
        assert!(BOT_TOKENS.contains(&"gptbot"));
        assert!(BRAND_NAMES.contains(&"manifest.json"));
        // An empty token would match every browser.
        assert!(BOT_TOKENS.iter().all(|token| !token.is_empty()));
    }

    #[test]
    fn device_names_are_not_plain() {
        for name in ["con", "NUL.json", "Com1.txt", "lpt9", "aux.tar.json"] {
            assert!(!is_plain_name(name), "{name}");
        }
        for name in [
            "console.json",
            "com10.txt",
            "lpt.png",
            "null.svg",
            "a.b-c_d",
        ] {
            assert!(is_plain_name(name), "{name}");
        }
    }

    #[test]
    fn only_names_and_addresses_with_a_port_are_hosts() {
        assert_eq!(host_name("a.example:80"), Some("a.example"));
        assert_eq!(host_name("[::1]:80"), Some("::1"));
        assert_eq!(host_name("[::1]"), Some("::1"));
        for bad in [
            "", ":80", "a:", "a:x", "a:+80", "a:99999", "::1", "[a]:80", "[::1]80", "a b",
        ] {
            assert_eq!(host_name(bad), None, "{bad}");
        }
    }
}

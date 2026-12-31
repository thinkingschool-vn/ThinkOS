//! Which headers go on to the Python side. This decides who Python believes is calling: see `docs/dev/rust/dot-2-dac-ta.md`,
//! sections 1 and 2.2.

use std::net::SocketAddr;

use hyper::{
    HeaderMap, Method, Version,
    header::{
        CONNECTION, CONTENT_LENGTH, HeaderName, HeaderValue, SET_COOKIE, TE, TRAILER,
        TRANSFER_ENCODING, UPGRADE,
    },
    http::request,
};
use thinkos_types::bridge::{HEADER_PREFIX, KEY_HEADER, PEER_HEADER};
use thiserror::Error;

const KEEP_ALIVE: HeaderName = HeaderName::from_static("keep-alive");
const PROXY_CONNECTION: HeaderName = HeaderName::from_static("proxy-connection");
const HOP_BY_HOP: [HeaderName; 7] = [
    CONNECTION,
    KEEP_ALIVE,
    PROXY_CONNECTION,
    TE,
    TRAILER,
    TRANSFER_ENCODING,
    UPGRADE,
];

/// Python decides on these who is calling. `Connection` may not name them, since that would remove one a tunnel added.
const PROTECTED: [&str; 11] = [
    "host",
    "cookie",
    "authorization",
    "content-length",
    "content-type",
    "origin",
    "forwarded",
    "via",
    "x-real-ip",
    "true-client-ip",
    "x-client-ip",
];
const PROTECTED_PREFIXES: [&str; 4] = ["x-forwarded-", "cf-", "sec-", "x-javis-"];

#[derive(Debug, Error, PartialEq, Eq)]
pub enum HeaderError {
    #[error("the Connection header is not a list of names")]
    MalformedConnection,
    #[error("the Connection header names a header that must stay")]
    ProtectedHeader,
}

/// The headers of a request on their way to Python.
#[derive(Debug)]
pub struct Forwarded {
    pub headers: HeaderMap,
    /// The caller asks for a WebSocket. Any other upgrade is dropped and the request goes on as a plain one.
    pub websocket: bool,
}

/// The headers of `request` without those of the connection and those reserved for the bridge. All others keep their
/// values and their order, duplicates included.
pub fn forward(request: &request::Parts) -> Result<Forwarded, HeaderError> {
    let named = named_by_connection(&request.headers)?;
    if named.iter().any(is_protected) {
        return Err(HeaderError::ProtectedHeader);
    }
    let mut headers = HeaderMap::with_capacity(request.headers.len() + 2);
    for (name, value) in &request.headers {
        let dropped = HOP_BY_HOP.contains(name)
            || named.contains(name)
            || name.as_str().starts_with(HEADER_PREFIX);
        if !dropped {
            headers.append(name, value.clone());
        }
    }
    // The body is framed again on the next connection, the way the caller framed it.
    if request.headers.contains_key(TRANSFER_ENCODING) {
        headers.remove(CONTENT_LENGTH);
        headers.insert(TRANSFER_ENCODING, HeaderValue::from_static("chunked"));
    }
    let websocket = named.contains(&UPGRADE) && asks_for_websocket(request);
    if websocket {
        keep_upgrade(&request.headers, &mut headers);
    }
    Ok(Forwarded { headers, websocket })
}

/// Adds what proves to Python that the request came through this server, and from whom.
pub fn identify(headers: &mut HeaderMap, key: &HeaderValue, peer: SocketAddr) {
    headers.insert(HeaderName::from_static(KEY_HEADER), key.clone());
    let peer = format!("{} {}", peer.ip(), peer.port());
    match HeaderValue::from_str(&peer) {
        Ok(peer) => headers.insert(HeaderName::from_static(PEER_HEADER), peer),
        // Cannot happen for an address. Python refuses a request without this header.
        Err(_) => headers.remove(PEER_HEADER),
    };
}

/// The headers of an answer of Python on their way to the caller, without those of the connection and of the bridge.
pub fn backward(answer: &HeaderMap, websocket: bool) -> HeaderMap {
    let named = named_by_connection(answer).unwrap_or_default();
    let mut headers: HeaderMap = HeaderMap::with_capacity(answer.len());
    for (name, value) in answer {
        let dropped = HOP_BY_HOP.contains(name)
            || named.contains(name)
            || name.as_str().starts_with(HEADER_PREFIX);
        if !dropped {
            headers.append(name, value.clone());
        }
    }
    if websocket {
        keep_upgrade(answer, &mut headers);
    }
    headers
}

/// Adds the cookies of `earlier`, an answer the caller does not get, except for those that `headers` sets itself. Python
/// renews a sign-in once a day, and says so in one answer only.
pub fn keep_cookies(earlier: &HeaderMap, headers: &mut HeaderMap) {
    let missing: Vec<_> = earlier
        .get_all(SET_COOKIE)
        .iter()
        .filter(|cookie| {
            let mut set = headers.get_all(SET_COOKIE).iter();
            !set.any(|other| cookie_name(other) == cookie_name(cookie))
        })
        .cloned()
        .collect();
    for cookie in missing {
        headers.append(SET_COOKIE, cookie);
    }
}

fn cookie_name(cookie: &HeaderValue) -> &[u8] {
    let name = cookie.as_bytes().split(|byte| *byte == b'=').next();
    name.unwrap_or_default().trim_ascii()
}

fn keep_upgrade(from: &HeaderMap, to: &mut HeaderMap) {
    if let Some(protocol) = from.get(UPGRADE) {
        to.insert(CONNECTION, HeaderValue::from_static("Upgrade"));
        to.insert(UPGRADE, protocol.clone());
    }
}

fn asks_for_websocket(request: &request::Parts) -> bool {
    let mut protocols = request.headers.get_all(UPGRADE).iter();
    let only_websocket = protocols
        .next()
        .is_some_and(|value| value.as_bytes().eq_ignore_ascii_case(b"websocket"))
        && protocols.next().is_none();
    only_websocket && request.method == Method::GET && request.version == Version::HTTP_11
}

fn named_by_connection(headers: &HeaderMap) -> Result<Vec<HeaderName>, HeaderError> {
    headers
        .get_all(CONNECTION)
        .iter()
        .flat_map(|value| value.as_bytes().split(|byte| *byte == b','))
        .map(<[u8]>::trim_ascii)
        .filter(|name| !name.is_empty())
        .map(|name| HeaderName::from_bytes(name).map_err(|_| HeaderError::MalformedConnection))
        .collect()
}

fn is_protected(name: &HeaderName) -> bool {
    let name = name.as_str();
    PROTECTED.contains(&name)
        || PROTECTED_PREFIXES
            .iter()
            .any(|prefix| name.starts_with(prefix))
}

#[cfg(test)]
mod tests {
    use super::*;
    use hyper::Request;

    fn parts(method: &str, headers: &[(&str, &[u8])]) -> request::Parts {
        let mut request = Request::builder().method(method).uri("/x");
        for (name, value) in headers {
            request = request.header(*name, HeaderValue::from_bytes(value).unwrap());
        }
        request.body(()).unwrap().into_parts().0
    }

    fn forwarded(headers: &[(&str, &[u8])]) -> Vec<(String, Vec<u8>)> {
        forward(&parts("GET", headers))
            .unwrap()
            .headers
            .iter()
            .map(|(name, value)| (name.to_string(), value.as_bytes().to_vec()))
            .collect()
    }

    #[test]
    fn ordinary_headers_keep_duplicates_and_raw_bytes() {
        let sent: [(&str, &[u8]); 6] = [
            ("host", b"a.example"),
            ("cookie", b"a=1"),
            ("cookie", b"b=\xc3\xa9\xff"),
            ("x-forwarded-for", b"203.0.113.7"),
            ("x-forwarded-for", b""),
            ("via", b"1.1 tunnel"),
        ];
        let expected: Vec<_> = sent
            .iter()
            .map(|(name, value)| ((*name).to_owned(), value.to_vec()))
            .collect();
        assert_eq!(forwarded(&sent), expected);
    }

    #[test]
    fn bridge_headers_of_a_caller_never_pass() {
        let sent: [(&str, &[u8]); 7] = [
            ("X-Thinkos-Key", b"forged"),
            ("x-thinkos-key", b"forged again"),
            ("X-THINKOS-PEER", b"127.0.0.1 1"),
            ("x-thinkos-sign-in", b"{}"),
            ("x-thinkos-anything", b"1"),
            ("connection", b"X-Thinkos-Peer, close"),
            ("accept", b"*/*"),
        ];
        assert_eq!(forwarded(&sent), [("accept".to_owned(), b"*/*".to_vec())]);
    }

    #[test]
    fn hop_by_hop_headers_and_those_connection_names_are_dropped() {
        let sent: [(&str, &[u8]); 9] = [
            ("connection", b"keep-alive , X-Hop"),
            ("connection", b",http2-settings"),
            ("keep-alive", b"timeout=5"),
            ("proxy-connection", b"keep-alive"),
            ("te", b"trailers"),
            ("trailer", b"x"),
            ("upgrade", b"h2c"),
            ("x-hop", b"1"),
            ("accept", b"*/*"),
        ];
        assert_eq!(forwarded(&sent), [("accept".to_owned(), b"*/*".to_vec())]);
    }

    #[test]
    fn connection_may_not_remove_what_python_decides_on() {
        for name in [
            "Host",
            "cookie",
            "AUTHORIZATION",
            "Content-Length",
            "Origin",
            "Sec-Fetch-Site",
            "Sec-Fetch-Dest",
            "X-Forwarded-For",
            "x-forwarded-proto",
            "X-Real-IP",
            "Forwarded",
            "Via",
            "CF-Connecting-IP",
            "cf-ray",
            "X-Javis-Mode",
        ] {
            let value = format!("keep-alive, {name}");
            let refused = forward(&parts("GET", &[("connection", value.as_bytes())]));
            assert_eq!(refused.unwrap_err(), HeaderError::ProtectedHeader, "{name}");
        }
        let odd = forward(&parts("GET", &[("connection", b"a b\xff")]));
        assert_eq!(odd.unwrap_err(), HeaderError::MalformedConnection);
    }

    #[test]
    fn only_a_get_with_one_websocket_upgrade_is_a_websocket() {
        let upgrade: (&str, &[u8]) = ("connection", b"keep-alive, Upgrade");
        let ask =
            |method: &str, headers: &[(&str, &[u8])]| forward(&parts(method, headers)).unwrap();

        let yes = ask("GET", &[upgrade, ("upgrade", b"WebSocket")]);
        assert!(yes.websocket);
        assert_eq!(yes.headers[CONNECTION], "Upgrade");
        assert_eq!(yes.headers[UPGRADE], "WebSocket");

        for (method, headers) in [
            ("POST", vec![upgrade, ("upgrade", b"websocket" as &[u8])]),
            ("GET", vec![("upgrade", b"websocket" as &[u8])]),
            ("GET", vec![upgrade, ("upgrade", b"h2c")]),
            ("GET", vec![upgrade, ("upgrade", b"websocket, h2c")]),
            (
                "GET",
                vec![upgrade, ("upgrade", b"websocket"), ("upgrade", b"h2c")],
            ),
        ] {
            let no = ask(method, &headers);
            assert!(!no.websocket, "{method} {headers:?}");
            assert!(no.headers.is_empty(), "{method} {headers:?}");
        }
    }

    #[test]
    fn bridge_headers_of_an_answer_never_pass() {
        let mut answer = HeaderMap::new();
        for name in ["x-thinkos-plan", "x-thinkos-anything", "x-robots-tag"] {
            answer.append(name, HeaderValue::from_static("a"));
        }
        let headers = backward(&answer, false);
        assert_eq!(headers.len(), 1);
        assert!(headers.contains_key("x-robots-tag"));
    }

    #[test]
    fn cookies_of_the_earlier_answer_give_way_to_newer_ones() {
        let cookies = |values: &[&'static str]| {
            let mut headers = HeaderMap::new();
            for value in values {
                headers.append(SET_COOKIE, HeaderValue::from_static(value));
            }
            headers
        };
        let mut headers = cookies(&["a=; Max-Age=0"]);
        keep_cookies(&cookies(&["a=1; Path=/", "b=2; Path=/"]), &mut headers);
        assert_eq!(headers, cookies(&["a=; Max-Age=0", "b=2; Path=/"]));
    }

    #[test]
    fn the_peer_is_the_address_and_the_port() {
        for (address, expected) in [
            ("203.0.113.7:51234", "203.0.113.7 51234"),
            ("[::1]:51234", "::1 51234"),
        ] {
            let mut headers = HeaderMap::new();
            let key = HeaderValue::from_static("key");
            identify(&mut headers, &key, address.parse().unwrap());
            assert_eq!(headers[PEER_HEADER], expected);
            assert_eq!(headers[KEY_HEADER], "key");
        }
    }
}

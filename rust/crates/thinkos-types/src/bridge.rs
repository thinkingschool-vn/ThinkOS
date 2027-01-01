//! What the Rust server and `server/thinkos_bridge.py` say to each other. See `docs/dev/rust/dot-2-dac-ta.md`, section 2.

use std::fmt;

use serde::{Deserialize, Serialize};

pub const PROTOCOL_VERSION: u32 = 1;

/// Every header with this prefix belongs to the bridge: one sent by a caller is removed before the request goes on.
pub const HEADER_PREFIX: &str = "x-thinkos-";
pub const KEY_HEADER: &str = "x-thinkos-key";
/// The address that connected to the Rust server, as `<ip> <port>`.
pub const PEER_HEADER: &str = "x-thinkos-peer";
/// A [`SignInVerdict`] as one line of JSON.
pub const SIGN_IN_HEADER: &str = "x-thinkos-sign-in";

/// Starts each stdout line of the Python side that is an [`Announcement`]. Any other line is ordinary output.
pub const ANNOUNCEMENT_PREFIX: &str = "THINKOS-BRIDGE ";

/// The one line the Rust server writes to the stdin of the Python side.
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Hello {
    pub v: u32,
    /// 32 random bytes in hex.
    pub key: String,
    /// Where [`crate::line`] is spoken, with the same key. Missing when it is off.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub line_port: Option<u16>,
}

impl fmt::Debug for Hello {
    /// Without the key, so that it never ends up in a log.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Hello")
            .field("v", &self.v)
            .finish_non_exhaustive()
    }
}

/// What the Python side reports: first its port, then that it is ready and where its data lives.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Announcement {
    pub v: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub port: Option<u16>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub ready: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub state_dir: Option<String>,
}

/// What the Rust server found when it checked a sign-in. Python uses it only when all three digests match what it reads
/// itself, and it alone spends the code.
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SignInVerdict {
    pub v: u32,
    /// Digest of the account settings the check was made against.
    pub auth: String,
    pub password_sha256: String,
    pub code_sha256: String,
    pub password_ok: bool,
    /// The time step of the matching 6-digit code.
    pub totp_step: Option<u64>,
}

impl fmt::Debug for SignInVerdict {
    /// Without the digests: one of them is a fast hash of the password.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("SignInVerdict")
            .field("password_ok", &self.password_ok)
            .finish_non_exhaustive()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn announcements_from_python_parse() {
        let port: Announcement = serde_json::from_str(r#"{"v":1,"port":50123}"#).unwrap();
        assert_eq!((port.port, port.ready), (Some(50123), false));
        let ready: Announcement =
            serde_json::from_str(r#"{"v":1,"ready":true,"state_dir":"/data"}"#).unwrap();
        assert_eq!(
            (ready.ready, ready.state_dir.as_deref()),
            (true, Some("/data"))
        );
    }

    #[test]
    fn the_key_is_not_in_the_debug_output() {
        let hello = Hello {
            v: PROTOCOL_VERSION,
            key: "not-for-logs".into(),
            line_port: Some(1),
        };
        assert!(!format!("{hello:?}").contains("not-for-logs"));
    }

    #[test]
    fn the_digests_of_a_verdict_are_not_in_the_debug_output() {
        let verdict = SignInVerdict {
            v: 1,
            auth: "marker".into(),
            password_sha256: "marker".into(),
            code_sha256: "marker".into(),
            password_ok: true,
            totp_step: Some(1),
        };
        assert!(!format!("{verdict:?}").contains("marker"));
    }

    #[test]
    fn a_verdict_keeps_its_empty_fields() {
        let verdict = SignInVerdict {
            v: 1,
            auth: "a".into(),
            password_sha256: "b".into(),
            code_sha256: "c".into(),
            password_ok: false,
            totp_step: None,
        };
        assert_eq!(
            serde_json::to_string(&verdict).unwrap(),
            r#"{"v":1,"auth":"a","password_sha256":"b","code_sha256":"c","password_ok":false,"totp_step":null}"#
        );
    }
}

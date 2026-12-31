//! ETag, Last-Modified and the 304 rules of Starlette's `FileResponse` and `StaticFiles`.

use std::{
    fmt::Write,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use hyper::{HeaderMap, header};
use md5::{Digest, Md5};

/// What the caller already has.
#[derive(Debug, PartialEq)]
pub(super) enum Conditions {
    None,
    /// The `If-None-Match` header, never empty.
    ETags(String),
    ModifiedSince(SystemTime),
}

impl Conditions {
    /// `None` when Python may read the headers differently.
    pub fn from_headers(headers: &HeaderMap) -> Option<Self> {
        if let Some(tags) = headers.get(header::IF_NONE_MATCH) {
            let tags = tags.to_str().ok()?;
            // Python treats an empty header as a missing one.
            if !tags.is_empty() {
                return Some(Self::ETags(tags.to_owned()));
            }
        }
        let Some(date) = headers.get(header::IF_MODIFIED_SINCE) else {
            return Some(Self::None);
        };
        // Python also reads dates that are not in the usual form; those are its business.
        let date = date.to_str().ok()?;
        let since = httpdate::parse_http_date(date).ok()?;
        (httpdate::fmt_http_date(since) == date).then_some(Self::ModifiedSince(since))
    }
}

pub(super) struct Validators {
    pub etag: String,
    pub last_modified: String,
    modified: SystemTime,
}

impl Validators {
    pub fn new(modified: SystemTime, size: u64) -> Option<Self> {
        let since_epoch = modified.duration_since(UNIX_EPOCH).ok()?;
        // Python's st_mtime: a float, with the rounding that comes with it.
        let mtime = since_epoch.as_secs() as f64 + 1e-9 * f64::from(since_epoch.subsec_nanos());
        // datetime.fromtimestamp rounds to microseconds, which can reach the next second.
        let next_second = (mtime.fract() * 1e6).round_ties_even() >= 1e6;
        let seconds = mtime.trunc() as u64 + u64::from(next_second);
        let modified = UNIX_EPOCH.checked_add(Duration::from_secs(seconds))?;
        // Debug prints a float the way Python's str() does: shortest form, always with a decimal point.
        let digest = Md5::digest(format!("{mtime:?}-{size}"));
        let mut etag = String::from("\"");
        for byte in digest {
            write!(etag, "{byte:02x}").ok()?;
        }
        etag.push('"');
        Some(Self {
            etag,
            last_modified: httpdate::fmt_http_date(modified),
            modified,
        })
    }

    pub fn is_not_modified(&self, conditions: &Conditions) -> bool {
        match conditions {
            Conditions::None => false,
            Conditions::ETags(tags) => tags.split(',').any(|tag| {
                let tag = tag.trim();
                tag.strip_prefix("W/").unwrap_or(tag) == self.etag
            }),
            Conditions::ModifiedSince(since) => *since >= self.modified,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Made with Python: `md5(f"{mtime}-{size}")` and `email.utils.formatdate(mtime, usegmt=True)`.
    #[test]
    fn etag_and_date_equal_those_of_python() {
        for (seconds, nanos, size, etag, date) in [
            (
                1_767_139_200,
                0,
                782,
                "d22b0b4f350b80eccf1cc3ef04b1fd77",
                "Wed, 31 Dec 2025 00:00:00 GMT",
            ),
            (
                1_767_139_200,
                123_456_700,
                19556,
                "a5b4890564d87e377215358d4badeaec",
                "Wed, 31 Dec 2025 00:00:00 GMT",
            ),
            (
                1_767_139_200,
                999_999_900,
                5,
                "7061d5f79df6267b7acf930ebe33b4ea",
                "Wed, 31 Dec 2025 00:00:01 GMT",
            ),
            (
                1_767_139_200,
                999_999_400,
                5,
                "7bf31fc14866f9c83523fcbf69b8af11",
                "Wed, 31 Dec 2025 00:00:00 GMT",
            ),
            (
                0,
                0,
                0,
                "a10a9b3bebddaf0fc961ceee55436513",
                "Thu, 01 Jan 1970 00:00:00 GMT",
            ),
            (
                1_767_139_199,
                500_000,
                1024,
                "855ba7343ab6ee24757cec4125799612",
                "Tue, 30 Dec 2025 23:59:59 GMT",
            ),
        ] {
            let modified = UNIX_EPOCH + Duration::new(seconds, nanos);
            let validators = Validators::new(modified, size).unwrap();
            assert_eq!(validators.etag, format!("\"{etag}\""));
            assert_eq!(validators.last_modified, date);
        }
    }

    #[test]
    fn a_time_before_1970_is_left_to_python() {
        let modified = UNIX_EPOCH - Duration::from_secs(1);
        assert!(Validators::new(modified, 1).is_none());
    }

    #[test]
    fn an_empty_if_none_match_counts_as_missing() {
        let mut headers = HeaderMap::new();
        headers.insert(header::IF_NONE_MATCH, "".parse().unwrap());
        assert_eq!(Conditions::from_headers(&headers), Some(Conditions::None));
    }
}

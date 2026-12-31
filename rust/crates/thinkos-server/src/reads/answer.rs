//! From finished work to the answer the caller would have got from Python: `server/nen_phan_hoi.py` for gzip,
//! `server/routes/graph.py` for the 304.

use std::io::Write;

use bytes::Bytes;
use flate2::{Compression, write::GzEncoder};
use hyper::{
    HeaderMap, Response, StatusCode,
    header::{
        ACCEPT_ENCODING, ACCEPT_RANGES, CACHE_CONTROL, CONTENT_ENCODING, CONTENT_LENGTH,
        CONTENT_RANGE, CONTENT_TYPE, ETAG, HeaderName, HeaderValue, IF_NONE_MATCH, LAST_MODIFIED,
        VARY,
    },
    http::response,
};

use super::Answer;
use crate::{
    body::{ResponseBody, full, none},
    headers,
};

/// `MIN_SIZE` and `level` of `server/nen_phan_hoi.py`.
const MIN_GZIP: usize = 1400;
const GZIP_LEVEL: u32 = 5;
const ABOUT_THE_BODY: [HeaderName; 7] = [
    ACCEPT_RANGES,
    CONTENT_ENCODING,
    CONTENT_LENGTH,
    CONTENT_RANGE,
    CONTENT_TYPE,
    ETAG,
    LAST_MODIFIED,
];

/// What the caller said about the form of the answer. Python looks at the first header of each name only.
pub(super) struct Wishes {
    takes_gzip: bool,
    if_none_match: Option<HeaderValue>,
}

impl Wishes {
    pub fn of(request: &HeaderMap) -> Self {
        Self {
            takes_gzip: request
                .get(ACCEPT_ENCODING)
                .is_some_and(|value| contains(&value.as_bytes().to_ascii_lowercase(), b"gzip")),
            if_none_match: request.get(IF_NONE_MATCH).cloned(),
        }
    }

    fn has(&self, etag: &str) -> bool {
        self.if_none_match
            .as_ref()
            .is_some_and(|value| contains(value.as_bytes(), etag.as_bytes()))
    }
}

fn contains(text: &[u8], part: &[u8]) -> bool {
    !part.is_empty() && text.windows(part.len()).any(|window| window == part)
}

pub(super) struct Finished {
    etag: Option<String>,
    body: Content,
}

enum Content {
    NotModified,
    Plain(Bytes),
    Gzip(Bytes),
}

/// Compresses where Python would. Blocks.
pub(super) fn finish(answer: Answer, wishes: &Wishes) -> Finished {
    let (etag, body) = match answer {
        Answer::Json(body) => (None, body),
        Answer::Tagged { etag, body } => (Some(etag), body),
    };
    let body = if etag.as_ref().is_some_and(|etag| wishes.has(etag)) {
        Content::NotModified
    } else if wishes.takes_gzip && body.len() >= MIN_GZIP {
        gzip(&body).map_or(Content::Plain(body), Content::Gzip)
    } else {
        Content::Plain(body)
    };
    Finished { etag, body }
}

fn gzip(plain: &[u8]) -> Option<Bytes> {
    let mut encoder = GzEncoder::new(Vec::new(), Compression::new(GZIP_LEVEL));
    encoder.write_all(plain).ok()?;
    encoder.finish().ok().map(Bytes::from)
}

impl Finished {
    /// The answer with the headers of `plan`, except for those that describe the plan itself. `None` when the tag is no
    /// header value.
    pub fn into_response(self, plan: &response::Parts) -> Option<Response<ResponseBody>> {
        let mut headers = headers::backward(&plan.headers, false);
        for name in &ABOUT_THE_BODY {
            headers.remove(name);
        }
        if let Some(etag) = self.etag {
            headers.insert(ETAG, HeaderValue::try_from(etag).ok()?);
            headers.insert(CACHE_CONTROL, HeaderValue::from_static("no-cache"));
        }
        let (status, body) = match self.body {
            Content::NotModified => (StatusCode::NOT_MODIFIED, none()),
            Content::Plain(body) => {
                describe(&mut headers, &body);
                (StatusCode::OK, full(body))
            }
            Content::Gzip(body) => {
                describe(&mut headers, &body);
                headers.insert(CONTENT_ENCODING, HeaderValue::from_static("gzip"));
                vary_by_encoding(&mut headers);
                (StatusCode::OK, full(body))
            }
        };
        let mut response = Response::new(body);
        *response.status_mut() = status;
        *response.headers_mut() = headers;
        Some(response)
    }
}

fn describe(headers: &mut HeaderMap, body: &Bytes) {
    headers.insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
    headers.insert(CONTENT_LENGTH, HeaderValue::from(body.len()));
}

/// First in the list: what the plan already has comes from the layers around the compression, which add theirs after it.
fn vary_by_encoding(headers: &mut HeaderMap) {
    let mut names = b"Accept-Encoding".to_vec();
    for value in headers.get_all(VARY) {
        names.extend_from_slice(b", ");
        names.extend_from_slice(value.as_bytes());
    }
    // Cannot fail: it is made of header values.
    if let Ok(names) = HeaderValue::from_bytes(&names) {
        headers.insert(VARY, names);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::read::GzDecoder;
    use http_body_util::BodyExt;
    use std::io::Read;

    const TAG: &str = "\"g-1\"";

    fn wishes(headers: &[(&'static str, &'static str)]) -> Wishes {
        let mut map = HeaderMap::new();
        for (name, value) in headers {
            map.append(*name, HeaderValue::from_static(value));
        }
        Wishes::of(&map)
    }

    fn answer(
        size: usize,
        asked: &[(&'static str, &'static str)],
        plan: &[(&str, &str)],
    ) -> Response<ResponseBody> {
        let plan = plan
            .iter()
            .fold(Response::builder(), |plan, (name, value)| {
                plan.header(*name, *value)
            });
        let plan = plan.body(()).unwrap().into_parts().0;
        finish(Answer::Json(vec![b'a'; size].into()), &wishes(asked))
            .into_response(&plan)
            .unwrap()
    }

    #[test]
    fn gzip_starts_where_python_starts_it() {
        let gzip = [("accept-encoding", "br, GZIP;q=0")];
        assert!(answer(1400, &gzip, &[]).headers().contains_key(VARY));
        for (size, asked) in [
            (1399, &gzip[..]),
            (1400, &[]),
            (1400, &[("accept-encoding", "br")]),
            (
                1400,
                &[("accept-encoding", "br"), ("accept-encoding", "gzip")],
            ),
        ] {
            let answer = answer(size, asked, &[]);
            assert!(!answer.headers().contains_key(CONTENT_ENCODING));
            assert!(!answer.headers().contains_key(VARY));
            assert_eq!(answer.headers()[CONTENT_LENGTH], size.to_string());
        }
    }

    #[tokio::test]
    async fn the_compressed_body_is_the_same_text() {
        let answer = answer(5000, &[("accept-encoding", "gzip")], &[("vary", "Origin")]);
        assert_eq!(answer.headers()[VARY], "Accept-Encoding, Origin");
        assert_eq!(answer.headers()[CONTENT_ENCODING], "gzip");
        let length = answer.headers()[CONTENT_LENGTH].clone();
        let body = answer.into_body().collect().await.unwrap().to_bytes();
        assert_eq!(length, body.len().to_string());
        let mut plain = Vec::new();
        GzDecoder::new(&body[..]).read_to_end(&mut plain).unwrap();
        assert_eq!(plain, vec![b'a'; 5000]);
    }

    #[test]
    fn a_tag_the_caller_has_is_a_304() {
        let plan = Response::new(()).into_parts().0;
        for (sent, expected) in [
            (Some(TAG), 304),
            (Some("W/\"g-1\", \"x\""), 304),
            (Some("\"g-12\""), 200),
            (Some("*"), 200),
            (None, 200),
        ] {
            let sent: Vec<_> = sent.map(|tag| ("if-none-match", tag)).into_iter().collect();
            let tagged = Answer::Tagged {
                etag: TAG.into(),
                body: "{}".into(),
            };
            let answer = finish(tagged, &wishes(&sent)).into_response(&plan).unwrap();
            assert_eq!(answer.status(), expected, "{sent:?}");
            assert_eq!(answer.headers()[ETAG], TAG);
            assert_eq!(answer.headers()[CACHE_CONTROL], "no-cache");
            assert_eq!(answer.headers().contains_key(CONTENT_TYPE), expected == 200);
        }
    }

    #[test]
    fn a_tag_that_is_no_header_is_no_answer() {
        let tagged = Answer::Tagged {
            etag: "\"\n\"".into(),
            body: "{}".into(),
        };
        let plan = Response::new(()).into_parts().0;
        assert!(finish(tagged, &wishes(&[])).into_response(&plan).is_none());
    }
}

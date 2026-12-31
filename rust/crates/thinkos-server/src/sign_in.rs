//! `POST /auth/login`: checks the password here, off the Python process, and sends the finding along with the untouched
//! request. Python stays in charge. Every doubt means that no finding is sent and Python checks by itself.

use std::{
    collections::HashMap,
    fmt,
    net::IpAddr,
    sync::{Arc, Mutex, PoisonError},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use bytes::{Bytes, BytesMut};
use http_body_util::{BodyDataStream, BodyExt, Full};
use hyper::{
    Method, StatusCode,
    body::{Body, Incoming},
    header::{CONTENT_TYPE, HeaderValue},
    http::request,
};
use thinkos_config::{SettingsReader, judge};
use thinkos_types::bridge::SignInVerdict;
use tokio::{sync::Semaphore, time::timeout_at};

use crate::{
    body::{Replayed, ResponseBody},
    gate::visitor,
};

const MAX_BODY: usize = 64 * 1024;
/// A form that arrives slower than this goes on as it comes, without a check.
const READ_AHEAD_TIME: Duration = Duration::from_secs(5);
/// Longer than any code: neither side has to look at it.
const MAX_CODE: usize = 64;
/// Each holds up to `MAX_BODY` for a caller nobody knows yet.
const READ_AHEADS_AT_A_TIME: usize = 32;
/// A check is slow on purpose. More at a time would let strangers keep every core busy; on a small machine even two would.
const MOST_CHECKS_AT_A_TIME: usize = 2;
/// How long the forms of a caller go unchecked after Python said "too many attempts". Python refuses those without
/// looking at the password, so a check here would only be work a stranger can order.
const REFUSED_FOR: Duration = Duration::from_secs(60);
const MOST_REFUSED: usize = 4096;

/// Checks a password and a code against the settings, at a time in Unix seconds.
pub type Judge =
    Arc<dyn Fn(&SettingsReader, &str, &str, u64) -> Option<SignInVerdict> + Send + Sync>;

#[derive(Clone)]
pub struct SignIn {
    judge: Judge,
    slots: Arc<Semaphore>,
    read_aheads: Arc<Semaphore>,
    refused: Arc<Mutex<HashMap<IpAddr, Instant>>>,
}

impl fmt::Debug for SignIn {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("SignIn").finish_non_exhaustive()
    }
}

impl Default for SignIn {
    fn default() -> Self {
        let cores = thread::available_parallelism().map_or(1, usize::from);
        let judge = Arc::new(
            |settings: &SettingsReader, password: &str, code: &str, now| {
                judge(&*settings.snapshot().ok()?, password, code, now)
            },
        );
        Self {
            slots: Arc::new(Semaphore::new((cores / 2).clamp(1, MOST_CHECKS_AT_A_TIME))),
            ..Self::new(judge)
        }
    }
}

/// One sign-in on its way. Dropped before Python answered, it counts like "too many attempts": Python never counted it, so a
/// caller that always hangs up early could order any number of checks here.
pub struct Attempt {
    sign_in: SignIn,
    caller: IpAddr,
    counted: bool,
}

impl Attempt {
    pub fn answered(mut self, answer: StatusCode) {
        // Python counts what its sign-in route answers. Anything else, a refusal by one of the layers in front of that route
        // among them, was counted by nobody.
        self.counted = matches!(answer, StatusCode::OK | StatusCode::UNAUTHORIZED);
    }
}

impl Drop for Attempt {
    fn drop(&mut self) {
        if !self.counted {
            self.sign_in.refuse(self.caller);
        }
    }
}

pub fn is_sign_in(request: &request::Parts) -> bool {
    request.method == Method::POST && request.uri.path() == "/auth/login"
}

impl SignIn {
    pub fn new(judge: Judge) -> Self {
        Self {
            judge,
            slots: Arc::new(Semaphore::new(MOST_CHECKS_AT_A_TIME)),
            read_aheads: Arc::new(Semaphore::new(READ_AHEADS_AT_A_TIME)),
            refused: Arc::default(),
        }
    }

    /// To be held until Python has answered a sign-in of `caller`.
    pub fn attempt(&self, caller: IpAddr) -> Attempt {
        Attempt {
            sign_in: self.clone(),
            caller,
            counted: false,
        }
    }

    fn refuse(&self, caller: IpAddr) {
        let now = Instant::now();
        let mut refused = self.refused.lock().unwrap_or_else(PoisonError::into_inner);
        refused.retain(|_, since| now.duration_since(*since) < REFUSED_FOR);
        // Full: whoever is left out is checked as before, two at a time.
        if refused.len() < MOST_REFUSED {
            refused.insert(visitor(caller), now);
        }
    }

    fn is_refused(&self, caller: IpAddr) -> bool {
        let refused = self.refused.lock().unwrap_or_else(PoisonError::into_inner);
        refused
            .get(&visitor(caller))
            .is_some_and(|since| since.elapsed() < REFUSED_FOR)
    }

    /// The finding for a sign-in request, if there is one, and the body to forward: the same bytes as `body`. Fails when
    /// the caller does not finish sending.
    pub async fn examine(
        &self,
        caller: IpAddr,
        request: &request::Parts,
        body: Incoming,
        settings: &SettingsReader,
    ) -> Result<(Option<HeaderValue>, ResponseBody), hyper::Error> {
        let Some(kind) = FormKind::of(request) else {
            return Ok((None, body.boxed_unsync()));
        };
        let Ok(_place) = self.read_aheads.try_acquire() else {
            return Ok((None, body.boxed_unsync()));
        };
        if self.is_refused(caller) {
            return Ok((None, body.boxed_unsync()));
        }
        let (first, rest, complete) = read_ahead(body).await?;
        let verdict = if complete {
            self.check(kind, first.clone(), settings).await
        } else {
            None
        };
        let header = verdict
            .and_then(|verdict| serde_json::to_string(&verdict).ok())
            .and_then(|json| HeaderValue::from_str(&json).ok())
            .map(|mut header| {
                header.set_sensitive(true);
                header
            });
        Ok((header, Replayed::new(first, rest).boxed_unsync()))
    }

    async fn check(
        &self,
        kind: FormKind,
        body: Bytes,
        settings: &SettingsReader,
    ) -> Option<SignInVerdict> {
        let form = Form::parse(kind, body).await?;
        // With every slot taken Python does the check, as it would without this server.
        let slot = Arc::clone(&self.slots).try_acquire_owned().ok()?;
        let now = SystemTime::now().duration_since(UNIX_EPOCH).ok()?.as_secs();
        let (judge, settings) = (Arc::clone(&self.judge), settings.clone());
        tokio::task::spawn_blocking(move || {
            // Held by the check, not by the request: a caller that hangs up does not free the slot early.
            let _slot = slot;
            judge(&settings, &form.password, &form.code, now)
        })
        .await
        .ok()?
    }
}

/// Reads `body` up to its end, just past the limit, or until the time is up. The flag tells whether that was all of it.
///
/// Copied into one buffer: each frame on its own would keep the whole read buffer of its connection alive, however small
/// the frame is.
async fn read_ahead<B>(mut body: B) -> Result<(Bytes, B, bool), B::Error>
where
    B: Body<Data = Bytes> + Unpin,
{
    let deadline = tokio::time::Instant::now() + READ_AHEAD_TIME;
    let mut first = BytesMut::new();
    while first.len() <= MAX_BODY {
        match timeout_at(deadline, body.frame()).await {
            Ok(Some(frame)) => {
                if let Ok(chunk) = frame?.into_data() {
                    first.extend_from_slice(&chunk);
                }
            }
            Ok(None) => return Ok((first.freeze(), body, true)),
            Err(_) => break,
        }
    }
    Ok((first.freeze(), body, false))
}

#[derive(Debug, PartialEq, Eq)]
enum FormKind {
    UrlEncoded,
    Multipart { boundary: String },
}

impl FormKind {
    fn of(request: &request::Parts) -> Option<Self> {
        let mut values = request.headers.get_all(CONTENT_TYPE).iter();
        let value = values.next()?.to_str().ok()?;
        if values.next().is_some() {
            return None;
        }
        let (essence, parameters) = value.split_once(';').unwrap_or((value, ""));
        match essence.trim().to_ascii_lowercase().as_str() {
            "application/x-www-form-urlencoded" => {
                let parameters = parameters.trim().to_ascii_lowercase();
                matches!(parameters.as_str(), "" | "charset=utf-8").then_some(Self::UrlEncoded)
            }
            "multipart/form-data" => multer::parse_boundary(value)
                .ok()
                .map(|boundary| Self::Multipart { boundary }),
            _ => None,
        }
    }
}

/// The fields of the sign-in form. No `Debug`: it holds a password.
struct Form {
    password: String,
    code: String,
}

impl Form {
    /// `None` for anything that Python might read in another way.
    async fn parse(kind: FormKind, body: Bytes) -> Option<Self> {
        let fields = match kind {
            FormKind::UrlEncoded => url_encoded_fields(&body)?,
            FormKind::Multipart { boundary } => multipart_fields(body, boundary).await?,
        };
        let (mut username, mut password, mut code, mut remember) = (None, None, None, None);
        for (name, value) in fields {
            let slot = match name.as_str() {
                "username" => &mut username,
                "password" => &mut password,
                "code" => &mut code,
                "remember" => &mut remember,
                _ => return None,
            };
            if slot.replace(value).is_some() {
                return None;
            }
        }
        username?;
        let form = Self {
            password: password.filter(|password| !password.is_empty())?,
            code: code.unwrap_or_default(),
        };
        (form.code.is_ascii() && form.code.len() <= MAX_CODE).then_some(form)
    }
}

fn url_encoded_fields(body: &[u8]) -> Option<Vec<(String, String)>> {
    // Some parsers also split at ";", and raw bytes outside ASCII have no agreed meaning here.
    if !body.is_ascii() || body.contains(&b';') {
        return None;
    }
    form_urlencoded::parse(body)
        .map(|(name, value)| {
            // The replacement character stands for bytes that were not UTF-8.
            let clear = !name.contains('\u{FFFD}') && !value.contains('\u{FFFD}');
            clear.then(|| (name.into_owned(), value.into_owned()))
        })
        .collect()
}

async fn multipart_fields(body: Bytes, boundary: String) -> Option<Vec<(String, String)>> {
    let mut form = multer::Multipart::new(BodyDataStream::new(Full::new(body)), boundary);
    let mut fields = Vec::new();
    while let Some(field) = form.next_field().await.ok()? {
        if field.file_name().is_some() || field.content_type().is_some() {
            return None;
        }
        let name = field.name()?.to_owned();
        let value = String::from_utf8(field.bytes().await.ok()?.to_vec()).ok()?;
        fields.push((name, value));
    }
    Some(fields)
}

#[cfg(test)]
mod tests {
    use super::*;
    use http_body_util::StreamBody;
    use hyper::{Request, body::Frame};

    fn kind(content_type: &str) -> Option<FormKind> {
        let request = Request::post("/auth/login").header(CONTENT_TYPE, content_type);
        FormKind::of(&request.body(()).unwrap().into_parts().0)
    }

    async fn url_encoded(body: &'static [u8]) -> Option<(String, String)> {
        let form = Form::parse(FormKind::UrlEncoded, body.into()).await?;
        Some((form.password, form.code))
    }

    async fn multipart(parts: &[(&str, &[u8])]) -> Option<(String, String)> {
        let mut body = Vec::new();
        for (head, value) in parts {
            body.extend(b"--XX\r\nContent-Disposition: form-data; ");
            body.extend(head.as_bytes());
            body.extend(b"\r\n\r\n");
            body.extend(*value);
            body.extend(b"\r\n");
        }
        body.extend(b"--XX--\r\n");
        let kind = kind("multipart/form-data; boundary=XX").unwrap();
        let form = Form::parse(kind, body.into()).await?;
        Some((form.password, form.code))
    }

    fn found(password: &str, code: &str) -> Option<(String, String)> {
        Some((password.into(), code.into()))
    }

    #[test]
    fn a_refused_caller_is_remembered_with_its_whole_network() {
        let sign_in = SignIn::default();
        let address = |text: &str| text.parse::<IpAddr>().unwrap();
        let answered = |caller, status| sign_in.attempt(address(caller)).answered(status);
        for counted in [StatusCode::OK, StatusCode::UNAUTHORIZED] {
            answered("192.0.2.1", counted);
            assert!(!sign_in.is_refused(address("192.0.2.1")));
        }
        for (caller, status) in [("192.0.2.3", 403), ("192.0.2.4", 400), ("192.0.2.5", 500)] {
            answered(caller, StatusCode::from_u16(status).unwrap());
            assert!(sign_in.is_refused(address(caller)), "{status}");
        }
        answered("192.0.2.1", StatusCode::TOO_MANY_REQUESTS);
        answered("2001:db8::1", StatusCode::TOO_MANY_REQUESTS);
        assert!(sign_in.is_refused(address("192.0.2.1")));
        assert!(!sign_in.is_refused(address("192.0.2.2")));
        assert!(sign_in.is_refused(address("2001:db8::ffff:2")));
        assert!(!sign_in.is_refused(address("2001:db8:0:1::1")));
    }

    #[test]
    fn a_caller_that_hangs_up_before_the_answer_is_refused() {
        let sign_in = SignIn::default();
        let caller = IpAddr::from([192, 0, 2, 1]);
        drop(sign_in.attempt(caller));
        assert!(sign_in.is_refused(caller));
    }

    /// A read buffer that knows whether somebody still holds a piece of it.
    struct Buffer(#[expect(dead_code, reason = "counted, never read")] Arc<()>);

    impl AsRef<[u8]> for Buffer {
        fn as_ref(&self) -> &[u8] {
            b"x"
        }
    }

    #[tokio::test]
    async fn reading_ahead_keeps_no_read_buffer() {
        let alive = Arc::new(());
        let frames: Vec<_> = (0..100)
            .map(|_| Bytes::from_owner(Buffer(Arc::clone(&alive))))
            .map(|piece| Ok::<_, std::convert::Infallible>(Frame::data(piece)))
            .collect();
        let body = StreamBody::new(futures_util::stream::iter(frames));
        let (first, rest, complete) = read_ahead(body).await.unwrap();
        assert!(complete);
        assert_eq!(first.len(), 100);
        drop(rest);
        assert_eq!(Arc::strong_count(&alive), 1);
    }

    #[test]
    fn only_the_two_form_types_are_read() {
        assert_eq!(
            kind("application/x-www-form-urlencoded"),
            Some(FormKind::UrlEncoded)
        );
        assert_eq!(
            kind("Application/X-WWW-Form-Urlencoded; charset=UTF-8"),
            Some(FormKind::UrlEncoded)
        );
        assert!(kind("multipart/form-data; boundary=abc").is_some());
        for other in [
            "application/json",
            "multipart/form-data",
            "application/x-www-form-urlencoded; charset=latin1",
            "text/plain",
            "",
        ] {
            assert_eq!(kind(other), None, "{other}");
        }
    }

    #[tokio::test]
    async fn a_url_encoded_form_is_decoded() {
        assert_eq!(
            url_encoded(b"username=a&password=p%C3%A9+%2B%3B&code=123456&remember=1").await,
            found("p\u{e9} +;", "123456")
        );
        assert_eq!(url_encoded(b"username=a&password=p").await, found("p", ""));
    }

    #[tokio::test]
    async fn a_doubtful_url_encoded_form_is_left_to_python() {
        for body in [
            b"username=a&password=p&password=q" as &[u8],
            b"username=a&username=b&password=p",
            b"username=a&password=p&code=1&code=2",
            b"username=a&password=p&extra=1",
            b"username=a&password=%FF",
            b"username=a&password=p;code=1",
            b"username=a&password=\xc3\xa9",
            b"username=a&password=p&code=%D9%A1",
            b"username=a&password=",
            b"username=a",
            b"password=p",
            b"",
        ] {
            assert_eq!(url_encoded(body).await, None, "{body:?}");
        }
    }

    #[tokio::test]
    async fn a_multipart_form_is_decoded() {
        let form: [(&str, &[u8]); 3] = [
            ("name=\"username\"", b"a"),
            ("name=\"password\"", "p\u{e9} \r\n".as_bytes()),
            ("name=\"code\"", b"123456"),
        ];
        assert_eq!(multipart(&form).await, found("p\u{e9} \r\n", "123456"));
    }

    #[tokio::test]
    async fn a_doubtful_multipart_form_is_left_to_python() {
        let user: (&str, &[u8]) = ("name=\"username\"", b"a");
        let password: (&str, &[u8]) = ("name=\"password\"", b"p");
        for form in [
            vec![user],
            vec![user, password, password],
            vec![user, password, ("name=\"other\"", b"1")],
            vec![user, ("name=\"password\"", b"\xff")],
            vec![user, ("name=\"password\"; filename=\"x\"", b"p")],
            vec![
                user,
                (
                    "name=\"password\"\r\nContent-Type: text/plain; charset=latin1",
                    b"p",
                ),
            ],
        ] {
            assert_eq!(multipart(&form).await, None, "{form:?}");
        }
    }

    #[tokio::test]
    async fn a_code_too_long_for_a_code_gets_no_check() {
        let form =
            |length| Bytes::from(format!("username=a&password=b&code={}", "1".repeat(length)));
        for (length, checked) in [(MAX_CODE, true), (MAX_CODE + 1, false)] {
            let parsed = Form::parse(FormKind::UrlEncoded, form(length)).await;
            assert_eq!(parsed.is_some(), checked, "{length}");
        }
    }
}

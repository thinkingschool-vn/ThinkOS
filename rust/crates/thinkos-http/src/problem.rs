//! What went wrong, by the name of the class that httpx raises at the same place: people and Python read it.

use std::error::Error;
use std::fmt;
use std::io::{self, ErrorKind};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Problem {
    pub kind: &'static str,
    /// Without the address, which may hold a key.
    pub detail: String,
}

impl fmt::Display for Problem {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: {}", self.kind, self.detail)
    }
}

impl Error for Problem {}

impl Problem {
    pub fn new(kind: &'static str, detail: impl Into<String>) -> Self {
        Self {
            kind,
            detail: detail.into(),
        }
    }

    /// For the places where only an I/O error can travel.
    pub(crate) fn into_io(self) -> io::Error {
        io::Error::new(ErrorKind::TimedOut, self)
    }

    /// An I/O error before the connection stands.
    pub(crate) fn of_connect(error: &io::Error) -> Self {
        inside(error).unwrap_or_else(|| Self::new("ConnectError", root_cause(error)))
    }

    /// By a name that the place of the failure decides.
    pub(crate) fn named(kind: &'static str, error: &(dyn Error + 'static)) -> Self {
        Self::new(kind, root_cause(error))
    }

    /// Looks through the causes for the one that has a name.
    pub(crate) fn of(error: &(dyn Error + 'static)) -> Self {
        let mut cause = Some(error);
        while let Some(current) = cause {
            if let Some(found) = known(current) {
                return found;
            }
            cause = current.source();
        }
        Self::new("ReadError", root_cause(error))
    }
}

fn known(cause: &(dyn Error + 'static)) -> Option<Problem> {
    if let Some(problem) = cause.downcast_ref::<Problem>() {
        return Some(problem.clone());
    }
    if let Some(hyper) = cause.downcast_ref::<hyper::Error>() {
        if hyper.is_incomplete_message() || hyper.is_canceled() {
            return Some(Problem::new(
                "RemoteProtocolError",
                "Server disconnected without sending a response.",
            ));
        }
        if hyper.is_parse() {
            return Some(Problem::new("RemoteProtocolError", root_cause(hyper)));
        }
    }
    let io = cause.downcast_ref::<io::Error>()?;
    Some(inside(io).unwrap_or_else(|| match io.kind() {
        ErrorKind::UnexpectedEof => Problem::new(
            "RemoteProtocolError",
            "peer closed connection without sending complete message body",
        ),
        ErrorKind::InvalidInput | ErrorKind::InvalidData => {
            Problem::new("RemoteProtocolError", root_cause(io))
        }
        _ => Problem::new("ReadError", root_cause(io)),
    }))
}

fn inside(error: &io::Error) -> Option<Problem> {
    error.get_ref()?.downcast_ref::<Problem>().cloned()
}

/// The innermost message. The outer ones may hold the address.
fn root_cause(error: &(dyn Error + 'static)) -> String {
    let mut cause = error;
    while let Some(deeper) = cause.source() {
        cause = deeper;
    }
    cause.to_string()
}

//! Telling a plan from an answer, and reading it.

use std::time::Duration;

use bytes::Bytes;
use http_body_util::{BodyExt, Limited};
use hyper::{
    HeaderMap, StatusCode,
    body::Body,
    header::{CONTENT_ENCODING, CONTENT_TYPE},
    http::response,
};
use thinkos_types::plan::{PLAN_CONTENT_TYPE, PLAN_HEADER, Plan};
use tokio::time::timeout;

use super::{Failure, Kind};

/// Far more than the folders of every brain need.
const MAX_PLAN: usize = 256 * 1024;
/// Python sends a plan in one piece, right after its head.
const PLAN_TIME: Duration = Duration::from_secs(2);

/// What Python sent to a request that asked for a plan.
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Offer {
    /// An answer for the caller.
    Answer,
    /// The plan that was asked for.
    Plan,
    /// A plan nobody asked for. It must not reach the caller.
    Foreign,
}

impl Offer {
    pub fn of(kind: Kind, answer: &response::Parts) -> Self {
        if !is_plan(&answer.headers) {
            return Self::Answer;
        }
        let mut names = answer.headers.get_all(PLAN_HEADER).iter();
        let named = names.next().is_some_and(|name| name == kind.name()) && names.next().is_none();
        let asked_for = named
            && answer.status == StatusCode::OK
            && has_plan_type(&answer.headers)
            && !answer.headers.contains_key(CONTENT_ENCODING);
        if asked_for { Self::Plan } else { Self::Foreign }
    }
}

/// Either header is enough: half a plan is not for the caller either.
pub(crate) fn is_plan(headers: &HeaderMap) -> bool {
    headers.contains_key(PLAN_HEADER) || has_plan_type(headers)
}

fn has_plan_type(headers: &HeaderMap) -> bool {
    headers.get_all(CONTENT_TYPE).iter().any(|value| {
        let essence = value.as_bytes().split(|byte| *byte == b';').next();
        essence.is_some_and(|essence| {
            essence
                .trim_ascii()
                .eq_ignore_ascii_case(PLAN_CONTENT_TYPE.as_bytes())
        })
    })
}

pub(super) async fn read<B>(kind: Kind, body: B) -> Result<Plan, Failure>
where
    B: Body<Data = Bytes>,
    B::Error: Into<Box<dyn std::error::Error + Send + Sync>>,
{
    let json = timeout(PLAN_TIME, Limited::new(body, MAX_PLAN).collect())
        .await
        .map_err(|_| Failure::LatePlan)?
        .map_err(|_| Failure::BrokenPlan)?
        .to_bytes();
    serde_json::from_slice(&json)
        .ok()
        .filter(|plan| kind.fits(plan))
        .ok_or(Failure::InvalidPlan)
}

#[cfg(test)]
mod tests {
    use super::*;
    use hyper::Response;

    fn offer(status: u16, headers: &[(&str, &str)]) -> Offer {
        let answer = headers.iter().fold(
            Response::builder().status(status),
            |answer, (name, value)| answer.header(*name, *value),
        );
        Offer::of(Kind::Graph, &answer.body(()).unwrap().into_parts().0)
    }

    #[test]
    fn only_the_plan_that_was_asked_for_is_taken() {
        let kind = ("x-thinkos-plan", "graph");
        let content = ("content-type", PLAN_CONTENT_TYPE);
        assert_eq!(offer(200, &[kind, content]), Offer::Plan);
        assert_eq!(
            offer(200, &[("content-type", "application/json")]),
            Offer::Answer
        );
        for (status, headers) in [
            (200, vec![kind]),
            (200, vec![content]),
            (200, vec![kind, ("content-type", "application/json")]),
            (200, vec![("x-thinkos-plan", "sessions.list"), content]),
            (200, vec![kind, kind, content]),
            (200, vec![kind, content, ("content-encoding", "gzip")]),
            (201, vec![kind, content]),
            (404, vec![kind, content]),
        ] {
            assert_eq!(offer(status, &headers), Offer::Foreign, "{headers:?}");
        }
    }
}

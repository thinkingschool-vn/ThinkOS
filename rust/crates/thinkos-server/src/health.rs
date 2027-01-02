use hyper::{
    Method, Response,
    header::{CONNECTION, CONTENT_TYPE, HeaderName, HeaderValue},
    http::request,
};
use serde_json::json;

use crate::{
    body::{ResponseBody, full},
    static_files::ROBOTS_TAG,
};

/// Answers `GET /healthz`: this server is alive, and `ready` tells whether Python is too. `None` for any other request.
/// The connection ends with it: nobody can keep one by asking again and again.
pub fn answer(request: &request::Parts, ready: bool) -> Option<Response<ResponseBody>> {
    if request.uri.path() != "/healthz" || !matches!(request.method, Method::GET | Method::HEAD) {
        return None;
    }
    let health = json!({"status": "ok", "ready": ready});
    let mut response = Response::new(full(health.to_string()));
    let headers = response.headers_mut();
    headers.insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
    headers.insert(CONNECTION, HeaderValue::from_static("close"));
    headers.insert(
        HeaderName::from_static("x-robots-tag"),
        HeaderValue::from_static(ROBOTS_TAG),
    );
    Some(response)
}

#[cfg(test)]
mod tests {
    use super::*;
    use http_body_util::BodyExt;
    use hyper::{Request, StatusCode};
    use serde_json::Value;

    fn get(path: &str) -> Option<Response<ResponseBody>> {
        answer(&Request::get(path).body(()).unwrap().into_parts().0, false)
    }

    #[tokio::test]
    async fn healthz_tells_that_python_is_not_ready() {
        let response = get("/healthz").unwrap();
        assert_eq!(response.status(), StatusCode::OK);
        assert_eq!(response.headers()[CONTENT_TYPE], "application/json");
        assert_eq!(response.headers()["x-robots-tag"], ROBOTS_TAG);
        let body = response.into_body().collect().await.unwrap().to_bytes();
        assert_eq!(
            serde_json::from_slice::<Value>(&body).unwrap(),
            json!({"status": "ok", "ready": false})
        );
    }

    #[test]
    fn other_paths_are_not_answered_here() {
        assert!(get("/").is_none());
        assert!(get("/healthz/").is_none());
    }
}

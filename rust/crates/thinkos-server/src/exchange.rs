//! One request of a connection, from its arrival to the head of its answer.

use std::{convert::Infallible, future::Future, net::SocketAddr, pin::Pin, sync::Arc};

use hyper::{Method, Request, Response, body::Incoming};
use tokio::{
    sync::oneshot,
    time::{Duration, Instant, sleep_until},
};

use crate::{
    App,
    body::{Arrived, ResponseBody, Upload},
    caller::Line,
    refusal::Refusal,
};

/// What is known about a request apart from its bytes.
pub struct Call {
    /// The address at the other end of the socket.
    pub peer: SocketAddr,
    /// It came on a connection that is kept for questions about the health of the server.
    pub only_health: bool,
    pub line: Arc<Line>,
}

type Answer = Result<Response<ResponseBody>, Infallible>;

/// Answers a request. Dropping the future, which happens when the caller hangs up, ends the request to Python too. One that
/// changes something first gets the time to reach Python: hyper notices the end of the connection before the request has
/// even started, and a page that closes sends its last words this way.
pub fn answer(
    app: App,
    call: Call,
    request: Request<Incoming>,
) -> Pin<Box<dyn Future<Output = Answer> + Send>> {
    let arrived = Arrived::default();
    let request = request.map(|body| Upload::new(body, &call.line, Arc::clone(&arrived)));
    if matches!(
        *request.method(),
        Method::GET | Method::HEAD | Method::OPTIONS
    ) {
        return Box::pin(app.answer(call, request));
    }
    let (here, gone) = oneshot::channel::<Infallible>();
    let given_up = given_up(gone, arrived, app.room().limits().delivery);
    let task = tokio::spawn(async move {
        tokio::select! {
            answer = app.answer(call, request) => Some(answer),
            () = given_up => None,
        }
    });
    Box::pin(async move {
        let _here = here;
        match task.await {
            Ok(Some(answer)) => answer,
            _ => Ok(Refusal::BadGateway("its request failed here".into()).into_response(false)),
        }
    })
}

async fn given_up(gone: oneshot::Receiver<Infallible>, arrived: Arrived, delivery: Duration) {
    // An error, which means that the other end was dropped.
    let _ = gone.await;
    let since = arrived.get().copied().unwrap_or_else(Instant::now);
    sleep_until(since + delivery).await;
}

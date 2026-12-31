//! The static files module alone behind a loopback port, for `tests/contract/test_static_parity.py`.
//!
//!     static_parity <app root> <password|open>
//!
//! Prints its port. A request the module leaves to Python gets status 599. Ends when stdin closes.

use std::{env, error::Error, io, path::Path};

use axum::{
    Router,
    body::Body,
    extract::Request,
    http::StatusCode,
    response::{IntoResponse, Response},
};
use thinkos_server::static_files::StaticFiles;
use tokio::net::TcpListener;

const LEFT_TO_PYTHON: u16 = 599;

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let mut arguments = env::args().skip(1);
    let (Some(root), Some(mode)) = (arguments.next(), arguments.next()) else {
        return Err("usage: static_parity <app root> <password|open>".into());
    };
    let password_set = mode == "password";
    let files = StaticFiles::new(Path::new(&root));
    let app = Router::new().fallback(move |request: Request| {
        let files = files.clone();
        async move { answer(&files, request, password_set).await }
    });
    let listener = TcpListener::bind(("127.0.0.1", 0)).await?;
    println!("{}", listener.local_addr()?.port());
    tokio::select! {
        result = axum::serve(listener, app) => result?,
        _ = tokio::task::spawn_blocking(|| io::copy(&mut io::stdin(), &mut io::sink())) => {}
    }
    Ok(())
}

async fn answer(files: &StaticFiles, request: Request<Body>, password_set: bool) -> Response {
    let (parts, _body) = request.into_parts();
    match files.answer(&parts, move || password_set).await {
        Some(response) => response.map(Body::new),
        None => StatusCode::from_u16(LEFT_TO_PYTHON)
            .unwrap_or(StatusCode::NOT_IMPLEMENTED)
            .into_response(),
    }
}

//! A server behind a URL: Streamable HTTP. `McpHttpSession` of `mcp_client.py`.

mod answer;
mod exchange;

use std::{collections::HashMap, future, sync::Arc, time::Duration};

use reqwest::{Client, redirect::Policy};
use thinkos_types::line::{McpAnswer, Net};
use tokio::{
    task::{AbortHandle, Id, JoinError, JoinSet},
    time::timeout,
};

use crate::{
    protocol::Problem,
    serve::{Answers, Call, Session, answer, outcome_of, too_slow},
};
use answer::problem_of;
use exchange::{Exchange, Shared};

const CONNECT_LIMIT: Duration = Duration::from_secs(10);
/// As long as httpx keeps one. A server that closes it first would cost a tool call that cannot be repeated.
const IDLE_LIMIT: Duration = Duration::from_secs(5);
/// For a whole request, however alive the server looks. Python has no such limit; its end of the line waits longer.
const WHOLE_LIMIT: Duration = Duration::from_secs(3600);
const HTTP_ERROR: &str = "McpHttpError";

pub(crate) struct Http {
    net: Net,
    client: Option<Client>,
    shared: Arc<Shared>,
    running: JoinSet<McpAnswer>,
    /// The request of each task that runs.
    requests: HashMap<Id, (u64, AbortHandle)>,
}

impl Session for Http {
    type News = Result<(Id, McpAnswer), JoinError>;

    async fn next(&mut self) -> Self::News {
        match self.running.join_next_with_id().await {
            Some(ended) => ended,
            None => future::pending().await,
        }
    }

    async fn take(&mut self, news: Self::News, out: &mut Answers) {
        match news {
            Ok((task, answer)) => {
                self.requests.remove(&task);
                out.push_back(answer);
            }
            // Not one that was cancelled: that one is no longer in the map.
            Err(error) => {
                if let Some((id, _)) = self.requests.remove(&error.id()) {
                    tracing::error!("a request to an MCP server failed unexpectedly");
                    let problem = Problem::failed("RuntimeError", "lỗi bên trong ThinkOS");
                    out.push_back(answer(id, outcome_of(Err(problem), true)));
                }
            }
        }
    }

    async fn ask(&mut self, call: Call, out: &mut Answers) {
        let client = match self.client() {
            Ok(client) => client,
            Err(problem) => {
                out.push_back(answer(call.id, outcome_of(Err(problem), false)));
                return;
            }
        };
        let id = call.id;
        let task = self
            .running
            .spawn(carry_out(client, Arc::clone(&self.shared), call));
        self.requests.insert(task.id(), (id, task));
    }

    /// The server sees the caller hang up, as with httpx.
    fn cancel(&mut self, id: u64) {
        let found = self
            .requests
            .iter()
            .find(|(_, (request, _))| *request == id);
        if let Some(task) = found.map(|(task, _)| *task)
            && let Some((_, running)) = self.requests.remove(&task)
        {
            running.abort();
        }
    }

    async fn close(&mut self) {
        self.running.shutdown().await;
    }
}

impl Http {
    pub(crate) fn new(url: String, headers: Vec<(String, String)>, net: Net) -> Self {
        Self {
            net,
            client: None,
            shared: Arc::new(Shared::new(url, headers)),
            running: JoinSet::new(),
            requests: HashMap::new(),
        }
    }

    fn client(&mut self) -> Result<Client, Problem> {
        if let Some(client) = &self.client {
            return Ok(client.clone());
        }
        let client = thinkos_http::reqwest_builder(&self.net)
            .map_err(|problem| Problem::failed(problem.kind, problem.detail))?
            .connect_timeout(CONNECT_LIMIT)
            .pool_idle_timeout(IDLE_LIMIT)
            .redirect(Policy::none())
            // As httpx does: a load balancer may find the machine of a session by its cookie.
            .cookie_store(true)
            .http1_only()
            .build()
            .map_err(problem_of)?;
        Ok(self.client.insert(client).clone())
    }
}

async fn carry_out(client: Client, shared: Arc<Shared>, call: Call) -> McpAnswer {
    let mut sent = false;
    let exchange = Exchange {
        client,
        shared,
        extra: call.headers,
        silence: call.limit,
    };
    let work = async {
        match call.what.message() {
            Some((method, params)) => exchange.ask(method, params, &mut sent).await,
            None => exchange.handshake(&mut sent).await,
        }
    };
    let result = timeout(WHOLE_LIMIT, work)
        .await
        .unwrap_or_else(|_| Err(too_slow("ReadTimeout", WHOLE_LIMIT)));
    answer(call.id, outcome_of(result, sent))
}

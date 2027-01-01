use std::{collections::VecDeque, time::Duration};

use serde_json::{Value, json};
use thinkos_types::line::{
    McpAnswer, McpAsk, McpFrame, McpJob, McpOutcome, McpRequest, ProcessJob,
};
use tokio::sync::mpsc;

use crate::{http::Http, permission::judge, protocol::Problem, stdio::Stdio};

/// Failures after which the pool of Python sends the call again, because nothing was sent.
const SAFE_TO_REPEAT: [&str; 3] = ["ConnectError", "ConnectTimeout", "ConnectionError"];

/// Answers that Python has not taken yet.
pub(crate) type Answers = VecDeque<McpAnswer>;

/// One MCP session for Python. Its requests run side by side. It lasts until `frames` or `answers` closes; what still
/// runs is given up then, and every process of the session is gone when this returns.
pub async fn serve(
    job: McpJob,
    frames: mpsc::Receiver<McpFrame>,
    answers: mpsc::Sender<McpAnswer>,
) {
    match job {
        McpJob::Stdio {
            label: _,
            program,
            args,
            env,
            cwd,
        } => {
            let job = ProcessJob {
                program,
                args,
                env,
                cwd,
            };
            run(Stdio::new(job), frames, answers).await;
        }
        McpJob::Http {
            label: _,
            url,
            headers,
            net,
        } => run(Http::new(url, headers, net), frames, answers).await,
    }
}

/// A transport. Only `next` may be dropped while it waits.
pub(crate) trait Session: Send {
    type News: Send;

    /// Waits for the other side.
    fn next(&mut self) -> impl Future<Output = Self::News> + Send;
    fn take(&mut self, news: Self::News, out: &mut Answers) -> impl Future<Output = ()> + Send;
    /// Sends the request, or keeps it until the session is open.
    fn ask(&mut self, call: Call, out: &mut Answers) -> impl Future<Output = ()> + Send;
    /// Nobody waits for this request any more.
    fn cancel(&mut self, id: u64);
    fn close(&mut self) -> impl Future<Output = ()> + Send;
}

/// A request that passed the last check.
pub(crate) struct Call {
    pub(crate) id: u64,
    pub(crate) what: What,
    pub(crate) limit: Duration,
    /// Replace headers of the same name.
    pub(crate) headers: Vec<(String, String)>,
}

pub(crate) enum What {
    Initialize,
    ListTools,
    /// The `params` of `tools/call`.
    CallTool(Value),
}

impl What {
    /// `None` for the handshake, which is more than one message.
    pub(crate) fn message(&self) -> Option<(&'static str, Option<&Value>)> {
        match self {
            Self::Initialize => None,
            Self::ListTools => Some(("tools/list", None)),
            Self::CallTool(params) => Some(("tools/call", Some(params))),
        }
    }
}

async fn run<S: Session>(
    mut session: S,
    mut frames: mpsc::Receiver<McpFrame>,
    answers: mpsc::Sender<McpAnswer>,
) {
    enum News<N> {
        Frame(McpFrame),
        Session(N),
    }
    let mut out = Answers::new();
    loop {
        // Frames first: a request and its end that came together must not be sent.
        let news = tokio::select! {
            biased;
            frame = frames.recv() => match frame {
                Some(frame) => News::Frame(frame),
                None => break,
            },
            place = answers.reserve(), if !out.is_empty() => {
                let (Ok(place), Some(answer)) = (place, out.pop_front()) else { break };
                place.send(answer);
                continue;
            }
            () = answers.closed(), if out.is_empty() => break,
            news = session.next() => News::Session(news),
        };
        match news {
            News::Session(news) => session.take(news, &mut out).await,
            News::Frame(McpFrame::Cancel { id }) => session.cancel(id),
            News::Frame(McpFrame::Unfit(answer)) => out.push_back(answer),
            News::Frame(McpFrame::Ask(request)) => {
                let id = request.id;
                match check(*request) {
                    Ok(call) => session.ask(call, &mut out).await,
                    Err(why) => out.push_back(answer(id, McpOutcome::Denied { why })),
                }
            }
        }
    }
    session.close().await;
}

/// Before anything else, so that a refused call does not even start the server.
fn check(request: McpRequest) -> Result<Call, String> {
    let what = match request.ask {
        McpAsk::Initialize => What::Initialize,
        McpAsk::ListTools => What::ListTools,
        McpAsk::CallTool { tool, args, gate } => {
            if let Some(gate) = gate {
                judge(&gate, &tool, &args)?;
            }
            let args = if args.is_null() { json!({}) } else { args };
            What::CallTool(json!({"name": tool, "arguments": args}))
        }
    };
    Ok(Call {
        id: request.id,
        what,
        limit: Duration::from_millis(request.timeout_ms),
        headers: request.headers,
    })
}

pub(crate) fn answer(id: u64, outcome: McpOutcome) -> McpAnswer {
    McpAnswer {
        id,
        tools_changed: false,
        outcome,
    }
}

/// `sent`: the request may have arrived. Then it must not carry a name that makes the pool send it again.
pub(crate) fn outcome_of(result: Result<Value, Problem>, sent: bool) -> McpOutcome {
    match result {
        Ok(result) => McpOutcome::Ok { result },
        Err(Problem::Rpc(error)) => McpOutcome::RpcError { error },
        Err(Problem::Failed { kind, message }) => {
            let repeats = sent && SAFE_TO_REPEAT.contains(&kind);
            McpOutcome::Failed {
                kind: if repeats { "RuntimeError" } else { kind }.to_owned(),
                message,
                sent,
            }
        }
    }
}

pub(crate) fn too_slow(kind: &'static str, limit: Duration) -> Problem {
    let seconds = limit.as_secs_f64();
    Problem::failed(kind, format!("tool không phản hồi sau {seconds}s"))
}

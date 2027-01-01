//! A server that is a program of ours: one JSON message per line on its pipes. `McpStdioSession` of `mcp_client.py`.

use std::{collections::BTreeMap, future, io, mem, time::Duration};

use serde_json::Value;
use thinkos_types::line::{McpOutcome, ProcessJob, SESSION_ENDED};
use tokio::{
    task::JoinSet,
    time::{Instant, sleep_until},
};

use crate::{
    json::{self, Unreadable},
    lines::{Line, MAX_LINE},
    pipes::{Moved, Pipes},
    protocol::{INITIALIZE, INITIALIZED, Problem, UNSURE, answered, hello, message, outcome},
    serve::{Answers, Call, Session, What, answer, outcome_of, too_slow},
    stderr::StderrTail,
};

pub(crate) struct Stdio {
    job: ProcessJob,
    state: State,
    next_id: u64,
    stderr: StderrTail,
    /// The server announced other tools since the last list.
    tools_changed: bool,
    /// Requests that came before the end of the handshake.
    held: Vec<(Call, Instant)>,
    /// Requests on their way or at the server, by the id they have there.
    asked: BTreeMap<u64, Asked>,
    /// Programs that are being ended, while the answers that say why go out.
    endings: JoinSet<()>,
}

enum State {
    /// Not started, or the handshake failed: the next request starts the program.
    Off,
    Greeting {
        pipes: Box<Pipes>,
        id: u64,
        /// When the last of those who wait for it gives up.
        until: Instant,
    },
    Ready {
        pipes: Box<Pipes>,
        /// What the server made of `initialize`. An error there does not end the session, as in Python.
        hello: McpOutcome,
    },
    /// The program left by itself. Why, as far as stderr says.
    Ended(String),
}

struct Asked {
    request: u64,
    limit: Duration,
    deadline: Instant,
}

pub(crate) enum News {
    Moved(Moved),
    /// A time limit passed.
    Late,
}

impl Session for Stdio {
    type News = News;

    async fn next(&mut self) -> News {
        let deadline = self.first_deadline();
        let waited_for = !self.asked.is_empty() || !self.held.is_empty();
        let (State::Greeting { pipes, .. } | State::Ready { pipes, .. }) = &mut self.state else {
            return future::pending().await;
        };
        let late = async {
            match deadline {
                Some(deadline) => sleep_until(deadline).await,
                None => future::pending().await,
            }
        };
        tokio::select! {
            moved = pipes.next(waited_for) => News::Moved(moved),
            () = late => News::Late,
        }
    }

    async fn take(&mut self, news: News, out: &mut Answers) {
        match news {
            News::Late => self.give_up_late(out).await,
            News::Moved(Moved::Closed) => {
                if let Some(Line::Text(raw)) = self.pipes().and_then(Pipes::rest) {
                    self.hear(&raw, out);
                }
                self.program_left(out).await;
            }
            News::Moved(Moved::Out(count)) => {
                if let Some(pipes) = self.pipes() {
                    pipes.wrote(count);
                }
            }
            News::Moved(Moved::In(count)) => {
                let lines = self.pipes().map(|pipes| pipes.read(count));
                for line in lines.unwrap_or_default() {
                    match line {
                        Line::Text(raw) => self.hear(&raw, out),
                        Line::TooLong => self.line_too_long(out),
                    }
                }
            }
        }
    }

    async fn ask(&mut self, call: Call, out: &mut Answers) {
        if let State::Ready { pipes, .. } = &mut self.state
            && pipes.has_exited()
        {
            self.program_left(out).await;
        }
        let deadline = Instant::now() + call.limit;
        if matches!(self.state, State::Off) {
            // Two of the same program could get in each other's way.
            self.ended().await;
        }
        match &mut self.state {
            State::Ready { .. } => self.send(call, deadline, out),
            State::Ended(why) => {
                let gone = Problem::failed("ConnectionError", format!("process chết ({why})"));
                out.push_back(answer(call.id, outcome_of(Err(gone), false)));
            }
            State::Greeting { until, .. } => {
                *until = deadline.max(*until);
                self.held.push((call, deadline));
            }
            State::Off => match self.start(deadline) {
                Ok(()) => self.held.push((call, deadline)),
                Err(error) => {
                    out.push_back(answer(
                        call.id,
                        outcome_of(Err(cannot_start(&error)), false),
                    ));
                }
            },
        }
    }

    /// A call that the server has is left alone; its answer is passed over.
    fn cancel(&mut self, id: u64) {
        self.held.retain(|(call, _)| call.id != id);
        let Some((&number, _)) = self.asked.iter().find(|(_, asked)| asked.request == id) else {
            return;
        };
        self.asked.remove(&number);
        if let Some(pipes) = self.pipes() {
            pipes.withdraw(number);
        }
    }

    async fn close(&mut self) {
        self.end();
        self.ended().await;
    }
}

impl Stdio {
    pub(crate) fn new(job: ProcessJob) -> Self {
        Self {
            job,
            state: State::Off,
            next_id: 0,
            stderr: StderrTail::default(),
            tools_changed: false,
            held: Vec::new(),
            asked: BTreeMap::new(),
            endings: JoinSet::new(),
        }
    }

    /// Ends the program without waiting for it.
    fn end(&mut self) {
        let state = mem::replace(&mut self.state, State::Off);
        if let State::Greeting { pipes, .. } | State::Ready { pipes, .. } = state {
            self.endings.spawn(pipes.end());
        }
    }

    async fn ended(&mut self) {
        while self.endings.join_next().await.is_some() {}
    }

    fn pipes(&mut self) -> Option<&mut Pipes> {
        match &mut self.state {
            State::Greeting { pipes, .. } | State::Ready { pipes, .. } => Some(pipes),
            State::Off | State::Ended(_) => None,
        }
    }

    fn first_deadline(&self) -> Option<Instant> {
        let held = self.held.iter().map(|(_, deadline)| *deadline);
        let asked = self.asked.values().map(|asked| asked.deadline);
        let greeting = match &self.state {
            State::Greeting { until, .. } => Some(*until),
            _ => None,
        };
        held.chain(asked).chain(greeting).min()
    }

    fn start(&mut self, until: Instant) -> io::Result<()> {
        self.stderr = StderrTail::default();
        let mut pipes = Box::new(Pipes::start(&self.job, &self.stderr)?);
        self.next_id += 1;
        let id = self.next_id;
        pipes.push(Some(id), message(INITIALIZE, Some(id), Some(&hello())));
        self.state = State::Greeting { pipes, id, until };
        Ok(())
    }

    fn send(&mut self, call: Call, deadline: Instant, out: &mut Answers) {
        let State::Ready { pipes, hello } = &mut self.state else {
            return;
        };
        let Some((method, params)) = call.what.message() else {
            let hello = hello.clone();
            return self.say(call.id, hello, out);
        };
        self.next_id += 1;
        let id = self.next_id;
        pipes.push(Some(id), message(method, Some(id), params));
        if matches!(call.what, What::ListTools) {
            self.tools_changed = false;
        }
        let asked = Asked {
            request: call.id,
            limit: call.limit,
            deadline,
        };
        self.asked.insert(id, asked);
    }

    fn say(&self, id: u64, outcome: McpOutcome, out: &mut Answers) {
        let mut answer = answer(id, outcome);
        answer.tools_changed = self.tools_changed;
        out.push_back(answer);
    }

    /// Notes, requests of the server and lines that are no message are passed over.
    fn hear(&mut self, raw: &[u8], out: &mut Answers) {
        let text = String::from_utf8_lossy(raw);
        let (id, answer) = match json::parse(text.trim()) {
            Ok(message) => {
                if message.get("method").and_then(Value::as_str)
                    == Some("notifications/tools/list_changed")
                {
                    self.tools_changed = true;
                }
                let Some(id) = answered(&message) else { return };
                (id, outcome(message))
            }
            Err(Unreadable::NotJson) => return,
            Err(why) => {
                let Some(id) = json::answered(text.trim()) else {
                    return;
                };
                (id, Err(Problem::unreadable(why)))
            }
        };
        if matches!(self.state, State::Greeting { id: greeting, .. } if greeting == id) {
            match answer {
                Err(problem @ Problem::Failed { .. }) => self.greeting_failed(problem, out),
                answer => self.greeted(outcome_of(answer, true), out),
            }
        } else if let Some(asked) = self.asked.remove(&id) {
            self.say(asked.request, outcome_of(answer, true), out);
        }
    }

    fn greeted(&mut self, hello: McpOutcome, out: &mut Answers) {
        let State::Greeting { mut pipes, .. } = mem::replace(&mut self.state, State::Off) else {
            return;
        };
        self.next_id += 1;
        pipes.push(None, message(INITIALIZED, None, None));
        self.state = State::Ready { pipes, hello };
        for (call, deadline) in mem::take(&mut self.held) {
            self.send(call, deadline, out);
        }
    }

    /// The program is ended. Of those who wait, only the greeting itself was sent.
    fn greeting_failed(&mut self, problem: Problem, out: &mut Answers) {
        self.end();
        for (call, _) in mem::take(&mut self.held) {
            let sent = matches!(call.what, What::Initialize);
            self.say(call.id, outcome_of(Err(problem.clone()), sent), out);
        }
    }

    /// Nobody can tell whose answer it was.
    fn line_too_long(&mut self, out: &mut Answers) {
        let text = format!("a line of the server is longer than {MAX_LINE} bytes ({UNSURE})");
        let problem = Problem::failed("ValueError", text);
        if matches!(self.state, State::Greeting { .. }) {
            return self.greeting_failed(problem, out);
        }
        let numbers: Vec<u64> = self.asked.keys().copied().collect();
        for number in numbers {
            self.fail(number, |_| problem.clone(), out);
        }
    }

    /// Fails one request. `why` is told whether the server may have it; if not, it never gets it.
    fn fail(&mut self, number: u64, why: impl FnOnce(bool) -> Problem, out: &mut Answers) {
        let sent = !self.pipes().is_some_and(|pipes| pipes.withdraw(number));
        if let Some(asked) = self.asked.remove(&number) {
            self.say(asked.request, outcome_of(Err(why(sent)), sent), out);
        }
    }

    async fn give_up_late(&mut self, out: &mut Answers) {
        let now = Instant::now();
        let (late, held): (Vec<_>, Vec<_>) = mem::take(&mut self.held)
            .into_iter()
            .partition(|(_, deadline)| *deadline <= now);
        self.held = held;
        for (call, _) in late {
            let sent = matches!(call.what, What::Initialize);
            let slow = too_slow("TimeoutError", call.limit);
            self.say(call.id, outcome_of(Err(slow), sent), out);
        }
        let late = self.asked.iter().filter(|(_, asked)| asked.deadline <= now);
        let late: Vec<(u64, Duration)> = late.map(|(id, asked)| (*id, asked.limit)).collect();
        for (number, limit) in late {
            self.fail(number, |_| too_slow("TimeoutError", limit), out);
        }
        // A program that did not answer the greeting in time is not asked a second time.
        if matches!(self.state, State::Greeting { until, .. } if until <= now) {
            self.end();
        }
    }

    async fn program_left(&mut self, out: &mut Answers) {
        // Its last line may have been a greeting that failed.
        let Some(pipes) = self.pipes() else { return };
        pipes.last_words().await;
        let why = self.stderr.text();
        let closed = Problem::failed(
            "RuntimeError",
            format!(
                "process đóng stdout ({})",
                why.as_deref().unwrap_or("exit?")
            ),
        );
        if matches!(self.state, State::Greeting { .. }) {
            return self.greeting_failed(closed, out);
        }
        let why = why.unwrap_or_else(|| "không rõ lý do".to_owned());
        let gone = Problem::failed("ConnectionError", format!("process chết ({why})"));
        let numbers: Vec<u64> = self.asked.keys().copied().collect();
        for number in numbers {
            let (closed, gone) = (closed.clone(), gone.clone());
            self.fail(number, |sent| if sent { closed } else { gone }, out);
        }
        self.say(SESSION_ENDED, outcome_of(Err(gone), false), out);
        self.end();
        self.state = State::Ended(why);
    }
}

fn cannot_start(error: &io::Error) -> Problem {
    let kind = match error.kind() {
        io::ErrorKind::NotFound => "FileNotFoundError",
        io::ErrorKind::PermissionDenied => "PermissionError",
        _ => "OSError",
    };
    Problem::failed(kind, error.to_string())
}

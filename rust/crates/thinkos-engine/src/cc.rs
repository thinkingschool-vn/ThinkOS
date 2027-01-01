//! `_cc_tool_loop`: the tool loop over OpenAI Chat Completions and everything that copies it.

use hyper::HeaderMap;
use serde_json::{Map, Value, json};
use thinkos_types::line::{EngineJob, Wire};

use crate::cc_merge::{arguments, ended_empty};
use crate::conversation::{Cell, append, read};
use crate::errors::{
    failure_event, http_error, is_tool_syntax_failure, refuses_fast, refuses_stream,
    refuses_thinking,
};
use crate::http::{Endpoint, Failure, header_map};
use crate::limits::{LimitFact, parse_limit_error};
use crate::link::{Gone, Link, name_of};
use crate::round::{Payload, Reply, Shown, Stop, pause, post, stream, wait_to_resend};
use crate::text::{count, get, get_str, head, truthy};
use crate::tools::{Flow, Tools};
use crate::words::{self, Lang};

/// A longer wait for a full window is the person's choice, not ours.
const LONGEST_WAIT: f64 = 25.0;
const REASON_CHARS: usize = 160;
const ANY_TOOL: &str = "required";
const FAST_FIELD: &str = "service_tier";

struct Turn<'a> {
    job: &'a EngineJob,
    lang: Lang,
    endpoint: Endpoint,
    headers: HeaderMap,
    messages: Vec<Value>,
    /// None once the model showed that it cannot call them.
    tools: &'a [Value],
    extra: Map<String, Value>,
    thinking: bool,
    stream: bool,
    /// The tool that the next answer has to call.
    required: Option<&'a str>,
    ignored_required: u32,
    fumbles: u32,
    waited: bool,
    shown: Shown,
    rounds: Tools,
}

pub async fn run(job: &EngineJob, link: &mut Link) -> Result<(), Gone> {
    let mut turn = match Turn::new(job) {
        Ok(turn) => turn,
        Err(failure) => {
            let lang = Lang::of(&job.lang);
            let label = words::failed_label(lang, &job.label);
            return link.event(failure_event(lang, &label, &failure)).await;
        }
    };
    for round in 0..job.max_rounds {
        turn.rounds.before_round(&mut turn.messages);
        if let Flow::Over = turn.round(link, round).await? {
            return Ok(());
        }
    }
    turn.rounds.report_rounds_used(link).await
}

impl<'a> Turn<'a> {
    fn new(job: &'a EngineJob) -> Result<Self, Failure> {
        Ok(Self {
            job,
            lang: Lang::of(&job.lang),
            endpoint: Endpoint::new(&job.url, &job.net)?,
            headers: header_map(job.headers.iter())?,
            messages: job.messages.clone(),
            tools: &job.tools,
            extra: job.extra.clone(),
            thinking: job.thinking_fallback.is_some(),
            stream: job.stream,
            required: job.required_tool.as_deref().filter(|name| !name.is_empty()),
            ignored_required: 0,
            fumbles: 0,
            waited: false,
            shown: Shown::default(),
            rounds: Tools::new(job),
        })
    }

    async fn round(&mut self, link: &mut Link, round: u32) -> Result<Flow, Gone> {
        self.shown.this_round.clear();
        let reply = match self.ask(link).await {
            Ok(Some(reply)) => reply,
            Ok(None) => return Ok(Flow::Again),
            Err(Stop::Gone) => return Err(Gone),
            Err(Stop::Failed(failure)) => return self.failed(link, &failure).await,
        };
        if !reply.is_ok() {
            return self.refused(link, &reply).await;
        }
        if self.asks_fast() {
            self.note_fast(link, "on", "").await?;
        }
        let data = match reply.into_json() {
            Ok(data) => data,
            Err(failure) => return self.failed(link, &failure).await,
        };
        self.count_tokens(&data);
        let message = data.pointer("/choices/0/message").unwrap_or(&Value::Null);
        match get(message, "tool_calls").and_then(Value::as_array) {
            Some(calls) => self.run_calls(link, round, message, calls).await,
            None => self.answer(link, message).await,
        }
    }

    fn asks_fast(&self) -> bool {
        self.extra.get(FAST_FIELD).is_some_and(truthy)
    }

    async fn failed(&self, link: &Link, failure: &Failure) -> Result<Flow, Gone> {
        let label = words::failed_label(self.lang, &self.job.label);
        link.event(failure_event(self.lang, &label, failure))
            .await?;
        Ok(Flow::Over)
    }

    async fn note_fast(&self, link: &Link, state: &str, reason: &str) -> Result<(), Gone> {
        let provider = self.job.label.to_lowercase();
        let about = json!({"provider": provider, "state": state, "reason": reason});
        link.note("fast", about).await
    }

    fn count_tokens(&mut self, data: &Value) {
        if let Some(usage) = get(data, "usage") {
            self.rounds.count_tokens(
                count(usage, "prompt_tokens"),
                count(usage, "completion_tokens"),
            );
        }
    }

    fn payload(&self) -> Payload<'_> {
        let mut fields = Map::new();
        fields.insert("model".into(), json!(self.job.model));
        fields.insert("messages".into(), Value::Null);
        fields.insert("stream".into(), json!(false));
        // Some endpoints refuse an empty list.
        if !self.tools.is_empty() {
            fields.insert("tools".into(), json!(self.tools));
            if let Some(name) = self.required {
                let choice = if name == ANY_TOOL {
                    json!(ANY_TOOL)
                } else {
                    json!({"type": "function", "function": {"name": name}})
                };
                fields.insert("tool_choice".into(), choice);
            }
        }
        fields.extend(self.extra.clone());
        Payload {
            fields,
            messages: self.messages.iter().collect(),
        }
    }

    /// Sends the round. None is a round that is over without an answer and goes again in another form.
    async fn ask(&mut self, link: &Link) -> Result<Option<Reply>, Stop> {
        let mut payload = self.payload();
        // The text of a round that has to call a tool may be thrown away, so nobody sees it early.
        if !self.stream || self.required.is_some() {
            return self.ask_whole(link, payload).await.map(Some);
        }
        payload.ask_for_stream(Wire::Cc);
        let body = payload.body();
        let mut shown = std::mem::take(&mut self.shown);
        let answer = stream(
            link,
            &self.endpoint,
            &self.headers,
            body,
            Wire::Cc,
            &mut shown,
        )
        .await;
        self.shown = shown;
        let reply = answer?;
        if !reply.is_ok() && refuses_stream(reply.status, &reply.text) {
            self.stream = false;
            let provider = json!({"provider": self.job.provider});
            link.note("no_stream", provider).await?;
            return Ok(None);
        }
        if self.job.retry_empty_stream
            && self.shown.this_round.is_empty()
            && let Some(data) = reply.streamed()
            && ended_empty(data)
        {
            let data = data.clone();
            self.count_tokens(&data);
            let mut payload = self.payload();
            return self.send_whole(link, &mut payload).await.map(Some);
        }
        Ok(Some(reply))
    }

    async fn ask_whole(&self, link: &Link, mut payload: Payload<'_>) -> Result<Reply, Stop> {
        let mut sent = 0;
        loop {
            sent += 1;
            match self.send_whole(link, &mut payload).await {
                Err(Stop::Failed(broken)) if broken.is_network() => {
                    wait_to_resend(broken, sent).await?;
                }
                other => return other,
            }
        }
    }

    async fn send_whole(&self, link: &Link, payload: &mut Payload<'_>) -> Result<Reply, Stop> {
        let reply = post(link, &self.endpoint, &self.headers, payload.body()).await?;
        // Some endpoints take "required" but no tool by name.
        if matches!(reply.status, 400 | 422) && self.required.is_some_and(|name| name != ANY_TOOL) {
            payload.fields.insert("tool_choice".into(), json!(ANY_TOOL));
            return post(link, &self.endpoint, &self.headers, payload.body()).await;
        }
        Ok(reply)
    }

    /// The provider said no. Every way out costs a round, and the first one that fits is taken.
    async fn refused(&mut self, link: &Link, reply: &Reply) -> Result<Flow, Gone> {
        let (status, body) = (reply.status, reply.text.as_str());
        if self.asks_fast() && refuses_fast(status, body, FAST_FIELD) {
            self.extra.shift_remove(FAST_FIELD);
            self.note_fast(link, "fallback", head(body, REASON_CHARS))
                .await?;
            return Ok(Flow::Again);
        }
        if self.thinking && refuses_thinking(status, body) {
            self.stop_thinking();
            link.event(words::thinking_off(self.lang, &self.job.label))
                .await?;
            return Ok(Flow::Again);
        }
        // Writing is random, so the same request often works the second time. After that, an answer without tools
        // is better than none.
        if is_tool_syntax_failure(body) && self.fumbles < 2 {
            self.fumbles += 1;
            if self.fumbles == 2 {
                self.tools = &[];
                self.required = None;
                link.event(words::no_tools(self.lang)).await?;
            }
            return Ok(Flow::Again);
        }
        let fact = parse_limit_error(body);
        if let Some(fact) = &fact
            && let Flow::Again = self.limited(link, fact).await?
        {
            return Ok(Flow::Again);
        }
        link.event(http_error(
            &self.job.label,
            status,
            body,
            &reply.headers,
            fact.as_ref(),
        ))
        .await?;
        Ok(Flow::Over)
    }

    fn stop_thinking(&mut self) {
        self.thinking = false;
        self.extra = self.job.thinking_fallback.clone().unwrap_or_default();
        for message in &mut self.messages {
            if let Value::Object(message) = message {
                message.shift_remove("reasoning_content");
            }
        }
    }

    /// Waits once for a window that opens soon; otherwise says which limit it was.
    async fn limited(&mut self, link: &Link, fact: &LimitFact) -> Result<Flow, Gone> {
        link.note("limit", fact.note(&self.job.provider, &self.job.model))
            .await?;
        let seconds = fact.retry_after;
        if fact.remedy() == "wait" && seconds > 0.0 && seconds <= LONGEST_WAIT && !self.waited {
            self.waited = true;
            link.event(words::wait_quota(self.lang, seconds)).await?;
            pause(seconds + 0.5).await;
            return Ok(Flow::Again);
        }
        link.event(json!({
            "type": "limit_exceeded", "provider": self.job.provider, "model": self.job.model,
            "kind": fact.kind, "limit": fact.limit, "requested": fact.requested, "used": fact.used,
            "window_full": fact.window_full(), "retry_after": fact.retry_after,
            "shrink_to": fact.shrink_target(), "remedy": fact.remedy(), "raw": fact.raw,
        }))
        .await?;
        Ok(Flow::Over)
    }

    async fn run_calls(
        &mut self,
        link: &mut Link,
        round: u32,
        message: &Value,
        calls: &[Value],
    ) -> Result<Flow, Gone> {
        self.required = None;
        self.messages.push(self.kept(message, calls));
        let first = self.messages.len();
        let mut asked = Vec::new();
        for call in calls {
            let function = call.get("function").unwrap_or(&Value::Null);
            let name = name_of(function.get("name"));
            let cell = Cell {
                message: self.messages.len(),
                block: None,
            };
            let args = arguments(function);
            let text = self
                .rounds
                .call(
                    link,
                    &self.messages,
                    cell,
                    name.as_deref().unwrap_or_default(),
                    args.as_deref(),
                )
                .await?;
            self.messages
                .push(json!({"role": "tool", "tool_call_id": call.get("id"), "content": text}));
            asked.push((
                name.unwrap_or_else(|| "None".into()),
                args.unwrap_or_default(),
            ));
        }
        let last = Cell {
            message: self.messages.len() - 1,
            block: None,
        };
        let results = (first..=last.message).filter_map(|message| {
            read(
                &self.messages,
                Cell {
                    message,
                    block: None,
                },
            )
        });
        let note = self.rounds.record(round, asked, results) + &link.steer().await?;
        append(&mut self.messages, last, &note);
        self.rounds
            .stop_if_stuck(link, round, &self.job.label)
            .await
    }

    /// The assistant turn for the history. Thinking goes back only to a provider that asks for it.
    fn kept(&self, message: &Value, calls: &[Value]) -> Value {
        let empty = json!("");
        let content = get(message, "content").unwrap_or(&empty);
        let mut kept = json!({"role": "assistant", "content": content, "tool_calls": calls});
        if self.thinking
            && let Some(thought) = get(message, "reasoning_content")
        {
            kept["reasoning_content"] = thought.clone();
        }
        kept
    }

    async fn answer(&mut self, link: &Link, message: &Value) -> Result<Flow, Gone> {
        if self.required.is_some() {
            self.ignored_required += 1;
            if self.ignored_required < 2 {
                self.messages
                    .push(json!({"role": "system", "content": words::MUST_CALL_TOOL}));
                return Ok(Flow::Again);
            }
            let skipped = words::skipped_required_tool(self.lang, &self.job.label, &self.job.model);
            link.event(skipped).await?;
            return Ok(Flow::Over);
        }
        self.rounds.report_tokens(link).await?;
        let label = &self.job.label;
        let event = if let Some(content) = get(message, "content") {
            let streamed = get_str(message, "content") == Some(&self.shown.this_round);
            json!({"type": "text", "content": content, "streamed": streamed})
        } else if get(message, "reasoning")
            .or_else(|| get(message, "reasoning_content"))
            .is_some()
        {
            words::thought_without_answer(self.lang, label)
        } else {
            words::empty_answer(self.lang, label)
        };
        link.event(event).await?;
        Ok(Flow::Over)
    }
}

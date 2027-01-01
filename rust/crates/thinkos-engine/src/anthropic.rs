//! `anthropic_chat_with_mcp`: the tool loop over Anthropic Messages, for Anthropic itself and for gateways.

use serde_json::{Map, Value, json};
use thinkos_types::line::{EngineJob, Wire};

use crate::conversation::{Cell, append, read};
use crate::errors::{failure_event, http_error, refuses_fast, refuses_stream};
use crate::http::{Endpoint, header_map};
use crate::limits::parse_limit_error;
use crate::link::{Gone, Link, name_of};
use crate::round::{Payload, Reply, Shown, Stop, post, stream, wait_to_resend};
use crate::text::{count, dumps, get, get_str, head, sorted};
use crate::thinking::{
    bind_thinking, is_bound_elsewhere, marked_last, refuses_binding, strip_thinking, with_beta,
};
use crate::tools::{Flow, Tools};
use crate::words::{self, Lang};

const DEFAULT_MODEL: &str = "claude-sonnet-4-6";
const MAX_TOKENS: u32 = 4096;
const REASON_CHARS: usize = 160;
const GATEWAY: &str = "anthropic-compat";
/// The card whose fast mode Python remembers.
const FAST_CARD: &str = "anthropic-api";

struct Turn<'a> {
    job: &'a EngineJob,
    lang: Lang,
    endpoint: Endpoint,
    messages: Vec<Value>,
    /// The thinking fields, until the model or the gateway refuses them.
    extra: Map<String, Value>,
    fast: bool,
    binding: bool,
    stream: bool,
    shown: Shown,
    rounds: Tools,
}

pub async fn run(job: &EngineJob, link: &mut Link) -> Result<(), Gone> {
    let lang = Lang::of(&job.lang);
    let endpoint = match Endpoint::new(&job.url, &job.net) {
        Ok(endpoint) => endpoint,
        Err(failure) => {
            let label = words::failed_label(lang, &job.label);
            return link.event(failure_event(lang, &label, &failure)).await;
        }
    };
    let mut turn = Turn {
        job,
        lang,
        endpoint,
        messages: job.messages.clone(),
        extra: job.extra.clone(),
        fast: !job.fast_body.is_empty(),
        binding: job.thinking_binding,
        stream: job.stream,
        shown: Shown::default(),
        rounds: Tools::new(job),
    };
    for round in 0..job.max_rounds {
        turn.rounds.before_round(&mut turn.messages);
        if let Flow::Over = turn.round(link, round).await? {
            return Ok(());
        }
    }
    turn.rounds.report_rounds_used(link).await
}

impl Turn<'_> {
    async fn round(&mut self, link: &mut Link, round: u32) -> Result<Flow, Gone> {
        self.shown.this_round.clear();
        let mut shown = std::mem::take(&mut self.shown);
        let (fields, headers) = self.request();
        let bound = get(
            fields.get("thinking").unwrap_or(&Value::Null),
            "block_binding",
        )
        .is_some();
        let answer = self.send(link, fields, &headers, &mut shown).await;
        self.shown = shown;
        let reply = match answer {
            Ok(reply) => reply,
            Err(Stop::Gone) => return Err(Gone),
            Err(Stop::Failed(failure)) => {
                let label = words::failed_label(self.lang, &self.job.label);
                link.event(failure_event(self.lang, &label, &failure))
                    .await?;
                return Ok(Flow::Over);
            }
        };
        if self.adapted(link, &reply, bound).await? {
            return Ok(Flow::Again);
        }
        if !reply.is_ok() {
            return self.refused(link, &reply).await;
        }
        let Ok(data) = reply.into_json() else {
            link.event(words::not_json(self.lang, &self.job.label))
                .await?;
            return Ok(Flow::Over);
        };
        if let Some(usage) = get(&data, "usage") {
            let input = count(usage, "input_tokens")
                + count(usage, "cache_read_input_tokens")
                + count(usage, "cache_creation_input_tokens");
            self.rounds
                .count_tokens(input, count(usage, "output_tokens"));
        }
        let blocks = data.get("content").and_then(Value::as_array);
        let blocks = blocks.map_or(&[][..], Vec::as_slice);
        let wants_tools = blocks.iter().any(is_call);
        if wants_tools && get_str(&data, "stop_reason") == Some("tool_use") {
            return self.run_calls(link, round, blocks).await;
        }
        self.answer(link, blocks).await
    }

    fn request(&self) -> (Map<String, Value>, Vec<(String, String)>) {
        let model = match self.job.model.as_str() {
            "" => DEFAULT_MODEL,
            model => model,
        };
        let mut fields = Map::new();
        fields.insert("model".into(), json!(model));
        fields.insert("max_tokens".into(), json!(MAX_TOKENS));
        fields.insert("messages".into(), Value::Null);
        fields.insert("tools".into(), json!(self.job.tools));
        fields.insert("stream".into(), json!(false));
        fields.extend(self.extra.clone());
        let mut headers = self.job.headers.clone();
        if self.fast {
            fields.extend(self.job.fast_body.clone());
            headers.extend(self.job.fast_headers.iter().cloned());
        }
        if !self.job.system.is_empty() {
            let mark = json!({"type": "ephemeral"});
            let system = json!([{"type": "text", "text": self.job.system, "cache_control": mark}]);
            fields.insert("system".into(), system);
        }
        // A gateway may not know the beta. Without a model in the job nothing is known about its thinking.
        if self.binding
            && self.job.provider != GATEWAY
            && let Some(beta) = bind_thinking(&mut fields, &self.job.model)
        {
            with_beta(&mut headers, beta);
        }
        (fields, headers)
    }

    async fn send(
        &self,
        link: &Link,
        fields: Map<String, Value>,
        headers: &[(String, String)],
        shown: &mut Shown,
    ) -> Result<Reply, Stop> {
        let headers = header_map(headers.iter())?;
        let last = self.messages.last().map(marked_last);
        let before = self.messages.len().saturating_sub(1);
        let mut payload = Payload {
            fields,
            messages: self.messages[..before].iter().chain(&last).collect(),
        };
        if self.stream {
            payload.ask_for_stream(Wire::Anthropic);
            let body = payload.body();
            return stream(link, &self.endpoint, &headers, body, Wire::Anthropic, shown).await;
        }
        let body = payload.body();
        let mut sent = 0;
        loop {
            sent += 1;
            match post(link, &self.endpoint, &headers, body.clone()).await {
                Err(Stop::Failed(broken)) if broken.is_network() => {
                    wait_to_resend(broken, sent).await?;
                }
                other => return other,
            }
        }
    }

    /// Drops the first thing that the provider does not take. True: the same round goes again without it.
    async fn adapted(&mut self, link: &Link, reply: &Reply, bound: bool) -> Result<bool, Gone> {
        let (status, body) = (reply.status, reply.text.as_str());
        let provider = self.job.provider.as_str();
        if self.stream && !reply.is_ok() && refuses_stream(status, body) {
            self.stream = false;
            link.note("no_stream", json!({"provider": provider}))
                .await?;
            return Ok(true);
        }
        if self.fast && refuses_fast(status, body, "speed") {
            self.fast = false;
            self.note_fast(link, "fallback", head(body, REASON_CHARS))
                .await?;
            return Ok(true);
        }
        if self.fast && reply.is_ok() {
            self.note_fast(link, "on", "").await?;
        }
        if self.binding && bound && refuses_binding(status, body) {
            self.binding = false;
            link.note("binding_off", json!({"provider": provider}))
                .await?;
            return Ok(true);
        }
        if is_bound_elsewhere(status, body) && strip_thinking(&mut self.messages) > 0 {
            return Ok(true);
        }
        if status == 400 && !self.extra.is_empty() && body.to_lowercase().contains("thinking") {
            self.extra = Map::new();
            return Ok(true);
        }
        Ok(false)
    }

    async fn note_fast(&self, link: &Link, state: &str, reason: &str) -> Result<(), Gone> {
        let about = json!({"provider": FAST_CARD, "state": state, "reason": reason});
        link.note("fast", about).await
    }

    async fn refused(&self, link: &Link, reply: &Reply) -> Result<Flow, Gone> {
        let fact = parse_limit_error(&reply.text);
        if let Some(fact) = &fact {
            let (provider, model) = (&self.job.provider, &self.job.model);
            link.note("limit", fact.note(provider, model)).await?;
            link.event(json!({
                "type": "limit_exceeded", "provider": provider, "model": model, "kind": fact.kind,
                "limit": fact.limit, "requested": fact.requested, "shrink_to": fact.shrink_target(),
                "remedy": fact.remedy(), "raw": fact.raw,
            }))
            .await?;
        }
        link.event(http_error(
            &self.job.label,
            reply.status,
            &reply.text,
            &reply.headers,
            fact.as_ref(),
        ))
        .await?;
        Ok(Flow::Over)
    }

    async fn run_calls(
        &mut self,
        link: &mut Link,
        round: u32,
        blocks: &[Value],
    ) -> Result<Flow, Gone> {
        // Unchanged, thinking and its signature included: the API checks them.
        self.messages
            .push(json!({"role": "assistant", "content": blocks}));
        let message = self.messages.len();
        self.messages.push(json!({"role": "user", "content": []}));
        let mut asked = Vec::new();
        for (index, call) in blocks.iter().filter(|block| is_call(block)).enumerate() {
            let name = name_of(call.get("name"));
            let args = get(call, "input").cloned().unwrap_or_else(|| json!({}));
            let cell = Cell {
                message,
                block: Some(index),
            };
            let text = self
                .rounds
                .call(
                    link,
                    &self.messages,
                    cell,
                    name.as_deref().unwrap_or_default(),
                    Some(&dumps(&args)),
                )
                .await?;
            self.add_block(
                json!({"type": "tool_result", "tool_use_id": call.get("id"), "content": text}),
            );
            asked.push((name.unwrap_or_else(|| "None".into()), dumps(&sorted(&args))));
        }
        let count = asked.len();
        let cell = |index| Cell {
            message,
            block: Some(index),
        };
        let results = (0..count).filter_map(|index| read(&self.messages, cell(index)));
        let note = self.rounds.record(round, asked, results);
        append(&mut self.messages, cell(count - 1), &note);
        let steer = link.steer().await?;
        if !steer.is_empty() {
            self.add_block(json!({"type": "text", "text": steer}));
        }
        self.rounds
            .stop_if_stuck(link, round, &self.job.label)
            .await
    }

    /// Adds a block to the user message that answers the calls.
    fn add_block(&mut self, block: Value) {
        if let Some(Value::Array(blocks)) = self
            .messages
            .last_mut()
            .and_then(|message| message.get_mut("content"))
        {
            blocks.push(block);
        }
    }

    async fn answer(&self, link: &Link, blocks: &[Value]) -> Result<Flow, Gone> {
        let text: String = blocks
            .iter()
            .filter(|block| get_str(block, "type") == Some("text"))
            .filter_map(|block| get_str(block, "text"))
            .collect();
        self.rounds.report_tokens(link).await?;
        let event = if text.is_empty() {
            words::empty_answer_try_another(self.lang, &self.job.label)
        } else {
            let streamed = self.shown.this_round == text;
            json!({"type": "text", "content": text, "streamed": streamed})
        };
        link.event(event).await?;
        Ok(Flow::Over)
    }
}

fn is_call(block: &Value) -> bool {
    get_str(block, "type") == Some("tool_use")
}

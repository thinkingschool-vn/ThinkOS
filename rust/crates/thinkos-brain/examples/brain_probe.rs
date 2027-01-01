//! Answers one JSON request per line, for `parity/compare.py`.

use std::io::{BufRead, Write};
use std::time::Instant;

use serde::Deserialize;
use serde_json::{Value, json};
use thinkos_brain::{BrainError, GraphCache, files_search, probe};
use thinkos_types::{
    exact::plain,
    plan::{Cancel, FilesSearch, Graph},
};

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase")]
enum Request {
    Text {
        name: String,
        items: Vec<String>,
    },
    Decode {
        #[serde(deserialize_with = "plain")]
        bytes: Vec<u8>,
        ignore: bool,
    },
    Search {
        #[serde(deserialize_with = "plain")]
        plan: FilesSearch,
    },
    Graph {
        #[serde(deserialize_with = "plain")]
        plan: Graph,
        #[serde(default)]
        fresh: bool,
    },
}

fn answer(cache: &mut GraphCache, request: Request) -> Value {
    let done = |result: Result<Value, BrainError>| match result {
        Ok(value) => value,
        Err(error) => json!({ "error": error.to_string() }),
    };
    match request {
        Request::Text { name, items } => json!({
            "results": items
                .iter()
                .map(|item| probe::apply(&name, item).ok())
                .collect::<Vec<_>>()
        }),
        Request::Decode { bytes, ignore } => json!({ "body": probe::decode(bytes, ignore) }),
        Request::Search { plan } => {
            let started = Instant::now();
            let result = files_search(&plan, &Cancel::default());
            let ms = started.elapsed().as_secs_f64() * 1000.0;
            done(result.map(|body| json!({ "body": body, "ms": ms })))
        }
        Request::Graph { plan, fresh } => {
            if fresh {
                *cache = GraphCache::new();
            }
            let started = Instant::now();
            let result = cache.graph(&plan);
            let ms = started.elapsed().as_secs_f64() * 1000.0;
            done(result.map(
                |a| json!({ "etag": a.etag, "body": String::from_utf8_lossy(&a.body), "ms": ms }),
            ))
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut cache = GraphCache::new();
    let mut out = std::io::stdout().lock();
    for line in std::io::stdin().lock().lines() {
        let reply = answer(&mut cache, serde_json::from_str(&line?)?);
        writeln!(out, "{reply}")?;
        out.flush()?;
    }
    Ok(())
}

//! For `tests/parity.py`: one plan of `thinkos_types::plan` as JSON on each input line, one answer
//! on each output line (the body, `NONE` for a chat that is gone, `ERR <why>`).

use std::collections::HashMap;
use std::io::{BufRead, Write};

use thinkos_store::{Store, StoreError};
use thinkos_types::plan::{Cancel, Plan};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut stores: HashMap<String, Store> = HashMap::new();
    let mut out = std::io::stdout().lock();
    let mut store = |db: &str| {
        stores
            .entry(db.to_owned())
            .or_insert_with(|| Store::new(db))
            .clone()
    };
    for line in std::io::stdin().lock().lines() {
        let answer: Result<Option<String>, StoreError> = match serde_json::from_str(&line?)? {
            Plan::SessionsList(p) => store(&p.db).sessions_list(&p).map(Some),
            Plan::SessionsSearch(p) => store(&p.db)
                .sessions_search(&p, &Cancel::default())
                .map(Some),
            Plan::SessionsGet(p) => store(&p.db).sessions_get(&p),
            _ => return Err("not a plan of this crate".into()),
        };
        match answer {
            Ok(Some(body)) => writeln!(out, "{body}")?,
            Ok(None) => writeln!(out, "NONE")?,
            Err(e) => writeln!(out, "ERR {}", e.to_string().replace('\n', " "))?,
        }
        out.flush()?;
    }
    Ok(())
}

//! Whether a query is one statement that only reads. Used for a server that runs read-only itself (Supabase with
//! `read_only=true`), so this is the second lock, not the only one.

use std::sync::LazyLock;

use regex::Regex;

use super::text::{is_space, strip};

const MAX_CHARS: usize = 20_000;

const START: &str = r"(?i)^\(*\s*(?:select|with|explain|values|table)(?:\W|$)";

const WRITE_WORDS: &[&str] = &[
    "insert|update|delete|merge|upsert|truncate|drop|alter|create|grant|revoke|copy|into|vacuum|analyze",
    r"reindex|cluster|refresh|listen|notify|unlisten|prepare|deallocate|discard|reset|security\s+definer",
    r"comment\s+on|lock\s+table|for\s+(?:update|share|no\s+key\s+update|key\s+share)",
];

/// Functions that act although a SELECT calls them: end sessions, change settings, sleep, touch files or the network.
const ACTING_FUNCTIONS: &[&str] = &[
    "pg_terminate_backend|pg_cancel_backend|pg_reload_conf|pg_rotate_logfile|pg_switch_wal",
    r"pg_create_restore_point|set_config|pg_sleep\w*|lo_import|lo_export|lo_unlink|lo_create|dblink\w*",
    r"pg_read_file|pg_read_binary_file|pg_ls_\w+|pg_stat_file|nextval|setval|pg_advisory\w*|pg_notify",
    r"pg_logical_emit_message|http\w*|net\.\w+|query_to_xml\w*",
];

struct Patterns {
    start: Regex,
    acts: Regex,
}

/// `None` cannot happen with the patterns above; it would refuse every query.
static PATTERNS: LazyLock<Option<Patterns>> = LazyLock::new(|| {
    // ASCII boundaries find a word in more places than Python's, never in fewer.
    let acts = format!(
        r"(?i)(?-u:\b)(?:(?:{})(?-u:\b)|(?:{})\s*\()",
        WRITE_WORDS.join("|"),
        ACTING_FUNCTIONS.join("|")
    );
    Some(Patterns {
        start: Regex::new(&python_classes(START)).ok()?,
        acts: Regex::new(&python_classes(&acts)).ok()?,
    })
});

/// `\w` and `\s` cover at least what they cover in Python.
fn python_classes(pattern: &str) -> String {
    pattern
        .replace(r"\W", r"[^\w\p{N}\p{M}]")
        .replace(r"\w*", r"[\w\p{N}\p{M}]*")
        .replace(r"\w+", r"[\w\p{N}\p{M}]+")
        .replace(r"\s", r"[\s\x1c-\x1f]")
}

/// `is_read_only_sql` of `mcp_catalog.py`, or stricter for letters outside ASCII.
pub fn is_read_only_sql(sql: &str) -> bool {
    let (Some(patterns), Some(body)) = (&*PATTERNS, visible(sql)) else {
        return false;
    };
    let mut body = strip(&body);
    while let Some(shorter) = body.strip_suffix(';') {
        body = shorter.trim_end_matches(is_space);
    }
    if body.is_empty() || body.contains(';') || body.chars().count() > MAX_CHARS {
        return false;
    }
    patterns.start.is_match(body) && !patterns.acts.is_match(&plain_letters(body))
}

/// The letters that Python, ignoring case, takes for `i`, `s` and `k`.
fn plain_letters(body: &str) -> String {
    body.chars()
        .map(|c| match c {
            '\u{130}' | '\u{131}' => 'i',
            '\u{17f}' => 's',
            '\u{212a}' => 'k',
            other => other,
        })
        .collect()
}

/// The query without comments, string literals, dollar-quoted bodies and quoted identifiers. `None` when a quote is not
/// closed, and when it is unclear where one ends.
fn visible(sql: &str) -> Option<String> {
    let mut out = String::with_capacity(sql.len());
    let mut rest = sql;
    while let Some(c) = rest.chars().next() {
        if rest.starts_with("--") {
            let (comment, after) = rest.split_at(rest.find('\n').unwrap_or(rest.len()));
            if comment.trim_end_matches('\r').contains('\r') {
                return None;
            }
            out.push(' ');
            rest = after;
        } else if let Some(inside) = rest.strip_prefix("/*") {
            let (comment, after) = inside.split_once("*/")?;
            if comment.contains("/*") {
                return None;
            }
            out.push(' ');
            rest = after;
        } else if c == '\'' || c == '"' {
            let (literal, after) = quoted(&rest[1..], c)?;
            if c == '\'' && out.ends_with(['e', 'E']) && literal.contains('\\') {
                return None;
            }
            out.push_str(" x ");
            rest = after;
        } else if let Some(tag) = dollar_tag(rest) {
            if out.ends_with(continues_a_name) {
                return None;
            }
            let (_, after) = rest[tag.len()..].split_once(tag)?;
            out.push_str(" x ");
            rest = after;
        } else {
            out.push(c);
            rest = &rest[c.len_utf8()..];
        }
    }
    Some(out)
}

/// The literal up to its closing quote, and what follows. A doubled quote does not close it.
fn quoted(text: &str, quote: char) -> Option<(&str, &str)> {
    let mut from = 0;
    loop {
        let end = from + text[from..].find(quote)?;
        let after = &text[end + 1..];
        if !after.starts_with(quote) {
            return Some((&text[..end], after));
        }
        from = end + 2;
    }
}

/// `$$` or `$name$` at the start of `text`.
fn dollar_tag(text: &str) -> Option<&str> {
    let name = text.strip_prefix('$')?;
    let length = name.find('$')?;
    let name = &name[..length];
    let valid = !name.starts_with(|c: char| c.is_ascii_digit())
        && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_');
    valid.then(|| &text[..length + 2])
}

fn continues_a_name(c: char) -> bool {
    c == '$' || c == '_' || c.is_alphanumeric() || !c.is_ascii()
}

#[cfg(test)]
mod tests {
    use super::is_read_only_sql;

    #[test]
    fn one_statement_that_reads() {
        for sql in [
            "select 1",
            "  (SELECT 'delete from t') ; ",
            "with a as (select 1) select * from a",
            "explain select \"update\" from t",
            "values (1)",
            "select $$ drop table t $$, $a$ ; $a$",
            "select 1 -- delete\n",
            "select 1 /* delete */",
            "select created_at, updates from t",
        ] {
            assert!(is_read_only_sql(sql), "{sql}");
        }
    }

    #[test]
    fn anything_else_is_refused() {
        for sql in [
            "",
            ";",
            "delete from t",
            "select 1; select 2",
            "select * into x from t",
            "with a as (delete from t returning *) select * from a",
            "select * from t for update",
            "select pg_sleep(1)",
            "select net.http_get('x')",
            "select 'open",
            "select /* open",
            "select $a$ open",
            "explain analyze select 1",
            "selected",
        ] {
            assert!(!is_read_only_sql(sql), "{sql}");
        }
        assert!(!is_read_only_sql(&format!("select {}", "1".repeat(20_001))));
    }

    #[test]
    fn quoting_whose_end_is_unclear_is_refused() {
        for sql in [
            r"select E'a\nb'",
            "select 1 -- x\r, 2",
            "select 1 /* /* */ */",
            "select a$$ b $$",
        ] {
            assert!(!is_read_only_sql(sql), "{sql}");
        }
    }
}

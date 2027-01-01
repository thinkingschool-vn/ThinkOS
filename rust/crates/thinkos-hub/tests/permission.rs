//! The permission check against `server/mcp_catalog.py`. The fixtures come from `permission_fixtures.py`.
#![allow(clippy::unwrap_used, reason = "tests")]

use std::{fs, path::Path};

use serde_json::{Value, json};
use thinkos_hub::permission::{
    Class, Mode, Perm, allowed, classify, effective_perm, is_read_only_sql, judge,
};
use thinkos_types::line::Gate;

const APPROVAL: &str = "Hành động ra ngoài của nhóm cần chủ nhóm duyệt";

fn read(path: &str) -> String {
    fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join(path)).unwrap()
}

fn json_file(path: &str) -> Value {
    serde_json::from_str(&read(path)).unwrap()
}

fn class(name: &str) -> Class {
    [Class::Read, Class::Write, Class::Danger]
        .into_iter()
        .find(|class| class.name() == name)
        .unwrap()
}

fn gate(rule: Value, perm: &str, mode: &str) -> Gate {
    Gate {
        rule,
        perm: perm.into(),
        mode: mode.into(),
        account: false,
        approved: false,
    }
}

struct Levels(Vec<(Perm, Mode, String, String)>);

impl Levels {
    fn of(fixture: &Value) -> Self {
        let rows = fixture["levels"].as_array().unwrap().iter();
        Self(
            rows.map(|row| {
                let (perm, mode) = (row[0].as_str().unwrap(), row[1].as_str().unwrap());
                let parsed = (Perm::parse(perm).unwrap(), Mode::parse(mode).unwrap());
                assert_eq!(effective_perm(parsed.0, parsed.1).name(), row[2]);
                (parsed.0, parsed.1, perm.to_owned(), mode.to_owned())
            })
            .collect(),
        )
    }
}

/// What Python said, turned into what we must say.
fn expected(verdict: &Value, tool: &str) -> Option<Result<(), String>> {
    match verdict {
        Value::Bool(true) => Some(Ok(())),
        Value::String(why) => Some(Err(why.replace("'%T'", &format!("'{tool}'")))),
        // Python stopped with an exception: nothing was sent either.
        _ => None,
    }
}

#[test]
fn every_tool_of_the_catalog_gets_the_answer_of_python() {
    let fixture = json_file("tests/fixtures/permission.json");
    let levels = Levels::of(&fixture);
    let rows = fixture["rows"].as_array().unwrap();
    let mut checked = 0;
    for row in rows {
        let (name, tool) = (row[0].as_str().unwrap(), row[1].as_str().unwrap());
        let connector = &fixture["connectors"][name];
        let args = &fixture["args"][usize::try_from(row[2].as_u64().unwrap()).unwrap()];
        let args = (!args.is_null()).then_some(args);
        let unknown = class(row[3].as_str().unwrap());
        let what = classify(connector, tool, args, unknown);
        assert_eq!(what.name(), row[4], "{name} {tool} {args:?}");
        for (level, answer) in levels.0.iter().zip(row[5].as_array().unwrap()) {
            let verdict = &fixture["verdicts"][usize::try_from(answer.as_u64().unwrap()).unwrap()];
            let ours = allowed(connector, level.0, level.1, tool, args, unknown);
            let shown = format!("{name} {tool} {args:?} {} {}", level.2, level.3);
            match expected(verdict, tool) {
                Some(theirs) => assert_eq!(ours, theirs, "{shown}"),
                None => assert!(ours.is_err(), "{shown}"),
            }
            if let Some(args) = args {
                check_judge(connector, level, tool, args, unknown, what, ours, &shown);
            }
            checked += 1;
        }
    }
    assert!(checked > 30_000, "only {checked} answers in the fixture");
}

#[allow(clippy::too_many_arguments, reason = "one row of the table")]
fn check_judge(
    connector: &Value,
    level: &(Perm, Mode, String, String),
    tool: &str,
    args: &Value,
    unknown: Class,
    what: Class,
    ours: Result<(), String>,
    shown: &str,
) {
    let mut gate = gate(connector.clone(), &level.2, &level.3);
    gate.account = unknown == Class::Write;
    let verdict = judge(&gate, tool, args);
    if level.1 != Mode::Gated || what == Class::Read {
        assert_eq!(verdict, ours, "{shown}");
        return;
    }
    // As `_guard` of mcp_hub.py: first what the connection allows, then the yes of a person.
    let connection = allowed(connector, level.0, Mode::Full, tool, Some(args), unknown);
    let approved = Gate {
        approved: true,
        ..gate
    };
    assert_eq!(judge(&approved, tool, args), connection, "{shown}");
    match connection {
        Ok(()) => assert!(verdict.unwrap_err().starts_with(APPROVAL), "{shown}"),
        Err(why) => assert_eq!(verdict, Err(why), "{shown}"),
    }
}

#[test]
fn queries_get_the_answer_of_python_or_a_stricter_one() {
    let fixture = json_file("tests/fixtures/sql.json");
    let mut reads = 0;
    for row in fixture.as_array().unwrap() {
        let (sql, theirs) = (row[0].as_str().unwrap(), row[1].as_bool().unwrap());
        let ours = is_read_only_sql(sql);
        assert!(theirs || !ours, "more open than Python: {sql:?}");
        if theirs && !ours {
            // Rust sees the end of a word in more places.
            assert!(!sql.is_ascii(), "refused without a reason: {sql:?}");
        }
        reads += u32::from(ours);
    }
    assert!(reads > 200, "only {reads} reads in the fixture");
}

/// Everything that decides and is missing or unknown refuses, also where Python would let the call through.
#[test]
fn what_is_not_known_is_refused() {
    let args = json!({});
    for (perm, mode) in [
        ("", "full"),
        ("admin", "full"),
        ("Full", "full"),
        ("full", ""),
        ("full", "write"),
        ("full", "safe"),
        ("full", "readonly"),
        ("full", "FULL"),
    ] {
        let why = judge(&gate(json!({}), perm, mode), "list", &args).unwrap_err();
        assert!(why.starts_with("Tool 'list' bị chặn"), "{why}");
    }
    for rule in [
        json!(null),
        json!([]),
        json!("zalo"),
        json!({"tool_meta": []}),
        json!({"tool_meta": {"read": "*"}}),
        json!({"tool_meta": {"read": [["*"]]}}),
        json!({"call_rules": {"list": null}}),
        json!({"call_rules": {"list": {"else": "anything"}}}),
        json!({"call_rules": {"list": {"key": 1}}}),
        json!({"arg_rules": {"param": ["a"]}}),
        json!({"sql_read_tools": "list"}),
    ] {
        assert!(
            judge(&gate(rule.clone(), "full", "full"), "list", &args).is_err(),
            "{rule}"
        );
        assert_eq!(classify(&rule, "list", None, Class::Read), Class::Danger);
    }
    for args in [json!([]), json!("x"), json!(1), json!(false)] {
        assert!(judge(&gate(json!({}), "full", "full"), "list", &args).is_err());
    }
}

/// Python has no arguments to look at then and takes the lightest class; a call is not a list.
#[test]
fn a_call_without_arguments_is_judged_as_an_empty_one() {
    let rule = json!({"call_rules": {"run": {"key": "op", "read_values": ["peek"]}}});
    assert_eq!(classify(&rule, "run", None, Class::Read), Class::Read);
    assert!(judge(&gate(rule.clone(), "readonly", "full"), "run", &Value::Null).is_err());
    assert!(
        judge(
            &gate(rule, "readonly", "full"),
            "run",
            &json!({"op": "peek"})
        )
        .is_ok()
    );
}

/// Python prints the list and finds the read verbs in the text.
#[test]
fn an_action_that_is_a_list_is_no_read() {
    let rule = json!({"call_rules": {"run": {"key": "op", "read_tokens": ["GET"]}},
                      "arg_rules": {"param": "action", "read_prefixes": ["["]}});
    let read_only = gate(rule, "readonly", "full");
    assert!(judge(&read_only, "run", &json!({"op": "GET_X"})).is_ok());
    assert!(judge(&read_only, "run", &json!({"op": ["GET_X"]})).is_err());
    assert!(judge(&read_only, "other", &json!({"action": ["x"]})).is_err());
}

#[test]
fn the_list_of_write_hints_is_the_one_of_python() {
    let source = read("../../../server/mcp_catalog.py");
    let (_, list) = source.split_once("WRITE_HINTS = (").unwrap();
    let (list, _) = list.split_once("\n\n").unwrap();
    let words: Vec<&str> = list
        .lines()
        .flat_map(|line| {
            line.split('#')
                .next()
                .unwrap()
                .split('"')
                .skip(1)
                .step_by(2)
        })
        .collect();
    assert_eq!(words, thinkos_hub::permission::WRITE_HINTS);
}

#[test]
fn every_entry_of_the_catalog_has_the_right_shape() {
    let catalog = json_file("../../../system/mcp-catalog.json");
    let connectors = catalog["connectors"].as_array().unwrap();
    assert!(connectors.len() > 10);
    for connector in connectors {
        let verdict = judge(&gate(connector.clone(), "full", "full"), "x", &json!({}));
        assert_eq!(verdict, Ok(()), "{}", connector["id"]);
    }
}

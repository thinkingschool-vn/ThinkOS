use super::*;
use serde_json::json;

fn again(text: &str) -> String {
    dumps(&loads(text).unwrap())
}

#[test]
fn numbers_come_out_as_python_writes_them() {
    let cases = [
        ("NaN", "NaN"),
        ("[NaN,Infinity,-Infinity]", "[NaN, Infinity, -Infinity]"),
        ("1e400", "Infinity"),
        ("-1E+400", "-Infinity"),
        (
            r#"{"a":-0,"b":-0.0,"c":1E5}"#,
            r#"{"a": 0, "b": -0.0, "c": 100000.0}"#,
        ),
        (
            "123456789012345678901234567890",
            "123456789012345678901234567890",
        ),
        ("-9223372036854775809", "-9223372036854775809"),
        ("18446744073709551615", "18446744073709551615"),
        ("0.1234567890123456789", "0.12345678901234568"),
        ("1e22", "1e+22"),
        (
            r#"{"NaN":"NaN -0 12345678901234567890"}"#,
            r#"{"NaN": "NaN -0 12345678901234567890"}"#,
        ),
        (r#"{"a":1,"b":NaN,"a":3}"#, r#"{"a": 3, "b": NaN}"#),
    ];
    for (text, python) in cases {
        assert_eq!(again(text), python, "{text}");
    }
}

#[test]
fn levels_beyond_what_serde_reads_stay() {
    for levels in [89, 90, 91, 128, 200, 1000, 2900] {
        let text = format!(
            r#"{{"a": {}"é\"]", NaN{}}}"#,
            "[".repeat(levels),
            "]".repeat(levels)
        );
        assert_eq!(again(&text), text, "{levels} levels");
    }
    assert!(loads(&"[".repeat(100_000)).is_err());
    assert!(loads(&format!("{}{}", "[".repeat(5000), "]".repeat(5000))).is_err());
}

#[test]
fn what_python_refuses_is_refused() {
    let long = "1".repeat(MOST_DIGITS + 1);
    let broken = [
        "", "nan", "-NaN", "+1", "01", "1.", ".5", "1.e999", "NaNNaN", "xNaN", "{NaN:1}", "1e400x",
        "[1,]", "-", "[NaN", "\"abc", "[1}", &long,
    ];
    for text in broken {
        assert!(loads(text).is_err(), "{text:.20}");
    }
    let deep = format!("{}x{}", "[".repeat(200), "]".repeat(200));
    assert!(loads(&deep).is_err());
}

#[test]
fn a_body_holds_the_pieces_and_a_frame_does_not() {
    let value = loads(r#"{"a":[NaN,{"b":12345678901234567890123}],"c":"x"}"#).unwrap();
    let body = unfold(serde_json::to_string(&value).unwrap());
    assert_eq!(body, r#"{"a":[NaN,{"b":12345678901234567890123}],"c":"x"}"#);
    let settled = settled(value);
    assert_eq!(settled["a"][0], Value::Null);
    assert_eq!(settled["a"][1]["b"].as_f64(), Some(1.2345678901234568e22));
    assert_eq!(settled["c"], "x");
}

#[test]
fn keys_are_sorted_at_every_level() {
    let one = json!({"b": [{"z": 1, "a": 2}], "a": null});
    assert_eq!(
        dumps(&sorted(&one)),
        r#"{"a": null, "b": [{"a": 2, "z": 1}]}"#
    );
}

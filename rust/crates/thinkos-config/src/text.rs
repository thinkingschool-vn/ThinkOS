/// What `str.strip()` of Python removes: Unicode white space, and the four separators U+001C to U+001F.
fn is_space(c: char) -> bool {
    c.is_whitespace() || ('\x1c'..='\x1f').contains(&c)
}

pub(crate) fn strip(text: &str) -> &str {
    text.trim_matches(is_space)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strips_exactly_what_python_strips() {
        let fixtures: serde_json::Value =
            serde_json::from_str(include_str!("../tests/fixtures/parity.json")).unwrap();
        let python: Vec<u64> = fixtures["spaces"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(serde_json::Value::as_u64)
            .collect();
        let here: Vec<u64> = (0..=char::MAX as u32)
            .filter(|point| char::from_u32(*point).is_some_and(is_space))
            .map(u64::from)
            .collect();
        assert_eq!(here, python);
    }
}

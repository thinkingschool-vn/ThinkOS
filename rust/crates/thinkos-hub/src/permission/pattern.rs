/// `fnmatch.fnmatchcase`: `*`, `?` and `[...]`, over the whole name.
pub(crate) fn matches(name: &str, pattern: &str) -> bool {
    let name: Vec<char> = name.chars().collect();
    let pattern: Vec<char> = pattern.chars().collect();
    let (mut at, mut next) = (0, 0);
    // Where to go on after the last star when a later part does not fit.
    let mut star: Option<(usize, usize)> = None;
    while at < name.len() {
        if pattern.get(next) == Some(&'*') {
            star = Some((at, next + 1));
            next += 1;
        } else if let Some(length) = one(&pattern[next..], name[at]) {
            at += 1;
            next += length;
        } else if let Some((from, after)) = star {
            star = Some((from + 1, after));
            at = from + 1;
            next = after;
        } else {
            return false;
        }
    }
    pattern[next..].iter().all(|&c| c == '*')
}

/// The length of the first element of `pattern` when it accepts `c`.
fn one(pattern: &[char], c: char) -> Option<usize> {
    match *pattern.first()? {
        '?' => Some(1),
        '[' => match set_end(pattern) {
            Some(end) => in_set(&pattern[1..end], c).then_some(end + 1),
            None => (c == '[').then_some(1),
        },
        other => (other == c).then_some(1),
    }
}

/// A `]` right at the start belongs to the set.
fn set_end(pattern: &[char]) -> Option<usize> {
    let mut from = 1;
    if pattern.get(from) == Some(&'!') {
        from += 1;
    }
    if pattern.get(from) == Some(&']') {
        from += 1;
    }
    let length = pattern.get(from..)?.iter().position(|&c| c == ']')?;
    Some(from + length)
}

fn in_set(set: &[char], c: char) -> bool {
    let (negated, mut set) = match set {
        ['!', rest @ ..] => (true, rest),
        _ => (false, set),
    };
    let mut found = false;
    while let [first, rest @ ..] = set {
        match rest {
            ['-', last, rest @ ..] => {
                found |= (*first..=*last).contains(&c);
                set = rest;
            }
            _ => {
                found |= *first == c;
                set = rest;
            }
        }
    }
    found != negated
}

#[cfg(test)]
mod tests {
    use super::matches;

    #[test]
    fn stars_sets_and_question_marks() {
        let cases = [
            ("gmail_send_message", "*send*", true),
            ("send", "*send*", true),
            ("sen", "*send*", false),
            ("mark_x_spam", "*_mark_*_spam", false),
            ("gmail_mark_x_spam", "*_mark_*_spam", true),
            ("aXbXc", "a*b*c", true),
            ("aXbXcd", "a*b*c", false),
            ("", "*", true),
            ("", "?", false),
            ("a.c", "a.c", true),
            ("abc", "a.c", false),
            ("a1", "a[0-9]", true),
            ("ax", "a[!0-9]", true),
            ("a]", "a[]]", true),
            ("a-", "a[b-]", true),
            ("a[", "a[", true),
            ("ab", "a[z-a]", false),
        ];
        for (name, pattern, expected) in cases {
            assert_eq!(matches(name, pattern), expected, "{name} {pattern}");
        }
    }
}

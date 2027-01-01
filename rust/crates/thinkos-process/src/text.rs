/// Turns reads that can end anywhere into text. Invalid bytes become U+FFFD.
#[derive(Default)]
pub(crate) struct TextDecoder {
    /// The start of a character whose rest has not come yet: three bytes at most.
    pending: Vec<u8>,
}

impl TextDecoder {
    pub(crate) fn push(&mut self, bytes: &[u8]) -> String {
        let mut data = std::mem::take(&mut self.pending);
        data.extend_from_slice(bytes);
        self.pending = data.split_off(data.len() - cut_character(&data));
        String::from_utf8_lossy(&data).into_owned()
    }

    /// What is left when the stream ends inside a character.
    pub(crate) fn finish(&mut self) -> String {
        String::from_utf8_lossy(&std::mem::take(&mut self.pending)).into_owned()
    }
}

/// How many bytes at the end are the start of a character that is not complete.
fn cut_character(data: &[u8]) -> usize {
    let tail = data
        .utf8_chunks()
        .last()
        .map_or(&[][..], |last| last.invalid());
    match std::str::from_utf8(tail) {
        Err(error) if error.error_len().is_none() => tail.len(),
        _ => 0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn decode(raw: &[u8], size: usize) -> String {
        let mut decoder = TextDecoder::default();
        let mut text: String = raw.chunks(size).map(|chunk| decoder.push(chunk)).collect();
        text += &decoder.finish();
        text
    }

    #[test]
    fn any_split_gives_the_same_text() {
        let cases: [&[u8]; 5] = [
            "Tiếng Việt 🙂 xong\n".as_bytes(),
            b"a\xff\xfeb\xe1\xba\n",
            b"\xf0\x9f\x99",
            b"\xe1\xba\xf0\x9f\x99\x82",
            b"",
        ];
        for raw in cases {
            let whole = String::from_utf8_lossy(raw);
            for size in 1..=raw.len().max(1) {
                assert_eq!(decode(raw, size), whole, "{raw:?} in pieces of {size}");
            }
        }
    }

    #[test]
    fn a_complete_character_is_not_held_back() {
        let mut decoder = TextDecoder::default();
        assert_eq!(decoder.push("ế".as_bytes()), "ế");
        assert_eq!(decoder.push(&"🙂".as_bytes()[..3]), "");
        assert_eq!(decoder.push(&"🙂".as_bytes()[3..]), "🙂");
    }
}

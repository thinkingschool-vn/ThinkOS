//! The check of server/totp.py for six digit codes (RFC 6238).

use hmac::{Hmac, KeyInit, Mac};
use sha1::Sha1;
use subtle::ConstantTimeEq;

use crate::text::strip;

const PERIOD_SECONDS: u64 = 30;
const DIGITS: usize = 6;

/// The time step the code belongs to, one step either side of now and later than `last_step`, which was spent already.
/// The outer `None` means that the key is not one this side can read.
pub(crate) fn matching_step(
    secret: &str,
    code: &str,
    last_step: u64,
    unix_seconds: u64,
) -> Option<Option<u64>> {
    let digits: String = code.chars().filter(char::is_ascii_digit).collect();
    if digits.len() != DIGITS || strip(secret).is_empty() {
        return Some(None);
    }
    let key = base32(secret)?;
    let now = unix_seconds / PERIOD_SECONDS;
    for step in now.saturating_sub(1)..=now + 1 {
        if step > last_step && bool::from(code_of(&key, step)?.as_bytes().ct_eq(digits.as_bytes()))
        {
            return Some(Some(step));
        }
    }
    Some(None)
}

fn code_of(key: &[u8], step: u64) -> Option<String> {
    let mut mac = Hmac::<Sha1>::new_from_slice(key).ok()?;
    mac.update(&step.to_be_bytes());
    let digest = mac.finalize().into_bytes();
    let offset = usize::from(digest[digest.len() - 1] & 0x0f);
    let word = u32::from_be_bytes(digest.get(offset..offset + 4)?.try_into().ok()?);
    Some(format!("{:06}", (word & 0x7fff_ffff) % 1_000_000))
}

/// Base32 as `totp._giai_secret` reads it: spaces and letter case do not count, the padding may be left out.
fn base32(secret: &str) -> Option<Vec<u8>> {
    let mut text = strip(secret).replace(' ', "").to_ascii_uppercase();
    text.extend(std::iter::repeat_n('=', (8 - text.len() % 8) % 8));
    let data = text.trim_end_matches('=');
    // The paddings Python accepts.
    if !text.len().is_multiple_of(8) || !matches!(text.len() - data.len(), 0 | 1 | 3 | 4 | 6) {
        return None;
    }
    let (mut buffer, mut bits, mut bytes) = (0u32, 0u32, Vec::new());
    for letter in data.bytes() {
        let value = match letter {
            b'A'..=b'Z' => letter - b'A',
            b'2'..=b'7' => letter - b'2' + 26,
            _ => return None,
        };
        buffer = (buffer << 5 | u32::from(value)) & 0x0fff;
        bits += 5;
        if bits >= 8 {
            bits -= 8;
            bytes.push((buffer >> bits) as u8);
        }
    }
    Some(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    // "12345678901234567890", the key of the test vectors in RFC 6238.
    const RFC_SECRET: &str = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ";

    #[test]
    fn matches_the_rfc_vectors() {
        for (time, code) in [
            (59, "287082"),
            (1_111_111_109, "081804"),
            (1_234_567_890, "005924"),
            (2_000_000_000, "279037"),
        ] {
            let step = matching_step(RFC_SECRET, code, 0, time);
            assert_eq!(step, Some(Some(time / PERIOD_SECONDS)), "{time}");
        }
    }

    #[test]
    fn reads_base32_the_way_python_does() {
        assert_eq!(base32(" mz xw6 "), Some(b"foo".to_vec()));
        assert_eq!(base32("MZXW6==="), Some(b"foo".to_vec()));
        for bad in ["M", "MZX", "MZXW61", "MZ=XW6", "========", "MZXW6Y!"] {
            assert_eq!(base32(bad), None, "{bad}");
        }
    }

    #[test]
    fn an_unreadable_key_matters_only_for_six_digits() {
        assert_eq!(matching_step("not base32!", "123456", 0, 90), None);
        assert_eq!(matching_step("not base32!", "ABCD-EFGH", 0, 90), Some(None));
    }
}

//! Reading a Fernet token (AES-128-CBC with HMAC-SHA256) as Python's `cryptography` writes it. Nothing is encrypted here.

use aes::Aes128;
use base64::{Engine, engine::general_purpose::URL_SAFE};
use cbc::cipher::{BlockModeDecrypt, KeyIvInit, block_padding::Pkcs7};
use hmac::{Hmac, KeyInit, Mac};
use sha2::Sha256;

const VERSION: u8 = 0x80;
const TIMESTAMP_END: usize = 9;
const IV_END: usize = 25;
const MAC_LEN: usize = 32;
const HALF_KEY: usize = 16;

/// The text inside `token`, or `None` for any problem. `key_file` is the content of `.secret_key`. The age of the token
/// is not checked, as in Python.
pub(crate) fn decrypt(key_file: &[u8], token: &str) -> Option<String> {
    // The characters `bytes.strip` removes.
    let blank = |byte: &u8| byte.is_ascii_whitespace() || *byte == 0x0b;
    let start = key_file.iter().position(|byte| !blank(byte))?;
    let end = key_file.iter().rposition(|byte| !blank(byte))?;
    let key = URL_SAFE.decode(&key_file[start..=end]).ok()?;
    let (signing, encryption) = key.split_at_checked(HALF_KEY)?;
    let encryption: [u8; HALF_KEY] = encryption.try_into().ok()?;

    let raw = URL_SAFE.decode(token).ok()?;
    let (signed, mac) = raw.split_at_checked(raw.len().checked_sub(MAC_LEN)?)?;
    if signed.len() < IV_END || signed[0] != VERSION {
        return None;
    }
    // The signature comes first, in constant time: nothing unsigned is ever decrypted.
    let mut expected = Hmac::<Sha256>::new_from_slice(signing).ok()?;
    expected.update(signed);
    expected.verify_slice(mac).ok()?;

    let iv: [u8; HALF_KEY] = signed[TIMESTAMP_END..IV_END].try_into().ok()?;
    let plain = cbc::Decryptor::<Aes128>::new(&encryption.into(), &iv.into())
        .decrypt_padded_vec::<Pkcs7>(&signed[IV_END..])
        .ok()?;
    String::from_utf8(plain).ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    // The vector of the Fernet specification (github.com/fernet/spec, generate.json).
    const SPEC_KEY: &[u8] = b"cw_0x689RpI-jtRR7oE8h_eQsKImvJapLeSbXpwF4e4=";
    const SPEC_TOKEN: &str = "gAAAAAAdwJ6wAAECAwQFBgcICQoLDA0ODy021cpGVWKZ_eEwCGM4BLLF_5CV9dOPmrhuVUPgJobwOz7JcbmrR64jVmpU4IwqDA==";

    #[test]
    fn reads_the_specification_vector() {
        assert_eq!(decrypt(SPEC_KEY, SPEC_TOKEN).as_deref(), Some("hello"));
    }

    #[test]
    fn every_changed_byte_and_every_cut_is_refused() {
        let raw = URL_SAFE.decode(SPEC_TOKEN).unwrap();
        for at in 0..raw.len() {
            let mut changed = raw.clone();
            changed[at] ^= 1;
            assert_eq!(
                decrypt(SPEC_KEY, &URL_SAFE.encode(changed)),
                None,
                "byte {at}"
            );
        }
        for length in 0..raw.len() {
            let cut = URL_SAFE.encode(&raw[..length]);
            assert_eq!(decrypt(SPEC_KEY, &cut), None, "length {length}");
        }
    }

    #[test]
    fn a_bad_key_is_refused() {
        for key in [
            &b""[..],
            b"  \n",
            b"abc",
            b"c2hvcnQ=",
            b"not base64 at all!",
        ] {
            assert_eq!(decrypt(key, SPEC_TOKEN), None);
        }
    }
}

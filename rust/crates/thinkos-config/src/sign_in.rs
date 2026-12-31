use std::fmt::Write;

use sha2::{Digest, Sha256};
use subtle::ConstantTimeEq;
use thinkos_types::bridge::{PROTOCOL_VERSION, SignInVerdict};

use crate::{Snapshot, settings::Account, text::strip, totp};

// As hash_password in server/config.py.
const PBKDF2_ROUNDS: u32 = 120_000;

/// Checks a password and a second-factor code against `settings`. `None` when this side cannot tell for sure: Python then
/// checks by itself. Blocking and slow on purpose (password hashing).
pub fn judge(
    settings: &Snapshot,
    password: &str,
    code: &str,
    unix_seconds: u64,
) -> Option<SignInVerdict> {
    let account = settings.account()?;
    // Python counts digits and upper-cases letters outside ASCII by rules not copied here.
    if !code.is_ascii() {
        return None;
    }
    let password_ok = verify_password(account, password);
    let typed = strip(code);
    // Recovery codes are left to Python, which knows whether the name is right. Hashing them here only after a right
    // password would tell by the time it takes that the password is right, whatever the name.
    let totp_step = if password_ok && account.two_factor && !typed.is_empty() {
        totp::matching_step(&account.totp_secret, typed, account.last_step, unix_seconds)?
    } else {
        None
    };
    Some(SignInVerdict {
        v: PROTOCOL_VERSION,
        auth: auth_digest(account),
        password_sha256: sha256_hex(password),
        code_sha256: sha256_hex(code),
        password_ok,
        totp_step,
    })
}

/// The password as typed, then without the white space around it. Always both, so that a hit and a miss cost the same.
fn verify_password(account: &Account, password: &str) -> bool {
    let cleaned = strip(password);
    !cleaned.is_empty()
        && [password, cleaned]
            .map(|candidate| hashes_to(candidate, &account.salt, &account.password_hash))
            .contains(&true)
}

/// The salt is used as its text, not as the bytes its hex digits stand for.
fn hashes_to(text: &str, salt: &str, expected: &str) -> bool {
    let hash =
        pbkdf2::pbkdf2_hmac_array::<Sha256, 32>(text.as_bytes(), salt.as_bytes(), PBKDF2_ROUNDS);
    hex(&hash).as_bytes().ct_eq(expected.as_bytes()).into()
}

/// What the check was made against, field by field as section 2.4 of docs/dev/rust/dot-2-dac-ta.md lists them.
fn auth_digest(account: &Account) -> String {
    let flag = if account.two_factor { "1" } else { "0" };
    let mut lines = vec![
        account.password_hash.clone(),
        account.salt.clone(),
        flag.to_owned(),
        account.totp_secret.clone(),
    ];
    lines.extend(
        account
            .recovery
            .iter()
            .map(|entry| format!("{}:{}", entry.hash, entry.salt)),
    );
    sha256_hex(&lines.join("\n"))
}

fn sha256_hex(text: &str) -> String {
    hex(&Sha256::digest(text.as_bytes()))
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut out, byte| {
        // Writing to a String cannot fail.
        let _ = write!(out, "{byte:02x}");
        out
    })
}

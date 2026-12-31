use std::{
    fmt, fs, io,
    path::{Path, PathBuf},
    sync::{Arc, Mutex, PoisonError},
    thread,
    time::{Duration, SystemTime},
};

use serde_json::{Map, Value};
use thiserror::Error;

use crate::fernet;

const SETTINGS_FILE: &str = "settings.json";
const KEY_FILE: &str = ".secret_key";
// As server/config.py: a scanner, a sync tool or a save in progress can hold the file for some milliseconds.
const READ_TRIES: u32 = 6;
const READ_PAUSE: Duration = Duration::from_millis(30);

#[derive(Debug, Error)]
pub enum SettingsError {
    #[error("settings.json cannot be read: {0}")]
    Read(#[from] io::Error),
    #[error("settings.json is not valid")]
    Invalid,
}

/// Why one read failed.
enum Failure {
    /// Maybe only for a moment.
    Again(SettingsError),
    /// The same broken file as before.
    Known,
}

impl<E: Into<SettingsError>> From<E> for Failure {
    fn from(error: E) -> Self {
        Self::Again(error.into())
    }
}

impl Failure {
    fn into_error(self) -> SettingsError {
        match self {
            Self::Again(error) => error,
            Self::Known => SettingsError::Invalid,
        }
    }
}

/// Modification time and size: a file is read again only when one of them changes.
type Stamp = (SystemTime, u64);
/// `None` in place of the snapshot: this file is not valid, and reading it again changes nothing.
type Cached = Option<(Signature, Option<Arc<Snapshot>>)>;

#[derive(Debug, Clone, PartialEq, Eq)]
struct Signature {
    settings: Stamp,
    key: Option<Stamp>,
}

/// Reads `settings.json` of one state folder. Blocking: call it off the async threads.
#[derive(Clone)]
pub struct SettingsReader {
    state_dir: PathBuf,
    cache: Arc<Mutex<Cached>>,
}

impl fmt::Debug for SettingsReader {
    /// Without the cache, which holds the account.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("SettingsReader")
            .field("state_dir", &self.state_dir)
            .finish_non_exhaustive()
    }
}

impl SettingsReader {
    pub fn new(state_dir: impl Into<PathBuf>) -> Self {
        Self {
            state_dir: state_dir.into(),
            cache: Arc::default(),
        }
    }

    /// The settings as they are on disk now.
    pub fn snapshot(&self) -> Result<Arc<Snapshot>, SettingsError> {
        let mut tries = 1;
        loop {
            match self.read_once(tries == READ_TRIES) {
                Err(Failure::Again(_)) if tries < READ_TRIES => {
                    thread::sleep(READ_PAUSE * tries);
                    tries += 1;
                }
                result => return result.map_err(Failure::into_error),
            }
        }
    }

    /// `last` is the try whose verdict on a broken file is kept.
    fn read_once(&self, last: bool) -> Result<Arc<Snapshot>, Failure> {
        let path = self.state_dir.join(SETTINGS_FILE);
        let key_path = self.state_dir.join(KEY_FILE);
        let Some(settings) = stamp(&path)? else {
            return Ok(Arc::default());
        };
        let signature = Signature {
            settings,
            key: stamp(&key_path)?,
        };
        if let Some((cached, snapshot)) = &*self.lock()
            && *cached == signature
        {
            return snapshot.clone().ok_or(Failure::Known);
        }
        let Some(bytes) = if_present(fs::read(&path))? else {
            return Ok(Arc::default());
        };
        let snapshot = serde_json::from_slice::<Map<String, Value>>(&bytes)
            .map_err(|_| SettingsError::Invalid)
            .and_then(|tree| Snapshot::parse(&tree, &key_path))
            .map(Arc::new);
        if last && matches!(snapshot, Err(SettingsError::Invalid)) {
            *self.lock() = Some((signature, None));
        } else if let Ok(snapshot) = &snapshot {
            *self.lock() = Some((signature, Some(Arc::clone(snapshot))));
        }
        Ok(snapshot?)
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, Cached> {
        self.cache.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// `None` for a file that is not there; every other failure stays a failure.
fn if_present<T>(result: io::Result<T>) -> io::Result<Option<T>> {
    match result {
        Ok(value) => Ok(Some(value)),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    }
}

fn stamp(path: &Path) -> io::Result<Option<Stamp>> {
    if_present(fs::metadata(path))?
        .map(|meta| Ok((meta.modified()?, meta.len())))
        .transpose()
}

/// One read of the settings.
#[derive(Default)]
pub struct Snapshot {
    has_password: bool,
    account: Option<Account>,
}

impl fmt::Debug for Snapshot {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Snapshot")
            .field("has_password", &self.has_password)
            .finish_non_exhaustive()
    }
}

/// The owner's sign-in data. No `Debug`: it must not reach a log.
pub(crate) struct Account {
    pub(crate) password_hash: String,
    pub(crate) salt: String,
    pub(crate) two_factor: bool,
    /// The decrypted 2FA key, empty when there is none or it cannot be decrypted.
    pub(crate) totp_secret: String,
    pub(crate) last_step: u64,
    pub(crate) recovery: Vec<RecoveryCode>,
}

pub(crate) struct RecoveryCode {
    pub(crate) hash: String,
    pub(crate) salt: String,
}

impl Snapshot {
    /// The owner has set a password, so every page asks for sign-in.
    pub fn has_password(&self) -> bool {
        self.has_password
    }

    pub(crate) fn account(&self) -> Option<&Account> {
        self.account.as_ref()
    }

    fn parse(tree: &Map<String, Value>, key_path: &Path) -> Result<Self, SettingsError> {
        let auth = match tree.get("auth") {
            None => return Ok(Self::default()),
            Some(Value::Object(auth)) => auth,
            // Whether there is a password cannot be told.
            Some(_) => return Err(SettingsError::Invalid),
        };
        let has_password = auth.get("password_hash").is_some_and(truthy);
        let account = match has_password.then(|| Fields::of(auth)).flatten() {
            None => None,
            Some(fields) => Some(Account {
                totp_secret: open_secret(fields.stored_secret, key_path)?,
                password_hash: fields.password_hash,
                salt: fields.salt,
                two_factor: fields.two_factor,
                last_step: fields.last_step,
                recovery: fields.recovery,
            }),
        };
        Ok(Self {
            has_password,
            account,
        })
    }
}

/// The account as written, only when every field has the type Python writes.
struct Fields<'a> {
    password_hash: String,
    salt: String,
    two_factor: bool,
    stored_secret: &'a str,
    last_step: u64,
    recovery: Vec<RecoveryCode>,
}

impl<'a> Fields<'a> {
    fn of(auth: &'a Map<String, Value>) -> Option<Self> {
        let password_hash = ascii(auth.get("password_hash")?)?;
        // Python hashes with a random salt when this one is empty.
        let salt = auth.get("salt")?.as_str().filter(|salt| !salt.is_empty())?;
        let mut fields = Self {
            password_hash,
            salt: salt.to_owned(),
            two_factor: false,
            stored_secret: "",
            last_step: 0,
            recovery: Vec::new(),
        };
        let totp = match set(auth.get("totp")) {
            None => return Some(fields),
            Some(totp) => totp.as_object()?,
        };
        if let Some(enabled) = set(totp.get("enabled")) {
            fields.two_factor = enabled.as_bool()?;
        }
        if let Some(secret) = set(totp.get("secret")) {
            fields.stored_secret = secret.as_str()?;
        }
        if let Some(step) = set(totp.get("last_step")) {
            fields.last_step = step.as_u64()?;
        }
        if let Some(list) = set(totp.get("recovery")) {
            fields.recovery = list
                .as_array()?
                .iter()
                .map(|entry| {
                    Some(RecoveryCode {
                        hash: ascii(entry.get("hash")?)?,
                        salt: entry.get("salt")?.as_str()?.to_owned(),
                    })
                })
                .collect::<Option<_>>()?;
        }
        Some(fields)
    }
}

/// `null` counts as not set.
fn set(value: Option<&Value>) -> Option<&Value> {
    value.filter(|value| !value.is_null())
}

/// Python refuses to compare text outside ASCII in constant time, so no hash may hold any.
fn ascii(value: &Value) -> Option<String> {
    value
        .as_str()
        .filter(|text| text.is_ascii())
        .map(str::to_owned)
}

/// As `bool()` in Python.
fn truthy(value: &Value) -> bool {
    match value {
        Value::Null => false,
        Value::Bool(flag) => *flag,
        Value::Number(number) => number.as_f64() != Some(0.0),
        Value::String(text) => !text.is_empty(),
        Value::Array(items) => !items.is_empty(),
        Value::Object(map) => !map.is_empty(),
    }
}

/// The forms of server/secrets_store.py. A value this machine's key cannot open is empty there too. A key file that is
/// there but cannot be read is an error, so that the empty answer is never cached.
fn open_secret(stored: &str, key_path: &Path) -> io::Result<String> {
    if let Some(token) = stored.strip_prefix("enc:") {
        let key = if_present(fs::read(key_path))?;
        return Ok(key
            .and_then(|key| fernet::decrypt(&key, token))
            .unwrap_or_default());
    }
    Ok(stored.strip_prefix("plain:").unwrap_or(stored).to_owned())
}

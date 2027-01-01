//! Numbers inside tagged and flattened types.
//!
//! With `arbitrary_precision`, serde_json gives a number that serde had to put aside (it reads the tag first) in a shape
//! that `u64` and `f64` do not know. `Value` knows it, so each numeric field of such a type is read through one:
//! `#[serde(deserialize_with = "plain")]`, with `default` when it may be missing. Not for a field that holds a `Value` of its
//! own: what serde put aside is exact, and the second reading rounds numbers of more than 38 digits.

use serde::{Deserialize, Deserializer, de::DeserializeOwned, de::Error};
use serde_json::Value;

/// A field of a type that serde reads in two steps.
pub fn plain<'de, D, T>(deserializer: D) -> Result<T, D::Error>
where
    D: Deserializer<'de>,
    T: DeserializeOwned,
{
    // Without the reason: it can quote a value, and some values are keys.
    serde_json::from_value(Value::deserialize(deserializer)?)
        .map_err(|_| D::Error::custom("a field has the wrong type"))
}

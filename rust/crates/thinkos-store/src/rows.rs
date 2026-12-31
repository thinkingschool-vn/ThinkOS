//! SQLite rows as the dicts Python makes of them.

use rusqlite::types::{Value, ValueRef};
use rusqlite::{Connection, Row, params_from_iter};

use crate::StoreError;
use crate::pyjson::{Json, Object};

pub(crate) fn json(value: ValueRef<'_>) -> Result<Json, StoreError> {
    Ok(match value {
        ValueRef::Null => Json::Null,
        ValueRef::Integer(n) => Json::Int(n),
        ValueRef::Real(f) => Json::Float(f),
        ValueRef::Text(bytes) => Json::Str(
            std::str::from_utf8(bytes)
                .map_err(|_| StoreError::Unsupported("text that is not UTF-8"))?
                .to_owned(),
        ),
        ValueRef::Blob(_) => return Err(StoreError::Unsupported("a blob")),
    })
}

/// `dict(row)`: the columns in the order of the statement; of two with one name the first counts.
pub(crate) fn object(row: &Row<'_>) -> Result<Object, StoreError> {
    let statement = row.as_ref();
    let mut object = Object::with_capacity(statement.column_count());
    for i in 0..statement.column_count() {
        let name = statement.column_name(i)?;
        if !object.contains_key(name) {
            object.insert(name.to_owned(), json(row.get_ref(i)?)?);
        }
    }
    Ok(object)
}

pub(crate) fn all(
    conn: &Connection,
    sql: &str,
    params: &[Value],
) -> Result<Vec<Object>, StoreError> {
    let mut statement = conn.prepare_cached(sql)?;
    let mut rows = statement.query(params_from_iter(params))?;
    let mut out = Vec::new();
    while let Some(row) = rows.next()? {
        out.push(object(row)?);
    }
    Ok(out)
}

/// `n` question marks for an `IN (...)`.
pub(crate) fn marks(n: usize) -> String {
    vec!["?"; n].join(",")
}

pub(crate) fn text(value: &str) -> Value {
    Value::Text(value.to_owned())
}

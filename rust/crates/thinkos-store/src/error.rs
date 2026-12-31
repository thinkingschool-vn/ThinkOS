/// Why this crate does not answer. The caller lets Python answer instead.
#[derive(Debug, thiserror::Error)]
pub enum StoreError {
    #[error("chat database: {0}")]
    Sqlite(#[from] rusqlite::Error),
    #[error("the plan names another database than this store")]
    OtherDatabase,
    #[error("nobody waits for the answer any more")]
    Cancelled,
    /// Stored data that Python would treat in a way this crate does not copy.
    #[error("data left to Python: {0}")]
    Unsupported(&'static str),
}

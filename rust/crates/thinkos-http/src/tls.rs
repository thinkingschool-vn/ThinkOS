//! TLS with the certificates Python trusts, and no others.

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, PoisonError};
use std::time::SystemTime;
use std::{fs, io};

use rustls::crypto::aws_lc_rs;
use rustls::pki_types::CertificateDer;
use rustls::pki_types::pem::PemObject;
use rustls::{ClientConfig, Error, RootCertStore};
use thinkos_types::line::Net;

use crate::Problem;
use crate::trusted::Trusted;

/// Where the certificates are, and when they changed last.
type Source = (Option<String>, Option<String>, Option<SystemTime>);

const HASH_DIGITS: usize = 8;

/// `Err` when the certificates cannot be read: then plain http still works.
fn config(net: &Net) -> Result<Arc<ClientConfig>, Problem> {
    let trusted = certificates(net).map_err(|error| {
        Problem::new(
            "ConnectError",
            format!("cannot read the trusted certificates: {error}"),
        )
    })?;
    with_roots(trusted).map_err(|error| Problem::new("ConnectError", error.to_string()))
}

/// Reading some hundred certificates takes longer than a request, so what was read last is kept until it changes.
pub fn shared_config(net: &Net) -> Result<Arc<ClientConfig>, Problem> {
    static LAST: Mutex<Option<(Source, Arc<ClientConfig>)>> = Mutex::new(None);
    let changed = net.ca_file.as_ref().or(net.ca_dir.as_ref());
    let changed = changed.and_then(|path| fs::metadata(path).ok()?.modified().ok());
    let source = (net.ca_file.clone(), net.ca_dir.clone(), changed);
    let mut last = LAST.lock().unwrap_or_else(PoisonError::into_inner);
    if let Some((known, config)) = &*last
        && *known == source
    {
        return Ok(Arc::clone(config));
    }
    let config = config(net)?;
    *last = Some((source, Arc::clone(&config)));
    Ok(config)
}

/// A client that trusts nobody, for plain http.
pub fn trusting_nobody() -> Result<Arc<ClientConfig>, Problem> {
    with_roots(Vec::new()).map_err(|error| Problem::new("ConnectError", error.to_string()))
}

fn certificates(net: &Net) -> io::Result<Vec<CertificateDer<'static>>> {
    match (&net.ca_file, &net.ca_dir) {
        (Some(file), _) => certificates_in(Path::new(file)),
        (None, Some(dir)) => certificates_of_folder(Path::new(dir)),
        (None, None) => Ok(Vec::new()),
    }
}

/// What is no certificate is passed over: bundles hold comments and now and then a broken entry.
fn certificates_in(file: &Path) -> io::Result<Vec<CertificateDer<'static>>> {
    let text = fs::read(file)?;
    let found = CertificateDer::pem_slice_iter(&text).filter_map(Result::ok);
    Ok(found.collect())
}

/// An entry that cannot be read, such as a link to nowhere, is no reason to do without the others.
fn certificates_of_folder(dir: &Path) -> io::Result<Vec<CertificateDer<'static>>> {
    let (mut found, mut problem) = (Vec::new(), None);
    for file in hashed_files(dir)? {
        match certificates_in(&file) {
            Ok(more) => found.extend(more),
            Err(error) => {
                tracing::warn!(%error, file = %file.display(), "a trusted certificate cannot be read");
                problem = Some(error);
            }
        }
    }
    match problem {
        Some(error) if found.is_empty() => Err(error),
        _ => Ok(found),
    }
}

/// OpenSSL reads only names such as `5ed36f99.0` in a folder of certificates, which `c_rehash` makes.
fn hashed_files(dir: &Path) -> io::Result<Vec<PathBuf>> {
    let mut files = Vec::new();
    for entry in fs::read_dir(dir)? {
        let Ok(path) = entry.map(|entry| entry.path()) else {
            continue;
        };
        let name = path.file_name().and_then(|name| name.to_str());
        if name.is_some_and(is_hashed) {
            files.push(path);
        }
    }
    Ok(files)
}

fn is_hashed(name: &str) -> bool {
    name.split_once('.').is_some_and(|(hash, number)| {
        hash.len() == HASH_DIGITS
            && hash.bytes().all(|byte| byte.is_ascii_hexdigit())
            && !number.is_empty()
            && number.bytes().all(|byte| byte.is_ascii_digit())
    })
}

fn with_roots(trusted: Vec<CertificateDer<'static>>) -> Result<Arc<ClientConfig>, Error> {
    let provider = Arc::new(aws_lc_rs::default_provider());
    let mut roots = RootCertStore::empty();
    roots.add_parsable_certificates(trusted.iter().cloned());
    let builder = ClientConfig::builder_with_provider(Arc::clone(&provider))
        .with_safe_default_protocol_versions()?;
    let mut config = if roots.is_empty() {
        builder.with_root_certificates(roots).with_no_client_auth()
    } else {
        let verifier = Trusted::new(roots, trusted, provider)?;
        builder
            .dangerous()
            .with_custom_certificate_verifier(Arc::new(verifier))
            .with_no_client_auth()
    };
    config.alpn_protocols = vec![b"http/1.1".to_vec()];
    Ok(Arc::new(config))
}

#[cfg(test)]
mod tests {
    use super::is_hashed;

    #[test]
    fn a_folder_is_read_by_the_names_openssl_looks_for() {
        assert!(is_hashed("5ed36f99.0"));
        for other in [
            "ca.pem",
            "5ed36f99",
            "5ed36f99.",
            "5ed36f99.r0",
            "5ed36f9.0",
        ] {
            assert!(!is_hashed(other), "{other}");
        }
    }
}

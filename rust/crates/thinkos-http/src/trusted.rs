//! Which servers the listed certificates vouch for, by the rules of OpenSSL where those of rustls differ. To rustls a
//! listed certificate is only a name and a key: how old it is and who signed it play no part.

use std::sync::Arc;

use rustls::client::danger::{HandshakeSignatureValid, ServerCertVerified, ServerCertVerifier};
use rustls::client::{WebPkiServerVerifier, verify_server_name};
use rustls::crypto::{CryptoProvider, WebPkiSupportedAlgorithms};
use rustls::pki_types::{CertificateDer, ServerName, TrustAnchor, UnixTime};
use rustls::server::ParsedCertificate;
use rustls::{CertificateError, DigitallySignedStruct, Error, RootCertStore, SignatureScheme};
use webpki::{EndEntityCert, KeyUsage, anchor_from_trusted_cert};

/// The extension that says what a certificate is for, and the word for servers in it, as they stand in the certificate.
const USAGE: &[u8] = b"\x06\x03\x55\x1d\x25";
const FOR_SERVERS: &[u8] = b"\x06\x08\x2b\x06\x01\x05\x05\x07\x03\x01";
const CRITICAL: &[u8] = b"\x01\x01\xff";

/// The usual check, and one more way to pass it that OpenSSL has too: a server may show a certificate that is itself in
/// the trusted list although it is marked as a CA, as the self signed ones of a gateway at home are.
#[derive(Debug)]
pub struct Trusted {
    usual: Arc<WebPkiServerVerifier>,
    listed: Vec<CertificateDer<'static>>,
    algorithms: WebPkiSupportedAlgorithms,
}

impl Trusted {
    pub fn new(
        roots: RootCertStore,
        listed: Vec<CertificateDer<'static>>,
        provider: Arc<CryptoProvider>,
    ) -> Result<Self, Error> {
        let algorithms = provider.signature_verification_algorithms;
        let usual = WebPkiServerVerifier::builder_with_provider(Arc::new(roots), provider)
            .build()
            .map_err(|error| Error::General(error.to_string()))?;
        Ok(Self {
            usual,
            listed,
            algorithms,
        })
    }

    /// Whether the chain still holds when only current roots end it. What else is listed may stand in its middle.
    fn ends_at_a_root(
        &self,
        shown: &CertificateDer<'_>,
        between: &[CertificateDer<'_>],
        now: UnixTime,
    ) -> bool {
        let (roots, others): (Vec<_>, Vec<_>) =
            self.listed.iter().partition(|listed| is_root(listed, now));
        if others.is_empty() {
            return true;
        }
        let anchors: Vec<TrustAnchor<'_>> = roots
            .into_iter()
            .filter_map(|root| anchor_from_trusted_cert(root).ok())
            .collect();
        let between: Vec<CertificateDer<'_>> = between.iter().chain(others).cloned().collect();
        EndEntityCert::try_from(shown).is_ok_and(|shown| {
            let usage = KeyUsage::server_auth();
            shown
                .verify_for_usage(
                    self.algorithms.all,
                    &anchors,
                    &between,
                    now,
                    usage,
                    None,
                    None,
                )
                .is_ok()
        })
    }
}

/// Signed by itself, and neither too old nor too new.
fn is_root(listed: &CertificateDer<'_>, now: UnixTime) -> bool {
    let Ok(cert) = EndEntityCert::try_from(listed) else {
        return false;
    };
    // The dates are looked at before anything else, so that without anchors every other answer means they are right.
    let usage = KeyUsage::server_auth();
    let checked = cert.verify_for_usage(&[], &[], &[], now, usage, None, None);
    let out_of_date = matches!(
        checked,
        Err(webpki::Error::CertExpired { .. } | webpki::Error::CertNotValidYet { .. })
    );
    cert.subject() == cert.issuer() && !out_of_date
}

/// Without the extension a certificate is for everything.
fn is_for_servers(cert: &[u8]) -> bool {
    let Some(at) = cert.windows(USAGE.len()).position(|part| part == USAGE) else {
        return true;
    };
    let rest = &cert[at + USAGE.len()..];
    let rest = rest.strip_prefix(CRITICAL).unwrap_or(rest);
    // A string with a list in it, which is always shorter than 128 bytes in practice: longer ones are refused.
    let [4, len @ 0..=127, rest @ ..] = rest else {
        return false;
    };
    rest.get(..usize::from(*len)).is_some_and(|uses| {
        uses.windows(FOR_SERVERS.len())
            .any(|part| part == FOR_SERVERS)
    })
}

/// Found after the dates of the certificate were checked, and before what it is for.
fn is_ca_as_server(error: &Error) -> bool {
    let Error::InvalidCertificate(CertificateError::Other(cause)) = error else {
        return false;
    };
    matches!(
        cause.0.downcast_ref::<webpki::Error>(),
        Some(webpki::Error::CaUsedAsEndEntity)
    )
}

impl ServerCertVerifier for Trusted {
    fn verify_server_cert(
        &self,
        shown: &CertificateDer<'_>,
        between: &[CertificateDer<'_>],
        name: &ServerName<'_>,
        ocsp: &[u8],
        now: UnixTime,
    ) -> Result<ServerCertVerified, Error> {
        let usual = self
            .usual
            .verify_server_cert(shown, between, name, ocsp, now);
        match usual {
            Err(error)
                if is_ca_as_server(&error)
                    && self.listed.contains(shown)
                    && is_root(shown, now) =>
            {
                if !is_for_servers(shown) {
                    return Err(CertificateError::InvalidPurpose.into());
                }
                verify_server_name(&ParsedCertificate::try_from(shown)?, name)?;
                Ok(ServerCertVerified::assertion())
            }
            Ok(_) if !self.ends_at_a_root(shown, between, now) => {
                Err(CertificateError::UnknownIssuer.into())
            }
            other => other,
        }
    }

    fn verify_tls12_signature(
        &self,
        message: &[u8],
        cert: &CertificateDer<'_>,
        signed: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, Error> {
        self.usual.verify_tls12_signature(message, cert, signed)
    }

    fn verify_tls13_signature(
        &self,
        message: &[u8],
        cert: &CertificateDer<'_>,
        signed: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, Error> {
        self.usual.verify_tls13_signature(message, cert, signed)
    }

    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        self.usual.supported_verify_schemes()
    }
}

#[cfg(test)]
mod tests {
    use super::is_for_servers;

    #[test]
    fn the_use_of_a_certificate_is_read() {
        const FOR_CLIENTS: &[u8] = b"\x06\x08\x2b\x06\x01\x05\x05\x07\x03\x02";
        let server = b"\x06\x08\x2b\x06\x01\x05\x05\x07\x03\x01";
        let cert = |critical: &[u8], uses: &[&[u8]]| {
            let uses = uses.concat();
            let len = u8::try_from(uses.len()).unwrap();
            let head = [
                b"xx\x06\x03\x55\x1d\x25",
                critical,
                &[4, len + 2, 0x30, len],
            ]
            .concat();
            // What follows is another extension.
            [&head, &uses[..], server].concat()
        };
        assert!(is_for_servers(b"no such extension"));
        assert!(is_for_servers(&cert(b"", &[FOR_CLIENTS, server])));
        assert!(is_for_servers(&cert(b"\x01\x01\xff", &[server])));
        assert!(!is_for_servers(&cert(b"", &[FOR_CLIENTS])));
        assert!(!is_for_servers(b"\x06\x03\x55\x1d\x25\x04\x40"));
    }
}

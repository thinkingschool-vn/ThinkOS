//! The same settings for a client of reqwest.

use reqwest::{ClientBuilder, Proxy};
use thinkos_types::line::{Net, NetProxy};

use crate::{Problem, tls};

/// A builder that knows the proxy and the trusted certificates, and nothing of this machine. Without readable
/// certificates only plain http works.
pub fn reqwest_builder(net: &Net) -> Result<ClientBuilder, Problem> {
    let trusted = match tls::shared_config(net) {
        Ok(config) => config,
        Err(problem) => {
            tracing::warn!(why = %problem, "https does not work");
            tls::trusting_nobody()?
        }
    };
    let builder = ClientBuilder::new()
        .no_proxy()
        .tls_backend_preconfigured((*trusted).clone());
    Ok(match &net.proxy {
        Some(proxy) => builder.proxy(as_reqwest(proxy)?),
        None => builder,
    })
}

fn as_reqwest(proxy: &NetProxy) -> Result<Proxy, Problem> {
    let host = match proxy.host.contains(':') {
        true => format!("[{}]", proxy.host),
        false => proxy.host.clone(),
    };
    // The proxy looks the name up, as with httpx.
    let scheme = match proxy.scheme.as_str() {
        "socks5" => "socks5h",
        other => other,
    };
    let all = Proxy::all(format!("{scheme}://{host}:{}", proxy.port))
        .map_err(|_| Problem::new("ProxyError", "this proxy is not known here"))?;
    Ok(match &proxy.auth {
        Some((user, password)) => all.basic_auth(user, password),
        None => all,
    })
}

//! Who a request comes from when proxies stand in between: the same answer as `client_ip` of `server/security_log.py`
//! behind uvicorn's `ProxyHeadersMiddleware`. `tests/python/test_rust_visitor.py` compares them.

use std::{
    net::{IpAddr, Ipv6Addr},
    sync::{Arc, LazyLock},
};

use hyper::{HeaderMap, header::HeaderName};

const FORWARDED_FOR: HeaderName = HeaderName::from_static("x-forwarded-for");
const REAL_IP: HeaderName = HeaderName::from_static("x-real-ip");
const CLOUDFLARE_IP: HeaderName = HeaderName::from_static("cf-connecting-ip");
const FORWARDED: HeaderName = HeaderName::from_static("forwarded");

/// `CLOUDFLARE_NETS` of `server/security_log.py`.
static CLOUDFLARE: LazyLock<Vec<Net>> = LazyLock::new(|| {
    nets(
        "173.245.48.0/20 103.21.244.0/22 103.22.200.0/22 103.31.4.0/22 141.101.64.0/18 108.162.192.0/18 \
         190.93.240.0/20 188.114.96.0/20 197.234.240.0/22 198.41.128.0/17 162.158.0.0/15 104.16.0.0/13 \
         104.24.0.0/14 172.64.0.0/13 131.0.72.0/22 2400:cb00::/32 2606:4700::/32 2803:f800::/32 \
         2405:b500::/32 2405:8100::/32 2a06:98c0::/29 2c0f:f248::/32",
    )
});
/// `PROXY_NETS` of the same file.
static LOCAL: LazyLock<Vec<Net>> =
    LazyLock::new(|| nets("127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 ::1/128 fc00::/7"));

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Net {
    address: IpAddr,
    prefix: u32,
}

impl Net {
    /// As `ipaddress.ip_network`: with bits beyond the prefix it is no network.
    fn parse(text: &str) -> Option<Self> {
        let (address, prefix) = text.split_once('/')?;
        let net = Self {
            address: address.parse().ok()?,
            prefix: prefix.parse().ok()?,
        };
        let longest = if net.address.is_ipv4() { 32 } else { 128 };
        let fits = net.prefix <= longest && masked(net.address, net.prefix) == net.address;
        fits.then_some(net)
    }

    fn holds(&self, address: IpAddr) -> bool {
        address.is_ipv4() == self.address.is_ipv4() && masked(address, self.prefix) == self.address
    }
}

fn masked(address: IpAddr, prefix: u32) -> IpAddr {
    match address {
        IpAddr::V4(v4) => {
            let mask = u32::MAX.checked_shl(32 - prefix).unwrap_or(0);
            IpAddr::V4((v4.to_bits() & mask).into())
        }
        IpAddr::V6(v6) => {
            let mask = u128::MAX.checked_shl(128 - prefix).unwrap_or(0);
            IpAddr::V6(Ipv6Addr::from_bits(v6.to_bits() & mask))
        }
    }
}

fn nets(list: &str) -> Vec<Net> {
    list.split_whitespace().filter_map(Net::parse).collect()
}

fn is_in(nets: &[Net], address: IpAddr) -> bool {
    nets.iter().any(|net| net.holds(address))
}

/// Somebody whom the limits count.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Counted {
    pub address: IpAddr,
    /// A proxy, a tunnel or the gateway of a container: many people can come from there, and one of them must not take
    /// everything.
    pub is_near: bool,
}

/// `FORWARDED_ALLOW_IPS`, read as uvicorn reads it. Names that are no address never match one.
#[derive(Debug, Clone)]
pub struct TrustedProxies(Arc<Trusted>);

#[derive(Debug)]
struct Trusted {
    all: bool,
    nets: Vec<Net>,
}

impl TrustedProxies {
    pub fn parse(list: &str) -> Self {
        let one = |item: &str| {
            let item = item.trim();
            match item.parse::<IpAddr>() {
                Ok(address) => Some(Net {
                    address,
                    prefix: if address.is_ipv4() { 32 } else { 128 },
                }),
                Err(_) => Net::parse(item),
            }
        };
        Self(Arc::new(Trusted {
            all: list == "*",
            nets: list.split(',').filter_map(one).collect(),
        }))
    }

    fn holds(&self, address: IpAddr) -> bool {
        self.0.all || is_in(&self.0.nets, address)
    }

    /// The other end of a socket, in the same way. Its headers are not known yet: it may speak for a visitor.
    pub fn counted_peer(&self, peer: IpAddr) -> Option<Counted> {
        let counted = self.counted(peer);
        counted.filter(|counted| counted.is_near || !self.0.all)
    }

    /// `visitor` as the limits count it, or `None` for a proxy that is known to speak for everybody.
    pub fn counted(&self, visitor: IpAddr) -> Option<Counted> {
        let address = visitor.to_canonical();
        let is_near = is_near(address);
        let is_proxy = is_in(&CLOUDFLARE, address) || is_in(&self.0.nets, address);
        (is_near || !is_proxy).then_some(Counted { address, is_near })
    }

    /// The address of the visitor, as far as it can be known.
    pub fn visitor(&self, peer: IpAddr, headers: &HeaderMap) -> IpAddr {
        match self.by_uvicorn(peer, headers) {
            Some(Some(client)) => by_security_log(client.to_canonical(), headers),
            // A proxy named something else than an address.
            Some(None) => peer,
            None => by_security_log(peer.to_canonical(), headers),
        }
    }

    /// `None` when the peer speaks for itself.
    fn by_uvicorn(&self, peer: IpAddr, headers: &HeaderMap) -> Option<Option<IpAddr>> {
        if !self.holds(peer) || !headers.contains_key(FORWARDED_FOR) {
            return None;
        }
        let all: Vec<_> = headers
            .get_all(FORWARDED_FOR)
            .iter()
            .flat_map(|value| value.as_bytes().split(|byte| *byte == b','))
            .map(<[u8]>::trim_ascii)
            .collect();
        let trusted = |hop| without_port(hop).is_some_and(|address| self.holds(address));
        let visitor = all.iter().rev().find(|hop| !self.0.all && !trusted(hop));
        // All of them proxies: the first one.
        let visitor = visitor.or(all.first()).filter(|hop| !hop.is_empty());
        visitor.map(|hop| without_port(hop))
    }
}

/// `_parse_host_port` of uvicorn. `None` for what is no address.
fn without_port(hop: &[u8]) -> Option<IpAddr> {
    let hop = std::str::from_utf8(hop).ok()?;
    if let Some(rest) = hop.strip_prefix('[') {
        let (address, port) = rest.split_once(']')?;
        return (port.is_empty() || port.starts_with(':'))
            .then(|| address.parse().ok())
            .flatten();
    }
    match hop.split_once(':') {
        Some((address, port)) if !port.contains(':') => {
            port.trim().parse::<i64>().ok()?;
            address.parse().ok()
        }
        _ => hop.parse().ok(),
    }
}

fn by_security_log(client: IpAddr, headers: &HeaderMap) -> IpAddr {
    let is_proxy = |address| is_in(&LOCAL, address) || is_in(&CLOUDFLARE, address);
    if !is_proxy(client) {
        return client;
    }
    // Starlette gives the first header of a name.
    let text = |name| headers.get(name).map_or(&b""[..], |value| value.as_bytes());
    let hops = || {
        let hops = text(FORWARDED_FOR).split(|byte| *byte == b',');
        hops.map(<[u8]>::trim_ascii).filter(|hop| !hop.is_empty())
    };
    let real_ip = Some(text(REAL_IP)).filter(|hop| !hop.is_empty() && hops().next().is_none());
    let mut current = client;
    for hop in hops().rev().chain(real_ip) {
        if is_in(&CLOUDFLARE, current) {
            break;
        }
        let Some(address) = address(hop) else {
            break;
        };
        current = address;
        if !is_proxy(address) {
            return address;
        }
    }
    if is_in(&CLOUDFLARE, current) || current.is_loopback() {
        return address(text(CLOUDFLARE_IP)).unwrap_or(current);
    }
    current
}

fn address(text: &[u8]) -> Option<IpAddr> {
    let text = std::str::from_utf8(text).ok()?;
    text.trim().parse().ok().map(|a: IpAddr| a.to_canonical())
}

/// Loopback, private and shared (100.64.0.0/10) addresses: this machine, its network, a tunnel or a reverse proxy there.
pub fn is_near(address: IpAddr) -> bool {
    let address = address.to_canonical();
    let is_shared =
        matches!(address, IpAddr::V4(v4) if v4.octets()[0] == 100 && v4.octets()[1] & 0xc0 == 64);
    is_shared || is_in(&LOCAL, address)
}

/// Whether a proxy passed the request on. Who checks the health of this machine asks without one.
pub fn is_forwarded(headers: &HeaderMap) -> bool {
    [FORWARDED_FOR, REAL_IP, CLOUDFLARE_IP, FORWARDED]
        .iter()
        .any(|name| headers.contains_key(name))
}

/// Who counts as one visitor: an IPv4 address or an IPv6 /64, as in `server/login_guard.py`.
pub fn network(address: IpAddr) -> IpAddr {
    match address.to_canonical() {
        IpAddr::V6(v6) => masked(v6.into(), 64),
        v4 => v4,
    }
}

/// The IPv6 /48 around an address, the most that one connection to the Internet usually gets.
pub fn wide_network(address: IpAddr) -> Option<IpAddr> {
    let address = address.to_canonical();
    address.is_ipv6().then(|| masked(address, 48))
}

#[cfg(test)]
mod tests {
    use super::*;
    use hyper::header::HeaderValue;
    use serde_json::Value;

    fn ip(text: &str) -> IpAddr {
        text.parse().unwrap()
    }

    /// The expected visitors are those of Python, as tests/python/test_rust_visitor.py checks.
    #[test]
    fn python_and_rust_see_the_same_visitor() {
        let cases = include_str!("../tests/fixtures/visitors.json");
        let cases: Vec<Value> = serde_json::from_str(cases).unwrap();
        assert!(cases.len() > 20);
        for case in &cases {
            let mut headers = HeaderMap::new();
            for header in case["headers"].as_array().unwrap() {
                let name = HeaderName::from_bytes(header[0].as_str().unwrap().as_bytes()).unwrap();
                headers.append(
                    name,
                    HeaderValue::from_str(header[1].as_str().unwrap()).unwrap(),
                );
            }
            let trusted = TrustedProxies::parse(case["trusted"].as_str().unwrap());
            let peer = ip(case["peer"].as_str().unwrap());
            // Python keeps a name that is no address. Here the peer then counts.
            let expected = case["visitor"].as_str().unwrap().parse().unwrap_or(peer);
            assert_eq!(trusted.visitor(peer, &headers), expected, "{case}");
        }
    }

    #[test]
    fn an_address_of_many_visitors_is_known() {
        let trusted = TrustedProxies::parse("198.51.100.7, 203.0.113.0/24, proxy.example");
        for shared in [
            "172.71.219.14",
            "2606:4700::1",
            "198.51.100.7",
            "203.0.113.200",
        ] {
            assert_eq!(trusted.counted(ip(shared)), None, "{shared}");
        }
        let counted = |address, is_near| {
            let address = ip(address);
            Some(Counted { address, is_near })
        };
        for near in ["127.0.0.1", "10.0.0.7", "100.100.1.1", "fd00::1"] {
            assert_eq!(trusted.counted(ip(near)), counted(near, true));
        }
        let mapped = trusted.counted(ip("::ffff:172.17.0.1"));
        assert_eq!(mapped, counted("172.17.0.1", true));
        for own in ["100.128.0.1", "198.51.100.8", "2001:db8::1", "8.8.8.8"] {
            assert_eq!(trusted.counted(ip(own)), counted(own, false));
        }
        let everybody = TrustedProxies::parse("*");
        assert_eq!(everybody.counted_peer(ip("8.8.8.8")), None);
        assert_eq!(
            everybody.counted_peer(ip("10.0.0.7")),
            counted("10.0.0.7", true)
        );
        assert_eq!(everybody.counted(ip("8.8.8.8")), counted("8.8.8.8", false));
    }

    #[test]
    fn an_ipv6_network_is_one_visitor() {
        assert_eq!(network(ip("2001:db8::1")), network(ip("2001:db8::2")));
        assert_ne!(network(ip("2001:db8::1")), network(ip("2001:db8:0:1::1")));
        assert_eq!(network(ip("::ffff:192.0.2.1")), ip("192.0.2.1"));
        let wide = |address| wide_network(ip(address));
        assert_eq!(wide("2001:db8:0:1::1"), wide("2001:db8:0:ffff::1"));
        assert_ne!(wide("2001:db8:0:1::1"), wide("2001:db8:1:1::1"));
        assert_eq!(wide("::ffff:192.0.2.1"), None);
    }
}

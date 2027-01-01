//! The public sockets.

use std::{
    collections::HashSet,
    future::poll_fn,
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
    sync::atomic::{AtomicUsize, Ordering},
    task::Poll,
};

use socket2::{Domain, Protocol, Socket, Type};
use tokio::net::{TcpListener, TcpStream, lookup_host};

use crate::{Config, ServeError};

/// The public sockets: one, or one for each address of a name such as `localhost`.
#[derive(Debug)]
pub struct Listeners {
    all: Vec<TcpListener>,
    /// Who is asked first. It moves on, so that one that is busy or broken cannot keep the others waiting.
    first: AtomicUsize,
}

impl From<TcpListener> for Listeners {
    fn from(listener: TcpListener) -> Self {
        vec![listener].into()
    }
}

impl From<Vec<TcpListener>> for Listeners {
    fn from(all: Vec<TcpListener>) -> Self {
        Self {
            all,
            first: AtomicUsize::new(0),
        }
    }
}

impl Listeners {
    /// The first address. All of them have the same port.
    pub fn local_addr(&self) -> io::Result<SocketAddr> {
        let first = self.all.first().ok_or(io::ErrorKind::AddrNotAvailable)?;
        first.local_addr()
    }

    /// The addresses, for the log.
    pub(crate) fn addresses(&self) -> impl Iterator<Item = io::Result<SocketAddr>> {
        self.all.iter().map(TcpListener::local_addr)
    }

    pub(crate) async fn accept(&self) -> io::Result<(TcpStream, SocketAddr)> {
        let first = self.first.fetch_add(1, Ordering::Relaxed) % self.all.len().max(1);
        let (later, sooner) = self.all.split_at(first);
        poll_fn(|cx| {
            sooner
                .iter()
                .chain(later)
                .map(|listener| listener.poll_accept(cx))
                .find(Poll::is_ready)
                .unwrap_or(Poll::Pending)
        })
        .await
    }
}

/// Opens the listening sockets, on every address that the host stands for, as Python does. One that is taken is an error:
/// the tools of this machine call 127.0.0.1, and must not reach another program there.
pub async fn bind(config: &Config) -> Result<Listeners, ServeError> {
    listen_on_all(&config.host, config.port)
        .await
        .map_err(|source| ServeError::Bind {
            host: config.host.clone(),
            port: config.port,
            source,
        })
}

async fn listen_on_all(host: &str, mut port: u16) -> io::Result<Listeners> {
    let mut listeners = Vec::new();
    // A hosts file can name the same address twice.
    let mut seen = HashSet::new();
    let mut unavailable = io::Error::from(io::ErrorKind::AddrNotAvailable);
    for mut address in lookup_host((host, port)).await? {
        if !seen.insert(address.ip()) {
            continue;
        }
        address.set_port(port);
        match listen(address) {
            Ok(listener) => {
                // Port 0 means any: the other addresses then get the same one.
                port = listener.local_addr()?.port();
                listeners.push(listener);
            }
            // A name can stand for ::1 on a machine without IPv6.
            Err(error)
                if address.is_ipv6()
                    && matches!(
                        error.kind(),
                        io::ErrorKind::AddrNotAvailable | io::ErrorKind::Unsupported
                    ) =>
            {
                unavailable = error;
            }
            Err(error) => return Err(error),
        }
    }
    if listeners.is_empty() {
        return Err(unavailable);
    }
    Ok(listeners.into())
}

fn loopback_is_free(address: SocketAddr) -> io::Result<()> {
    let loopback: IpAddr = if address.is_ipv6() {
        Ipv6Addr::LOCALHOST.into()
    } else {
        Ipv4Addr::LOCALHOST.into()
    };
    let address = SocketAddr::new(loopback, address.port());
    let socket = Socket::new(Domain::for_address(address), Type::STREAM, None)?;
    #[cfg(unix)]
    socket.set_reuse_address(true)?;
    #[cfg(windows)]
    socket.set_exclusive_address(true)?;
    socket.bind(&address.into())
}

pub(crate) fn listen(address: SocketAddr) -> io::Result<TcpListener> {
    let socket = Socket::new(
        Domain::for_address(address),
        Type::STREAM,
        Some(Protocol::TCP),
    )?;
    if address.is_ipv6() {
        // As asyncio: "::" does not take IPv4 callers too, who would look like ::ffff:127.0.0.1 and count as strangers.
        socket.set_only_v6(true)?;
    }
    // On Unix it allows a quick restart. On Windows it would let two programs share the port.
    #[cfg(unix)]
    socket.set_reuse_address(true)?;
    #[cfg(windows)]
    socket.set_exclusive_address(true)?;
    // "Every address" can succeed next to a program that holds the port on loopback only, where the tools of this machine
    // call. Seen on Windows, and macOS allows it too.
    if address.ip().is_unspecified() {
        loopback_is_free(address)?;
    }
    socket.bind(&address.into())?;
    socket.listen(1024)?;
    socket.set_nonblocking(true)?;
    TcpListener::from_std(socket.into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_program_on_loopback_keeps_every_address_from_being_taken() {
        let taken = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let everywhere = SocketAddr::from(([0, 0, 0, 0], taken.local_addr().unwrap().port()));
        // Only the check: listening on every address would make a firewall ask.
        assert!(loopback_is_free(everywhere).is_err());
        drop(taken);
        assert!(loopback_is_free(everywhere).is_ok());
    }

    #[test]
    fn ipv6_does_not_take_ipv4_callers() {
        let address = "[::1]:0".parse().unwrap();
        let runtime = tokio::runtime::Runtime::new().unwrap();
        let _inside = runtime.enter();
        // Not on a machine without IPv6.
        if let Ok(listener) = listen(address) {
            assert!(socket2::SockRef::from(&listener).only_v6().unwrap());
        }
    }
}

"""TLS in front of the fake provider, on 127.0.0.1, with certificates made for the run. Also an HTTP proxy that answers
CONNECT: it sends every tunnel here, whatever its address says, so a name that does not exist can be reached."""
from __future__ import annotations

import datetime
import hashlib
import ipaddress
import socket
import ssl
import tempfile
import threading
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

NAME = "ai.invalid"
ROOT = "ThinkOS test root"


def _certificate(name: str, is_ca: bool, signer=None, days: tuple = (-1, 2), usage=None):
    """(certificate, key). `signer`: another such pair; without one the certificate signs itself. `days`: from and to."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    issuer, signing_key = (signer[0].subject, signer[1]) if signer else (subject, key)
    names = x509.SubjectAlternativeName([x509.DNSName(NAME), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))])
    now = datetime.datetime.now(datetime.timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
               .serial_number(x509.random_serial_number()).not_valid_before(now + datetime.timedelta(days=days[0]))
               .not_valid_after(now + datetime.timedelta(days=days[1])).add_extension(names, critical=False)
               .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True))
    if usage is not None:
        builder = builder.add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
    return builder.sign(signing_key, hashes.SHA256()), key


def _certificates(kind: str) -> tuple:
    """(the one the server shows, those to trust)."""
    root = _certificate(ROOT, True)
    if kind == "alone":                     # the trusted one itself, as a gateway at home does
        return root, [root]
    if kind == "client":                    # the same, but made for clients
        root = _certificate(ROOT, True, usage=ExtendedKeyUsageOID.CLIENT_AUTH)
        return root, [root]
    if kind == "expired":
        root = _certificate(ROOT, True, days=(-900, -5))
    if kind in ("middle", "chain"):         # signed by a certificate between: trusted without its root, or with it
        between = _certificate("ThinkOS test middle", True, root)
        return _certificate(NAME, False, between), [between, root] if kind == "chain" else [between]
    return _certificate(NAME, False, root), [root]


def _hash(name: str) -> str:
    """The file name under which OpenSSL looks for a certificate with this common name."""
    text = name.lower().encode()
    value = b"\x06\x03\x55\x04\x03\x0c" + bytes([len(text)]) + text
    pair = b"\x30" + bytes([len(value)]) + value
    return hashlib.sha1(b"\x31" + bytes([len(pair)]) + pair).digest()[3::-1].hex()


class TlsFront:
    """Use as a context manager. `ca`: the file with the certificates to trust, `folder`: the same as OpenSSL reads a
    folder, with an entry that cannot be read. `kind`: see `_certificates`."""

    def __init__(self, provider_url: str, kind: str = "usual"):
        self._target = int(provider_url.rsplit(":", 1)[1])
        self._folder = tempfile.TemporaryDirectory(prefix="thinkos-tls-", ignore_cleanup_errors=True)
        shown, trusted = _certificates(kind)
        folder = Path(self._folder.name)
        self.ca, chain = str(folder / "ca.pem"), folder / "server.pem"
        pem = serialization.Encoding.PEM
        bundle = b"".join(certificate.public_bytes(pem) for certificate, _key in trusted)
        Path(self.ca).write_bytes(bundle)
        self.folder = str(folder / "certificates")
        (folder / "certificates" / "0000dead.0").mkdir(parents=True)
        (folder / "certificates" / f"{_hash(ROOT)}.0").write_bytes(bundle)
        chain.write_bytes(shown[1].private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                          + shown[0].public_bytes(pem))
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.load_cert_chain(chain)
        self.tunnels = []       # the head of each CONNECT
        self._listener = socket.create_server(("127.0.0.1", 0), backlog=50)
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def __enter__(self) -> "TlsFront":
        return self

    def __exit__(self, *_exc) -> None:
        self._listener.close()
        self._folder.cleanup()

    def _accept(self) -> None:
        while True:
            try:
                caller, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(caller,), daemon=True).start()

    def _serve(self, caller: socket.socket) -> None:
        try:
            if caller.recv(1, socket.MSG_PEEK) == b"C":
                self._open_tunnel(caller)
            secure = self._context.wrap_socket(caller, server_side=True)
            inner = socket.create_connection(("127.0.0.1", self._target))
        except OSError:         # a handshake that fails is part of the tests
            caller.close()
            return
        threading.Thread(target=_pump, args=(secure, inner), daemon=True).start()
        _pump(inner, secure)

    def _open_tunnel(self, caller: socket.socket) -> None:
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            byte = caller.recv(1)
            if not byte:
                raise OSError("the caller left")
            head += byte
        self.tunnels.append(head.decode("ascii"))
        caller.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")


def _pump(source: socket.socket, sink: socket.socket) -> None:
    try:
        while data := source.recv(65536):
            sink.sendall(data)
    except (OSError, ValueError):
        pass
    for end in (source, sink):
        try:
            end.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

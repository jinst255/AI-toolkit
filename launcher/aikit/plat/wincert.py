"""The certificates of a Wi-Fi share on Windows, where there is no openssl program: the same ones that share.py makes with it on Linux
(an authority that can only vouch for home-network addresses, and this computer's certificate signed by it)."""
from __future__ import annotations

import datetime as dt
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

HOME_NETS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")


def _usage(**on) -> x509.KeyUsage:
    names = ("digital_signature", "content_commitment", "key_encipherment", "data_encipherment", "key_agreement", "key_cert_sign", "crl_sign",
             "encipher_only", "decipher_only")
    return x509.KeyUsage(**{n: on.get(n, False) for n in names})


def _new_key(to: Path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    to.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return key


def _builder(name: x509.Name, issuer: x509.Name, public, days: int) -> x509.CertificateBuilder:
    now = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    return (x509.CertificateBuilder().subject_name(name).issuer_name(issuer).public_key(public).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + dt.timedelta(days=days)))


def authority(crt: Path, key_file: Path, common_name: str) -> None:
    key = _new_key(key_file)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    allowed = [x509.IPAddress(ipaddress.ip_network(n)) for n in HOME_NETS] + [x509.DNSName("home.arpa")]
    c = (_builder(name, name, key.public_key(), 3650)
         .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
         .add_extension(_usage(key_cert_sign=True, crl_sign=True), critical=True)
         .add_extension(x509.NameConstraints(permitted_subtrees=allowed, excluded_subtrees=None), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
         .sign(key, hashes.SHA256()))
    crt.write_bytes(c.public_bytes(serialization.Encoding.PEM))


def der(crt: Path, to: Path) -> None:
    to.write_bytes(x509.load_pem_x509_certificate(crt.read_bytes()).public_bytes(serialization.Encoding.DER))


def site(ip: str, ca_crt: Path, ca_key: Path, crt: Path, key_file: Path) -> None:
    ca = x509.load_pem_x509_certificate(ca_crt.read_bytes())
    signer = serialization.load_pem_private_key(ca_key.read_bytes(), None)
    key = _new_key(key_file)
    c = (_builder(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "AI Kit share")]), ca.subject, key.public_key(), 397)
         .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip)), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
         .add_extension(_usage(digital_signature=True, key_encipherment=True), critical=True)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
         .sign(signer, hashes.SHA256()))
    crt.write_bytes(c.public_bytes(serialization.Encoding.PEM))

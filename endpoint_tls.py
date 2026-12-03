"""Per-profile HTTPS identity for the prototype phone and robot service."""
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import tempfile


def context(home, address):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    from phone_inbox import protect
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    custom_cert=os.getenv("PIP_ENDPOINT_CERT"); custom_key=os.getenv("PIP_ENDPOINT_KEY")
    if custom_cert or custom_key:
        if not custom_cert or not custom_key:raise ValueError("Set both PIP_ENDPOINT_CERT and PIP_ENDPOINT_KEY.")
        ctx.load_cert_chain(custom_cert,custom_key)
        return ctx,Path(custom_cert)
    state=home/"endpoint-identity.json"
    cert_path=home/"endpoint-certificate.pem"
    if not state.exists():
        key=ec.generate_private_key(ec.SECP256R1());name=socket.gethostname();now=datetime.now(timezone.utc)
        # A fully qualified hostname can be longer than the X.509 common-name limit.
        common_name = name if len(name.encode("utf-8")) <= 64 else "Pip Desktop"
        subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,common_name)])
        names=[x509.DNSName("localhost"),x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
        try:
            dns_name = name.encode("idna").decode("ascii")
        except UnicodeError:
            dns_name = None
        if dns_name and dns_name != "localhost":
            names.append(x509.DNSName(dns_name))
        addr=ipaddress.ip_address(address)
        if addr!=ipaddress.ip_address("127.0.0.1"):names.append(x509.IPAddress(addr))
        else:
            try:
                addresses=socket.getaddrinfo(name,None,socket.AF_INET,socket.SOCK_STREAM)
                for lan in sorted({ipaddress.ip_address(item[4][0]) for item in addresses}):
                    if not lan.is_loopback:names.append(x509.IPAddress(lan))
            except (ValueError,OSError):pass
        cert=(x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
              .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5))
              .not_valid_after(now+timedelta(days=365)).add_extension(x509.SubjectAlternativeName(names),critical=False)
              .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
              .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False).sign(key,hashes.SHA256()))
        password=secrets.token_urlsafe(32)
        info={"cert":cert.public_bytes(serialization.Encoding.PEM).decode(),
              "key":key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                      serialization.BestAvailableEncryption(password.encode())).decode(),
              "password":protect(password)}
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=home,delete=False) as f:
            json.dump(info,f);tmp=Path(f.name)
        os.replace(tmp,state)
    data=json.loads(state.read_text())
    cert_path.write_text(data["cert"],encoding="ascii")
    with tempfile.TemporaryDirectory() as folder:
        key_file=Path(folder)/"endpoint.key"
        key_file.write_text(data["key"],encoding="ascii")
        ctx.load_cert_chain(cert_path,key_file,password=protect(data["password"],decrypt=True))
    return ctx,cert_path


def fingerprint(cert_file):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    return x509.load_pem_x509_certificate(Path(cert_file).read_bytes()).fingerprint(hashes.SHA256()).hex()

import datetime
import hashlib
import ipaddress
import os
import socket
import ssl
from pathlib import Path


def garantir(pasta, ip):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cert, chave = Path(pasta) / "certificado.pem", Path(pasta) / "chave.pem"
    if not (cert.exists() and chave.exists()):
        privada = ec.generate_private_key(ec.SECP256R1())
        nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Monitor de Rede")])
        agora = datetime.datetime.now(datetime.timezone.utc)
        nomes = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
        if ip and ip != "127.0.0.1":
            nomes.append(x509.IPAddress(ipaddress.ip_address(ip)))
        maquina = socket.gethostname()
        if maquina and maquina.isascii() and all(c.isalnum() or c in "-." for c in maquina):
            nomes.append(x509.DNSName(maquina))
        pronto = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(privada.public_key())
                  .serial_number(x509.random_serial_number())
                  .not_valid_before(agora - datetime.timedelta(days=1))
                  .not_valid_after(agora + datetime.timedelta(days=3650))
                  .add_extension(x509.SubjectAlternativeName(nomes), False)
                  .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
                  .sign(privada, hashes.SHA256()))
        segredo = privada.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption())
        for caminho, dados in ((chave, segredo), (cert, pronto.public_bytes(serialization.Encoding.PEM))):
            caminho.unlink(missing_ok=True)
            fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(dados)
    return str(cert), str(chave)


def impressao(cert):
    der = ssl.PEM_cert_to_DER_cert(Path(cert).read_text(encoding="ascii"))
    return hashlib.sha256(der).hexdigest()

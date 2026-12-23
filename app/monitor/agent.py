"""Agent trên Windows Server: cấp chứng chỉ, đóng gói bộ cài.

EveSystem tự làm nơi cấp chứng chỉ riêng cho agent. Agent chỉ trả lời máy có chứng chỉ của
EveSystem, EveSystem chỉ nhận agent có chứng chỉ đúng IP của máy đó.
"""

import io
import ipaddress
import logging
import zipfile
from datetime import timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.seal import SealBroken, seal, unseal

from .models import AgentAuthority, AgentCertificate

log = logging.getLogger("eve.monitor")

AGENT_KEY = "eve.agent-key"
AUTHORITY_LIFE = timedelta(days=3650)
AGENT_LIFE = timedelta(days=5 * 365)
WINDOWS_PORT = 9182
FILES = Path(__file__).parent / "agent_files"
CA, CLIENT, CLIENT_KEY = "ca.crt", "client.crt", "client.key"


def _name(text):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def _pem(key):
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _builder(subject, issuer, key, life, now):
    return (
        x509.CertificateBuilder()
        .subject_name(_name(subject))
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        # Lùi một ngày để đồng hồ máy chủ lệch một chút vẫn dùng được.
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + life)
    )


def _leaf(subject, usage, ca, ca_key, life, now, address=None):
    key = ec.generate_private_key(ec.SECP256R1())
    builder = (
        _builder(subject, ca.subject, key, life, now)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
    )
    if address:
        names = x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))])
        builder = builder.add_extension(names, critical=False)
    signed = builder.sign(ca_key, hashes.SHA256())
    return signed.public_bytes(serialization.Encoding.PEM), _pem(key)


def _new_authority():
    now = timezone.now()
    key = ec.generate_private_key(ec.SECP256R1())
    usage = dict.fromkeys(
        (
            "digital_signature",
            "content_commitment",
            "key_encipherment",
            "data_encipherment",
            "key_agreement",
            "encipher_only",
            "decipher_only",
        ),
        False,
    )
    ca = (
        _builder("EveSystem Agent CA", _name("EveSystem Agent CA"), key, AUTHORITY_LIFE, now)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(key_cert_sign=True, crl_sign=True, **usage), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    client, client_key = _leaf(
        "EveSystem", ExtendedKeyUsageOID.CLIENT_AUTH, ca, key, AUTHORITY_LIFE, now
    )
    return {
        "certificate": ca.public_bytes(serialization.Encoding.PEM).decode(),
        "sealed_key": seal(_pem(key), "ca", AGENT_KEY),
        "client_certificate": client.decode(),
        "sealed_client_key": seal(client_key, "client", AGENT_KEY),
        "created_at": now,
    }


def authority():
    """Nơi cấp chứng chỉ. Chưa có, hoặc DJANGO_SECRET_KEY đã đổi nên không mở được, thì tạo mới."""
    with transaction.atomic():
        found = AgentAuthority.objects.select_for_update().filter(pk=1).first()
        if found:
            try:
                unseal(found.sealed_key, "ca", AGENT_KEY)
                return found
            except SealBroken:
                log.warning("DJANGO_SECRET_KEY đã đổi, phải cài lại agent trên các máy chủ")
        return AgentAuthority.objects.update_or_create(pk=1, defaults=_new_authority())[0]


def export():
    """Ba file cho Prometheus, blackbox_exporter dùng khi hỏi agent."""
    found = authority()
    return {
        CA: found.certificate.encode(),
        CLIENT: found.client_certificate.encode(),
        CLIENT_KEY: unseal(found.sealed_client_key, "client", AGENT_KEY),
    }


class CertificateFiles:
    """Ghi chứng chỉ ra thư mục trong RAM. Prometheus tự đọc lại khi file đổi."""

    def __init__(self):
        self.written = None

    def sync(self):
        files = export()
        if files == self.written:
            return False
        for name, body in files.items():
            path = settings.AGENT_CERT_DIR / name
            draft = path.with_suffix(".tam")
            draft.touch(mode=0o600)
            draft.write_bytes(body)
            draft.replace(path)
        self.written = files
        return True


def address(device):
    ip = f"[{device.mgmt_ip}]" if ":" in device.mgmt_ip else device.mgmt_ip
    return f"{ip}:{WINDOWS_PORT}"


def windows_package(device, eve_ip):
    """File zip chứa script cài, chứng chỉ riêng của máy này. EveSystem không giữ khoá riêng."""
    found = authority()
    ca = x509.load_pem_x509_certificate(found.certificate.encode())
    ca_key = serialization.load_pem_private_key(unseal(found.sealed_key, "ca", AGENT_KEY), None)
    now = timezone.now()
    certificate, key = _leaf(
        # Tên chứng chỉ tối đa 64 ký tự.
        f"eve-agent-{device.pk}",
        ExtendedKeyUsageOID.SERVER_AUTH,
        ca,
        ca_key,
        AGENT_LIFE,
        now,
        address=device.mgmt_ip,
    )
    AgentCertificate.objects.update_or_create(
        device=device,
        defaults={
            "address": device.mgmt_ip,
            "issued_at": now,
            "expires_on": timezone.localdate(now + AGENT_LIFE),
        },
    )
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w", zipfile.ZIP_DEFLATED) as pack:
        for path in sorted((FILES / "windows").iterdir()):
            text = path.read_text(encoding="utf-8")
            text = text.replace("@@EVE_IP@@", eve_ip).replace("@@TEN_MAY@@", device.name)
            # Windows PowerShell 5.1 cần BOM mới đọc đúng tiếng Việt.
            encoding = "utf-8" if path.suffix == ".yml" else "utf-8-sig"
            pack.writestr(path.name, text.replace("\n", "\r\n").encode(encoding))
        pack.writestr("agent.crt", certificate)
        pack.writestr("agent.key", key)
        pack.writestr(CA, found.certificate)
    return body.getvalue()


def problem(device):
    """Vì sao agent đang cài không dùng được nữa. Rỗng là vẫn dùng được."""
    issued = AgentCertificate.objects.filter(device=device).first()
    if not issued:
        return "Chưa tải bộ cài agent cho máy này"
    if issued.address != device.mgmt_ip:
        return "IP quản trị đã đổi. Tải lại bộ cài, chạy lại trên máy chủ"
    found = AgentAuthority.objects.filter(pk=1).first()
    if not found or issued.issued_at < found.created_at:
        return "Chứng chỉ cũ không còn dùng được. Tải lại bộ cài, chạy lại trên máy chủ"
    if issued.expires_on <= timezone.localdate() + timedelta(days=30):
        day = f"{issued.expires_on:%d/%m/%Y}"
        return f"Chứng chỉ hết hạn ngày {day}. Tải lại bộ cài, chạy lại trên máy chủ"
    return ""

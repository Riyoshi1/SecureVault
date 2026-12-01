"""
Sertifikat X.509 v3 self-signed — dibangun dan dibaca dengan DER buatan sendiri (der.py).

Mengapa perlu sertifikat? Pembaca PDF (Adobe, poppler/pdfsig) tidak mengenal "kunci RSA
mentah": tanda tangan PDF berformat CMS/PKCS#7 yang MEMBAWA sertifikat penanda tangan.
Sertifikat mengikat identitas (CN = username) ke kunci publik.

Certificate ::= SEQUENCE { tbsCertificate, signatureAlgorithm, signatureValue BIT STRING }
tbsCertificate = version[0], serial, sigAlg, issuer, validity, subject, SPKI, extensions[3]
Self-signed: issuer == subject, ditandatangani dengan kunci privat milik sendiri.
"""
import base64
import hashlib
import os
from datetime import datetime, timedelta, timezone

from app.crypto import der
from app.crypto.rsa_sign import private_numbers, sign_digest, verify_digest

OID_RSA_ENCRYPTION = "1.2.840.113549.1.1.1"
OID_SHA256_RSA = "1.2.840.113549.1.1.11"
OID_CN = "2.5.4.3"
OID_ORG = "2.5.4.10"
OID_KEY_USAGE = "2.5.29.15"
OID_BASIC_CONSTRAINTS = "2.5.29.19"

CERT_VALID_DAYS = 730


def _alg_sha256_rsa() -> bytes:
    return der.sequence(der.oid(OID_SHA256_RSA), der.null())


def _name(common_name: str) -> bytes:
    """Name = SEQUENCE OF RDN; RDN = SET OF SEQUENCE{ OID, value }"""
    def rdn(o, value):
        return der.set_of([der.sequence(der.oid(o), der.utf8(value))])
    return der.sequence(rdn(OID_ORG, "SecureVault"), rdn(OID_CN, common_name))


def _spki(n: int, e: int) -> bytes:
    """SubjectPublicKeyInfo = SEQUENCE{ AlgId(rsaEncryption), BIT STRING{ SEQUENCE{n, e} } }"""
    rsa_pub = der.sequence(der.integer(n), der.integer(e))
    return der.sequence(
        der.sequence(der.oid(OID_RSA_ENCRYPTION), der.null()),
        der.bit_string(rsa_pub),
    )


def _extensions() -> bytes:
    critical = der.tlv(0x01, b"\xff")  # BOOLEAN TRUE
    basic = der.sequence(der.oid(OID_BASIC_CONSTRAINTS), critical,
                         der.octet_string(der.sequence()))          # CA = false
    # keyUsage: digitalSignature (bit0) + nonRepudiation/contentCommitment (bit1) -> 0b11000000
    usage = der.sequence(der.oid(OID_KEY_USAGE), critical,
                         der.octet_string(der.bit_string(b"\xc0", unused_bits=6)))
    return der.context(3, der.sequence(basic, usage))


def create_self_signed_certificate(private_pem: str, common_name: str) -> bytes:
    """Return sertifikat DER. Ditandatangani dengan kunci privat pemilik (self-signed)."""
    n, e, d = private_numbers(private_pem)
    now = datetime.now(timezone.utc)
    serial = int.from_bytes(os.urandom(16), "big") >> 1       # positif, 127 bit acak
    tbs = der.sequence(
        der.context(0, der.integer(2)),                        # version = v3
        der.integer(serial),
        _alg_sha256_rsa(),
        _name(common_name),                                    # issuer
        der.sequence(der.utc_time(now - timedelta(minutes=5)),
                     der.utc_time(now + timedelta(days=CERT_VALID_DAYS))),
        _name(common_name),                                    # subject (= issuer)
        _spki(n, e),
        _extensions(),
    )
    digest = hashlib.sha256(tbs).digest()
    signature = sign_digest(digest, n, d)
    return der.sequence(tbs, _alg_sha256_rsa(), der.bit_string(signature))


# ---------------------------------------------------------------- parser
def _parse_utc(value: bytes) -> datetime:
    return datetime.strptime(value.decode("ascii"), "%y%m%d%H%M%SZ").replace(tzinfo=timezone.utc)


def parse_certificate(cert_der: bytes) -> dict:
    """Ambil field penting. Raise ValueError bila bentuknya tidak sesuai."""
    tag, body, _, _ = der.read_tlv(cert_der)
    if tag != der.SEQUENCE:
        raise ValueError("sertifikat bukan SEQUENCE")
    top = der.children(body)
    tbs_raw, sigalg, sigval = top[0][2], top[1], top[2]
    if der.decode_oid(der.children(sigalg[1])[0][1]) != OID_SHA256_RSA:
        raise ValueError("algoritma tanda tangan sertifikat bukan sha256WithRSA")
    signature = sigval[1][1:]                                  # buang byte 'unused bits'

    fields = der.children(top[0][1])
    i = 1 if fields[0][0] == 0xA0 else 0                       # lewati [0] version
    serial = der.to_int(fields[i][1])
    issuer_raw = fields[i + 2][2]
    validity = der.children(fields[i + 3][1])
    subject_raw = fields[i + 4][2]
    spki = der.children(fields[i + 5][1])
    rsa_pub = der.children(der.read_tlv(spki[1][1][1:])[1])    # isi BIT STRING -> SEQUENCE{n,e}

    cn = None
    for _, rdn_val, _ in der.children(fields[i + 4][1]):       # tiap RDN (SET)
        for _, atv, _ in der.children(rdn_val):                # AttributeTypeAndValue
            t, v = der.children(atv)[0], der.children(atv)[1]
            if der.decode_oid(t[1]) == OID_CN:
                cn = v[1].decode("utf-8")

    return {
        "tbs": tbs_raw, "signature": signature, "serial": serial,
        "issuer_raw": issuer_raw, "subject_raw": subject_raw, "common_name": cn,
        "not_before": _parse_utc(validity[0][1]), "not_after": _parse_utc(validity[1][1]),
        "n": der.to_int(rsa_pub[0][1]), "e": der.to_int(rsa_pub[1][1]),
        "sha256": hashlib.sha256(cert_der).hexdigest(),
    }


def verify_self_signature(cert: dict) -> bool:
    """Sertifikat self-signed harus valid terhadap kunci publiknya sendiri."""
    return verify_digest(hashlib.sha256(cert["tbs"]).digest(), cert["signature"], cert["n"], cert["e"])


def to_pem(cert_der: bytes) -> str:
    b64 = base64.encodebytes(cert_der).decode("ascii")
    return "-----BEGIN CERTIFICATE-----\n" + b64 + "-----END CERTIFICATE-----\n"


def from_pem(pem: str) -> bytes:
    lines = [l for l in pem.strip().splitlines() if not l.startswith("-----")]
    return base64.b64decode("".join(lines))

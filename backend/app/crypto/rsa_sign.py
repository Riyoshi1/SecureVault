"""
RSA signature (RSASSA-PKCS1-v1_5 + SHA-256) — logika penandatanganan ditulis sendiri.

Library hanya dipakai untuk MEMBANGKITKAN pasangan kunci (diizinkan soal) dan membaca
bilangan (n, e, d) dari PEM. Padding dan operasi RSA dilakukan di sini:

    tanda tangan :  s = EM^d  mod n          (EM = hasil encoding digest, dijadikan bilangan)
    verifikasi   :  EM' = s^e mod n          lalu EM' harus SAMA PERSIS dengan EM yang
                                             dihitung ulang dari digest dokumen

EM (Encoded Message, panjang k = ukuran modulus dalam byte):
    0x00 || 0x01 || 0xFF ... 0xFF || 0x00 || DigestInfo(SHA-256) || digest
"""
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

SIGN_KEY_BITS = 2048
MIN_VERIFY_BITS = 2048   # kunci lebih kecil ditolak saat verifikasi

# DigestInfo ::= SEQUENCE { AlgorithmIdentifier(sha256), OCTET STRING digest }  -> prefiks tetap:
SHA256_DIGESTINFO_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def generate_signing_keypair(bits: int = SIGN_KEY_BITS) -> tuple[str, str]:
    """Bangkitkan RSA key pair. Return (public_pem, private_pem)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),   # dibungkus sendiri (AES+HMAC) sebelum disimpan
    ).decode()
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return public_pem, private_pem


def private_numbers(private_pem: str) -> tuple[int, int, int]:
    """Return (n, e, d) dari PEM kunci privat."""
    key = serialization.load_pem_private_key(private_pem.encode(), password=None)
    pn = key.private_numbers()
    return pn.public_numbers.n, pn.public_numbers.e, pn.d


def _emsa_pkcs1_v15(digest: bytes, k: int) -> bytes:
    t = SHA256_DIGESTINFO_PREFIX + digest
    pad_len = k - len(t) - 3
    if pad_len < 8:
        raise ValueError("modulus terlalu kecil")
    return b"\x00\x01" + b"\xff" * pad_len + b"\x00" + t


def sign_digest(digest: bytes, n: int, d: int) -> bytes:
    """digest SHA-256 (32 byte) -> tanda tangan (k byte)."""
    k = (n.bit_length() + 7) // 8
    em = _emsa_pkcs1_v15(digest, k)
    m = int.from_bytes(em, "big")          # byte -> bilangan
    s = pow(m, d, n)                       # s = m^d mod n
    return s.to_bytes(k, "big")


def verify_digest(digest: bytes, signature: bytes, n: int, e: int) -> bool:
    k = (n.bit_length() + 7) // 8
    if n.bit_length() < MIN_VERIFY_BITS or len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    m = pow(s, e, n)                       # m = s^e mod n
    recovered = m.to_bytes(k, "big")
    expected = _emsa_pkcs1_v15(digest, k)
    # Bandingkan SELURUH blok (bukan mem-parse padding) -> menutup serangan
    # pemalsuan tanda tangan karena parser padding yang longgar (Bleichenbacher '06).
    diff = 0
    for a, b in zip(recovered, expected):
        diff |= a ^ b
    return diff == 0

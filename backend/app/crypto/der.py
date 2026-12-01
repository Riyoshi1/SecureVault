"""
DER (Distinguished Encoding Rules) — encoder + parser minimal, ditulis sendiri.

Setiap objek ASN.1 dikodekan sebagai TLV:   [Tag][Length][Value]
  - Tag    : 1 byte (jenis objek: 0x30 SEQUENCE, 0x02 INTEGER, 0x06 OID, ...)
  - Length : 1 byte bila < 128, selain itu 0x80|n lalu n byte panjang (big-endian)
  - Value  : isi (bisa berisi TLV lain -> struktur bersarang)

Dipakai oleh x509_selfsigned.py (membangun sertifikat), pdf_signer.py (membangun CMS)
dan pdf_verifier.py (membaca CMS + sertifikat).
"""

# ---------------------------------------------------------------- tag
SEQUENCE = 0x30
SET = 0x31
INTEGER = 0x02
BIT_STRING = 0x03
OCTET_STRING = 0x04
NULL = 0x05
OID = 0x06
UTF8_STRING = 0x0C
UTC_TIME = 0x17


# ================================================================ ENCODER
def encode_length(n: int) -> bytes:
    if n < 0x80:                       # bentuk pendek: 1 byte
        return bytes([n])
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(body)]) + body   # bentuk panjang


def tlv(tag: int, value: bytes) -> bytes:
    return bytes([tag]) + encode_length(len(value)) + value


def integer(n: int) -> bytes:
    """INTEGER two's complement; bilangan positif yang bit tertingginya 1 diberi 0x00 di depan."""
    if n == 0:
        return tlv(INTEGER, b"\x00")
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    if body[0] & 0x80:
        body = b"\x00" + body
    return tlv(INTEGER, body)


def oid(dotted: str) -> bytes:
    """OID '1.2.840.113549.1.1.11' -> 2 arc pertama digabung (40*a+b), sisanya base-128."""
    arcs = [int(x) for x in dotted.split(".")]
    body = bytes([40 * arcs[0] + arcs[1]])
    for arc in arcs[2:]:
        chunk = [arc & 0x7F]
        arc >>= 7
        while arc:
            chunk.append(0x80 | (arc & 0x7F))
            arc >>= 7
        body += bytes(reversed(chunk))
    return tlv(OID, body)


def null() -> bytes:
    return tlv(NULL, b"")


def octet_string(b: bytes) -> bytes:
    return tlv(OCTET_STRING, b)


def bit_string(b: bytes, unused_bits: int = 0) -> bytes:
    return tlv(BIT_STRING, bytes([unused_bits]) + b)


def utf8(s: str) -> bytes:
    return tlv(UTF8_STRING, s.encode("utf-8"))


def utc_time(dt) -> bytes:
    """datetime (UTC) -> UTCTime 'YYMMDDHHMMSSZ' (berlaku sampai tahun 2049)."""
    return tlv(UTC_TIME, dt.strftime("%y%m%d%H%M%SZ").encode("ascii"))


def sequence(*items: bytes) -> bytes:
    return tlv(SEQUENCE, b"".join(items))


def set_of(items: list) -> bytes:
    """
    SET OF dalam DER WAJIB diurutkan menurut byte hasil encoding tiap elemen.
    Urutan ini ikut menentukan byte yang ditandatangani (signedAttrs), jadi harus tepat.
    """
    return tlv(SET, b"".join(sorted(items)))


def context(n: int, value: bytes, constructed: bool = True) -> bytes:
    """Tag context-specific [n]. EXPLICIT/IMPLICIT constructed = 0xA0|n, primitive = 0x80|n."""
    return tlv((0xA0 if constructed else 0x80) | n, value)


# ================================================================ PARSER
def read_tlv(data: bytes, pos: int = 0):
    """Baca satu TLV di data[pos:]. Return (tag, value, posisi_berikutnya, posisi_awal_tlv)."""
    if pos + 2 > len(data):
        raise ValueError("DER terpotong (header)")
    tag = data[pos]
    first = data[pos + 1]
    p = pos + 2
    if first < 0x80:
        length = first
    else:
        n = first & 0x7F
        if n == 0 or n > 4 or p + n > len(data):
            raise ValueError("panjang DER tidak valid")
        length = int.from_bytes(data[p:p + n], "big")
        p += n
    if p + length > len(data):
        raise ValueError("DER terpotong (isi)")
    return tag, data[p:p + length], p + length, pos


def children(value: bytes) -> list:
    """Pecah isi sebuah SEQUENCE/SET menjadi daftar (tag, value, raw_bytes_tlv)."""
    out, pos = [], 0
    while pos < len(value):
        tag, val, nxt, start = read_tlv(value, pos)
        out.append((tag, val, value[start:nxt]))
        pos = nxt
    return out


def to_int(value: bytes) -> int:
    return int.from_bytes(value, "big", signed=False)


def decode_oid(value: bytes) -> str:
    arcs = [value[0] // 40, value[0] % 40]
    acc = 0
    for byte in value[1:]:
        acc = (acc << 7) | (byte & 0x7F)
        if not byte & 0x80:
            arcs.append(acc)
            acc = 0
    return ".".join(str(a) for a in arcs)

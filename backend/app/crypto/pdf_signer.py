"""
Penandatanganan PDF — format standar PDF digital signature (ISO 32000, SubFilter adbe.pkcs7.detached).

pypdf HANYA dipakai untuk membaca/menulis struktur PDF (menambah field tanda tangan lewat
incremental update, sehingga byte dokumen asli tidak berubah). Semua logika tanda tangan
ada di sini: ByteRange, hash, pembentukan CMS SignedData (DER), dan operasi RSA.

Alur sign_pdf():
  1. Tambah field tanda tangan + kamus /Sig berisi PLACEHOLDER (/ByteRange dan /Contents).
  2. Cari posisi /Contents di byte file -> hitung ByteRange = semua byte KECUALI /Contents.
  3. digest = SHA-256(byte pada ByteRange).
  4. Bangun CMS SignedData: signedAttrs{contentType, signingTime, messageDigest(digest)},
     tanda tangani SHA-256(signedAttrs) dengan kunci privat (rsa_sign.py).
  5. Tulis CMS (hex) ke dalam placeholder /Contents. Panjang file tidak berubah.
"""
import hashlib
import io
import re
from datetime import datetime, timezone

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject, ByteStringObject, DictionaryObject, NameObject,
    NumberObject, TextStringObject,
)

from app.crypto import der
from app.crypto.rsa_sign import private_numbers, sign_digest
from app.crypto.x509_selfsigned import parse_certificate

SIG_SIZE = 8192                       # byte yang dicadangkan untuk CMS (hex = 2x)
BR_PLACEHOLDER = 9999999999           # 10 digit: cukup untuk file < 10 GB

OID_DATA = "1.2.840.113549.1.7.1"
OID_SIGNED_DATA = "1.2.840.113549.1.7.2"
OID_CONTENT_TYPE = "1.2.840.113549.1.9.3"
OID_MESSAGE_DIGEST = "1.2.840.113549.1.9.4"
OID_SIGNING_TIME = "1.2.840.113549.1.9.5"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
OID_RSA_ENCRYPTION = "1.2.840.113549.1.1.1"


# ------------------------------------------------------------------ langkah 1
def _add_signature_field(pdf_bytes: bytes, signer_name: str, reason: str) -> bytes:
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Berkas bukan PDF")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    if reader.is_encrypted:
        raise ValueError("PDF terenkripsi (password) tidak didukung")

    writer = PdfWriter(fileobj=io.BytesIO(pdf_bytes), incremental=True)
    # pypdf menomori objek baru dari objek terbesar yang DIBACA, padahal /Size di trailer bisa
    # lebih besar (nomor terakhir dipakai xref stream revisi sebelumnya). Tanpa ini, tanda
    # tangan ke-2 bertabrakan dengan objek xref stream. Majukan penghitung ke /Size.
    size = int(reader.trailer["/Size"])
    while len(writer._objects) < size - 1:
        writer._objects.append(None)
    root = writer._root_object
    page = writer.pages[0]
    now = datetime.now(timezone.utc).strftime("D:%Y%m%d%H%M%S+00'00'")

    sig = DictionaryObject({
        NameObject("/Type"): NameObject("/Sig"),
        NameObject("/Filter"): NameObject("/Adobe.PPKLite"),
        NameObject("/SubFilter"): NameObject("/adbe.pkcs7.detached"),
        NameObject("/ByteRange"): ArrayObject([NumberObject(0)] + [NumberObject(BR_PLACEHOLDER)] * 3),
        NameObject("/Contents"): ByteStringObject(b"\x00" * SIG_SIZE),
        NameObject("/M"): TextStringObject(now),
        NameObject("/Name"): TextStringObject(signer_name),
        NameObject("/Reason"): TextStringObject(reason or "Persetujuan dokumen"),
    })
    sig_ref = writer._add_object(sig)

    # AcroForm: ambil yang ada atau buat baru
    if "/AcroForm" not in root:
        root[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject()})
    acro = root["/AcroForm"]
    if "/Fields" not in acro:
        acro[NameObject("/Fields")] = ArrayObject()
    fields = acro["/Fields"]
    # SigFlags 3 = SignaturesExist | AppendOnly (pembaca PDF wajib menambah, bukan menimpa)
    acro[NameObject("/SigFlags")] = NumberObject(3)

    field = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Sig"),
        NameObject("/T"): TextStringObject(f"Signature{len(fields) + 1}"),
        NameObject("/V"): sig_ref,
        NameObject("/F"): NumberObject(132),                       # Print + Locked
        NameObject("/Rect"): ArrayObject([NumberObject(0)] * 4),   # tak terlihat
        NameObject("/P"): page.indirect_reference,
    })
    field_ref = writer._add_object(field)
    fields.append(field_ref)
    if "/Annots" not in page:
        page[NameObject("/Annots")] = ArrayObject()
    page["/Annots"].append(field_ref)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# ------------------------------------------------------------------ langkah 4
def build_cms(cert_der: bytes, digest: bytes, n: int, d: int, signing_time: datetime) -> bytes:
    cert = parse_certificate(cert_der)

    # --- signedAttrs: bagian yang BENAR-BENAR ditandatangani
    def attribute(oid_str, value_der):
        return der.sequence(der.oid(oid_str), der.set_of([value_der]))

    attrs = [
        attribute(OID_CONTENT_TYPE, der.oid(OID_DATA)),
        attribute(OID_SIGNING_TIME, der.utc_time(signing_time)),
        attribute(OID_MESSAGE_DIGEST, der.octet_string(digest)),
    ]
    attrs_set = der.set_of(attrs)                          # tag 0x31, urut DER
    signature = sign_digest(hashlib.sha256(attrs_set).digest(), n, d)
    attrs_implicit = bytes([0xA0]) + attrs_set[1:]         # di SignerInfo tag-nya [0] IMPLICIT

    sha256_alg = der.sequence(der.oid(OID_SHA256), der.null())
    signer_info = der.sequence(
        der.integer(1),
        der.sequence(cert["issuer_raw"], der.integer(cert["serial"])),   # IssuerAndSerialNumber
        sha256_alg,
        attrs_implicit,
        der.sequence(der.oid(OID_RSA_ENCRYPTION), der.null()),
        der.octet_string(signature),
    )
    signed_data = der.sequence(
        der.integer(1),
        der.set_of([sha256_alg]),
        der.sequence(der.oid(OID_DATA)),                   # detached: tanpa isi
        der.context(0, cert_der),                          # certificates [0] IMPLICIT
        der.set_of([signer_info]),
    )
    return der.sequence(der.oid(OID_SIGNED_DATA), der.context(0, signed_data))


# ------------------------------------------------------------------ utama
def sign_pdf(pdf_bytes: bytes, private_pem: str, cert_der: bytes,
             signer_name: str, reason: str = "") -> bytes:
    n, e, d = private_numbers(private_pem)
    cert = parse_certificate(cert_der)
    if (cert["n"], cert["e"]) != (n, e):
        raise ValueError("Sertifikat tidak cocok dengan kunci privat")

    pdf = bytearray(_add_signature_field(pdf_bytes, signer_name, reason))

    # 2. posisi /Contents  ("<" + 16384 nol + ">") harus tepat satu
    contents = b"<" + b"0" * (2 * SIG_SIZE) + b">"
    if pdf.count(contents) != 1:
        raise ValueError("placeholder /Contents tidak ditemukan atau ambigu")
    start = pdf.find(contents)
    end = start + len(contents)
    byte_range = [0, start, end, len(pdf) - end]

    # ByteRange: ganti dengan teks yang PANJANGNYA SAMA (sisa diisi spasi)
    pattern = re.compile(rb"\[\s*0\s+%d\s+%d\s+%d\s*\]" % ((BR_PLACEHOLDER,) * 3))
    matches = list(pattern.finditer(bytes(pdf)))
    if len(matches) != 1:
        raise ValueError("placeholder /ByteRange tidak ditemukan atau ambigu")
    m = matches[0]
    text = b"[0 %d %d %d]" % tuple(byte_range[1:])
    pdf[m.start():m.end()] = text.ljust(m.end() - m.start())

    # 3. hash atas semua byte kecuali /Contents
    digest = hashlib.sha256(bytes(pdf[:start]) + bytes(pdf[end:])).digest()

    # 4. CMS
    cms = build_cms(cert_der, digest, n, d, datetime.now(timezone.utc))
    if len(cms) > SIG_SIZE:
        raise ValueError("CMS melebihi ruang yang dicadangkan")

    # 5. isi placeholder
    hex_cms = cms.hex().upper().ljust(2 * SIG_SIZE, "0").encode("ascii")
    pdf[start + 1:end - 1] = hex_cms
    return bytes(pdf)

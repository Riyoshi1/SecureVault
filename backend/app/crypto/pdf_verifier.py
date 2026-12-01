"""
Verifikasi tanda tangan PDF — ditulis sendiri. pypdf hanya dipakai untuk MENEMUKAN field
tanda tangan (membaca struktur PDF); pemeriksaan kriptografinya ada di file ini.

Pemeriksaan per tanda tangan (tiap lapis dilaporkan terpisah):
  1. ByteRange masuk akal & celahnya TEPAT sama dengan string /Contents.
  2. integrity   : SHA-256(byte pada ByteRange) == messageDigest di dalam CMS.
  3. signature   : RSA-verify atas SHA-256(signedAttrs) dengan kunci publik di sertifikat.
  4. certificate : sertifikat sesuai SignerInfo, self-signature valid, masa berlaku mencakup
                   waktu tanda tangan, kunci >= 2048 bit.
  5. coverage    : tanda tangan terakhir harus menutup SAMPAI AKHIR FILE (bila tidak, ada data
                   yang ditempel setelah penandatanganan).
Identitas "dipercaya atau tidak" diputuskan pemanggil (route) dengan mencocokkan
cert_sha256 ke daftar pengguna terdaftar, karena sertifikat self-signed tidak punya CA.
"""
import hashlib
import io
from datetime import datetime, timezone

from pypdf import PdfReader

from app.crypto import der
from app.crypto.rsa_sign import verify_digest
from app.crypto.x509_selfsigned import parse_certificate, verify_self_signature

OID_SIGNED_DATA = "1.2.840.113549.1.7.2"
OID_DATA = "1.2.840.113549.1.7.1"
OID_CONTENT_TYPE = "1.2.840.113549.1.9.3"
OID_MESSAGE_DIGEST = "1.2.840.113549.1.9.4"
OID_SIGNING_TIME = "1.2.840.113549.1.9.5"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
CLOCK_SKEW_SECONDS = 600


# ------------------------------------------------------------ temukan field
def _find_signatures(reader: PdfReader) -> list:
    root = reader.trailer["/Root"]
    acro = root.get("/AcroForm")
    if acro is None:
        return []
    found, stack = [], list(acro.get_object().get("/Fields", []))
    while stack:
        f = stack.pop(0).get_object()
        stack = list(f.get("/Kids", [])) + stack
        if f.get("/FT") == "/Sig" and "/V" in f:
            v = f["/V"].get_object()
            if "/ByteRange" in v:
                found.append((str(f.get("/T", "?")), [int(x) for x in v["/ByteRange"]]))
    return found


# ------------------------------------------------------------ parse CMS
def _parse_signing_time(tag: int, value: bytes) -> datetime:
    s = value.decode("ascii")
    fmt = "%y%m%d%H%M%SZ" if tag == der.UTC_TIME else "%Y%m%d%H%M%SZ"   # 0x18 = GeneralizedTime
    return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)


def _parse_cms(cms: bytes) -> dict:
    tag, body, _, _ = der.read_tlv(cms)                       # hanya TLV pertama (sisanya padding nol)
    top = der.children(body)
    if tag != der.SEQUENCE or der.decode_oid(top[0][1]) != OID_SIGNED_DATA:
        raise ValueError("bukan CMS SignedData")
    sd = der.children(der.read_tlv(top[1][1])[1])             # isi [0] EXPLICIT -> SEQUENCE SignedData
    certs_val = next((v for t, v, _ in sd if t == 0xA0), None)
    if certs_val is None or sd[-1][0] != der.SET:
        raise ValueError("sertifikat atau SignerInfo tidak ada")
    signer_infos = sd[-1][1]                                  # elemen terakhir SignedData = signerInfos
    certs = [raw for t, _, raw in der.children(certs_val) if t == der.SEQUENCE]
    infos = der.children(signer_infos)
    if len(infos) != 1:
        raise ValueError("harus tepat satu SignerInfo")
    si = der.children(infos[0][1])
    if si[3][0] != 0xA0:
        raise ValueError("signedAttrs tidak ada")

    sid = der.children(si[1][1])
    attrs = {}
    for _, av, _ in der.children(si[3][1]):
        parts = der.children(av)
        attrs[der.decode_oid(parts[0][1])] = der.children(parts[1][1])[0]   # (tag, value, raw)

    return {
        "certs": certs,
        "issuer_raw": sid[0][2], "serial": der.to_int(sid[1][1]),
        "digest_oid": der.decode_oid(der.children(si[2][1])[0][1]),
        "attrs_set": bytes([der.SET]) + si[3][2][1:],         # tag [0] -> 0x31 : byte yg ditandatangani
        "attrs": attrs,
        "signature": si[5][1],
    }


# ------------------------------------------------------------ satu tanda tangan
def _verify_one(pdf: bytes, name: str, br: list, is_last: bool) -> dict:
    res = {"field": name, "signer": None, "cert_sha256": None, "signing_time": None,
           "integrity_ok": False, "signature_ok": False, "certificate_ok": False,
           "covers_whole_document": False, "later_revision": False,
           "valid": False, "errors": []}
    try:
        if len(br) != 4 or br[0] != 0 or not (0 < br[1] <= br[2]) or br[2] + br[3] > len(pdf):
            raise ValueError("ByteRange tidak valid")
        gap = pdf[br[1]:br[2]]
        if gap[:1] != b"<" or gap[-1:] != b">":
            raise ValueError("celah ByteRange bukan string /Contents")
        raw = bytes.fromhex(gap[1:-1].decode("ascii"))
        used = der.read_tlv(raw)[2]                           # panjang CMS sebenarnya
        if any(raw[used:]):
            raise ValueError("ada data selain nol setelah CMS")

        # 1. hash dokumen (semua byte kecuali /Contents)
        digest = hashlib.sha256(pdf[:br[1]] + pdf[br[2]:br[2] + br[3]]).digest()

        cms = _parse_cms(raw)
        if cms["digest_oid"] != OID_SHA256:
            raise ValueError("algoritma digest bukan SHA-256 (ditolak: cegah downgrade)")

        # cari sertifikat yang cocok dengan SignerInfo
        signer = None
        for c in cms["certs"]:
            info = parse_certificate(c)
            if info["serial"] == cms["serial"] and info["issuer_raw"] == cms["issuer_raw"]:
                signer = info
                break
        if signer is None:
            raise ValueError("sertifikat penanda tangan tidak ditemukan di CMS")
        res["signer"], res["cert_sha256"] = signer["common_name"], signer["sha256"]

        # 2. integritas: messageDigest harus sama dengan hash yang kita hitung ulang
        md = cms["attrs"].get(OID_MESSAGE_DIGEST)
        ct = cms["attrs"].get(OID_CONTENT_TYPE)
        res["integrity_ok"] = (md is not None and md[1] == digest
                               and ct is not None and der.decode_oid(ct[1]) == OID_DATA)
        if not res["integrity_ok"]:
            res["errors"].append("dokumen berubah sejak ditandatangani (hash tidak cocok)")

        # 3. tanda tangan RSA atas signedAttrs
        res["signature_ok"] = verify_digest(hashlib.sha256(cms["attrs_set"]).digest(),
                                            cms["signature"], signer["n"], signer["e"])
        if not res["signature_ok"]:
            res["errors"].append("tanda tangan RSA tidak valid")

        # 4. sertifikat
        st = cms["attrs"].get(OID_SIGNING_TIME)
        signing_time = _parse_signing_time(st[0], st[1]) if st else None
        res["signing_time"] = signing_time.isoformat() if signing_time else None
        cert_self = verify_self_signature(signer)
        in_validity = (signing_time is not None and
                       signer["not_before"].timestamp() - CLOCK_SKEW_SECONDS <= signing_time.timestamp()
                       <= signer["not_after"].timestamp())
        res["certificate_ok"] = cert_self and in_validity and signer["n"].bit_length() >= 2048
        if not res["certificate_ok"]:
            res["errors"].append("sertifikat tidak valid / di luar masa berlaku / kunci terlalu pendek")

        # 5. cakupan
        res["covers_whole_document"] = (br[2] + br[3] == len(pdf))
        res["later_revision"] = not res["covers_whole_document"] and not is_last
        if is_last and not res["covers_whole_document"]:
            res["errors"].append("ada data ditambahkan setelah tanda tangan terakhir")

        res["valid"] = (res["integrity_ok"] and res["signature_ok"] and res["certificate_ok"]
                        and (res["covers_whole_document"] or res["later_revision"]))
    except (ValueError, IndexError, KeyError) as exc:
        res["errors"].append(f"struktur tanda tangan rusak: {exc}")
    return res


# ------------------------------------------------------------ utama
def verify_pdf(pdf: bytes) -> dict:
    if not pdf.startswith(b"%PDF-"):
        raise ValueError("Berkas bukan PDF")
    reader = PdfReader(io.BytesIO(pdf))
    sigs = _find_signatures(reader)
    last_end = max((br[2] + br[3] for _, br in sigs if len(br) == 4), default=0)
    results = [_verify_one(pdf, name, br, is_last=(len(br) == 4 and br[2] + br[3] == last_end))
               for name, br in sigs]
    return {
        "signature_count": len(results),
        "signatures": results,
        "all_valid": bool(results) and all(r["valid"] for r in results),
    }

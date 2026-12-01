"""
Digital Signature Routes (Tugas 3)

  GET  /api/signing/identity            kunci + sertifikat milik user (dibangkitkan bila belum ada)
  GET  /api/signing/certificate/{name}  sertifikat publik user lain (untuk dipercaya pihak ketiga)
  POST /api/signing/sign/{file_id}      tandatangani PDF tersimpan -> berkas baru terenkripsi
  POST /api/signing/verify              verifikasi PDF yang diunggah
  POST /api/signing/verify-file/{id}    verifikasi PDF tersimpan milik sendiri

Aturan keamanan yang diterapkan di sini:
  * Penandatanganan butuh KONFIRMASI PASSWORD (bukan hanya token sesi): token sesi yang
    dicuri tidak cukup untuk menandatangani atas nama pemilik.
  * Kunci privat tanda tangan terbungkus (AES-256-CBC + HMAC) dengan kunci turunan master
    key; dibuka hanya di memori selama proses tanda tangan.
  * PDF asli TIDAK diubah: hasil tanda tangan disimpan sebagai berkas baru.
  * Identitas penanda tangan dicocokkan ke pengguna terdaftar lewat fingerprint sertifikat,
    BUKAN lewat nama (CN) di sertifikat yang bisa dipalsukan siapa pun.
"""
import hashlib
import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.future import select

from app.config import settings
from app.crypto import rsa_cipher, rsa_sign, x509_selfsigned as x509
from app.crypto import pdf_signer, pdf_verifier
from app.crypto.engine import CryptoEngine
from app.database import get_db
from app.models import UploadedFile, User
from app.routes.auth import get_current_user
from app.schemas import SignRequest
from app.utils.security import derive_signing_wrap_keys, verify_password

router = APIRouter(prefix="/api/signing", tags=["signing"])

MAX_PDF_BYTES = 25 * 1024 * 1024     # PDF diproses utuh di memori -> dibatasi


# ---------------------------------------------------------------- identitas
async def ensure_signing_identity(user: User, master_key: bytes, db) -> None:
    """Bangkitkan pasangan kunci tanda tangan + sertifikat bila user belum punya (idempotent)."""
    if user.sign_public_key and user.sign_private_key_encrypted and user.sign_cert_pem:
        return
    public_pem, private_pem = rsa_sign.generate_signing_keypair()
    cert_der = x509.create_self_signed_certificate(private_pem, user.username)
    wrap = derive_signing_wrap_keys(master_key)
    user.sign_public_key = public_pem
    user.sign_private_key_encrypted = rsa_cipher.wrap_private_key(
        private_pem, wrap["aes_key"], wrap["hmac_key"]
    )
    user.sign_cert_pem = x509.to_pem(cert_der)
    user.sign_cert_sha256 = hashlib.sha256(cert_der).hexdigest()
    await db.commit()


def _cert_summary(user: User) -> dict:
    cert = x509.parse_certificate(x509.from_pem(user.sign_cert_pem))
    return {
        "username": user.username,
        "common_name": cert["common_name"],
        "serial_hex": format(cert["serial"], "x"),
        "not_before": cert["not_before"].isoformat(),
        "not_after": cert["not_after"].isoformat(),
        "key_bits": cert["n"].bit_length(),
        "signature_algorithm": "RSASSA-PKCS1-v1_5 + SHA-256",
        "cert_sha256": cert["sha256"],
        "certificate_pem": user.sign_cert_pem,
    }


@router.get("/identity")
async def identity(current_user: tuple = Depends(get_current_user), db=Depends(get_db)):
    user, master_key, _ = current_user
    await ensure_signing_identity(user, master_key, db)
    return _cert_summary(user)


@router.get("/certificate/{username}")
async def certificate(username: str, current_user: tuple = Depends(get_current_user),
                      db=Depends(get_db)):
    res = await db.execute(select(User).where(User.username == username))
    target = res.scalar_one_or_none()
    if target is None or not target.sign_cert_pem:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan")
    return _cert_summary(target)


# ---------------------------------------------------------------- helper berkas
async def _load_own_pdf(file_id: str, user: User, keys_dict: dict, db) -> tuple:
    res = await db.execute(select(UploadedFile).where(
        UploadedFile.id == file_id, UploadedFile.user_id == user.id))
    record = res.scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=404, detail="Berkas tidak ditemukan")
    if not os.path.exists(record.encrypted_file_path):
        raise HTTPException(status_code=404, detail="Berkas terenkripsi hilang dari disk")
    with open(record.encrypted_file_path, "rb") as f:
        encrypted = f.read()
    plain = CryptoEngine.decrypt(encrypted, record.algorithm, keys_dict)
    if not plain.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Berkas bukan PDF")
    return record, plain


async def _annotate_identity(report: dict, db) -> dict:
    """Cocokkan fingerprint sertifikat ke pengguna terdaftar (sertifikat self-signed tak punya CA)."""
    for sig in report["signatures"]:
        sig["registered_user"] = None
        if sig["cert_sha256"]:
            res = await db.execute(select(User).where(User.sign_cert_sha256 == sig["cert_sha256"]))
            owner = res.scalar_one_or_none()
            if owner is not None:
                sig["registered_user"] = owner.username
        sig["identity_trusted"] = sig["registered_user"] is not None and sig["valid"]
    return report


def _run_verify(pdf: bytes) -> dict:
    if len(pdf) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="PDF terlalu besar (maks 25 MB)")
    try:
        return pdf_verifier.verify_pdf(pdf)
    except Exception as exc:       # pypdf melempar banyak jenis error untuk PDF cacat
        raise HTTPException(status_code=400, detail=f"PDF tidak dapat dibaca: {exc}")


# ---------------------------------------------------------------- tanda tangan
@router.post("/sign/{file_id}")
async def sign_file(file_id: str, body: SignRequest,
                    current_user: tuple = Depends(get_current_user), db=Depends(get_db)):
    user, master_key, keys_dict = current_user

    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=403, detail="Password salah — penandatanganan dibatalkan")

    await ensure_signing_identity(user, master_key, db)
    record, pdf = await _load_own_pdf(file_id, user, keys_dict, db)
    if len(pdf) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="PDF terlalu besar (maks 25 MB)")

    wrap = derive_signing_wrap_keys(master_key)
    private_pem = rsa_cipher.unwrap_private_key(
        user.sign_private_key_encrypted, wrap["aes_key"], wrap["hmac_key"])
    cert_der = x509.from_pem(user.sign_cert_pem)

    try:
        signed = pdf_signer.sign_pdf(pdf, private_pem, cert_der, user.username, body.reason)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # simpan sebagai berkas BARU terenkripsi (AES-CBC); berkas asli tidak disentuh
    user_dir = os.path.join(settings.ENCRYPTED_FILES_DIR, user.id)
    os.makedirs(user_dir, exist_ok=True)
    new_id = str(uuid.uuid4())
    path = os.path.join(user_dir, f"{new_id}.enc")
    with open(path, "wb") as f:
        f.write(CryptoEngine.encrypt(signed, "AES-CBC", keys_dict))

    stem = os.path.splitext(record.original_filename)[0]
    new_file = UploadedFile(
        id=new_id, user_id=user.id, original_filename=f"{stem}_signed.pdf",
        file_category="document", mime_type="application/pdf", algorithm="AES-CBC",
        encrypted_file_path=path, original_size=len(signed))
    db.add(new_file)
    await db.commit()

    report = await _annotate_identity(_run_verify(signed), db)   # bukti langsung: verifikasi hasilnya
    return {"file_id": new_id, "filename": new_file.original_filename,
            "size": len(signed), "verification": report}


# ---------------------------------------------------------------- verifikasi
@router.post("/verify")
async def verify_upload(file: UploadFile = File(...),
                        current_user: tuple = Depends(get_current_user), db=Depends(get_db)):
    pdf = await file.read()
    return await _annotate_identity(_run_verify(pdf), db)


@router.post("/verify-file/{file_id}")
async def verify_stored(file_id: str, current_user: tuple = Depends(get_current_user),
                        db=Depends(get_db)):
    user, _, keys_dict = current_user
    _, pdf = await _load_own_pdf(file_id, user, keys_dict, db)
    return await _annotate_identity(_run_verify(pdf), db)

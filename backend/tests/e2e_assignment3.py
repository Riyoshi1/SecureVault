"""
End-to-end verification for Assignment 3 (PDF Digital Signature API + migration).

Run from backend/:   python tests/e2e_assignment3.py

Starts with an Assignment-2 SQLite `users` schema (without sign_* columns) to
verify automatic `_migrate_assignment3()`, signing identity creation, PDF signing,
password enforcement, verification of stored & uploaded PDFs, tampering detection,
and countersigning.
"""
import io
import os
import sqlite3
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="sv_a3_")
DB = os.path.join(TMP, "test.db")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB}"
os.environ["ENCRYPTED_FILES_DIR"] = os.path.join(TMP, "enc")
os.environ["SERVER_SECRET"] = "test-secret"
os.environ["JWT_SECRET"] = "test-jwt"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.utils.security import generate_salt, hash_password  # noqa: E402

# Build an Assignment-2 style DB (has rsa_* columns, lacks Assignment-3 sign_* columns)
con = sqlite3.connect(DB)
con.execute("""
    CREATE TABLE users (
        id VARCHAR(36) PRIMARY KEY,
        username VARCHAR(50) UNIQUE NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        encryption_salt BLOB NOT NULL,
        rsa_public_key TEXT,
        rsa_private_key_encrypted BLOB,
        created_at DATETIME,
        updated_at DATETIME
    )
""")
con.execute(
    "INSERT INTO users (id, username, password_hash, encryption_salt) VALUES (?,?,?,?)",
    ("legacy-a2-0001", "legacy_ani", hash_password("AniPass123"), generate_salt()),
)
con.commit()
con.close()

from fastapi.testclient import TestClient  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402
from app.main import app  # noqa: E402


def make_pdf(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 740, text)
    c.showPage()
    c.save()
    return buf.getvalue()


PASS = FAIL = 0


def check(cond: bool, msg: str):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


with TestClient(app) as client:
    H = lambda t: {"Authorization": f"Bearer {t}"}

    print("== 1. Migration & Signing Identity ==")
    r_login = client.post("/api/auth/login", json={"username": "legacy_ani", "password": "AniPass123"})
    check(r_login.status_code == 200, "Legacy Assignment-2 user can log in after Assignment-3 migration")
    t_ani = r_login.json()["access_token"]

    r_reg = client.post("/api/auth/register", json={"username": "budi_hr", "password": "BudiPass123"})
    check(r_reg.status_code == 200, "New user budi_hr registered")
    t_budi = r_reg.json()["access_token"]

    id_ani = client.get("/api/signing/identity", headers=H(t_ani))
    check(id_ani.status_code == 200 and id_ani.json()["common_name"] == "legacy_ani", "Identity returns Ani X.509 cert")
    check(id_ani.json()["key_bits"] == 2048, "Signing key is 2048-bit RSA")

    cert_budi = client.get("/api/signing/certificate/budi_hr", headers=H(t_ani))
    check(cert_budi.status_code == 200 and cert_budi.json()["common_name"] == "budi_hr",
          "Can look up public certificate of another user")

    row = sqlite3.connect(DB).execute(
        "SELECT sign_public_key, sign_private_key_encrypted, sign_cert_sha256 FROM users WHERE username='legacy_ani'"
    ).fetchone()
    check(row[0].startswith("-----BEGIN PUBLIC KEY-----"), "Signing public key persisted")
    check(b"PRIVATE KEY" not in row[1], "Signing private key wrapped/encrypted in DB")
    check(len(row[2]) == 64, "Signing certificate SHA-256 fingerprint persisted")

    print("== 2. Upload PDF & Sign ==")
    raw_pdf = make_pdf("Kontrak Kerja SecureVault 2026")
    up = client.post(
        "/api/files/upload",
        files={"file": ("kontrak.pdf", raw_pdf, "application/pdf")},
        data={"algorithm": "AES-CBC"},
        headers=H(t_ani),
    )
    check(up.status_code == 200, "Upload PDF succeeds")
    orig_id = up.json()["id"]

    bad_pw = client.post(
        f"/api/signing/sign/{orig_id}",
        json={"password": "WrongPassword1", "reason": "Test"},
        headers=H(t_ani),
    )
    check(bad_pw.status_code == 403, "Wrong password rejected during signing")

    signed_resp = client.post(
        f"/api/signing/sign/{orig_id}",
        json={"password": "AniPass123", "reason": "Persetujuan kontrak"},
        headers=H(t_ani),
    )
    check(signed_resp.status_code == 200, "Sign PDF with valid password succeeds")
    signed_data = signed_resp.json()
    signed_id = signed_data["file_id"]
    check(signed_data["filename"] == "kontrak_signed.pdf", "Signed file saved as kontrak_signed.pdf")
    check(signed_data["verification"]["all_valid"] is True, "Immediate verification report is valid")
    check(signed_data["verification"]["signatures"][0]["identity_trusted"] is True,
          "Signer identity matched against registered user")

    print("== 3. Verify Stored & Uploaded PDFs ==")
    vs = client.post(f"/api/signing/verify-file/{signed_id}", headers=H(t_ani))
    check(vs.status_code == 200 and vs.json()["all_valid"] is True, "verify-file returns valid")

    signed_bytes = client.get(f"/api/files/download/{signed_id}", headers=H(t_ani)).content
    vu = client.post(
        "/api/signing/verify",
        files={"file": ("kontrak_signed.pdf", signed_bytes, "application/pdf")},
        headers=H(t_budi),
    )
    check(vu.status_code == 200 and vu.json()["all_valid"] is True, "Budi can verify Ani's uploaded signed PDF")
    check(vu.json()["signatures"][0]["registered_user"] == "legacy_ani", "Verified registered_user == legacy_ani")

    tampered = bytearray(signed_bytes)
    tampered[25] ^= 0x01
    vt = client.post(
        "/api/signing/verify",
        files={"file": ("tampered.pdf", bytes(tampered), "application/pdf")},
        headers=H(t_budi),
    )
    check(vt.status_code == 200 and vt.json()["all_valid"] is False, "1-bit tampered PDF rejected")

    print("== 4. Countersign by Budi ==")
    up_b = client.post(
        "/api/files/upload",
        files={"file": ("kontrak_signed.pdf", signed_bytes, "application/pdf")},
        data={"algorithm": "DES-CBC"},
        headers=H(t_budi),
    )
    check(up_b.status_code == 200, "Budi uploads Ani's signed PDF (DES-CBC)")
    cs = client.post(
        f"/api/signing/sign/{up_b.json()['id']}",
        json={"password": "BudiPass123", "reason": "Countersign HR"},
        headers=H(t_budi),
    )
    check(cs.status_code == 200, "Budi countersigns PDF")
    rep2 = cs.json()["verification"]
    check(rep2["signature_count"] == 2 and rep2["all_valid"] is True, "Both signatures valid after countersign")
    users_found = {s["registered_user"] for s in rep2["signatures"]}
    check(users_found == {"legacy_ani", "budi_hr"}, "Both registered signers identified")

print(f"\nHASIL E2E TUGAS 3: {PASS} lulus, {FAIL} gagal")
sys.exit(1 if FAIL else 0)

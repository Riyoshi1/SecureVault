# 🛡️ SecureVault — Aplikasi Web Kriptografi Terapan (Tugas Besar Keamanan Informasi)

Aplikasi web *full-stack* untuk penyimpanan data pribadi (PII) sesuai **UU PDP No. 27 Tahun 2022 & GDPR EU** serta enkripsi berkas multi-format (`JPG/PNG`, `PDF/DOC/XLS`, `MP4`) menggunakan tiga algoritma kriptografi simetris yang diajarkan pada perkuliahan **Keamanan Informasi**:
1. **AES-256-CBC** (*Advanced Encryption Standard* — Block Cipher SPN 128-bit block, 256-bit key)
2. **DES-CBC** (*Data Encryption Standard* — Feistel Cipher 64-bit block, 56-bit effective key + 8 parity bits)
3. **RC4 (ARC4)** (*Rivest Cipher 4* — Stream Cipher KSA + PRGA dengan Nonce & Drop-3072)

---

## 📚 Pemetaan Materi Perkuliahan Keamanan Informasi (Modul 01 – 05)

| Modul Perkuliahan | Konsep Teoretis di Kelas | Implementasi Nyata pada Kode *SecureVault* |
| :--- | :--- | :--- |
| **01 - Introduction** | **CIA Triad** (*Confidentiality, Integrity, Availability*), *Authentication*, & Regulasi Privasi Data | • **Confidentiality:** Seluruh PII & file disimpan sebagai *ciphertext*.<br>• **Integrity:** Skema *Encrypt-then-MAC* (`HMAC-SHA256`) mencegah modifikasi *ciphertext*.<br>• **Authentication:** Password hashing `bcrypt` + derivasi kunci `PBKDF2-HMAC-SHA256` (600.000 iterasi) & pemisahan kunci `HKDF` (`app/utils/security.py`). |
| **02 - Classical Encryption & DES** | *Confusion & Diffusion* (Claude Shannon), Struktur **Feistel Cipher** 16-putaran, blok 64-bit (8 byte), kunci 56-bit + 8 bit *odd parity* | • Diimplementasikan pada `app/crypto/des_cipher.py`.<br>• Fungsi `adjust_key_parity()` mengatur *Least Significant Bit* (LSB) tiap byte kunci agar memenuhi *odd parity* sesuai standar FIPS 46-3.<br>• Menggunakan mode **CBC** + *PKCS#5 Padding* dan IV acak 8-byte. |
| **03 - Advanced Encryption Standard (AES)** | Struktur **SPN (*Substitution-Permutation Network*)** di $GF(2^8)$, *State Matrix* $4\times 4$ byte (128-bit), 14 putaran (kunci 256-bit): `SubBytes`, `ShiftRows`, `MixColumns`, `AddRoundKey` | • Diimplementasikan pada `app/crypto/aes_cipher.py`.<br>• Menggunakan kunci 256-bit (32 byte) dengan mode **CBC** (*Cipher Block Chaining*), *PKCS#7 Padding* ke kelipatan 16 byte, dan IV acak 16-byte per enkripsi. |
| **04 - AES Decryption & Modes of Operation** | Transformasi invers (`InvShiftRows`, `InvSubBytes`, `AddRoundKey`, `InvMixColumns`), bahaya mode **ECB**, serta persamaan mode **CBC** | • **Larangan Mutlak ECB:** Mode ECB tidak digunakan karena blok *plaintext* identik menghasilkan blok *ciphertext* identik.<br>• **CBC Enkripsi:** $C_i = E_K(P_i \oplus C_{i-1})$ dengan $C_0 = \text{IV}$.<br>• **CBC Dekripsi:** $P_i = D_K(C_i) \oplus C_{i-1}$.<br>• Verifikasi `HMAC-SHA256` dilakukan **sebelum** dekripsi untuk menangkal *Padding Oracle Attack*. |
| **05 - Stream Cipher (RC4)** | Pembangkitan *keystream* byte-demi-byte melalui **KSA** (*Key Scheduling Algorithm*) & **PRGA** (*Pseudo-Random Generation Algorithm*): $C_i = P_i \oplus k_i$ dan $P_i = C_i \oplus k_i$ | • Diimplementasikan pada `app/crypto/rc4_cipher.py`.<br>• Tanpa *padding* (ukuran *ciphertext* murni = ukuran *plaintext*).<br>• **Mitigasi Key Reuse (Two-Time Pad):** Menggunakan *random Nonce* 16-byte untuk menurunkan kunci unik per pesan via `HMAC-SHA256(base_key, nonce)[:16]`.<br>• **Mitigasi Serangan FMS:** Membuang 3.072 byte pertama *keystream* (`RC4-drop[3072]`). |

---

## 🔑 Tugas 2 — Key Management (RSA-2048-OAEP + Envelope Encryption)

Laporan lengkap: [`LAPORAN_TUGAS_2_KI.md`](LAPORAN_TUGAS_2_KI.md)

| Kebutuhan Tugas 2 | Referensi | Implementasi |
| :--- | :--- | :--- |
| 1. User dapat meminta melihat data privat user lain (PII, gambar, dokumen, video) | Stallings Ch. 10.1 | `POST /api/sharing/request` → tabel `access_requests` (status `PENDING`). UI: **Key Management & Sharing › B**. |
| 2. Pemilik data membangkitkan kunci simetris untuk berbagi | Stallings Ch. 10.1 (*session key*), OWASP KM (CSPRNG) | `POST /api/sharing/approve/{id}`: DEK 256-bit `os.urandom(32)`; PII + file pemilik di-dekripsi lalu dienkripsi ulang (AES-256-CBC + HMAC-SHA256, sub-kunci via HKDF dari DEK) ke tabel `shared_files` / `access_requests.encrypted_pii_snapshot`. |
| 3. Kunci simetris didistribusikan "dengan cara lain" (WA/Email) terenkripsi asimetris | Stallings Ch. 9.1 & 10.1, OWASP (RSA ≥ 2048, OAEP) | `app/crypto/rsa_cipher.py`: `Base64(RSA-OAEP-SHA256(PubKey_peminta, DEK))`. Tombol **Copy / WhatsApp (`wa.me`) / Email (`mailto:`) / Download `.key`**. Token **tidak** dikirim lewat API ke peminta. |
| 4. Seluruh kunci simetris disimpan aman di sistem | OWASP Cryptographic Storage & KM (*key wrapping*), Stallings KEK vs DEK | DEK disimpan **ter-wrap** di `stored_symmetric_keys` (`AES-256-CBC(KEK) ‖ HMAC`, KEK = HKDF(Master Key PBKDF2)). Private key RSA disimpan ter-wrap di `users.rsa_private_key_encrypted`. Hex ditampilkan di UI (Section A). |

**Endpoint baru** (`app/routes/sharing.py`): `GET /my-keys`, `GET /users`, `POST /request`, `GET /incoming`, `GET /outgoing`, `POST /approve/{id}`, `POST /deny/{id}`, `POST /revoke/{id}`, `POST /access-shared-data`, `POST /shared-file/{file_id}` (semua di bawah `/api/sharing`).

**Kompatibilitas Tugas 1:** kolom RSA ditambahkan otomatis via `ALTER TABLE` saat startup (`database.py::_migrate_assignment2`), dan user lama mendapat pasangan kunci RSA otomatis saat login berikutnya. Data & file Tugas 1 tidak diubah.

**Verifikasi E2E Tugas 2** (34 pemeriksaan, termasuk regresi Tugas 1, token yang dimanipulasi, pihak ketiga, dan revoke):
```powershell
cd backend
python tests/e2e_assignment2.py
```

---

## ✍️ Tugas 3 — Digital Signature PDF (X.509 v3 + CMS/PKCS#7 + RSASSA-PKCS1-v1_5)

Penandatanganan dan verifikasi dokumen PDF berstandar **ISO 32000** (`SubFilter: /adbe.pkcs7.detached`) sehingga kompatibel dengan pembaca PDF pihak ketiga (Adobe Reader, `pdfsig`/Poppler), dengan seluruh logika DER, X.509, CMS, dan padding RSA ditulis sendiri.

| Komponen | Lokasi | Peran & Detail Implementasi |
| :--- | :--- | :--- |
| **ASN.1 DER Encoder & Parser** | `app/crypto/der.py` | Encoder/parser TLV (`SEQUENCE`, `SET OF` terurut kanonis, `INTEGER`, `OID`, `BIT STRING`, `OCTET STRING`, `UTCTime`, *context-specific tags*). Dipakai oleh `x509_selfsigned.py`, `pdf_signer.py`, dan `pdf_verifier.py`. |
| **RSA Signing Primitive** | `app/crypto/rsa_sign.py` | RSASSA-PKCS1-v1_5 + SHA-256 (`EMSA-PKCS1-v1_5`, operasi $s = m^d \bmod n$ & $m' = s^e \bmod n$), penolakan kunci $< 2048$ bit, dan perbandingan blok penuh konstan-waktu (*Bleichenbacher-safe*). |
| **X.509 v3 Self-Signed** | `app/crypto/x509_selfsigned.py` | Pembentukan & parsing sertifikat X.509 v3 (CN = `username`, masa berlaku 730 hari, `BasicConstraints CA=false`, `KeyUsage digitalSignature + nonRepudiation`) serta verifikasi *self-signature*. |
| **PDF Signer** | `app/crypto/pdf_signer.py` | `pypdf` hanya untuk *incremental update* field `/Sig`; perhitungan `/ByteRange`, digest `SHA-256`, atribut bertanda tangan (`contentType`, `signingTime`, `messageDigest`), dan struktur CMS `SignedData` (DER) dibangun sendiri. |
| **PDF Verifier** | `app/crypto/pdf_verifier.py` | Verifikasi 5 lapis per tanda tangan: integritas `ByteRange` & `SHA-256`, verifikasi RSA atas `signedAttrs`, validitas sertifikat & masa berlaku, cakupan seluruh dokumen / deteksi revisi (`later_revision`), serta pencocokan *fingerprint* `cert_sha256` terhadap pengguna terdaftar. |
| **Signing API & Key Wrapping** | `app/routes/signing.py` | Kunci privat tanda tangan dibungkus dengan `AES-256-CBC + HMAC-SHA256` menggunakan kunci turunan `HKDF` terpisah (`derive_signing_wrap_keys` di `app/utils/security.py`). Penandatanganan **wajib konfirmasi password**; PDF bertanda tangan disimpan terenkripsi sebagai berkas baru (`*_signed.pdf`). |
| **Frontend UI** | `frontend/app/dashboard/digital_signature/page.tsx` | Halaman **Digital Signature** di sidebar dashboard: manajemen identitas & unduh sertifikat `.pem`, pencarian sertifikat publik pengguna lain, penandatanganan & verifikasi PDF tersimpan, serta verifikasi PDF unggahan eksternal. |

**Endpoint Tugas 3** (`app/routes/signing.py`, semua di bawah `/api/signing`):
* `GET /identity` — melihat/membangkitkan identitas sertifikat X.509 milik user
* `GET /certificate/{username}` — mengambil sertifikat publik milik pengguna lain
* `POST /sign/{file_id}` — menandatangani PDF tersimpan (memerlukan konfirmasi `password`) → berkas baru terenkripsi
* `POST /verify-file/{file_id}` — memverifikasi tanda tangan PDF tersimpan milik sendiri
* `POST /verify` — memverifikasi berkas PDF yang diunggah dari luar

**Kompatibilitas Tugas 1 & 2:** kolom tanda tangan (`sign_public_key`, `sign_private_key_encrypted`, `sign_cert_pem`, `sign_cert_sha256`) ditambahkan otomatis via `ALTER TABLE` saat startup (`database.py::_migrate_assignment3`), dan user lama otomatis memperoleh pasangan kunci & sertifikat saat login atau membuka menu Digital Signature.

**Verifikasi Unit & E2E Tugas 3:**
```powershell
cd backend
python tests/test_pdf_signature.py
python tests/e2e_assignment3.py
```

---

## 🚀 Cara Menjalankan Aplikasi

### 1. Menjalankan Backend (Python FastAPI — Port `8000`)
```powershell
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
* Dokumentasi Swagger UI interaktif dapat diakses di: `http://localhost:8000/docs`

### 2. Menjalankan Frontend (Next.js + TailwindCSS — Port `3000`)
Buka terminal baru:
```powershell
cd frontend
npm install
npm run dev
```
* Buka aplikasi web di browser: `http://localhost:3000`

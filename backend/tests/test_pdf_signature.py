"""
Uji tanda tangan PDF (Tugas 3). Jalankan:  cd backend && python tests/test_pdf_signature.py
Modul crypto diuji langsung (tanpa server). Bila ada `pdfsig` / `openssl`, hasilnya
dibandingkan dengan pembaca pihak ketiga.
"""
import io, os, shutil, subprocess, sys, tempfile, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
if "--bare" in sys.argv:   # lewati app/crypto/__init__ (mis. bila pycryptodome tidak terpasang)
    import types
    base = os.path.join(os.path.dirname(__file__), "..", "app")
    for name, path in (("app", base), ("app.crypto", base + "/crypto")):
        m = types.ModuleType(name); m.__path__ = [path]; sys.modules[name] = m

from app.crypto import rsa_sign, x509_selfsigned as x509, pdf_signer, pdf_verifier

PASS = FAIL = 0
def check(name, cond):
    global PASS, FAIL
    PASS += bool(cond); FAIL += (not cond)
    print(("  PASS  " if cond else "  FAIL  ") + name)

def make_pdf(pages=2):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); c = canvas.Canvas(buf)
    for i in range(pages):
        c.drawString(100, 750, f"Kontrak Kerja halaman {i+1}"); c.showPage()
    c.save(); return buf.getvalue()

def identity(name):
    pub, priv = rsa_sign.generate_signing_keypair()
    return priv, x509.create_self_signed_certificate(priv, name)

pdf = make_pdf()
ani_priv, ani_cert = identity("ani")
bud_priv, bud_cert = identity("budi")
signed = pdf_signer.sign_pdf(pdf, ani_priv, ani_cert, "ani", "Persetujuan kontrak")

print("[1] Tanda tangan normal")
r = pdf_verifier.verify_pdf(signed)
s = r["signatures"][0]
check("1 tanda tangan ditemukan", r["signature_count"] == 1)
check("valid", r["all_valid"])
check("integritas, tanda tangan, sertifikat OK", s["integrity_ok"] and s["signature_ok"] and s["certificate_ok"])
check("menutup seluruh dokumen", s["covers_whole_document"])
check("penanda tangan = ani", s["signer"] == "ani")
check("byte PDF asli tidak berubah (incremental)", signed[:len(pdf)] == pdf)
check("PDF tanpa tanda tangan -> 0 tanda tangan", pdf_verifier.verify_pdf(pdf)["signature_count"] == 0)

print("[2] Manipulasi (harus TERDETEKSI)")
def flip(data, pos):
    b = bytearray(data); b[pos] ^= 0x01; return bytes(b)
sig_start = signed.find(b"<" + b"0" * 4)  # awal /Contents tidak nol di depan -> cari lewat ByteRange
br = pdf_verifier._find_signatures(__import__("pypdf").PdfReader(io.BytesIO(signed)))[0][1]
a, b_ = br[1], br[2]
cases = {
    "ubah 1 bit isi PDF asli (sebelum tanda tangan)": flip(signed, 30),
    "ubah 1 bit metadata sig dict (sesudah /Contents)": flip(signed, b_ + 20),
    "ubah 1 bit di dalam /Contents (tanda tangan)": flip(signed, a + 400),
    "tempel data setelah tanda tangan": signed + b"\n% data tambahan\n",
}
for name, data in cases.items():
    try:
        res = pdf_verifier.verify_pdf(data)
        check(name, not res["all_valid"])
    except Exception:
        check(name + " (PDF rusak total)", True)

print("[3] Penggantian identitas")
# kunci Budi menandatangani, tapi sertifikat Ani ditempel -> harus ditolak saat pembuatan
try:
    pdf_signer.sign_pdf(pdf, bud_priv, ani_cert, "budi"); check("kunci != sertifikat ditolak", False)
except ValueError:
    check("kunci != sertifikat ditolak", True)
# tukar sertifikat di dalam CMS yang sudah jadi (serangan substitusi sertifikat)
swap = signed.replace(ani_cert.hex().upper().encode(), bud_cert.hex().upper().encode()) \
    if len(ani_cert) == len(bud_cert) else None
if swap:
    check("substitusi sertifikat terdeteksi", not pdf_verifier.verify_pdf(swap)["all_valid"])
else:
    print("  skip  substitusi sertifikat (panjang sertifikat berbeda)")

print("[4] Tanda tangan kedua (countersign) oleh Budi")
signed2 = pdf_signer.sign_pdf(signed, bud_priv, bud_cert, "budi", "Disetujui HR")
r2 = pdf_verifier.verify_pdf(signed2)
check("2 tanda tangan", r2["signature_count"] == 2)
check("keduanya valid", r2["all_valid"])
check("tanda tangan pertama = revisi lebih lama (later_revision)",
      any(s["signer"] == "ani" and s["later_revision"] for s in r2["signatures"]))
check("tanda tangan terakhir menutup seluruh file",
      any(s["signer"] == "budi" and s["covers_whole_document"] for s in r2["signatures"]))
check("dokumen yang sudah dua kali ditandatangani lalu diubah -> ditolak",
      not pdf_verifier.verify_pdf(flip(signed2, 30))["all_valid"])

print("[5] Pembaca pihak ketiga")
tmp = tempfile.mkdtemp()
open(f"{tmp}/s.pdf", "wb").write(signed); open(f"{tmp}/s2.pdf", "wb").write(signed2)
if shutil.which("pdfsig"):
    out = subprocess.run(["pdfsig", f"{tmp}/s.pdf"], capture_output=True, text=True).stdout
    check("pdfsig: Signature is Valid", "Signature is Valid" in out)
    check("pdfsig: Total document signed", "Total document signed" in out)
    out2 = subprocess.run(["pdfsig", f"{tmp}/s2.pdf"], capture_output=True, text=True).stdout
    check("pdfsig: dua tanda tangan valid", out2.count("Signature is Valid") == 2)
    tam = open(f"{tmp}/t.pdf", "wb"); tam.write(flip(signed, 30)); tam.close()
    out3 = subprocess.run(["pdfsig", f"{tmp}/t.pdf"], capture_output=True, text=True).stdout
    check("pdfsig: PDF yang diubah dilaporkan tidak valid", "Signature is Valid" not in out3)
else:
    print("  skip  pdfsig tidak terpasang")

print("[6] Waktu (rata-rata 5 kali, PDF kecil)")
t0 = time.perf_counter()
for _ in range(5): pdf_signer.sign_pdf(pdf, ani_priv, ani_cert, "ani")
t1 = time.perf_counter()
for _ in range(5): pdf_verifier.verify_pdf(signed)
t2 = time.perf_counter()
print(f"  sign   : {(t1-t0)/5*1000:.1f} ms\n  verify : {(t2-t1)/5*1000:.1f} ms")

print(f"\nHASIL: {PASS} lulus, {FAIL} gagal")
sys.exit(1 if FAIL else 0)

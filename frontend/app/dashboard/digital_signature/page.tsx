"use client"

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '../../lib/api';

interface FileData {
  id: string;
  original_filename: string;
  mime_type: string;
  original_size: number;
}

const formatDate = (iso?: string | null) => {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('id-ID', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
};

const formatSize = (bytes: number) => {
  if (!bytes) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
};

const Badge = ({ ok, label }: { ok: boolean; label: string }) => (
  <span
    className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium border ${
      ok
        ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
        : 'bg-red-500/10 border-red-500/30 text-red-400'
    }`}
  >
    <span>{ok ? '✔' : '✖'}</span>
    <span>{label}</span>
  </span>
);

function Report({ report }: { report: any }) {
  if (!report) return null;
  if (report.signature_count === 0) {
    return (
      <div className="p-4 rounded-lg text-sm bg-yellow-500/10 border border-yellow-500/30 text-yellow-300">
        PDF ini tidak memiliki tanda tangan digital.
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <div
        className={`p-3.5 rounded-lg text-sm font-medium border ${
          report.all_valid
            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
            : 'bg-red-500/10 border-red-500/30 text-red-400'
        }`}
      >
        {report.all_valid ? '✔ Semua tanda tangan VALID' : '✖ Ada tanda tangan yang TIDAK VALID'}
        {' '}({report.signature_count} tanda tangan)
      </div>

      {report.signatures.map((s: any, i: number) => (
        <div key={i} className="bg-dark-900 border border-slate-700 rounded-lg p-4 space-y-3 text-sm min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800">
            <span className="font-semibold text-slate-200">Tanda Tangan #{i + 1} ({s.field})</span>
            <span className="text-xs text-slate-400">{formatDate(s.signing_time)}</span>
          </div>

          <div className="flex flex-wrap gap-2">
            <Badge ok={s.integrity_ok} label="Dokumen utuh" />
            <Badge ok={s.signature_ok} label="Tanda tangan sah" />
            <Badge ok={s.certificate_ok} label="Sertifikat valid" />
            <Badge ok={s.covers_whole_document || s.later_revision} label="Cakupan dokumen" />
            <Badge ok={!!s.identity_trusted} label="Identitas terdaftar" />
          </div>

          <div className="grid sm:grid-cols-2 gap-2 text-xs bg-dark-800/70 rounded-lg p-3 border border-slate-800">
            <div>
              <span className="text-slate-400">Penanda tangan (CN sertifikat): </span>
              <b className="text-slate-200">{s.signer ?? '-'}</b>
            </div>
            <div>
              <span className="text-slate-400">Pengguna terdaftar: </span>
              <b className={s.registered_user ? 'text-emerald-400' : 'text-amber-400'}>
                {s.registered_user ?? 'tidak dikenal'}
              </b>
            </div>
            <div className="sm:col-span-2 min-w-0">
              <span className="text-slate-400">SHA-256 sertifikat: </span>
              <code className="font-mono text-slate-300 break-all">{s.cert_sha256 ?? '-'}</code>
            </div>
          </div>

          {s.later_revision && (
            <div className="text-xs text-slate-400 bg-slate-800/50 rounded px-3 py-2">
              ℹ Ada revisi setelah tanda tangan ini (mis. tanda tangan berikutnya / countersign).
            </div>
          )}

          {s.errors.length > 0 && (
            <div className="space-y-1">
              {s.errors.map((e: string, k: number) => (
                <div key={k} className="text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded px-3 py-1.5">
                  ⚠ {e}
                </div>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

export default function SigningPage() {
  const [identity, setIdentity] = useState<any>(null);
  const [files, setFiles] = useState<FileData[]>([]);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [lastSigned, setLastSigned] = useState<{ file_id: string; filename: string } | null>(null);
  const [signTarget, setSignTarget] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [reason, setReason] = useState('Persetujuan kontrak kerja');
  const [report, setReport] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [lookupUsername, setLookupUsername] = useState('');
  const [lookupCert, setLookupCert] = useState<any>(null);
  const [uploadedName, setUploadedName] = useState<string | null>(null);

  const isPdf = (f: FileData) =>
    f.mime_type === 'application/pdf' || f.original_filename.toLowerCase().endsWith('.pdf');

  const load = async () => {
    try {
      const [idData, fileData] = await Promise.all([api.signingIdentity(), api.listFiles()]);
      setIdentity(idData);
      setFiles((fileData.files || []).filter(isPdf));
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    load();
    if (typeof window !== 'undefined') {
      const fileParam = new URLSearchParams(window.location.search).get('file');
      if (fileParam) setSignTarget(fileParam);
    }
  }, []);

  const doSign = async (fileId: string) => {
    setBusy(true);
    setError('');
    setInfo('');
    setLastSigned(null);
    setReport(null);
    try {
      const out = await api.signPdf(fileId, password, reason);
      setInfo(`PDF bertanda tangan tersimpan sebagai "${out.filename}" (terenkripsi AES-256-CBC).`);
      setLastSigned({ file_id: out.file_id, filename: out.filename });
      setReport(out.verification);
      setSignTarget(null);
      setPassword('');
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const doVerifyStored = async (fileId: string) => {
    setBusy(true);
    setError('');
    setInfo('');
    setLastSigned(null);
    setReport(null);
    try {
      setReport(await api.verifyStoredPdf(fileId));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const doVerifyUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploadedName(file.name);
    setBusy(true);
    setError('');
    setInfo('');
    setLastSigned(null);
    setReport(null);
    try {
      setReport(await api.verifyPdfUpload(file));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const doLookupCert = async () => {
    if (!lookupUsername.trim()) return;
    setBusy(true);
    setError('');
    setLookupCert(null);
    try {
      setLookupCert(await api.signingCertificate(lookupUsername.trim()));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const downloadCert = (certObj: any) => {
    const blob = new Blob([certObj.certificate_pem], { type: 'application/x-pem-file' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${certObj.username}_securevault_cert.pem`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6 max-w-full">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold">✍️ Digital Signature (PDF)</h1>
        <p className="text-slate-400 text-sm leading-relaxed">
          Tandatangani PDF dengan kunci privat RSA-2048 & sertifikat X.509 v3 Anda. Tanda tangan disematkan di dalam
          PDF (CMS/PKCS#7, <code className="text-slate-300">adbe.pkcs7.detached</code>) sehingga kompatibel dengan Adobe Reader maupun <code className="text-slate-300">pdfsig</code>.
        </p>
      </div>

      {error && (
        <div className="p-3.5 rounded-lg text-sm bg-red-500/10 border border-red-500/30 text-red-400">{error}</div>
      )}

      {info && (
        <div className="p-3.5 rounded-lg text-sm bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 flex flex-wrap items-center justify-between gap-3">
          <span>{info}</span>
          {lastSigned && (
            <button
              onClick={() => api.downloadFile(lastSigned.file_id, lastSigned.filename)}
              className="px-3 py-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium shrink-0"
            >
              ⬇️ Unduh {lastSigned.filename}
            </button>
          )}
        </div>
      )}

      {/* Section A */}
      <section className="bg-dark-800 border border-slate-700 rounded-xl p-5 sm:p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-100">A · Identitas Penandatangan (X.509 v3 Self-Signed)</h2>
          {identity && (
            <button
              onClick={() => downloadCert(identity)}
              className="px-3 py-1.5 rounded-lg bg-primary-600/20 hover:bg-primary-600/30 border border-primary-500/30 text-primary-400 text-xs font-medium"
            >
              ⬇️ Unduh Sertifikat (.pem)
            </button>
          )}
        </div>

        {!identity ? (
          <p className="text-slate-400 text-sm">Memuat identitas sertifikat…</p>
        ) : (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3 text-sm">
            <div className="p-3 rounded-lg bg-dark-900 border border-slate-700/80 min-w-0">
              <div className="text-xs text-slate-400 mb-0.5">Common Name (CN)</div>
              <div className="font-semibold text-slate-100 truncate">{identity.common_name}</div>
            </div>
            <div className="p-3 rounded-lg bg-dark-900 border border-slate-700/80 min-w-0">
              <div className="text-xs text-slate-400 mb-0.5">Algoritma & Kunci</div>
              <div className="font-medium text-slate-200">RSA-{identity.key_bits} · PKCS#1 v1.5 (SHA-256)</div>
            </div>
            <div className="p-3 rounded-lg bg-dark-900 border border-slate-700/80 min-w-0">
              <div className="text-xs text-slate-400 mb-0.5">Masa Berlaku</div>
              <div className="text-xs text-slate-200">{formatDate(identity.not_before)} – {formatDate(identity.not_after)}</div>
            </div>
            <div className="sm:col-span-2 lg:col-span-3 p-3 rounded-lg bg-dark-900 border border-slate-700/80 min-w-0">
              <div className="text-xs text-slate-400 mb-1">Fingerprint SHA-256 Sertifikat</div>
              <code className="block font-mono text-xs text-emerald-300 break-all">{identity.cert_sha256}</code>
            </div>
          </div>
        )}

        <div className="pt-4 border-t border-slate-700/70 space-y-2.5">
          <div className="text-xs font-medium text-slate-300">
            Cek Sertifikat Publik Pengguna Lain (Verifikasi Identitas Pihak Ketiga)
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              value={lookupUsername}
              onChange={e => setLookupUsername(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && doLookupCert()}
              placeholder="Masukkan username pengguna..."
              className="bg-dark-900 border border-slate-700 focus:border-primary-500 outline-none rounded-lg px-3 py-2 text-sm flex-1 min-w-[200px]"
            />
            <button
              disabled={busy || !lookupUsername.trim()}
              onClick={doLookupCert}
              className="px-4 py-2 rounded-lg border border-slate-600 hover:bg-dark-900 text-xs font-medium disabled:opacity-50"
            >
              Cari Sertifikat
            </button>
          </div>
          {lookupCert && (
            <div className="p-3.5 rounded-lg bg-dark-900 border border-slate-700 text-xs space-y-1.5 min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-semibold text-slate-200">{lookupCert.common_name}</span>
                <button
                  onClick={() => downloadCert(lookupCert)}
                  className="px-2.5 py-1 rounded bg-primary-600/20 hover:bg-primary-600/30 border border-primary-500/30 text-primary-400"
                >
                  ⬇️ Unduh .pem
                </button>
              </div>
              <div className="text-slate-400">
                RSA-{lookupCert.key_bits} · Serial: <code className="text-slate-300 break-all">{lookupCert.serial_hex}</code>
              </div>
              <div className="text-slate-400">
                Berlaku: {formatDate(lookupCert.not_before)} – {formatDate(lookupCert.not_after)}
              </div>
              <div className="text-slate-400 break-all">
                SHA-256: <code className="text-emerald-300">{lookupCert.cert_sha256}</code>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Section B */}
      <section className="bg-dark-800 border border-slate-700 rounded-xl p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-100">B · Tandatangani / Verifikasi PDF Tersimpan</h2>
          <Link href="/dashboard/upload" className="text-xs text-primary-400 hover:text-primary-300">
            + Unggah PDF Baru
          </Link>
        </div>

        {files.length === 0 ? (
          <div className="p-4 rounded-lg bg-dark-900 border border-dashed border-slate-700 text-sm text-slate-400">
            Belum ada file PDF di brankas Anda. Silakan unggah file PDF terlebih dahulu di menu <b>Upload</b>.
          </div>
        ) : (
          <div className="space-y-2.5">
            {files.map(f => (
              <div key={f.id} className="bg-dark-900 border border-slate-700 rounded-lg p-3.5 space-y-3 min-w-0">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-slate-200 truncate">📄 {f.original_filename}</div>
                    <div className="text-xs text-slate-500">{formatSize(f.original_size)}</div>
                  </div>
                  <div className="flex flex-wrap gap-2 shrink-0">
                    <button
                      disabled={busy}
                      onClick={() => api.downloadFile(f.id, f.original_filename)}
                      className="px-3 py-1.5 rounded-md border border-slate-700 text-slate-300 text-xs hover:bg-dark-800 disabled:opacity-50"
                    >
                      Unduh
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => doVerifyStored(f.id)}
                      className="px-3 py-1.5 rounded-md border border-slate-600 text-slate-200 text-xs hover:bg-dark-800 disabled:opacity-50"
                    >
                      Verifikasi
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => {
                        setSignTarget(signTarget === f.id ? null : f.id);
                        setPassword('');
                      }}
                      className="px-3 py-1.5 rounded-md bg-primary-600 hover:bg-primary-500 text-white text-xs font-medium disabled:opacity-50"
                    >
                      Tandatangani
                    </button>
                  </div>
                </div>

                {signTarget === f.id && (
                  <div className="space-y-2.5 pt-3 border-t border-slate-800">
                    <div className="text-xs text-slate-400">
                      Konfirmasi password akun diperlukan untuk membuka kunci privat tanda tangan di memori.
                    </div>
                    <div className="grid sm:grid-cols-2 gap-2.5">
                      <input
                        value={reason}
                        onChange={e => setReason(e.target.value)}
                        placeholder="Alasan / keterangan penandatanganan"
                        maxLength={200}
                        className="w-full bg-dark-800 border border-slate-600 focus:border-primary-500 outline-none rounded-lg px-3 py-2 text-sm"
                      />
                      <input
                        type="password"
                        value={password}
                        onChange={e => setPassword(e.target.value)}
                        onKeyDown={e => e.key === 'Enter' && password && !busy && doSign(f.id)}
                        placeholder="Konfirmasi password akun Anda"
                        className="w-full bg-dark-800 border border-slate-600 focus:border-primary-500 outline-none rounded-lg px-3 py-2 text-sm"
                      />
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        disabled={busy || !password}
                        onClick={() => doSign(f.id)}
                        className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium disabled:opacity-50"
                      >
                        {busy ? 'Menandatangani…' : '✔ Konfirmasi & Tandatangani'}
                      </button>
                      <button
                        disabled={busy}
                        onClick={() => { setSignTarget(null); setPassword(''); }}
                        className="px-3 py-1.5 rounded-lg border border-slate-700 text-slate-400 hover:text-slate-200 text-xs"
                      >
                        Batal
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Section C */}
      <section className="bg-dark-800 border border-slate-700 rounded-xl p-5 sm:p-6 space-y-3">
        <h2 className="text-base font-semibold text-slate-100">C · Verifikasi PDF dari Luar (Unggah)</h2>
        <p className="text-xs text-slate-400">
          Pilih berkas PDF bertanda tangan (dari unduhan, WhatsApp, atau hasil modifikasi untuk uji tampering) untuk diperiksa integritas & tanda tangannya.
        </p>
        <label className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-lg border border-dashed border-slate-600 bg-dark-900/60 hover:border-primary-500/60 cursor-pointer transition-colors">
          <div className="text-sm text-slate-300">
            {uploadedName ? (
              <span>📄 Berkas dipilih: <b>{uploadedName}</b></span>
            ) : (
              <span>Klik untuk memilih file <code className="text-slate-400">.pdf</code> yang ingin diverifikasi</span>
            )}
          </div>
          <span className="px-3 py-1.5 rounded-md bg-dark-800 border border-slate-600 text-xs text-slate-200 shrink-0 text-center">
            {busy ? 'Memeriksa…' : 'Pilih PDF'}
          </span>
          <input
            type="file"
            accept="application/pdf,.pdf"
            className="hidden"
            onChange={e => {
              const file = e.target.files?.[0];
              doVerifyUpload(file);
              e.target.value = '';
            }}
          />
        </label>
      </section>

      {report && (
        <section className="bg-dark-800 border border-slate-700 rounded-xl p-5 sm:p-6 space-y-3">
          <h2 className="text-base font-semibold text-slate-100">Hasil Verifikasi Kriptografis</h2>
          <Report report={report} />
        </section>
      )}
    </div>
  );
}

# AI Influencer Director

Agen Python yang mengoperasikan influencer virtual. Folder `src/` dipasang sebagai package `influencer`.

## Perintah
```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev,postgres]'
.venv/bin/python -m pytest                 # semua tes, tanpa jaringan
.venv/bin/influencer doctor                # kesiapan
.venv/bin/influencer run daily_cycle       # mode default: mock (gratis)
```
Untuk mengoperasikan agen, ikuti skill `influencer-director`.

## Aturan yang tidak boleh dilanggar kode
- Semua panggilan berbayar melewati `Budget.reserve` sebelum request. Jangan memanggil provider langsung.
- Provider sosial wajib memanggil `mark(handle)` sebelum langkah yang bisa menerbitkan. Tanpa handle berarti pasti belum terbit.
- Hasil publikasi yang tidak pasti menjadi `unknown`, tidak pernah diulang otomatis.
- `published` hanya bila platform mengonfirmasi. Draft TikTok = `awaiting_human`.
- Metrik yang tidak tersedia disimpan `None`, bukan 0.
- Keterangan persona AI wajib ada di setiap caption.
- Data mock tidak boleh masuk database live (dijaga `Database`).
- Jangan ubah `publishing_enabled`, `owner_consent`, `approved`, atau batas anggaran tanpa perintah pemilik.

## Menambah sesuatu
- Provider: satu kelas dari `src/providers/base.py`, daftarkan di `registry.py`, tulis tes dengan `MockTransport`.
- Langkah workflow: tambah di `src/workflows/actions.py`, lalu pakai di `workflows/*.yaml`.
- Perilaku kreatif: ubah `skills/<nama>/SKILL.md`; isinya langsung menjadi instruksi LLM.

Peta kode: `docs/architecture.md`.

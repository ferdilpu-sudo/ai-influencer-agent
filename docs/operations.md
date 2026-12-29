# Operasi

## Rutinitas
Cukup lihat `influencer status` sesekali. Bagian `perlu_manusia` adalah satu-satunya yang menunggu tindakanmu.

| Status | Arti | Tindakan |
|---|---|---|
| `awaiting_human` | draft ada di inbox TikTok | terbitkan dari aplikasi; caption ada di `influencer posts` |
| `unknown` | koneksi putus saat menerbitkan | dicocokkan otomatis selama 7 hari. Bila tetap, cek akun lalu `resolve <id> --published <REMOTE_ID>` atau `resolve <id> --retry` |
| `failed` | ditolak platform atau gagal pemeriksaan | baca catatannya, perbaiki, lalu `resolve <id> --retry` |

Gunakan `--retry` pada `unknown` hanya setelah memastikan posting benar-benar tidak ada.

## Darurat
`influencer kill "alasan"`, atau `touch data/KILL_SWITCH`, atau `KILL_SWITCH=1`. Dicek sebelum setiap pengeluaran, setiap langkah, dan tepat sebelum terbit. Posting yang sudah terbit tidak ditarik kembali.

## Anggaran
- Tercapai: produksi ditunda ke hari berikutnya, publikasi yang sudah siap tetap jalan.
- Reel terlalu mahal: turun ke video gerak lokal gratis, lalu carousel, lalu foto.
- Cocokkan `status` dengan tagihan asli setiap bulan; harga gambar dan video berasal dari konfigurasi.

## Mutu wajah
Pemeriksaan identitas memakai penilaian visual Claude, bukan pengenalan wajah biometrik. Tinjau hasil dua minggu pertama sendiri. Bila terlalu longgar, naikkan `identity_match` di `config/quality.yaml`.

## Log
`data/agent.log` (JSON, rahasia disamarkan). Tabel `audit_log` mencatat setiap percobaan publikasi, `ledger` setiap pengeluaran, `decisions` setiap keputusan.

# Arsitektur

```
Scheduler (tick/daemon) -> Engine (workflows/*.yaml) -> Director -> skillset/* -> providers/*
                                                          |              |
                                                   decision_engine    Budget + KillSwitch
                                                          |
                                              database (memori, buku kas, audit)
```

| Folder `src/` | Isi |
|---|---|
| `agent/` | konfigurasi, identitas, pemuat skill, LLM, `Director` (Master Agent) |
| `skillset/` | implementasi tiap skill, satu berkas per tugas |
| `decision_engine/` | `policy` (apa yang dikerjakan), `scoring` (ide mana), `learning` (statistik) |
| `providers/` | kontrak, implementasi nyata, tiruan, dan `router` (retry, fallback, circuit breaker) |
| `publishing/` | caption, media, jadwal, publikasi sekali-tepat |
| `analytics/` | pengambilan metrik dan perhitungan hasil |
| `orchestrator/` | mesin workflow, lease, scheduler |
| `memory/`, `database/`, `monitoring/` | memori berversi, tabel, anggaran, kill switch, log |

## Keputusan desain

**LLM untuk kreativitas, kode untuk kendali.** Claude membuat ide, brief, caption, dan menilai mutu. Jumlah produksi, seleksi, anggaran, bobot, dan publikasi dihitung kode yang bisa diuji. Setiap keputusan tersimpan di tabel `decisions` beserta alasannya.

**Status sebagai titik lanjut.** Konten bergerak `planned -> briefed -> produced -> approved -> scheduled -> published`. Setiap langkah aman diulang, jadi proses yang mati dilanjutkan dari langkah terakhir. Pekerjaan video yang sudah dibayar diambil hasilnya lewat `job_id`, bukan dibeli ulang.

**Publikasi sekali-tepat.** Provider menyimpan handle sebelum langkah tak terbatalkan. Bila koneksi putus setelah itu, status menjadi `unknown` dan dicocokkan ke platform, bukan dikirim lagi.

**Anggaran dicadangkan di muka** sebesar estimasi maksimum, secara atomik, lalu disesuaikan ke biaya nyata (LLM) atau harga konfigurasi (gambar/video).

## Cara belajar

1. Metrik diambil pada umur 1, 24, 48, 72 jam, 7, 14, dan 30 hari.
2. Posting dinilai setelah 48 jam, dibandingkan dalam platform yang sama: separuh peringkat engagement, separuh peringkat views.
3. Skor potensi engagement dari LLM pelan-pelan digantikan rata-rata nyata per pilar dan format.
4. Setelah 8 konten matang: bobot pilar, format, jam, dan bobot penilaian ide diperbarui. Perubahan dibatasi 0.5x-2x, konsistensi merek minimum 15%, dan 20% porsi selalu untuk eksplorasi.
5. Eksperimen A/B dinyatakan menang hanya bila p < 0.10 dengan minimal 5 sampel per lengan.

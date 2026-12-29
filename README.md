# AI Influencer Director

Agen otonom yang meriset, membuat, menerbitkan, dan belajar untuk satu influencer virtual di Instagram, Facebook, dan TikTok.

## Coba sekarang (gratis, tanpa API key)

Butuh Python 3.11+ dan ffmpeg.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev,postgres]'
```
```bash
.venv/bin/influencer simulate --days 21
```

Simulasi memakai provider tiruan. Audiens tiruannya punya selera tersembunyi, dan agen harus menemukannya sendiri lewat data.

## Tiga mode

| Mode | LLM, riset, gambar, video | Publikasi | Biaya |
|---|---|---|---|
| `mock` (default) | tiruan | tiruan | nol |
| `dry_run` | asli | tiruan | ya |
| `live` | asli | asli | ya |

Setiap mode memakai database sendiri.

## Menuju live

1. Tulis identitas karakter di `identity/`, lalu set `approved: true` di `character_profile.md`.
2. Taruh 3-6 foto referensi di `storage/references/`.
3. Salin `.env.example` ke `.env` dan isi kuncinya. Lihat [docs/provider_setup.md](docs/provider_setup.md).
   Untuk Claude: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
4. Periksa batas di `config/budget.yaml`.
5. Jalankan `influencer --mode dry_run doctor`, lalu `influencer --mode dry_run run daily_cycle`, dan nilai hasilnya sendiri.
6. Set `publishing_enabled: true`, jalankan `influencer --mode live doctor --online`, lalu `influencer --mode live daemon`.

## Perintah

| Perintah | Fungsi |
|---|---|
| `status` | anggaran, antrean, keputusan terakhir, hal yang butuh manusia |
| `posts` | posting beserta caption dan media |
| `run <workflow>` | `daily_cycle`, `publish_queue`, `analytics_cycle` |
| `tick` / `daemon` | jalankan yang jatuh tempo sekali / terus-menerus |
| `resolve <id>` | selesaikan posting `unknown` atau draft setelah dicek manual |
| `kill` / `resume` | hentikan / lanjutkan semua operasi |

Dokumen: [arsitektur](docs/architecture.md) · [skill](docs/skills.md) · [provider](docs/provider_setup.md) · [deployment](docs/deployment.md) · [operasi](docs/operations.md)

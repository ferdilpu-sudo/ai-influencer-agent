# Deployment

Satu server kecil cukup: Python 3.11+, ffmpeg, dan web server HTTPS untuk `storage/published/`.

## Pilihan penjadwalan (pilih satu)

**systemd (disarankan)**
```ini
[Service]
WorkingDirectory=/opt/ai-influencer-agent
Environment=INFLUENCER_MODE=live
ExecStart=/opt/ai-influencer-agent/.venv/bin/influencer --quiet daemon
Restart=always
```

**cron**
```
*/5 * * * * cd /opt/ai-influencer-agent && .venv/bin/influencer --mode live --quiet tick
```

**n8n:** jadwalkan perintah `tick` yang sama lewat node SSH atau Execute Command. Jadwal per workflow tetap diatur `workflows/*.yaml`.

Hanya satu proses yang bekerja pada satu waktu. Bila proses mati mendadak, kuncinya kedaluwarsa sendiri dalam satu jam. Selama produksi video berjalan, antrean publikasi menunggu sampai selesai.

## PostgreSQL
Isi `DATABASE_URL=postgresql+psycopg://...`. Tabel dibuat otomatis. Gunakan database berbeda per mode. Belum ada alat migrasi skema; tambahkan Alembic sebelum mengubah tabel yang sudah berisi data.

## Tes Postgres
`TEST_POSTGRES_URL` harus menunjuk database kosong, karena tes menghapus tabelnya:
```bash
TEST_POSTGRES_URL=postgresql+psycopg://user@localhost/tes .venv/bin/python -m pytest tests/integration/test_postgres.py
```

## Cadangan
Database, `identity/`, `storage/references/`, `.env`, dan `data/secrets/` (token TikTok yang berganti otomatis).

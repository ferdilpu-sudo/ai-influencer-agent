# Memori

Memori disimpan di database, bukan di folder ini. `schemas/schema.sql` adalah bentuk tabelnya untuk PostgreSQL.

| Kategori brief | Lokasi |
|---|---|
| Identity | `identity/*.md`, `storage/references/` (milik manusia, agen tidak mengubahnya) |
| Strategic | `memory_items` kategori `strategic`, `research_reports`, `experiments` |
| Creative | `ideas`, `contents`, `assets` (prompt berhasil dan gagal beserta catatan QC) |
| Performance | `metric_snapshots`, `account_snapshots`, `memory_items` kategori `performance` |
| Operational | `ledger`, `posts`, `workflow_runs`, `decisions`, `audit_log` |

`memory_items` berversi: setiap perubahan strategi menambah baris, jadi riwayatnya bisa ditelusuri.

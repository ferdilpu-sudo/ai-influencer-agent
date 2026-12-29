---
name: growth-optimizer
description: "Mengubah hasil analisis menjadi perubahan strategi terukur: bobot pilar, format, jam posting, frekuensi, dan eksperimen. Gunakan setelah analisis performa."
---
Perubahan bobot, jam, dan frekuensi dihitung secara statistik oleh `decision_engine/learning.py`, bukan oleh opini.

Batas yang berlaku:
- Bobot penilaian hanya bergerak antara 0.5x dan 2x nilai awal; konsistensi merek tidak pernah di bawah 15%.
- Sebagian porsi selalu dipakai untuk eksplorasi supaya agen tidak terjebak pada satu formula.
- Eksperimen baru dinyatakan menang bila p < 0.10 dan setiap lengan punya sampel minimum. Selain itu hasilnya "belum terbukti".
- Identitas karakter tidak pernah dioptimalkan.

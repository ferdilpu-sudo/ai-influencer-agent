# Provider

## Status verifikasi (29 Desember 2026)

**Belum satu pun integrasi diuji dengan akun atau kunci asli.** Yang sudah dilakukan: bentuk request diuji dengan transport tiruan, dan dicocokkan dengan sumber di bawah.

| Provider | Dicocokkan dengan | Yang masih perlu dipastikan |
|---|---|---|
| Claude | SDK resmi `anthropic` 2.25 (dijalankan di tes) | mutu dan biaya nyata |
| Gemini gambar & video | SDK resmi `google-genai` 3.12; endpoint dihubungi dan menolak kunci palsu | dukungan `background` untuk Omni, harga, mutu wajah |
| Instagram | SDK resmi `facebook_business` 27.0.2 + ringkasan dokumentasi Meta | izin aplikasi, kuota akun (dokumen Meta menyebut 50 dan 100) |
| Facebook | sama | nama metrik insights video; nilai mentah disimpan di `raw` |
| TikTok | ringkasan dokumentasi resmi TikTok, tanpa SDK | refresh token dan endpoint `user/info` ditulis dari pengetahuan umum |

Halaman dokumentasi Meta, TikTok, dan Google tidak bisa dibuka langsung saat pengembangan karena dibatasi jaringan. Uji baca dulu dengan `influencer --mode live doctor --online`.

## Claude
`ant auth login   # or set ANTHROPIC_API_KEY`. Model di `config/agent.yaml`. Opus 5.6 mensyaratkan retensi data 30 hari. Bila pengaman menolak permintaan, server mencoba model cadangan otomatis (`fallbacks: "default"`).

## Gemini
`GEMINI_API_KEY` dari Google AI Studio.
- Gambar: `gemini-3.1-flash-image`, lalu versi Lite yang lebih murah.
- Video: `gemini-omni-1.2-flash`. Veo di Gemini API dilaporkan sudah dihentikan, jadi tidak dipakai.
- Harga di `config/providers.yaml` adalah perkiraan yang harus dicocokkan dengan halaman harga Google. Buku kas mencatat harga ini, bukan tagihan asli.

## Instagram
Akun Business/Creator yang tertaut ke Facebook Page, dan aplikasi Meta dengan izin publikasi konten, insights, dan akses Page. Isi `INSTAGRAM_USER_ID` dan token berumur panjang. Label AI resmi (`is_ai_generated`) selalu dikirim.

## Facebook Page
`FACEBOOK_PAGE_ID` dan token Page. Reels memakai label AI resmi. Untuk foto tidak ditemukan parameter setara, jadi pengungkapan lewat caption.

## TikTok
- **`draft` (default):** konten masuk inbox TikTok, kamu menekan Post. Untuk video, caption tidak ikut terkirim; salin dari `influencer posts`.
- **`direct`:** pedoman TikTok meminta persetujuan eksplisit kreator dan pilihan privasi manual. Aplikasi yang belum diaudit hanya bisa `SELF_ONLY`. Jadi otonomi penuh di TikTok bergantung pada hasil audit TikTok, bukan pada kode ini.
- Foto harus diambil dari domain yang sudah kamu verifikasi di TikTok.

## Aset publik
Gambar Instagram, foto Facebook, dan foto TikTok diambil platform lewat URL. Sajikan `storage/published/` di HTTPS dan isi `PUBLIC_ASSET_BASE_URL`. Video diunggah langsung dan tidak membutuhkannya.

## Riset
Memakai web search Claude. Tidak ada scraping Instagram atau TikTok, jadi angka viral yang presisi tidak tersedia.

## Mengganti provider
Tulis kelas dari `src/providers/base.py`, daftarkan di `src/providers/registry.py`, lalu urutkan di `config/providers.yaml`.

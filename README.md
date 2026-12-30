# BC Store

Website katalog aplikasi resmi **Ropick** bergaya Play Store, tayang di GitHub Pages:
**<https://ropick.github.io/>**

Menampilkan ikon, galeri gambar pratinjau, penjelasan fitur Bahasa Indonesia, catatan rilis,
ukuran file, checksum SHA-256, tombol **Download APK** (Android) atau **Download EXE** (Windows)
sekali klik, dan tombol donasi (QRIS / Sociabuzz).

## Aplikasi yang Ditampilkan Saat Ini

1. **BC Browser** — `ropick/bcbrowser-releases` (Browser + VPN WARP, Android)
2. **BC VPN** — `ropick/bc-vpn-releases` (VPN WireGuard murni STB/TV & HP, Android)
3. **OneKey Pro** — `ropick/YD1KTP-OneKey-Pro-` (Logbook QSO radio amatir, **Windows `.exe`**, aplikasi kurasi terbuka)
4. **BC Cleaner** — `ropick/bc-cleaner-releases` (Pembersih sampah Android bertampilan lembut, sumber tertutup, kategori `Alat`)
5. **Otomatis (Android saja)** — repo publik lain milik `ropick` yang menerbitkan GitHub Release ber-`.apk`
   akan ikut tampil otomatis sebagai kartu aplikasi tambahan (kecuali yang tercantum di `ignoreRepos`).

> **Privasi source code:** Auto-discovery hanya mencari paket `.apk` di GitHub Releases publik.
> Untuk aplikasi Android sumber tertutup (BC Browser, BC VPN, BC Cleaner), kode sumber tetap berada di repositori privat
> dan **tidak pernah** disalin atau ditautkan ke BC Store. Aplikasi terkurasi lain (mis. OneKey Pro yang
> memang open source) cukup didaftarkan manual di `apps.json` dengan `platform` & `assetExtensions`.

### Menambahkan aplikasi Windows (non-APK)

Agar aplikasi non-APK tidak tercampur otomatis, paket Windows hanya dimuat dari entri kurasi di `apps.json`:

- `"platform": "windows"`
- `"assetExtensions": [".exe", ".msi"]`
- `"assetContains": "Setup"` (opsional — potongan nama file installer yang diprioritaskan)
- `"downloadLabel": "Download EXE"`, `"osName": "Windows"`, `"osShort"`, `"osMin"`
- Pastikan rilis di GitHub Releases repo terkait benar-benar melampirkan file `.exe` installer siap pakai
  (bukan hanya `.zip` kode sumber) beserta `.sha256`.

## Cara Kerja Update Otomatis

- Workflow `.github/workflows/update-store.yml` berjalan otomatis **setiap 6 jam**, setiap kali
  `apps.json` / `templates/` / `scripts/` / `assets/` di-push, atau manual lewat tab **Actions → Sinkronkan Katalog BC Store → Run workflow**.
- Skrip `scripts/update_store.py` (Python stdlib, tanpa `pip install`) mengambil rilis terbaru yang
  memiliki paket yang sesuai (`assetExtensions`, default `.apk`), membaca ukuran file, versi, tanggal
  rilis (WIB), catatan rilis, dan file `.sha256` pendamping bila tersedia.
- Hasilnya ditulis ke `index.html` dan `data/catalog.json`, lalu di-commit kembali ke branch `main`.
- GitHub Pages menerbitkan isi branch `main` root `/` (mode `legacy` + `.nojekyll`) dalam kurang lebih 1 menit.

## Mengubah Deskripsi, Gambar, atau Menambah Kurasi Aplikasi

Semua teks promosi dan gambar dikatur di **`apps.json`**:

- `name`, `tagline`, `shortDesc`: nama, slogan singkat, dan deskripsi kartu.
- `description`: daftar paragraf penjelasan lengkap pada bagian detail.
- `features`: daftar fitur dengan tanda centang.
- `category`: kategori chip filter (contoh `Browser`, `VPN`, `Video`, `Lainnya`).
- `icon`: path lokal di `assets/icons/...` atau URL gambar.
- `screenshots`: daftar objek `{"src": "assets/screenshots/...", "alt": "..."}`.
- `releaseRepos`: daftar repo GitHub yang diperiksa rilisnya (urutan prioritas).
- `donation`: `{"type": "qris"}` atau `{"type": "sociabuzz", "url": "https://sociabuzz.com/..."}`.
- `ignoreRepos`: repo publik yang tidak ingin ikut di-auto-discovery.

Jika aplikasi baru muncul otomatis lewat auto-discovery namun Anda ingin memberinya ikon kustom,
galeri screenshot, dan deskripsi lengkap, cukup tambahkan entrinya ke array `apps` di `apps.json`
dengan `id` yang sama — entri kurasi akan selalu didahulukan.

Setelah mengedit `apps.json` atau mengganti gambar di `assets/`, push ke `main` — GitHub Actions
akan membuat ulang `index.html` secara otomatis.

## Menjalankan Secara Lokal

```bash
python3 scripts/update_store.py
# lalu buka index.html di browser, atau jalankan server lokal:
python3 -m http.server 8080
```

Opsional: set environment `GH_TOKEN` (atau `GITHUB_TOKEN`) berisi token GitHub agar tidak terkena
batas *rate limit* API anonim saat menjalankan skrip di komputer lokal.

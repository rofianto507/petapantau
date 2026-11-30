<p align="center">
  <img src="static/description/banner.png" alt="PetaPantau: Pemetaan Terpadu Pemantauan Keamanan Wilayah, D.I. Yogyakarta" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Odoo-19.0-714B67?logo=odoo&logoColor=white" alt="Odoo 19">
  <img src="https://img.shields.io/badge/versi-19.0.1.0.0-D4A537" alt="Versi 19.0.1.0.0">
  <img src="https://img.shields.io/badge/PostgreSQL-13%2B-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 13+">
  <img src="https://img.shields.io/badge/Leaflet-ECharts-199900?logo=leaflet&logoColor=white" alt="Leaflet dan ECharts">
  <img src="https://img.shields.io/badge/lisensi-LGPL--3-blue" alt="Lisensi LGPL-3">
</p>

<p align="center">
  <a href="#sembilan-peta">Peta</a> ·
  <a href="#peta-tematik">Peta Tematik</a> ·
  <a href="#fitur-pendukung">Fitur Pendukung</a> ·
  <a href="#akses-berbasis-peran">Hak Akses</a> ·
  <a href="#instalasi">Instalasi</a> ·
  <a href="#pengembangan">Pengembangan</a>
</p>

**PetaPantau** adalah modul Odoo 19 untuk pemetaan dan pemantauan keamanan wilayah D.I. Yogyakarta. Data diisi oleh satuan sesuai wewenangnya, lalu dipakai bersama oleh peta, angka ringkasan, grafik, tabel, dan laporan.

> [!IMPORTANT]
> Proyek ini berstatus **purwarupa**. Data demo adalah data contoh, bukan data resmi. Sebelum dipakai untuk operasional, baca [Sebelum dipakai di server](#sebelum-dipakai-di-server).

```mermaid
flowchart LR
    A["Satuan kerja<br/>(web dan ponsel)"] --> B["PetaPantau<br/>wewenang · wilayah · status"]
    B --> C["Dashboard peta<br/>dan daftar prioritas"]
    C --> D["Analisis AI (opsional)<br/>dan laporan PDF"]
```

---

## Sembilan Peta

| Peta | Pertanyaan yang dijawab |
|---|---|
| Peta Umum | Bagaimana susunan wilayah dan satuannya? |
| **Potensi Konflik** *(tematik)* | Isu mana yang memanas, belum diverifikasi, atau terlantar? |
| Kriminalitas | Di mana, jenis apa, dan kapan kejadian terkonsentrasi? |
| Bencana | Wilayah mana yang terdampak dan masih aktif? |
| Lalu Lintas | Di mana kejadian lalu lintas berulang? |
| Patroli | Sudahkah patroli hadir di area rawan? |
| **Pariwisata** *(tematik)* | Siapkah pengamanan destinasi menghadapi agenda? |
| **Pembinaan Pendidikan** *(tematik)* | Sekolah dan kampus mana yang perlu didatangi? |
| Lokasi Penting | Di mana objek dan fasilitas penting berada? |

**Di dashboard:**

- Penelusuran wilayah **Kabupaten/Kota → Kecamatan → Desa/Kelurahan** berbasis GeoJSON.
- Kartu KPI yang dapat diklik, grafik ECharts, tabel data, dan filter yang selaras dengan peta.
- **Heatmap** pada peta kriminalitas, lalu lintas, bencana, dan patroli.
- **Rawan vs Patroli**: jumlah kasus yang berjarak paling jauh 500 meter dari titik patroli. Ukuran ini menunjukkan kedekatan lokasi, bukan urutan waktu.
- Lapisan titik patroli, titik kriminalitas, dan heatmap pada peta Pariwisata dan Pendidikan.
- Overlay lokasi penting, *marker clustering*, tampilan responsif, dan posisi dashboard yang dipulihkan saat kembali dari rincian data.

---

## Peta Tematik

### Potensi Konflik
Isu dipetakan sebagai **area** yang dapat melintasi beberapa wilayah.

- Tingkat eskalasi *Laten → Memanas → Krisis → Pascakonflik*; setiap perubahan tingkat disertai alasan.
- Verifikasi, catatan perkembangan, dan rencana aksi dengan pelaksana serta tenggat.
- Penanda isu terlantar (Krisis 7 hari, Memanas 14 hari tanpa aktivitas) dan tindakan lewat tenggat.
- Visibilitas mengikuti satuan penanggung jawab. Isu diarsipkan, tidak dihapus.

### Pengamanan Pariwisata
- Destinasi berupa titik atau area, agenda pengamanan, dan kalender agenda.
- **Daftar periksa kesiapan** per destinasi untuk setiap agenda; yang belum siap tampil paling atas.
- Rekap kejadian di sekitar destinasi serta jarak garis lurus ke kantor polisi dan rumah sakit terdekat.
- Warna menyatakan kesiapan pengamanan, bukan tingkat kerawanan.

### Pembinaan Sekolah dan Kampus
- Status per lembaga: **Sudah Dibina** (6 bulan terakhir), **Perlu Diulang**, atau **Belum Pernah**.
- Rekap kejadian dalam radius 500 meter sebagai bahan memilih materi penyuluhan.
- Tidak menyimpan data pribadi pelajar; peserta dicatat sebagai jumlah.

---

## Fitur Pendukung

### Pengelolaan data
| Entitas | Isi |
|---|---|
| Kriminalitas | LP A/B, kategori dan sub kategori, jenis TKP, status perkara, tujuan (subdit), wilayah, koordinat |
| Bencana | Kategori, penyebab, tindak lanjut, status |
| Lalu Lintas | Kategori, jenis jalan, lokasi, penanggung jawab, status |
| Patroli | Wilayah, personel, titik lokasi bertanggal beserta foto, status |
| Lokasi Penting | Kategori berikon, alamat, kontak, koordinat |

- **Import LP**: wizard dua langkah yang membaca dokumen `.docx` Laporan Polisi A/B menjadi data Kriminalitas.
- Menentukan titik dan menggambar area langsung pada peta.
- Tampilan List, Form, Pivot, Graph, dan Calendar.

### Aplikasi patroli di ponsel
Aplikasi web (PWA) di `/petapantau`: ringkasan dan aktivitas tujuh hari, daftar dan input patroli, personel, titik lokasi berfoto, serta profil.

### Analisis AI dan laporan PDF
- Analisis mengikuti peta, filter, dan wilayah yang sedang dibuka, dan data yang akan dikirim dapat dilihat lebih dulu.
- Laporan PDF dilengkapi grafik dan tabel yang disusun dari data rekap, bukan dari jawaban AI.
- Memakai **Google Gemini**, yaitu layanan di luar server sendiri. Fitur ini opsional; peta tetap berjalan tanpa AI.
- Yang dikirim berupa rekap beserta nama wilayah, kategori, dan satuan, tanpa nama orang, No. LP, alamat, koordinat, atau teks isian. Nama destinasi, sekolah, dan kampus diganti kode. Penggantian ini bukan penyamaran penuh.
- Data Potensi Konflik **tidak dikirim secara bawaan** dan harus diizinkan khusus.
- Jawaban AI dapat keliru dan wajib diperiksa sebelum dipakai.

---

## Akses Berbasis Peran

| Grup | Cakupan utama |
|---|---|
| Administrator | Akses penuh |
| Polres | Data wilayah Polres dan Polsek jajarannya |
| Polsek | Data wilayah Polsek sendiri |
| Subdit | Kriminalitas sesuai subditnya |
| Subdit Patroli | Data patroli per subdit; memakai aplikasi ponsel atas nama Polda |
| Subdit Satintel | Potensi konflik seluruh DIY |
| Subdit Pamobvit | Pariwisata seluruh DIY |
| Subdit Binmas | Pembinaan pendidikan seluruh DIY |
| Dashboard Viewer | Hanya baca pada menu Maps, **kecuali Potensi Konflik** |
| Pengguna PetaPantau | Grup dasar |

Tabel ini ringkasan. Aturan rinci ada di folder `security/` dan di model terkait.

---

## Wilayah D.I. Yogyakarta

Terpasang otomatis saat instalasi (`data/wilayah_diy.xml`): **5 kabupaten/kota, 78 kecamatan (masing-masing satu Polsek), dan 438 desa/kelurahan** beserta batas GeoJSON.

| Satuan | Wilayah |
|---|---|
| Polda D.I. Yogyakarta | Satuan tingkat Polda (untuk subdit) |
| Polresta Yogyakarta | Kota Yogyakarta |
| Polresta Sleman | Kabupaten Sleman |
| Polres Bantul | Kabupaten Bantul |
| Polres Kulon Progo | Kabupaten Kulon Progo |
| Polres Gunungkidul | Kabupaten Gunungkidul |

Geometri dapat dibuat ulang dengan `tools/rebuild_geometry_hdx.py` (butuh `shapely` 2.1 atau lebih baru); id, kode, dan nama berasal dari `tools/generate_wilayah_diy.py`.

---

## Instalasi

### Kebutuhan

| Komponen | Keterangan |
|---|---|
| Odoo | 19.0 (modul bergantung pada `base`, `web`, `mail`) |
| PostgreSQL | 13 atau lebih baru |
| Python | `shapely` 2.0 atau lebih baru, dan `python-docx` untuk Import LP |
| wkhtmltopdf | 0.12.6 *patched Qt*, untuk laporan PDF |
| Koneksi keluar | Latar peta OpenStreetMap; Google Gemini bila AI digunakan |

### Langkah

1. Salin folder `petapantau` ke direktori addons Odoo 19.
2. Pasang dependensi Python:
   ```bash
   pip install python-docx "shapely>=2.0"
   ```
3. Instal modul (tambahkan `--with-demo` untuk data contoh):
   ```bash
   python odoo-bin -c odoo.conf -d <nama_database> -i petapantau
   ```
4. User `admin` otomatis masuk grup Administrator PetaPantau.

### Mengaktifkan Analisis AI (opsional)
Buka **Pengaturan → PetaPantau** sebagai administrator sistem, isi API Key Gemini, lalu gunakan **Tes Koneksi**. Model bawaan: `gemini-2.5-flash`. Tiap pengguna dibatasi 20 analisis per jam. Periksa ketentuan penggunaan data pada paket API sebelum memakai data asli, dan jangan menyimpan API Key di repositori.

### Data demo
Dengan `--with-demo` tersedia data contoh di wilayah DIY untuk semua peta, termasuk kejadian, patroli, potensi konflik, destinasi wisata, dan kegiatan pembinaan.

Akun demo mencakup `admin.demo` (Administrator), `viewer.demo` (Dashboard Viewer), serta akun contoh untuk Polres, Polsek, dan tiap jenis Subdit. Daftar login dan kata sandinya ada di [`demo/01_users.xml`](demo/01_users.xml).

> [!WARNING]
> Akun demo **hanya untuk komputer pengembangan**. Kata sandinya terbuka bagi siapa pun yang dapat membaca repositori ini.

### Sebelum dipakai di server
- Pasang **tanpa** data demo. Bila akun demo sudah terlanjur ada, nonaktifkan semuanya.
- Gunakan HTTPS, batasi akses jaringan, siapkan pencadangan terjadwal, dan uji pemulihannya.
- Lakukan pemeriksaan keamanan menyeluruh oleh pihak yang berkompeten.
- Tetapkan kebijakan pelindungan data pribadi dan penggunaan layanan AI eksternal.
- Server publik OpenStreetMap memiliki kebijakan pemakaian; untuk pemakaian operasional siapkan server peta sendiri atau penyedia berlangganan.
- Aplikasi ponsel mengunggah foto dalam base64. Bila memakai Nginx + ModSecurity dan unggahan terblokir, buat pengecualian aturan sesempit mungkin untuk endpoint unggah foto.

---

## Pengembangan

### Struktur modul
```
petapantau/
├── controllers/   # aplikasi ponsel (/petapantau)
├── data/          # sequence, wilayah DIY, data master peta tematik
├── demo/          # referensi, akun, dan data contoh
├── models/        # data operasional, peta tematik, analisis AI
├── report/        # laporan PDF analisis AI
├── security/      # grup, record rules, ACL
├── static/        # dashboard JS, aset aplikasi ponsel, library peta
├── tests/         # tes hak akses dan aturan data
├── tools/         # generator data dan skrip migrasi
├── utils/         # parser LP A / LP B
├── views/
└── wizard/        # import LP dan wizard peta tematik
```

### Tes
Mencakup hak akses dan aturan data untuk Potensi Konflik, Pariwisata, Pembinaan, serta Analisis AI. Jalankan dari folder `server` setiap kali mengubah model, `security/`, atau aturan akses. Sebaiknya di database pengembangan, karena nomor urut tetap terpakai.

```bash
python odoo-bin -c odoo.conf -d <database> -u petapantau --test-enable --test-tags /petapantau --stop-after-init --http-port=8099
```

Pastikan log menyebut jumlah tes yang berjalan, bukan nol (saat README ini ditulis ada 84 tes). Exit code 0 dengan `of 0 tests` berarti filter tidak cocok. Di Git Bash, awali perintah dengan `MSYS_NO_PATHCONV=1`.

### Aturan keamanan tampilan
- Data (nama, catatan, alamat, dan lain-lain) wajib lewat `escapeHtml()` di `static/src/js/dashboard_helpers.js` sebelum masuk ke HTML; di aplikasi ponsel gunakan `_esc()`.
- Jangan menyarangkan *template string* di JavaScript: pemadat aset Odoo membuang spasi di dalamnya.

---

## Kredit dan Lisensi

- Batas wilayah: [COD-AB Indonesia](https://data.humdata.org/dataset/cod-ab-idn), Badan Pusat Statistik (BPS) melalui OCHA/HDX, lisensi CC BY-IGO. Desa/kelurahan disederhanakan bersama sehingga batas bersama tetap berimpit, lalu digabung menjadi kecamatan dan kabupaten agar ketiga tingkat konsisten tanpa celah maupun tumpang tindih.
- Peta latar: © kontributor [OpenStreetMap](https://www.openstreetmap.org/copyright).

© 2026 [fendira.net](https://fendira.net). Dilisensikan di bawah [LGPL-3](https://www.gnu.org/licenses/lgpl-3.0.html).
